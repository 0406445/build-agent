"""设计契约校验：场景是否有流程/实现，完成项是否有验证证据。"""

from __future__ import annotations

from typing import Any


def review_design(design: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not design:
        return [
            {
                "level": "warning",
                "code": "design_missing",
                "message": "还没有设计契约（design.json）",
            }
        ]

    issues: list[dict[str, Any]] = []
    contract = design.get("contract") or {}
    scenarios = design.get("scenarios") or []
    flows = design.get("flows") or []
    impl = design.get("implementation_map") or []

    if not str(contract.get("outcome") or "").strip():
        issues.append(
            {
                "level": "error",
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
        s
        for s in scenarios
        if str(s.get("disposition") or "active") in {"active", "merged"}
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
                    "level": "error",
                    "code": "scenario_flow_missing",
                    "message": f"场景「{name}」没有业务流",
                    "scenario": name,
                }
            )
            continue
        stages = flow.get("stages") or []
        if not stages:
            issues.append(
                {
                    "level": "error",
                    "code": "flow_stages_missing",
                    "message": f"场景「{name}」的业务流没有 Stage",
                    "scenario": name,
                }
            )
            continue
        for stage in stages:
            stage_name = str(stage.get("stage") or "").strip() or "(未命名 Stage)"
            item = impl_by_stage.get(stage_name)
            if item is None:
                issues.append(
                    {
                        "level": "warning",
                        "code": "stage_not_mapped",
                        "message": f"Stage「{stage_name}」没有实现映射",
                        "scenario": name,
                        "stage": stage_name,
                    }
                )

    for item in impl:
        stage_name = str(item.get("stage") or "").strip()
        status = str(item.get("status") or "").strip()
        if status == "needs_realization":
            issues.append(
                {
                    "level": "warning",
                    "code": "stage_not_implemented",
                    "message": f"Stage「{stage_name or '?'}」标记为待实现",
                    "stage": stage_name,
                }
            )
        if status == "done" and not str(item.get("evidence") or "").strip():
            issues.append(
                {
                    "level": "warning",
                    "code": "stage_done_without_evidence",
                    "message": f"Stage「{stage_name or '?'}」标记完成但没有验证证据",
                    "stage": stage_name,
                }
            )

    return issues
