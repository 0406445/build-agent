"""Template smoke runner: read tests/cases.json and exercise real graphs.

Run from ``agent-template/``:

    uv run python scripts/smoke.py

- cases with ``requires_model=true`` are skipped when ``OLLAMA_API_KEY`` is unset;
- HITL cases really invoke interrupt/resume with an in-memory checkpointer;
- exits non-zero when validation or any executed case fails.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from langchain_core.messages import HumanMessage  # noqa: E402
from langgraph.types import Command  # noqa: E402

from agent.graph import graph as agent_graph  # noqa: E402
from agent.graph_hitl import graph_hitl  # noqa: E402

CASES_PATH = ROOT / "tests" / "cases.json"
GRAPHS = {"agent": agent_graph, "agent_hitl": graph_hitl}
REQUIRED = {"name", "graph", "input", "expect"}
ALLOWED_EXPECT = {"contains", "interrupt", "approved", "status"}
TEXT_KEYS = ("content",)


def load_cases() -> list[dict]:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    if not isinstance(cases, list):
        raise ValueError("cases.json 顶层必须是数组")
    return cases


def validate(cases: list[dict]) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()

    for i, case in enumerate(cases):
        where = f"case[{i}]"
        if not isinstance(case, dict):
            errors.append(f"{where}: 必须是对象")
            continue
        missing = REQUIRED - set(case)
        if missing:
            errors.append(f"{where}: 缺少字段 {sorted(missing)}")
            continue

        name = case["name"]
        if not isinstance(name, str) or not name:
            errors.append(f"{where}: name 必须是非空字符串")
        elif name in seen:
            errors.append(f"{where}: name 重复 {name!r}")
        seen.add(name)

        if case["graph"] not in GRAPHS:
            errors.append(f"{name}: graph 必须是 {sorted(GRAPHS)} 之一")
        if case["graph"] == "agent" and not case.get("requires_model"):
            errors.append(f"{name}: graph=agent 必须标记 requires_model=true")

        message = (case["input"] or {}).get("message") if isinstance(case["input"], dict) else None
        if not isinstance(message, str) or not message:
            errors.append(f"{name}: input.message 必须是非空字符串")

        expect = case["expect"]
        if not isinstance(expect, dict) or not expect:
            errors.append(f"{name}: expect 必须是非空对象")
            continue
        unknown = set(expect) - ALLOWED_EXPECT
        if unknown:
            errors.append(f"{name}: expect 含未知字段 {sorted(unknown)}")

        contains = expect.get("contains")
        if contains is not None and (
            not isinstance(contains, list) or not all(isinstance(x, str) for x in contains)
        ):
            errors.append(f"{name}: expect.contains 必须是字符串数组")

        interrupt = expect.get("interrupt")
        if interrupt is not None:
            if not isinstance(interrupt, dict):
                errors.append(f"{name}: expect.interrupt 必须是对象")
            else:
                if "action" in interrupt and not isinstance(interrupt["action"], str):
                    errors.append(f"{name}: expect.interrupt.action 必须是字符串")
                if "amount" in interrupt and not isinstance(interrupt["amount"], (int, float)):
                    errors.append(f"{name}: expect.interrupt.amount 必须是数字")

        if "approved" in expect and not isinstance(expect["approved"], bool):
            errors.append(f"{name}: expect.approved 必须是 bool")
        if "status" in expect and not isinstance(expect["status"], str):
            errors.append(f"{name}: expect.status 必须是字符串")

    return errors


def message_text(messages: list) -> str:
    parts: list[str] = []
    for message in messages:
        for key in TEXT_KEYS:
            value = getattr(message, key, None)
            if value is not None:
                parts.append(str(value))
    return "\n".join(parts)


def check_contains(case: dict, text: str) -> None:
    for expected in case["expect"].get("contains", []):
        if expected not in text:
            raise AssertionError(f"输出缺少 {expected!r}")


def check_amount(actual: object, expected: object, label: str) -> None:
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if not isinstance(actual, (int, float)) or float(actual) != float(expected):
            raise AssertionError(f"{label}={actual!r}，期望 {expected!r}")
    elif actual != expected:
        raise AssertionError(f"{label}={actual!r}，期望 {expected!r}")


def run_hitl(case: dict) -> None:
    thread_id = f"smoke-{case['name']}-{uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id}}
    first = graph_hitl.invoke(
        {"messages": [HumanMessage(content=case["input"]["message"])]},
        config=config,
    )
    if "__interrupt__" not in first:
        raise AssertionError("未产生 __interrupt__，检查 approval 节点/checkpointer")

    payload = first["__interrupt__"][0].value
    expected_interrupt = case["expect"].get("interrupt", {})
    for key, expected in expected_interrupt.items():
        check_amount(payload.get(key), expected, f"interrupt.{key}")

    resume = case.get("resume", True)
    final = graph_hitl.invoke(Command(resume=resume), config=config)

    if "approved" in case["expect"]:
        if final.get("approved") is not case["expect"]["approved"]:
            raise AssertionError(
                f"approved={final.get('approved')!r}，期望 {case['expect']['approved']!r}"
            )

    if "status" in case["expect"]:
        status = (final.get("pending_action") or {}).get("status")
        if status != case["expect"]["status"]:
            raise AssertionError(f"status={status!r}，期望 {case['expect']['status']!r}")

    check_contains(case, message_text(final.get("messages", [])))


def run_model(case: dict) -> None:
    thread_id = f"smoke-{case['name']}-{uuid4().hex[:8]}"
    result = agent_graph.invoke(
        {"messages": [HumanMessage(content=case["input"]["message"])]},
        config={"configurable": {"thread_id": thread_id}},
    )
    check_contains(case, message_text(result.get("messages", [])))


def main() -> int:
    if not CASES_PATH.exists():
        print(f"FAIL 找不到 {CASES_PATH}", file=sys.stderr)
        return 1

    cases = load_cases()
    errors = validate(cases)
    if errors:
        for error in errors:
            print(f"INVALID {error}", file=sys.stderr)
        return 1

    has_key = bool(os.getenv("OLLAMA_API_KEY"))
    passed = skipped = failed = 0

    for case in cases:
        name = case["name"]
        if case.get("requires_model") and not has_key:
            skipped += 1
            print(f"[SKIP] {name}: requires_model=true 且未设置 OLLAMA_API_KEY")
            continue

        try:
            if case["graph"] == "agent_hitl":
                run_hitl(case)
            else:
                run_model(case)
        except Exception as exc:  # noqa: BLE001 - report every case failure
            failed += 1
            print(f"[FAIL] {name}: {exc}")
        else:
            passed += 1
            print(f"[PASS] {name}")

    print(f"passed={passed} skipped={skipped} failed={failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
