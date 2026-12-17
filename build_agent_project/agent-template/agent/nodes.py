"""Node implementations for the template graph.

The chat model is created lazily inside the node so importing this module (and
calling ``get_graph()``) never requires credentials or a network connection.

支持两类 Provider（``LLM_PROVIDER``）：
- ``ollama``（默认）：ChatOllama + OLLAMA_*（也兼容 https://ollama.com）
- ``deepseek`` / ``openai``：OpenAI 兼容接口 + LLM_*（DeepSeek 官方 API）
"""

from __future__ import annotations

import os
from functools import lru_cache

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_ollama import ChatOllama
from langgraph.graph import END
from langgraph.prebuilt import ToolNode

from agent.state import AgentState
from agent.tools import TOOLS

DEFAULT_BASE_URL = "https://ollama.com"
DEFAULT_MODEL = "gpt-oss:120b"
OPENAI_COMPATIBLE = {"deepseek", "openai", "openai-compatible"}


def _provider() -> str:
    return (os.getenv("LLM_PROVIDER") or "ollama").strip().lower()


def _config() -> tuple[str, str, str | None]:
    """按 LLM_* -> OLLAMA_* 的优先级取 (base_url, model, api_key)。"""
    provider = _provider()
    default_base = "https://api.deepseek.com" if provider in OPENAI_COMPATIBLE else DEFAULT_BASE_URL
    default_model = "deepseek-chat" if provider in OPENAI_COMPATIBLE else DEFAULT_MODEL
    base_url = os.getenv("LLM_BASE_URL") or os.getenv("OLLAMA_BASE_URL") or default_base
    model = os.getenv("LLM_MODEL") or os.getenv("OLLAMA_MODEL") or default_model
    api_key = os.getenv("LLM_API_KEY") or os.getenv("OLLAMA_API_KEY") or None
    return base_url, model, api_key


@lru_cache(maxsize=1)
def get_model() -> BaseChatModel:
    """Build (once) the chat model from environment variables.

    Import and ``get_graph()`` never touch the network; without a key the
    client is still constructed and only fails when the graph actually runs.
    """
    base_url, model, api_key = _config()

    if _provider() in OPENAI_COMPATIBLE:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=model,
            base_url=base_url,
            api_key=api_key,
            temperature=0,
        )

    client_kwargs: dict = {}
    if api_key:
        client_kwargs["headers"] = {"Authorization": f"Bearer {api_key}"}

    return ChatOllama(
        model=model,
        base_url=base_url,
        temperature=0,
        client_kwargs=client_kwargs,
    )


def chat_node(state: AgentState) -> dict:
    """Call the model with the full message history and tool definitions.

    research 子图的摘要通过 ``state["summary"]`` 注入 system 上下文，
    而不是作为 AI 消息留在历史里——否则模型会认为最后一条是自己的
    上一轮回复，直接返回空内容。
    """
    from langchain_core.messages import SystemMessage

    messages = list(state.get("messages") or [])
    summary = state.get("summary")
    if summary:
        messages = [
            SystemMessage(content=f"Research context (from research subgraph):\n{summary}"),
            *messages,
        ]

    model = get_model().bind_tools(TOOLS)
    response = model.invoke(messages)
    return {"messages": [response]}


tools_node = ToolNode(TOOLS)


def route_after_chat(state: AgentState) -> str:
    """Send tool calls to the tools node; otherwise finish the run."""
    messages = state.get("messages") or []
    if not messages:
        return END
    last = messages[-1]
    if getattr(last, "tool_calls", None):
        return "tools"
    return END
