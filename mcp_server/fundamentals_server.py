"""MCP server exposing the analyst's capabilities to any MCP client.

Registers every function in ``agents.capabilities`` as an MCP tool (FastMCP
reads the signature and docstring), so Claude Code and other clients get the
same tools as the in-app orchestrator.

Run directly:  uv run python mcp_server/fundamentals_server.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Make the project root importable whether launched by .mcp.json or directly.
ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parent.parent)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from agents.capabilities import CAPABILITIES  # noqa: E402

mcp = FastMCP("stock-analyst-fundamentals")

for _fn in CAPABILITIES:
    mcp.tool()(_fn)


if __name__ == "__main__":
    mcp.run()
