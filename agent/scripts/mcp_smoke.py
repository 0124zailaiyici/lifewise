"""MCP stdio 冒烟测试：列出 tools 并调用 get_pantry。

用法：python scripts/mcp_smoke.py
"""

import asyncio
import sys
from pathlib import Path

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

AGENT_DIR = Path(__file__).resolve().parents[1]


async def main():
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(AGENT_DIR / "mcp_server.py")],
        cwd=str(AGENT_DIR),
    )
    async with Client(params) as client:
        tools = await client.list_tools()
        names = [tool.name for tool in getattr(tools, "tools", tools)]
        print("tools:", names)
        result = await client.call_tool("get_pantry", {"user_id": 65})
        print("call_tool:", str(result)[:600])


if __name__ == "__main__":
    asyncio.run(main())
