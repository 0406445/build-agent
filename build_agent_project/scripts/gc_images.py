#!/usr/bin/env python3
"""按保留策略清理 Agent 版本镜像。

默认保留：
- 所有 release 引用的镜像（active + archived，保证回滚可用）；
- 每个 Agent 最新 N 个带镜像的 draft 版本（Builder 调试）；
- 仍被 thread / 活跃 runtime 引用的镜像。

删除：
- 既不是 release、也不是最新 draft、也没有 thread/runtime 引用的版本镜像；
- 版本已删除的孤儿镜像。

用法（从 apps/api 运行，复用后端依赖）：
    cd apps/api && uv run python ../../scripts/gc_images.py --dry-run
    cd apps/api && uv run python ../../scripts/gc_images.py

不会动其他项目的镜像；不会动 aegra 主库/草稿库。
"""

from __future__ import annotations

import argparse
import asyncio

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.services.image_gc import prune_agent_images


async def main(dry_run: bool, keep_drafts: int) -> int:
    async with SessionLocal() as session:
        result = await prune_agent_images(
            session, keep_drafts=keep_drafts, dry_run=dry_run
        )
    keep = result["keep"]
    print(f"agent images: {result['total_images']}")
    print(
        "keep: "
        f"release={keep['release']} "
        f"draft={keep['draft']} "
        f"thread={keep['thread']} "
        f"runtime={keep['runtime']} "
        f"(去重后 {keep['total']})"
    )
    print(f"to remove: {len(result['to_remove'])}")
    for item in result["to_remove"]:
        print(f"  {item['tag']}  agent={item['agent']}  {item['reason']}")
    for item in result.get("to_retag", []):
        print(f"  retag {item['from']} -> {item['to']}  agent={item['agent']}")
    for item in result["skipped"]:
        print(f"  skip {item['tag']}: {item['error']}")
    if dry_run:
        print("dry-run: nothing changed")
    else:
        print(
            f"removed: {result['removed']}, retagged: {result.get('retagged', 0)}, "
            f"containers: {result.get('containers_removed', 0)}"
        )
    return 0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="按保留策略清理 Agent 版本镜像")
    parser.add_argument("--dry-run", action="store_true", help="只预览，不删除")
    parser.add_argument(
        "--keep-drafts",
        type=int,
        default=None,
        help="每个 Agent 保留的最新 draft 版本数（默认取 IMAGE_KEEP_DRAFTS，当前 1）",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    keep = args.keep_drafts
    if keep is None:
        keep = get_settings().image_keep_drafts
    raise SystemExit(asyncio.run(main(args.dry_run, max(0, keep))))
