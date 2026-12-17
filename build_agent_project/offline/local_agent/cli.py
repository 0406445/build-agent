"""CLI entry point for `agentctl-local`."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from . import __version__, bundle, check as check_mod, client, scaffold, store


def _normalize(argv: list[str]) -> list[str]:
    moved: list[str] = []
    rest: list[str] = []
    for arg in argv:
        if arg == "--json":
            moved.append(arg)
        else:
            rest.append(arg)
    return moved + rest


def _output(data: Any, human: str | None = None, as_json: bool = False) -> None:
    if as_json or human is None:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(human)


def cmd_init(args: argparse.Namespace) -> None:
    target = Path(args.path).expanduser()
    name = args.name or target.resolve().name or "my-agent"
    result = scaffold.init_project(
        target,
        name=name,
        agent_id=args.agent_id,
        server=args.server,
        force=args.force,
    )
    human = (
        f"Agent 项目已初始化：{result['root']}\n"
        f"下一步：编辑 agent/ 后运行 `agentctl-local check`"
    )
    _output(result, human, args.json)


def cmd_check(args: argparse.Namespace) -> None:
    root = check_mod.resolve_root(args.path)
    result = check_mod.check_project(root, run_runtime=not args.no_runtime)
    if args.json:
        _output(result, as_json=True)
    else:
        print(check_mod.summary(result))
    if not result["ok"]:
        raise SystemExit(1)


def cmd_pack(args: argparse.Namespace) -> None:
    root = check_mod.resolve_root(args.path)
    out = (
        Path(args.out).expanduser()
        if args.out
        else root / "agent-bundle.zip"
    )
    payload, files = bundle.build_zip(root, out)
    result = {
        "root": str(root),
        "out": str(out.resolve()),
        "files": files,
        "size": len(payload),
    }
    human = f"已打包：{out}（{len(payload)} 字节，{len(files)} 个文件）"
    _output(result, human, args.json)


def cmd_push(args: argparse.Namespace) -> None:
    root = check_mod.resolve_root(args.path)
    config = store.read_config(root)
    server = (
        args.server
        or os.environ.get("AGENT_BUILDER_URL")
        or config.get("server")
        or client.DEFAULT_SERVER
    )
    agent_id = (
        args.agent_id
        or os.environ.get("AGENT_BUILDER_AGENT_ID")
        or config.get("agent_id")
    )
    token = args.token or os.environ.get("AGENT_BUILDER_TOKEN") or ""

    if args.dry_run and args.confirm:
        raise SystemExit("--dry-run 与 --confirm 只能选一个")
    if not args.dry_run and not args.confirm:
        raise SystemExit("上传会覆盖平台草稿工作区，请加 --confirm（或先 --dry-run 预览）。")
    if not agent_id:
        raise SystemExit("需要 --agent-id <id>，或设置 AGENT_BUILDER_AGENT_ID，或在 .agentbuilder/agent.json 写入 agent_id")

    payload, files = bundle.build_zip(root)
    normalized = client.normalize_server(server)
    target = f"{normalized}/agents/{agent_id}/code/archive"

    if args.dry_run:
        result = {
            "dry_run": True,
            "root": str(root),
            "server": normalized,
            "agent_id": agent_id,
            "target": target,
            "files": files,
            "size": len(payload),
        }
        human = (
            f"预览上传目标：{target}\n"
            f"文件（{len(files)} 个，{len(payload)} 字节）：\n"
            + "\n".join(f"  - {name}" for name in files)
        )
        _output(result, human, args.json)
        return

    result = client.upload_archive(
        normalized,
        agent_id,
        payload,
        token=token,
        filename=f"{(config.get('name') or root.name)}.zip",
    )
    store.write_config(root, {"agent_id": agent_id, "server": normalized})
    human = (
        f"已上传到平台：agent {agent_id}\n"
        f"文件数：{result.get('files_count')}  snapshot：{result.get('snapshot_id')}"
    )
    _output(result, human, args.json)


def build_parser(prog: str | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=prog, description="Agent Builder 本地 CLI")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="用最小模板初始化本地 Agent 项目")
    p.add_argument("path", nargs="?", default=".", help="目标目录，默认当前目录")
    p.add_argument("--name", help="Agent 名称（只保存到本地配置）")
    p.add_argument("--agent-id", help="平台 Agent id")
    p.add_argument("--server", help="平台 API 根地址，如 http://localhost:7101/api")
    p.add_argument("--force", action="store_true", help="允许覆盖已有 Agent 项目")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("check", help="检查平台契约并本地 import 自检")
    p.add_argument("path", nargs="?", help="Agent 项目目录，默认向上查找")
    p.add_argument("--no-runtime", action="store_true", help="只做静态检查，不运行 uv import")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("pack", help="打包运行时代码为 zip")
    p.add_argument("path", nargs="?", help="Agent 项目目录，默认向上查找")
    p.add_argument("-o", "--out", help="输出 zip 路径，默认 <项目>/agent-bundle.zip")
    p.set_defaults(func=cmd_pack)

    p = sub.add_parser("push", help="上传代码到平台 Agent 草稿工作区")
    p.add_argument("path", nargs="?", help="Agent 项目目录，默认向上查找")
    p.add_argument("--agent-id", dest="agent_id", help="平台 Agent id")
    p.add_argument("--server", help="平台 API 根地址")
    p.add_argument("--token", help="X-API-Key（或 AGENT_BUILDER_TOKEN）")
    p.add_argument("--dry-run", action="store_true", help="只预览将上传的文件")
    p.add_argument("--confirm", action="store_true", help="确认上传")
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
            print(
                json.dumps(
                    {"error": {"code": type(exc).__name__, "message": str(exc)}},
                    ensure_ascii=False,
                )
            )
        else:
            print(f"错误：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
