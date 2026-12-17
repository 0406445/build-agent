"""Optional MCP example (not wired into TOOLS by default).

Usage:
    MCP_SERVERS='{"demo":{"command":"uv","args":["run","python","scripts/mcp_demo_server.py"],"transport":"stdio"}}' \
        uv run python scripts/mcp_smoke.py

Requires: `langchain-mcp-adapters` and `mcp` (already in pyproject).
"""

from __future__ import annotations

import json
import os
from typing import Any


def mcp_servers() -> dict[str, dict[str, Any]]:
    raw = os.getenv("MCP_SERVERS", "")
    if not raw:
        return {
            "demo": {
                "command": "uv",
                "args": ["run", "python", "scripts/mcp_demo_server.py"],
                "transport": "stdio",
            }
        }
    return json.loads(raw)


async def load_mcp_tools() -> list[Any]:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    client = MultiServerMCPClient(mcp_servers())
    return await client.get_tools()
