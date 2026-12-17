"""Smoke check for interrupt/resume on ``agent.graph_hitl``.

Run from ``agent-template/``:

    uv run python scripts/smoke_hitl.py

Exits non-zero when interrupt, resume or the execution result is missing.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running this file directly without relying on the editable install.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402
from langgraph.types import Command  # noqa: E402

from agent.graph_hitl import graph_hitl  # noqa: E402


def main() -> int:
    config = {"configurable": {"thread_id": "t1"}}

    first = graph_hitl.invoke(
        {"messages": [HumanMessage(content="请帮我退款 500 元")]},
        config=config,
    )
    interrupt_ok = "__interrupt__" in first
    interrupts = first.get("__interrupt__") or []
    if interrupts:
        print("interrupt payload:", interrupts[0].value)

    resumed = graph_hitl.invoke(Command(resume=True), config=config)
    texts = [
        str(message.content)
        for message in resumed.get("messages", [])
        if isinstance(message, AIMessage)
    ]
    resume_ok = resumed.get("approved") is True and any("已执行" in text for text in texts)

    print(f"interrupt_ok={interrupt_ok} resume_ok={resume_ok}")
    if not (interrupt_ok and resume_ok):
        print("messages:", texts, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
