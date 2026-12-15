"""CLI entry point for the NewsData MCP server.

Parses ``--transport`` (``stdio`` or ``streamable-http``), ``--host``,
``--port``, and ``--version``, then hands off to ``FastMCP.run``. The
side-effect ``from . import tools`` triggers every `@mcp.tool()`
decorator so every tool is registered before the server starts.
"""
import argparse
import logging
import sys

from . import (
    __version__,
    tools,  # noqa: F401 — side-effect: registers @mcp.tool() handlers
)
from ._mcp import mcp
from .settings import MCP_AUTH_TOKEN_RAW, auth_token_problem

logging.basicConfig(level=logging.INFO, stream=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(prog="newsdata-mcp")
    parser.add_argument(
        "--version",
        action="version",
        version=f"newsdata-mcp {__version__}",
    )
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default=mcp.settings.host)
    parser.add_argument("--port", type=int, default=mcp.settings.port)
    args = parser.parse_args()

    if args.transport == "streamable-http":
        problem = auth_token_problem(MCP_AUTH_TOKEN_RAW)
        if problem is not None:
            # The variable is set, so access control was wanted. Starting
            # without it would serve every tool, and the API key behind them,
            # to anyone who can reach the port.
            sys.exit(f"newsdata-mcp: {problem}; refusing to start the HTTP server without it.")
        mcp.settings.host = args.host
        mcp.settings.port = args.port

    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
