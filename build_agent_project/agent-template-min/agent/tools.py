"""Agent 暴露给平台的工具列表。

平台通过 ``TOOLS`` 读取工具，用于「工具」页展示和受限测试；请保持这个名字。
**只放当前图真正会用到的工具；没有工具时保持空列表。**
不要在模板里保留示例工具，否则新 Agent 的工具页会出现与业务无关的条目。
"""

from __future__ import annotations

from typing import Any

# 示例（需要时取消注释并改成真实工具）：
#
# from langchain_core.tools import tool
#
# @tool
# def order_lookup(order_id: str) -> dict[str, Any]:
#     """Look up an order by its id."""
#     return {"order_id": order_id}
#
# TOOLS = [order_lookup]

TOOLS: list[Any] = []
