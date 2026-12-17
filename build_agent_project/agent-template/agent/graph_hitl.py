"""HITL example: plan -> interrupt for approval -> execute / rejected.

The graph is fully local and mock-only (no model, no network), so it can be
imported and inspected without credentials. A checkpointer is required for
``interrupt()`` / ``Command(resume=...)`` to work.
"""

from __future__ import annotations

import json
import re
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import interrupt


class HITLState(TypedDict, total=False):
    """Message history plus the sensitive action awaiting approval."""

    messages: Annotated[list, add_messages]
    approved: bool | None
    pending_action: dict | None


SENSITIVE_ACTIONS = {
    "refund": ("refund", "退款", "退钱"),
    "transfer": ("transfer", "转账", "汇款"),
}


def _parse_action(text: str) -> dict:
    """Very small mock parser: keyword -> action, first number -> amount."""
    lowered = text.lower()
    action = "unknown"
    for name, keywords in SENSITIVE_ACTIONS.items():
        if any(keyword in lowered for keyword in keywords):
            action = name
            break

    match = re.search(r"\d+(?:\.\d+)?", text)
    amount = float(match.group(0)) if match else 100.0
    return {"action": action, "amount": amount}


def plan(state: HITLState) -> dict:
    """Parse the latest user message into a pending sensitive action."""
    messages = state.get("messages") or []
    text = ""
    if messages:
        text = str(getattr(messages[-1], "content", "") or "")

    pending = _parse_action(text)
    pending["status"] = "pending_approval"
    return {
        "pending_action": pending,
        "approved": None,
        "messages": [AIMessage(content=f"计划执行：{pending['action']} {pending['amount']:g}，等待人工审批")],
    }


def approval(state: HITLState) -> dict:
    """Pause the graph until a human resumes with True/False."""
    pending = state.get("pending_action") or {}
    decision = interrupt(
        {
            "action": pending.get("action"),
            "amount": pending.get("amount"),
            "question": "是否批准该操作？",
        }
    )

    if isinstance(decision, dict):
        approved = bool(decision.get("approved"))
    else:
        approved = bool(decision)
    return {"approved": approved}


def execute(state: HITLState) -> dict:
    """Mock execution after approval."""
    pending = dict(state.get("pending_action") or {})
    pending["status"] = "executed"
    return {
        "pending_action": pending,
        "messages": [
            AIMessage(
                content=(
                    f"已执行 {pending.get('action')}，金额 {pending.get('amount'):g}，"
                    f"流水号 MOCK-{abs(hash(json.dumps(pending, sort_keys=True))) % 100000:05d}"
                )
            )
        ],
    }


def rejected(state: HITLState) -> dict:
    """Mock rejection path."""
    pending = dict(state.get("pending_action") or {})
    pending["status"] = "rejected"
    return {
        "pending_action": pending,
        "messages": [
            AIMessage(
                content=f"操作已拒绝：{pending.get('action')} {pending.get('amount'):g}"
            )
        ],
    }


def route_after_approval(state: HITLState) -> str:
    return "execute" if state.get("approved") is True else "rejected"


builder = StateGraph(HITLState)
builder.add_node("plan", plan)
builder.add_node("approval", approval)
builder.add_node("execute", execute)
builder.add_node("rejected", rejected)

builder.add_edge(START, "plan")
builder.add_edge("plan", "approval")
builder.add_conditional_edges(
    "approval",
    route_after_approval,
    {"execute": "execute", "rejected": "rejected"},
)
builder.add_edge("execute", END)
builder.add_edge("rejected", END)

# In-memory checkpointer is enough for a template/demo; swap for a persistent
# saver in production.
checkpointer = InMemorySaver()
graph_hitl = builder.compile(checkpointer=checkpointer)


if __name__ == "__main__":
    print(json.dumps(graph_hitl.get_graph().to_json(), indent=2, ensure_ascii=False))
