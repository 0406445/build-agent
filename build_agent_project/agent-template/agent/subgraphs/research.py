"""Example subgraph: planner -> searcher -> summarizer.

All logic is local and deterministic (no network calls), so the subgraph can be
mounted and inspected with ``get_graph(xray=True)`` without credentials.
"""

from __future__ import annotations

from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages


class ResearchState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    query: str
    findings: list[str]
    summary: str


def planner(state: ResearchState) -> dict:
    """Derive a search query from the latest user message."""
    messages = state.get("messages") or []
    query = state.get("query", "")
    if not query and messages:
        query = str(getattr(messages[-1], "content", "") or "").strip()
    return {
        "query": query or "example query",
        "findings": [],
    }


def searcher(state: ResearchState) -> dict:
    """Mock retrieval: deterministic pseudo-findings."""
    query = state.get("query", "example query")
    findings = [
        f"[mock] Background for: {query}",
        "[mock] Key point #1 (replace with a real retriever)",
        "[mock] Key point #2 (replace with a real retriever)",
    ]
    return {"findings": findings}


def summarizer(state: ResearchState) -> dict:
    """Summarize findings into ``summary`` for the main graph.

    注意：不要往 ``messages`` 里塞 AIMessage。否则主图 chat 节点看到
    「最后一条是 AI」，模型会把它当成自己的上一轮而返回空内容。
    摘要通过 state.summary 传给 chat 节点，由它拼成 system 上下文。
    """
    query = state.get("query", "example query")
    findings = state.get("findings") or []
    summary = f"Research summary for {query!r}:\n" + "\n".join(
        f"- {item}" for item in findings
    )
    return {"summary": summary}


def build_research_graph():
    builder = StateGraph(ResearchState)
    builder.add_node("planner", planner)
    builder.add_node("searcher", searcher)
    builder.add_node("summarizer", summarizer)

    builder.add_edge(START, "planner")
    builder.add_edge("planner", "searcher")
    builder.add_edge("searcher", "summarizer")
    builder.add_edge("summarizer", END)
    return builder.compile()


research_graph = build_research_graph()
