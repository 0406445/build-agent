"""Mock tools exposed to the platform.

The platform imports this module and reads ``TOOLS``; keep that name stable.
Every tool returns a plain ``dict`` so results are JSON-serialisable.
"""

from __future__ import annotations

from langchain_core.tools import tool

from agent.rag import knowledge_search


@tool
def order_lookup(order_id: str) -> dict:
    """Look up an order by its id.

    Args:
        order_id: Order identifier, e.g. ``"A1001"``.
    """
    # Mock data: replace with a real backend call in a derived agent.
    return {
        "order_id": order_id,
        "status": "shipped",
        "carrier": "SF Express",
        "tracking_no": f"SF{order_id}",
        "items": [{"sku": "SKU-001", "qty": 1}],
        "mock": True,
    }


@tool
def logistics_query(tracking_no: str) -> dict:
    """Query logistics progress by tracking number.

    Args:
        tracking_no: Carrier tracking number, e.g. ``"SF1001"``.
    """
    # Mock data: replace with a real backend call in a derived agent.
    return {
        "tracking_no": tracking_no,
        "status": "in_transit",
        "last_event": "Arrived at Shanghai sorting center",
        "eta": "2026-12-16",
        "mock": True,
    }


TOOLS = [order_lookup, logistics_query, knowledge_search]
