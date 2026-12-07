import json
import sqlite3
from contextlib import closing

import pytest

from servers.database_server import config
from servers.database_server.server import mcp


@pytest.mark.asyncio
async def test_database_tool_serializes_binary_columns(tmp_path, monkeypatch):
    path = tmp_path / "data.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE documents (name TEXT, payload BLOB)")
        db.execute("INSERT INTO documents VALUES (?, ?)", ("document", bytes.fromhex("ffee")))
    monkeypatch.setattr(config, "DB_PATH", path)

    result = await mcp.call_tool("run_query", {"sql": "SELECT name, payload FROM documents"})
    data = result[1] if isinstance(result, tuple) else json.loads(result[0].text)
    assert data["rows"] == [["document", {"base64": "/+4="}]]


@pytest.mark.asyncio
async def test_discovery_keeps_names_that_start_with_sqlite_but_lack_the_reserved_prefix(tmp_path, monkeypatch):
    path = tmp_path / "data.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE sqliteX_reports (id INTEGER PRIMARY KEY AUTOINCREMENT)")
    monkeypatch.setattr(config, "DB_PATH", path)

    result = await mcp.call_tool("describe_table", {"table": "sqliteX_reports"})
    data = result[1] if isinstance(result, tuple) else json.loads(result[0].text)
    assert data["table"] == "sqliteX_reports"

    resource, = await mcp.read_resource("schema://main")
    assert "sqliteX_reports" in resource.content
    assert "sqlite_sequence" not in resource.content
