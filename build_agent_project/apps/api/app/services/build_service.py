"""Docker 构建 + 图提取（CONTRACTS §2.3/§5/§8）。

约定：**用户代码只在容器里 import**，API 进程永远不 import 用户代码。
"""

from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.agent import Agent, AgentVersion, Draft
from app.models.build import Build, GraphSnapshot, WorkspaceSnapshot
from app.services.agent_image import image_ref, image_tag
from app.services.code_source import workspace_dir
from app.services.design_review import review_design
from app.services.graph_labeler import auto_label
from app.services.graph_normalize import (
    apply_fallbacks,
    graph_hash,
    graph_review,
    normalize_graph,
    validate_graph,
)

META = '''\
"""构建期注入的元信息脚本：graph / tools / tool-test。"""

import importlib
import json
import sys


def _load():
    with open("/app/langgraph.json", encoding="utf-8") as fh:
        config = json.load(fh)
    graphs = config.get("graphs") or {}
    if not graphs:
        raise SystemExit("langgraph.json has no graphs")
    _graph_id, spec = next(iter(graphs.items()))
    path = spec if isinstance(spec, str) else str(spec.get("path", ""))
    module_path, _, attr = path.partition(":")
    module_name = module_path[2:] if module_path.startswith("./") else module_path
    module_name = module_name.removesuffix(".py").replace("/", ".")
    module = importlib.import_module(module_name)
    return (
        getattr(module, attr or "graph"),
        getattr(module, "NODE_LABELS", {}) or {},
        getattr(module, "NODE_DESCRIPTIONS", {}) or {},
        getattr(module, "EDGE_LABELS", {}) or {},
        getattr(module, "EDGE_DESCRIPTIONS", {}) or {},
    )


def graph_cmd() -> None:
    graph, labels, descriptions, edge_labels, edge_descriptions = _load()
    drawing = graph.get_graph(xray=True)
    print("###GRAPH_JSON###")
    print(json.dumps(drawing.to_json()))
    print("###MERMAID###")
    print(drawing.draw_mermaid())
    print("###LABELS###")
    print(json.dumps(labels, ensure_ascii=False))
    print("###DESCRIPTIONS###")
    print(json.dumps(descriptions, ensure_ascii=False))
    print("###EDGE_LABELS###")
    print(json.dumps(edge_labels, ensure_ascii=False))
    print("###EDGE_DESCRIPTIONS###")
    print(json.dumps(edge_descriptions, ensure_ascii=False))


def _tools():
    from agent.tools import TOOLS

    return TOOLS


def tools_cmd() -> None:
    payload = [
        {
            "name": tool.name,
            "description": tool.description,
            "args_schema": tool.args_schema.model_json_schema(),
        }
        for tool in _tools()
    ]
    print(json.dumps(payload, ensure_ascii=False))


def test_cmd(raw: str) -> None:
    try:
        request = json.loads(raw)
        name = request["tool"]
        args = request.get("args") or {}
        matches = [tool for tool in _tools() if tool.name == name]
        if not matches:
            raise ValueError(f"tool not found: {name}")
        result = matches[0].invoke(args)
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False, default=str))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        raise SystemExit(1) from None


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "graph"
    if command == "graph":
        graph_cmd()
    elif command == "tools":
        tools_cmd()
    elif command == "test":
        test_cmd(sys.argv[2] if len(sys.argv) > 2 else "{}")
    else:
        raise SystemExit(f"unknown command: {command}")


if __name__ == "__main__":
    main()
'''

DOCKERFILE = """\
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install --no-cache-dir uv aegra-cli
WORKDIR /app
COPY . /app
RUN if [ -f pyproject.toml ]; then uv pip install --system .; \\
    elif [ -f requirements.txt ]; then uv pip install --system -r requirements.txt; \\
    else uv pip install --system langgraph langchain-core; fi
"""

COPY_IGNORE = shutil.ignore_patterns(
    ".git", ".venv", "venv", "__pycache__", "*.pyc", "node_modules", "dist",
    ".pytest_cache", ".attachments",
)


class BuildError(Exception):
    def __init__(self, message: str, code: str = "BUILD_FAILED") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


async def _run_command(
    cmd: list[str], timeout: int, cwd: Path | None = None
) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        cwd=str(cwd) if cwd is not None else None,
    )

    async def collect() -> str:
        chunks: list[str] = []
        assert proc.stdout is not None
        while True:
            line = await proc.stdout.readline()
            if not line:
                break
            chunks.append(line.decode(errors="replace"))
        return "".join(chunks)

    try:
        output = await asyncio.wait_for(collect(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise BuildError(f"timeout after {timeout}s: {' '.join(cmd)}") from None
    code = await proc.wait()
    return code, output


def _prepare_context(workspace: Path) -> Path:
    if not workspace.is_dir():
        raise BuildError(f"workspace not found: {workspace}")
    if not any(workspace.iterdir()):
        raise BuildError("workspace is empty; upload code first")

    context = Path(tempfile.mkdtemp(prefix="builder-build-"))
    for item in workspace.iterdir():
        if item.name in {".git", ".venv", "node_modules", ".attachments"}:
            continue
        target = context / item.name
        if item.is_dir():
            shutil.copytree(item, target, ignore=COPY_IGNORE)
        else:
            shutil.copy2(item, target)
    (context / "Dockerfile").write_text(DOCKERFILE, encoding="utf-8")
    (context / ".builder_meta.py").write_text(META, encoding="utf-8")
    return context


def _parse_extraction(
    output: str,
) -> tuple[
    dict[str, Any], str, dict[str, str], dict[str, str], dict[str, str], dict[str, str]
]:
    if "###GRAPH_JSON###" not in output:
        raise BuildError("graph extraction produced no output:\n" + output[-2000:])
    _, rest = output.split("###GRAPH_JSON###", 1)
    raw_text, _, rest = rest.partition("###MERMAID###")
    mermaid, _, rest = rest.partition("###LABELS###")
    labels_text, _, rest = rest.partition("###DESCRIPTIONS###")
    descriptions_text, _, rest = rest.partition("###EDGE_LABELS###")
    edge_labels_text, _, edge_descriptions = rest.partition("###EDGE_DESCRIPTIONS###")
    try:
        raw = json.loads(raw_text.strip())
    except json.JSONDecodeError as exc:
        raise BuildError(f"invalid graph json: {exc}") from exc
    try:
        label_map = json.loads(labels_text.strip() or "{}")
    except json.JSONDecodeError:
        label_map = {}
    try:
        description_map = json.loads(descriptions_text.strip() or "{}")
    except json.JSONDecodeError:
        description_map = {}
    try:
        edge_label_map = json.loads(edge_labels_text.strip() or "{}")
    except json.JSONDecodeError:
        edge_label_map = {}
    try:
        edge_description_map = json.loads(edge_descriptions.strip() or "{}")
    except json.JSONDecodeError:
        edge_description_map = {}
    return (
        raw,
        mermaid.strip(),
        label_map,
        description_map,
        edge_label_map,
        edge_description_map,
    )


async def _write_logs(build_id: uuid.UUID, logs: str) -> None:
    async with SessionLocal() as session:
        build = await session.get(Build, build_id)
        if build is not None:
            build.logs = logs
            await session.commit()


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def run_build(build_id: uuid.UUID, version_id: uuid.UUID, agent_id: uuid.UUID) -> None:
    """后台构建任务。

    重要：**不要在 docker build 期间持有数据库连接**。构建可能持续几分钟，
    长连接会被网络/数据库回收，导致日志写入失败、build 永远卡在 running。
    每次读写都用短会话。
    """
    settings = get_settings()
    started = time.monotonic()
    context: Path | None = None
    logs: list[str] = []

    async with SessionLocal() as session:
        build = await session.get(Build, build_id)
        version = await session.get(AgentVersion, version_id)
        agent = await session.get(Agent, agent_id)
        draft = await session.scalar(select(Draft).where(Draft.agent_id == agent_id))
        if build is None or version is None or draft is None:
            return
        agent_slug = agent.slug if agent is not None else "agent"
        version_number = version.number
        workspace = workspace_dir(draft)
        requirement = dict(draft.requirement or {})
        design: dict[str, Any] | None = None
        design_path = workspace / "design.json"
        if design_path.is_file():
            try:
                design = json.loads(design_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                design = None
        build.status = "running"
        await session.commit()

    def log(text: str) -> None:
        logs.append(text)

    try:
        context = _prepare_context(workspace)
        image_name = image_ref(agent_slug, version_number, version_id, "draft")
        log(f"$ docker build ({context})\n")

        code, output = await _run_command(
            [
                settings.docker_bin,
                "build",
                "--progress=plain",
                "-t",
                image_name,
                "--label",
                "com.agent-builder.top=agent-builder",
                "--label",
                "com.agent-builder.group=agents",
                "--label",
                "com.agent-builder.stack=agent-image",
                "--label",
                f"com.agent-builder.agent-id={agent_id}",
                "--label",
                f"com.agent-builder.agent-slug={agent_slug}",
                "--label",
                f"com.agent-builder.version-id={version_id}",
                "--label",
                f"com.agent-builder.version-number={version_number}",
                "--label",
                f"com.agent-builder.image-tag={image_tag(agent_slug, version_number, version_id, 'draft')}",
                "-f",
                "Dockerfile",
                ".",
            ],
            timeout=settings.build_timeout_seconds,
            cwd=context,
        )
        log(output)
        await _write_logs(build_id, "".join(logs))
        if code != 0:
            raise BuildError(f"docker build exited with {code}")

        code, output = await _run_command(
            [
                settings.docker_bin,
                "image",
                "inspect",
                "-f",
                "{{.Id}}",
                image_name,
            ],
            timeout=30,
        )
        image_digest = output.strip()
        if code != 0 or not image_digest:
            raise BuildError("cannot resolve image digest")

        log("\n$ docker run (extract graph)\n")
        code, output = await _run_command(
            [
                settings.docker_bin,
                "run",
                "--rm",
                "--network",
                "none",
                "--memory",
                "1g",
                "--cpus",
                "2",
                "--pids-limit",
                "256",
                "-e",
                "PYTHONUNBUFFERED=1",
                image_name,
                "python",
                "/app/.builder_meta.py",
                "graph",
            ],
            timeout=settings.extract_timeout_seconds,
        )
        log(output)
        await _write_logs(build_id, "".join(logs))
        if code != 0:
            raise BuildError(f"graph extraction exited with {code}")

        (
            raw_graph,
            mermaid,
            labels,
            descriptions,
            edge_labels,
            edge_descriptions,
        ) = _parse_extraction(output)
        graph = normalize_graph(
            raw_graph, labels, descriptions, edge_labels, edge_descriptions
        )

        if settings.graph_labeler_enabled:
            try:
                code_parts: list[str] = []
                for relative in ("agent/graph.py", "agent/tools.py", "agent/nodes.py"):
                    target = workspace / relative
                    if target.is_file():
                        code_parts.append(f"# {relative}\n" + target.read_text(errors="replace"))
                async with SessionLocal() as session:
                    from app.services.settings import resolved_model

                    cfg = await resolved_model(session)
                graph, changed = await auto_label(
                    graph, requirement, "\n\n".join(code_parts), cfg
                )
                log(f"\n[labels] auto-labeled {changed} nodes/edges\n")
            except Exception as exc:  # noqa: BLE001 - 标注失败不应让构建失败
                log(f"\n[labels] auto-label skipped: {type(exc).__name__}: {exc}\n")

        if design is not None:
            design_issues = review_design(design)
            log(
                "\n[design] "
                + json.dumps(
                    {"issues": design_issues, "count": len(design_issues)},
                    ensure_ascii=False,
                )
                + "\n"
            )
        elif requirement:
            log("\n[design] missing design.json\n")

        apply_fallbacks(graph)
        review = graph_review(graph)
        log("\n[review] " + json.dumps(review, ensure_ascii=False) + "\n")
        errors = validate_graph(graph)

        async with SessionLocal() as session:
            build = await session.get(Build, build_id)
            version = await session.get(AgentVersion, version_id)
            if build is None or version is None:
                return

            snapshot = await session.scalar(
                select(GraphSnapshot).where(GraphSnapshot.agent_version_id == version_id)
            )
            if snapshot is None:
                snapshot = GraphSnapshot(
                    agent_version_id=version_id,
                    graph_json=graph,
                    mermaid=mermaid,
                    hash=graph_hash(graph),
                )
                session.add(snapshot)
            else:
                snapshot.graph_json = graph
                snapshot.mermaid = mermaid
                snapshot.hash = graph_hash(graph)

            now = _now()
            version.image_digest = image_digest
            version.built_at = now
            if errors:
                version.status = "draft_built"
                version.validation_error = {"code": "GRAPH_INVALID", "errors": errors}
                build.status = "succeeded"
                build.error = {
                    "code": "GRAPH_INVALID",
                    "message": "graph validation failed",
                    "details": {"errors": errors},
                }
            else:
                version.status = "draft_validated"
                version.validated_at = now
                version.validation_error = None
                build.status = "succeeded"
                build.error = None
            if design is not None:
                draft = await session.scalar(select(Draft).where(Draft.agent_id == agent_id))
                if draft is not None:
                    draft.design = design
            build.logs = "".join(logs)
            build.finished_at = now
            build.duration_ms = int((time.monotonic() - started) * 1000)
            await session.commit()

            # 新版本构建完成后停掉同一 Agent 旧版本的 draft 运行时，释放 Postgres 连接。
            from app.services.runtime_manager import stop_other_draft_runtimes

            stopped_runtimes = await stop_other_draft_runtimes(
                session, agent_id, keep_version_id=version_id
            )
            image_removed = 0
            try:
                from app.services.image_gc import prune_agent_images

                gc_result = await prune_agent_images(session)
                image_removed = int(gc_result.get("removed") or 0)
            except Exception as exc:  # noqa: BLE001 - 镜像回收失败不应让构建失败
                log(f"\n[images] gc skipped: {type(exc).__name__}: {exc}\n")
            if stopped_runtimes or image_removed:
                build = await session.get(Build, build_id)
                if build is not None:
                    extra = ""
                    if stopped_runtimes:
                        extra += (
                            f"\n[runtime] stopped {stopped_runtimes} old draft runtime(s)\n"
                        )
                    if image_removed:
                        extra += f"\n[images] removed {image_removed} old image(s)\n"
                    build.logs = (build.logs or "") + extra
                    await session.commit()

    except BuildError as exc:
        log(f"\nBUILD FAILED: {exc.message}\n")
        await _fail_build(build_id, version_id, logs, exc.code, exc.message, started)
    except Exception as exc:  # noqa: BLE001
        log(f"\nBUILD ERROR: {type(exc).__name__}: {exc}\n")
        await _fail_build(build_id, version_id, logs, "BUILD_FAILED", str(exc), started)
    finally:
        if context is not None:
            shutil.rmtree(context, ignore_errors=True)


async def _fail_build(
    build_id: uuid.UUID,
    version_id: uuid.UUID,
    logs: list[str],
    code: str,
    message: str,
    started: float,
) -> None:
    async with SessionLocal() as session:
        build = await session.get(Build, build_id)
        version = await session.get(AgentVersion, version_id)
        if build is not None:
            build.status = "failed"
            build.error = {"code": code, "message": message, "details": {}}
            build.logs = "".join(logs)
            build.finished_at = _now()
            build.duration_ms = int((time.monotonic() - started) * 1000)
        if version is not None:
            version.status = "build_failed"
        await session.commit()
