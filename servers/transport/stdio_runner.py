import logging
import sys


def run_stdio(mcp) -> None:
    # IMPORTANT: stdout belongs to the MCP protocol. Log to stderr only, and never print().
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    # The agent shares this stderr with its chat UI; per-request INFO lines are just noise there.
    logging.getLogger("mcp").setLevel(logging.WARNING)
    mcp.run(transport="stdio")