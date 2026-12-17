"""`ragctl local` 子命令实现。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from . import bundle, catalog as catalog_mod, ingest, plan as plan_mod, search, store


def _normalize(argv: list[str]) -> list[str]:
    moved: list[str] = []
    rest: list[str] = []
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--json":
            moved.append(arg)
            index += 1
            continue
        if arg == "--path":
            moved.append(arg)
            if index + 1 < len(argv):
                moved.append(argv[index + 1])
                index += 2
            else:
                index += 1
            continue
        if arg.startswith("--path="):
            moved.append(arg)
            index += 1
            continue
        rest.append(arg)
        index += 1
    return moved + rest


def _resolve_root(path: str | None, *, init: bool = False) -> Path:
    if path:
        base = Path(path).expanduser()
        if base.name == store.ROOT_NAME:
            return base
        return base / store.ROOT_NAME
    if init:
        return Path.cwd() / store.ROOT_NAME
    return store.find_root()


def _ensure_root(root: Path) -> dict[str, Any]:
    kb = store.read_kb(root)
    if not kb:
        raise SystemExit(f"本地知识库不存在：{root}\n先运行：ragctl local init --name <name>")
    return kb


def _output(data: Any, human: str | None = None, as_json: bool = False) -> None:
    if as_json or human is None:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(human)


def cmd_init(args: argparse.Namespace) -> None:
    root = _resolve_root(args.path, init=True)
    if (root / store.KB_FILE).is_file():
        _output({"root": str(root), "exists": True}, f"本地知识库已存在：{root}", args.json)
        return
    store.init_root(root, args.name, args.description)
    _output(
        {"root": str(root), "name": args.name},
        f"本地知识库已初始化：{root}\n下一步：ragctl local add <文件或目录>",
        args.json,
    )


def cmd_add(args: argparse.Namespace) -> None:
    root = _resolve_root(args.path)
    kb = _ensure_root(root)
    if args.kb and kb.get("name") != args.kb:
        raise SystemExit(f"当前知识库是「{kb.get('name')}」，不是「{args.kb}」")
    if not args.paths:
        raise SystemExit("至少给一个文件/目录：ragctl local add ./docs")
    result = ingest.add_paths(root, args.paths, include=args.include)
    human = (
        f"新增 {result['added']} 个源文件，跳过 {result['skipped']} 个。\n"
        f"下一步：ragctl local build"
    )
    if result["errors"]:
        human += "\n错误：\n" + "\n".join(f"- {item['path']}: {item['error']}" for item in result["errors"])
    _output(result, human, args.json)


def cmd_build(args: argparse.Namespace) -> None:
    root = _resolve_root(args.path)
    _ensure_root(root)
    result = ingest.build(root, embed=not args.no_embed, force=args.force)
    human = (
        f"构建完成：{result['documents']} 个文档，{result['chunks']} 个切片，"
        f"{result['embedded']} 个向量；跳过 {result['skipped']}，失败 {result['failed']}。"
    )
    if result["embedding_error"]:
        human += f"\n提示：{result['embedding_error']}"
    if result["errors"]:
        human += "\n错误：\n" + "\n".join(f"- {item['path']}: {item['error']}" for item in result["errors"])
    _output(result, human, args.json)


def cmd_status(args: argparse.Namespace) -> None:
    root = _resolve_root(args.path)
    kb = _ensure_root(root)
    data = search.status(root)
    if args.json:
        _output(data, as_json=True)
        return
    published = kb.get("published") or {}
    lines = [
        f"知识库：{kb.get('name')}  ({root})",
        f"文档：{data['documents']}  切片：{data['chunks']}  向量：{data['embedded_chunks']}",
        f"embedding：{data['embedding_model'] or '未启用'}  dim={data['embedding_dim']}",
        f"构建时间：{data['built_at'] or '未构建'}",
    ]
    if published:
        lines.append(f"已推送：{published.get('server')} / KB {published.get('kb_id')} / {published.get('at')}")
    print("\n".join(lines))


def cmd_search(args: argparse.Namespace) -> None:
    root = _resolve_root(args.path)
    _ensure_root(root)
    data = search.search(root, args.query, top_k=args.top_k, mode=args.mode)
    if args.json:
        _output(data, as_json=True)
        return
    print(f"query: {args.query}  mode={data['mode']}  hits={len(data['hits'])}")
    for hit in data["hits"]:
        heading = f" / {hit['heading']}" if hit.get("heading") else ""
        print(f"\n[{hit['score']}] {hit['filename']}{heading}  ({hit['sources']})")
        print(hit["content"][:500])


def cmd_ask(args: argparse.Namespace) -> None:
    root = _resolve_root(args.path)
    _ensure_root(root)
    data = search.ask(root, args.question, top_k=args.top_k)
    if args.json:
        _output(data, as_json=True)
        return
    print(data["answer"])
    if data["citations"]:
        print("\n引用：")
        for item in data["citations"]:
            heading = f" / {item['heading']}" if item.get("heading") else ""
            print(f"- {item['filename']}{heading}: {item['snippet'][:120]}")


def cmd_export(args: argparse.Namespace) -> None:
    root = _resolve_root(args.path)
    _ensure_root(root)
    out = Path(args.out).expanduser() if args.out else root / "publish" / "kb.bundle.zip"
    data = bundle.export_bundle(root, out, with_embeddings=args.with_embeddings)
    _output(data, f"bundle 已导出：{data['bundle']}（{data['documents']} 文档 / {data['chunks']} 切片）", args.json)


def cmd_push(args: argparse.Namespace) -> None:
    root = _resolve_root(args.path)
    kb = _ensure_root(root)
    if not args.dry_run and not args.confirm:
        raise SystemExit("推送会写入服务器，请加 --confirm（或先 --dry-run 预览）。")
    if not args.server:
        raise SystemExit("需要 --server http://host:7201/api")
    if not args.target_kb and not args.create_kb:
        raise SystemExit("需要 --target-kb <id> 或 --create-kb <name>")
    api_key = args.api_key or os.environ.get("RAG_API_KEY", "")
    data = bundle.push(
        root,
        server=args.server,
        target_kb=args.target_kb or "",
        create_name=args.create_kb or kb.get("name", ""),
        mode=args.mode,
        api_key=api_key,
        dry_run=args.dry_run,
        prune=args.prune,
        with_embeddings=args.with_embeddings,
        wait=args.wait,
    )
    if args.json:
        _output(data, as_json=True)
        return
    if args.dry_run:
        print("预览结果：")
        print(json.dumps(data["result"], ensure_ascii=False, indent=2))
    else:
        print(f"已推送：{data['target_kb']}")
        print(json.dumps(data["result"], ensure_ascii=False, indent=2)[:3000])


def cmd_catalog(args: argparse.Namespace) -> None:
    data = catalog_mod.catalog()
    if args.json:
        _output(data, as_json=True)
        return
    print("知识库类型：")
    for item in data["kb_types"]:
        print(f"  - {item['id']:<16} {item['name']}：{item['description']}")
    print("\n引擎：")
    for item in data["engines"]:
        print(f"  - {item['name']:<12} {item['kind']:<8} {', '.join(item['best_for'])}")
    print("\n模式：local / server（详见 --json）")


def cmd_plan(args: argparse.Namespace) -> None:
    data = plan_mod.build_plan(args.data, args.goal)
    if args.save:
        out = Path(args.save).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.json:
        _output(data, as_json=True)
    else:
        print(plan_mod.plan_summary(data))
        if args.save:
            print(f"\nBuild Plan 已保存：{Path(args.save).expanduser()}")


def build_parser(prog: str | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=prog, description="本地知识库 CLI")
    parser.add_argument("--path", help="项目目录或 .ragstudio 路径")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("catalog", help="查看平台支持的 KB 类型与引擎")
    p.set_defaults(func=cmd_catalog)

    p = sub.add_parser("plan", help="扫描数据并生成 Build Plan")
    p.add_argument("data", help="数据目录或文件")
    p.add_argument("--goal", required=True, help="业务目标，例如：客服任务执行知识库")
    p.add_argument("--save", help="保存 build-plan.json")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("init", help="初始化本地知识库")
    p.add_argument("--name", required=True)
    p.add_argument("--description", default="")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("add", help="添加文件/目录/zip 到 sources")
    p.add_argument("paths", nargs="+")
    p.add_argument("--kb")
    p.add_argument("--include", help="glob，例如 '**/*.md'")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("build", help="解析/清洗/切片/建索引")
    p.add_argument("--no-embed", action="store_true", help="只建 FTS，不做向量")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("status", help="查看本地知识库状态")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("search", help="检索")
    p.add_argument("query")
    p.add_argument("--top-k", dest="top_k", type=int, default=8)
    p.add_argument("--mode", choices=["hybrid", "keyword", "vector"], default="hybrid")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("ask", help="检索 + 可选 LLM 回答")
    p.add_argument("question")
    p.add_argument("--top-k", dest="top_k", type=int, default=6)
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("export", help="导出 bundle.zip")
    p.add_argument("--out")
    p.add_argument("--with-embeddings", action="store_true")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("push", help="推送到 RAG Studio 服务器")
    p.add_argument("--server", required=True)
    p.add_argument("--target-kb", dest="target_kb")
    p.add_argument("--create-kb", dest="create_kb")
    p.add_argument("--mode", choices=["bundle", "source"], default="bundle")
    p.add_argument("--api-key", dest="api_key")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--confirm", action="store_true")
    p.add_argument("--prune", action="store_true")
    p.add_argument("--with-embeddings", action="store_true")
    p.add_argument("--wait", action=argparse.BooleanOptionalAction, default=True)
    p.set_defaults(func=cmd_push)

    return parser


def main(argv: list[str] | None = None, prog: str | None = None) -> int:
    argv = _normalize(list(sys.argv[1:] if argv is None else argv))
    args = build_parser(prog=prog).parse_args(argv)
    try:
        args.func(args)
        return 0
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        if getattr(args, "json", False):
            print(json.dumps({"error": {"code": type(exc).__name__, "message": str(exc)}}, ensure_ascii=False))
        else:
            print(f"错误：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
