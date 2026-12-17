"""Minimal agent graph: START -> agent <-> tools -> END."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from agent.nodes import chat_node, route_after_chat, tools_node
from agent.state import AgentState

# 平台会读取这两个字典，流程图优先展示业务名称而不是节点 id
NODE_LABELS = {
    "agent": "理解需求并生成回答",
    "tools": "调用业务工具",
}
NODE_DESCRIPTIONS = {
    "agent": "理解用户问题，决定直接回答还是调用工具",
    "tools": "执行实际的业务动作（查询、计算、写入等）",
}
EDGE_LABELS = {
    "agent->tools": "需要调用工具时",
    "agent->__end__": "可以直接回答时",
}

builder = StateGraph(AgentState)
builder.add_node("agent", chat_node)
builder.add_node("tools", tools_node)
builder.add_edge(START, "agent")
builder.add_conditional_edges("agent", route_after_chat, {"tools": "tools", END: END})
builder.add_edge("tools", "agent")

graph = builder.compile()

if __name__ == "__main__":
    print(graph.get_graph(xray=True).to_json())
