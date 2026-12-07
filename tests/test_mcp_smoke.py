import asyncio
import os
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
import uvicorn

from agent.config import load_config
from agent.mcp_client.connection_manager import ConnectionManager
from agent.mcp_client.tool_router import ToolRouter
from data import seed
from registry.registry_loader import load_registry
from security.permissions import Permissions
from servers.internal_tools_server.server import mcp
from servers.transport.http_auth import BearerAuthMiddleware


@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv("RUN_MCP_SMOKE") != "1", reason="requires subprocess and loopback access")
async def test_registered_servers_over_stdio_and_http(tmp_path, monkeypatch):
    monkeypatch.setattr(seed, "DB", tmp_path / "demo.sqlite")
    monkeypatch.setattr(seed, "ICS", tmp_path / "demo.ics")
    seed.seed_demo()
    for name, value in {
        "DB_PATH": seed.DB,
        "ICS_PATH": seed.ICS,
        "CALENDAR_PROVIDER": "ics",
        "HTTP_SERVER_TOKEN": "local-test-token",
    }.items():
        monkeypatch.setenv(name, str(value))

    app = mcp.streamable_http_app()
    app.add_middleware(BearerAuthMiddleware)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    serving = asyncio.create_task(server.serve())

    async def wait_for_port():
        while not server.started and not serving.done():
            await asyncio.sleep(0.02)
        assert server.started
        return server.servers[0].sockets[0].getsockname()[1]

    try:
        port = await asyncio.wait_for(wait_for_port(), 5)
        url = f"http://127.0.0.1:{port}/mcp"
        async with httpx.AsyncClient() as client:
            assert (await client.get(url)).status_code == 401

        cfg = replace(load_config(), connect_timeout_s=8, call_timeout_s=5)
        registry = Path(__file__).resolve().parents[1] / "registry" / "servers.json"
        specs = [
            replace(spec, url=url) if spec.transport == "http" else
            replace(spec, env_vars=("DB_PATH", "ICS_PATH", "CALENDAR_PROVIDER"))
            for spec in load_registry(registry)
        ]
        async with ConnectionManager(specs, cfg) as manager:
            assert all(item["state"] == "up" for item in manager.status()), manager.status()
            router = ToolRouter(manager, Permissions.from_specs(specs), cfg)
            for name, args in (
                ("database__run_query", {"sql": "SELECT COUNT(*) FROM customers"}),
                ("calendar__list_events", {"start": "2026-12-08", "end": "2026-12-09"}),
                ("tickets__search_wiki", {"query": "customer"}),
            ):
                tool = router.resolve(name)
                assert tool is not None
                result = await router.call(tool, args)
                assert not result.is_error, result.text
    finally:
        server.should_exit = True
        await asyncio.wait_for(serving, 5)
