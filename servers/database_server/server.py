"""Database MCP server (SQLite).

    python -m servers.database_server.server                          # stdio
    python -m servers.database_server.server --transport http --port 8081
"""
from mcp.server.fastmcp import FastMCP

from servers.transport import main

from . import prompts, resources, tools, write_tools

mcp = FastMCP(
    "database",
    instructions="Query a SQLite database. Call list_tables and describe_table before run_query. "
    "run_query is read-only; insert_record modifies data and requires approval.",
)

tools.register(mcp)
write_tools.register(mcp)
resources.register(mcp)
prompts.register(mcp)

if __name__ == "__main__":
    main(mcp, default_port=8081)
