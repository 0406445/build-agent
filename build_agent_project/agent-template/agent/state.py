"""Graph state shared by the template's nodes."""

from __future__ import annotations

from typing import Annotated, TypedDict

from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    """Message-centric state.

    ``messages`` uses ``add_messages`` so every node can append messages
    without replacing the whole history.
    """

    messages: Annotated[list, add_messages]
    route: str
    summary: str
    next_node: str
