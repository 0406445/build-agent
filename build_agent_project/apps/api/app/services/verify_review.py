"""验收判定：只用用户提供的 expect 做 oracle。"""

from __future__ import annotations

from typing import Any


def _list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [part.strip() for part in value.split(",") if part.strip()]
    return []


def judge_case(case: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    expect = case.get("expect") or {}
    expected_status = str(expect.get("status") or "").strip()
    expected_tools = _list(expect.get("tools"))
    expected_contains = _list(expect.get("contains"))
    expected_nodes = _list(expect.get("nodes"))

    has_expectation = bool(
        expected_status or expected_tools or expected_contains or expected_nodes
    )
    if not has_expectation:
        return {
            "passed": None,
            "score": None,
            "reasons": ["用户未提供期望，仅记录实际结果"],
            "missing": [],
        }

    reasons: list[str] = []
    missing: list[str] = []
    checks = 0

    if expected_status:
        checks += 1
        actual_status = str(result.get("status") or "unknown")
        if actual_status != expected_status:
            reasons.append(f"状态不符：期望 {expected_status}，实际 {actual_status}")

    actual_tools = [str(item) for item in result.get("tools") or []]
    for tool in expected_tools:
        checks += 1
        if tool not in actual_tools:
            missing.append(f"未调用工具 {tool}")

    reply = str(result.get("reply") or "")
    for text in expected_contains:
        checks += 1
        if text.lower() not in reply.lower():
            missing.append(f"回复缺少「{text}」")

    actual_nodes = [str(item) for item in result.get("nodes") or []]
    for node in expected_nodes:
        checks += 1
        if not any(node == item or item.endswith(f":{node}") for item in actual_nodes):
            missing.append(f"未经过节点 {node}")

    if result.get("error"):
        reasons.append(f"运行错误：{result['error']}")

    passed = not reasons and not missing
    score = None
    if checks:
        score = round(max(0.0, 1.0 - (len(missing) + (1 if reasons else 0)) / checks), 2)
    return {
        "passed": passed,
        "score": score,
        "reasons": reasons + missing,
        "missing": missing,
    }
