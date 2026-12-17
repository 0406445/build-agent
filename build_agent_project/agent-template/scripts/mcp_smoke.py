"""MCP smoke: start the demo stdio server and list its tools."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.mcp_example import load_mcp_tools  # noqa: E402


async def main() -> int:
    tools = await load_mcp_tools()
    names = [tool.name for tool in tools]
    print("mcp tools:", names)
    if not names:
        print("FAIL: no MCP tools loaded")
        return 1
    tool = tools[0]
    result = await tool.ainvoke({"text": "hello"})
    print("mcp result:", result)
    print("mcp_ok=True")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
