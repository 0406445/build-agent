"""Minimal chat/tools nodes. The model is created lazily on first run."""

from __future__ import annotations

import os
from functools import lru_cache

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_ollama import ChatOllama
from langgraph.graph import END
from langgraph.prebuilt import ToolNode

from agent.state import AgentState
from agent.tools import TOOLS

OPENAI_COMPATIBLE = {"deepseek", "openai", "openai-compatible"}


def _provider() -> str:
    return (os.getenv("LLM_PROVIDER") or "ollama").strip().lower()


@lru_cache(maxsize=1)
def get_model() -> BaseChatModel:
    provider = _provider()
    base_url = os.getenv("LLM_BASE_URL") or os.getenv("OLLAMA_BASE_URL") or (
        "https://api.deepseek.com" if provider in OPENAI_COMPATIBLE else "https://ollama.com"
    )
    model = os.getenv("LLM_MODEL") or os.getenv("OLLAMA_MODEL") or (
        "deepseek-chat" if provider in OPENAI_COMPATIBLE else "gpt-oss:120b"
    )
    api_key = os.getenv("LLM_API_KEY") or os.getenv("OLLAMA_API_KEY") or None

    if provider in OPENAI_COMPATIBLE:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=model, base_url=base_url, api_key=api_key, temperature=0)

    client_kwargs: dict = {}
    if api_key:
        client_kwargs["headers"] = {"Authorization": f"Bearer {api_key}"}
    return ChatOllama(model=model, base_url=base_url, temperature=0, client_kwargs=client_kwargs)


def chat_node(state: AgentState) -> dict:
    model = get_model().bind_tools(TOOLS)
    response = model.invoke(list(state.get("messages") or []))
    return {"messages": [response]}


tools_node = ToolNode(TOOLS)


def route_after_chat(state: AgentState) -> str:
    messages = state.get("messages") or []
    if not messages:
        return END
    return "tools" if getattr(messages[-1], "tool_calls", None) else END
