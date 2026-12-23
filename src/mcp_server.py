"""THE MCP SERVER: the same 8 tools, offered to ANY AI assistant.

MCP (Model Context Protocol) is a "USB port for AI". Our own chat calls the tools directly, but
Claude Desktop, VS Code and many other programs can plug in through this file, with no extra code.

You don't start it by hand: the AI program starts it. To try it in a web page (needs Node.js):
    uv run mcp dev src/mcp_server.py
The API must be running.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from twin_tools import TOOLS

mcp = MCPServer("Greenfield Academy digital twin")
for tool in TOOLS:
    mcp.add_tool(tool, annotations=ToolAnnotations(read_only_hint=True))

if __name__ == "__main__":
    mcp.run()  # talks over standard input and output, so nothing is open to the network
