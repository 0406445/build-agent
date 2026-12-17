"""Main graph: research subgraph -> chat agent <-> tools.

Run ``python -m agent.graph`` or ``python agent/graph.py`` to print the
serialized graph JSON (the same shape the platform reads via
``graph.get_graph(xray=True).to_json()``).
"""

from __future__ import annotations

import json

from langgraph.graph import END, START, StateGraph

from agent.nodes import chat_node, route_after_chat, tools_node
from agent.state import AgentState
from agent.subgraphs.research import research_graph

builder = StateGraph(AgentState)

builder.add_node("research", research_graph)
builder.add_node("agent", chat_node)
builder.add_node("tools", tools_node)

builder.add_edge(START, "research")
builder.add_edge("research", "agent")
builder.add_conditional_edges(
    "agent",
    route_after_chat,
    {"tools": "tools", END: END},
)
builder.add_edge("tools", "agent")

graph = builder.compile()


if __name__ == "__main__":
    print(json.dumps(graph.get_graph(xray=True).to_json(), indent=2, ensure_ascii=False))
