"""Local contract checks for Agent Builder LangGraph projects."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from . import bundle, store

RUNTIME_ENV_KEYS = (
    "LLM_PROVIDER",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "LLM_API_KEY",
    "OLLAMA_BASE_URL",
    "OLLAMA_API_KEY",
    "OLLAMA_MODEL",
)

RUNTIME_SCRIPT = r'''
import importlib
import json
from pathlib import Path

root = Path.cwd()
config = json.loads((root / "langgraph.json").read_text(encoding="utf-8"))
graphs = config.get("graphs") or {}
result = {"graphs": {}, "tools": [], "labels": {}}

for name, spec in graphs.items():
    path = spec if isinstance(spec, str) else str(spec.get("path") or "")
    module_path, _, attr = path.partition(":")
    module_name = module_path[2:] if module_path.startswith("./") else module_path
    if module_name.endswith(".py"):
        module_name = module_name[:-3]
    module_name = module_name.replace("/", ".")
    module = importlib.import_module(module_name)
    graph = getattr(module, attr or "graph")
    drawing = graph.get_graph(xray=True).to_json()
    result["graphs"][name] = {
        "module": module_name,
        "attr": attr or "graph",
        "nodes": len(drawing.get("nodes") or []),
        "edges": len(drawing.get("edges") or []),
        "node_ids": sorted(str(node.get("id")) for node in (drawing.get("nodes") or [])),
    }
    result["labels"][name] = {
        "node_labels": bool(getattr(module, "NODE_LABELS", None)),
        "edge_labels": bool(getattr(module, "EDGE_LABELS", None)),
    }

tools_module = importlib.import_module("agent.tools")
tools = getattr(tools_module, "TOOLS", None)
if not isinstance(tools, list):
    raise SystemExit("agent.tools 必须导出列表 TOOLS")
result["tools"] = [str(getattr(tool, "name", tool)) for tool in tools]
print(json.dumps(result, ensure_ascii=False))
'''


def resolve_root(path: str | None) -> Path:
    if path:
        candidate = Path(path).expanduser().resolve()
        if (candidate / "langgraph.json").is_file() or (candidate / "agent").is_dir():
            return candidate
        found = store.find_project_root(candidate)
        if found is not None:
            return found
        return candidate
    found = store.find_project_root()
    return found if found is not None else Path.cwd().resolve()


def _design_issues(design: Any) -> list[dict[str, str]]:
    if not isinstance(design, dict):
        return [
            {
                "level": "error",
                "code": "design_invalid",
                "message": "design.json 必须是 JSON 对象",
            }
        ]
    issues: list[dict[str, str]] = []
    contract = design.get("contract") or {}
    scenarios = design.get("scenarios") or []
    flows = design.get("flows") or []
    impl = design.get("implementation_map") or []

    if not str(contract.get("outcome") or "").strip():
        issues.append(
            {
                "level": "warning",
                "code": "contract_outcome_missing",
                "message": "设计契约缺少目标（contract.outcome）",
            }
        )

    flow_by_scenario = {
        str(flow.get("scenario") or ""): flow for flow in flows if flow.get("scenario")
    }
    impl_by_stage = {
        str(item.get("stage") or ""): item for item in impl if item.get("stage")
    }
    active = [
        scenario
        for scenario in scenarios
        if str(scenario.get("disposition") or "active") in {"active", "merged"}
    ]
    if not active:
        issues.append(
            {
                "level": "warning",
                "code": "no_active_scenario",
                "message": "没有 active 业务场景",
            }
        )
    for scenario in active:
        name = str(scenario.get("name") or "").strip() or "(未命名场景)"
        flow = flow_by_scenario.get(name)
        if flow is None:
            issues.append(
                {
                    "level": "warning",
                    "code": "scenario_flow_missing",
                    "message": f"场景「{name}」没有业务流",
                }
            )
            continue
        stages = flow.get("stages") or []
        if not stages:
            issues.append(
                {
                    "level": "warning",
                    "code": "flow_stages_missing",
                    "message": f"场景「{name}」的业务流没有 Stage",
                }
            )
            continue
        for stage in stages:
            stage_name = str(stage.get("stage") or "").strip() or "(未命名 Stage)"
            if stage_name not in impl_by_stage:
                issues.append(
                    {
                        "level": "warning",
                        "code": "stage_not_mapped",
                        "message": f"Stage「{stage_name}」没有实现映射",
                    }
                )
    for item in impl:
        status = str(item.get("status") or "").strip()
        stage_name = str(item.get("stage") or "").strip()
        if status == "needs_realization":
            issues.append(
                {
                    "level": "warning",
                    "code": "stage_not_implemented",
                    "message": f"Stage「{stage_name or '?'}」标记为待实现",
                }
            )
        if status == "done" and not str(item.get("evidence") or "").strip():
            issues.append(
                {
                    "level": "warning",
                    "code": "stage_done_without_evidence",
                    "message": f"Stage「{stage_name or '?'}」标记完成但没有验证证据",
                }
            )
    return issues


def _run_runtime_check(root: Path) -> tuple[dict[str, Any] | None, str | None]:
    uv = shutil.which("uv")
    if not uv:
        return None, "未找到 uv；请先安装 uv 并在项目目录执行 uv sync"
    env = os.environ.copy()
    for key in RUNTIME_ENV_KEYS:
        env.pop(key, None)
    try:
        proc = subprocess.run(
            [uv, "run", "python", "-c", RUNTIME_SCRIPT],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, "本地 import 自检超时（180s）"
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return None, f"本地 import 自检失败：\n{detail[-2000:]}"
    for line in reversed((proc.stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                return json.loads(line), None
            except json.JSONDecodeError:
                continue
    return None, f"本地 import 自检没有返回可解析结果：\n{(proc.stdout or '')[-1000:]}"


def check_project(root: Path, *, run_runtime: bool = True) -> dict[str, Any]:
    root = root.expanduser().resolve()
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    def error(code: str, message: str) -> None:
        errors.append({"code": code, "message": message})

    def warning(code: str, message: str) -> None:
        warnings.append({"code": code, "message": message})

    if not root.is_dir():
        error("PROJECT_NOT_FOUND", f"项目目录不存在：{root}")
        return {
            "ok": False,
            "root": str(root),
            "errors": errors,
            "warnings": warnings,
            "files": [],
        }

    if not (root / "langgraph.json").is_file():
        error("LANGGRAPH_JSON_MISSING", "缺少 langgraph.json")
    else:
        try:
            config = json.loads((root / "langgraph.json").read_text(encoding="utf-8"))
            graphs = config.get("graphs") if isinstance(config, dict) else None
            if not isinstance(graphs, dict) or not graphs:
                error("GRAPHS_EMPTY", "langgraph.json 的 graphs 必须是非空对象")
            else:
                for name, spec in graphs.items():
                    path = spec if isinstance(spec, str) else str(spec.get("path") or "")
                    module_path, _, _attr = path.partition(":")
                    if not module_path:
                        error("GRAPH_SPEC_INVALID", f"图 {name} 的路径无效：{path!r}")
                        continue
                    relative = module_path[2:] if module_path.startswith("./") else module_path
                    if not (root / relative).is_file():
                        error(
                            "GRAPH_FILE_MISSING",
                            f"图 {name} 指向的文件不存在：{relative}",
                        )
            if isinstance(config, dict) and config.get("dependencies") != ["."]:
                warning(
                    "LANGGRAPH_DEPENDENCIES",
                    'langgraph.json 建议保持 "dependencies": ["."]',
                )
        except json.JSONDecodeError as exc:
            error("LANGGRAPH_JSON_INVALID", f"langgraph.json 不是合法 JSON：{exc}")

    if not (root / "agent").is_dir():
        error("AGENT_DIR_MISSING", "缺少 agent/ 目录")
    if not (root / "agent" / "tools.py").is_file():
        error("TOOLS_FILE_MISSING", "缺少 agent/tools.py（必须导出 TOOLS 列表）")
    if not (root / "pyproject.toml").is_file():
        error("PYPROJECT_MISSING", "缺少 pyproject.toml（平台构建依赖它安装依赖）")
    if not (root / "AGENTS.md").is_file():
        warning("AGENTS_MISSING", "缺少 AGENTS.md（平台 Agent 产品说明）")

    if (root / ".env").exists():
        warning("DOTENV_PRESENT", "存在 .env；它不会被打包或上传，平台运行时使用平台注入的环境变量")

    design_path = root / "design.json"
    design_issues: list[dict[str, str]] = []
    if not design_path.is_file():
        warning("DESIGN_MISSING", "缺少 design.json（平台设计卡会提示还没有设计契约）")
    else:
        try:
            design = json.loads(design_path.read_text(encoding="utf-8"))
            design_issues = _design_issues(design)
            for issue in design_issues:
                if issue.get("level") == "error":
                    error(str(issue["code"]).upper(), str(issue["message"]))
                else:
                    warning(str(issue["code"]).upper(), str(issue["message"]))
        except json.JSONDecodeError as exc:
            error("DESIGN_JSON_INVALID", f"design.json 不是合法 JSON：{exc}")

    files: list[str] = []
    try:
        files = [arcname for _, arcname in bundle.packable_files(root)]
        if not files:
            error("NO_PACKABLE_FILES", "没有可打包的运行时代码（检查 agent/ 与顶层配置文件）")
    except bundle.PackError as exc:
        error("PACK_FAILED", str(exc))

    runtime: dict[str, Any] | None = None
    if run_runtime and not any(
        item["code"] in {"PROJECT_NOT_FOUND", "LANGGRAPH_JSON_MISSING", "LANGGRAPH_JSON_INVALID"}
        for item in errors
    ):
        runtime, runtime_error = _run_runtime_check(root)
        if runtime_error:
            error("RUNTIME_CHECK_FAILED", runtime_error)
        elif runtime:
            for name, info in (runtime.get("labels") or {}).items():
                if not info.get("node_labels"):
                    warning("NODE_LABELS_MISSING", f"图 {name} 未导出 NODE_LABELS，平台会尝试自动命名")
                if not info.get("edge_labels"):
                    warning("EDGE_LABELS_MISSING", f"图 {name} 未导出 EDGE_LABELS，平台会尝试自动命名")

    return {
        "ok": not errors,
        "root": str(root),
        "errors": errors,
        "warnings": warnings,
        "files": files,
        "graphs": (runtime or {}).get("graphs", {}),
        "tools": (runtime or {}).get("tools", []),
    }


def summary(result: dict[str, Any]) -> str:
    lines: list[str] = []
    status = "通过" if result["ok"] else "失败"
    lines.append(f"检查结果：{status}  ({result['root']})")
    graphs = result.get("graphs") or {}
    if graphs:
        for name, info in graphs.items():
            lines.append(
                f"图 {name}: {info.get('nodes', 0)} 节点 / {info.get('edges', 0)} 边"
                f"  ({info.get('module')}:{info.get('attr')})"
            )
            node_ids = info.get("node_ids") or []
            if node_ids:
                lines.append("  节点：" + ", ".join(node_ids))
    if "tools" in result and result.get("graphs") is not None:
        tools = result.get("tools") or []
        lines.append("工具：" + (", ".join(tools) if tools else "[]"))
    if result.get("files"):
        lines.append(f"可打包文件：{len(result['files'])} 个")
    if result.get("errors"):
        lines.append("错误：")
        for item in result["errors"]:
            lines.append(f"  - [{item['code']}] {item['message']}")
    if result.get("warnings"):
        lines.append("提醒：")
        for item in result["warnings"]:
            lines.append(f"  - [{item['code']}] {item['message']}")
    return "\n".join(lines)
