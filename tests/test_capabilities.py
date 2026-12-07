import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from mcp.types import (
    PromptListChangedNotification,
    ResourceListChangedNotification,
    ServerNotification,
    ToolListChangedNotification,
)

from agent.config import load_config
from agent.mcp_client import connection_manager
from agent.mcp_client.capability_loader import load_capabilities
from registry.registry_loader import ServerSpec


def pages(attribute, first, second):
    async def list_page(*, params=None):
        if params is not None:
            assert params.cursor == "next"
        return SimpleNamespace(
            **{attribute: [first if params is None else second]},
            nextCursor="next" if params is None else None,
        )
    return list_page


def tool(name):
    return SimpleNamespace(name=name, inputSchema={}, annotations=None, description="")


@pytest.mark.asyncio
async def test_discovery_reads_every_page_of_each_capability():
    session = SimpleNamespace(
        list_tools=pages("tools", tool("first"), tool("second")),
        list_prompts=pages("prompts", SimpleNamespace(name="one", arguments=None, description=""),
                          SimpleNamespace(name="two", arguments=None, description="")),
        list_resources=pages("resources", SimpleNamespace(uri="test://one", name="one"),
                             SimpleNamespace(uri="test://two", name="two")),
        list_resource_templates=pages("resourceTemplates", SimpleNamespace(uriTemplate="test://{one}", name="one"),
                                      SimpleNamespace(uriTemplate="test://{two}", name="two")),
    )

    caps = await load_capabilities(ServerSpec("test", "stdio"), session)
    assert [item.namespaced for item in caps.tools] == ["test__first", "test__second"]
    assert [item.name for item in caps.prompts] == ["one", "two"]
    assert [item["uri"] for item in caps.resources] == ["test://one", "test://two"]
    assert [item["uri_template"] for item in caps.resource_templates] == ["test://{one}", "test://{two}"]


@pytest.mark.asyncio
async def test_discovery_rejects_repeated_cursors():
    async def list_tools(*, params=None):
        return SimpleNamespace(tools=[], nextCursor="repeated")

    with pytest.raises(RuntimeError, match="repeated a pagination cursor"):
        await load_capabilities(ServerSpec("test", "stdio"), SimpleNamespace(list_tools=list_tools))


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    ToolListChangedNotification(),
    ResourceListChangedNotification(),
    PromptListChangedNotification(),
])
async def test_connection_refreshes_capabilities_from_server_notifications(monkeypatch, change):
    async def empty(attribute):
        return SimpleNamespace(**{attribute: []}, nextCursor=None)

    async def initialize():
        return None

    current = "old"

    async def list_tools():
        return SimpleNamespace(tools=[tool(current)], nextCursor=None)

    @asynccontextmanager
    async def client(*_, message_handler):
        yield SimpleNamespace(
            notify=message_handler, initialize=initialize, list_tools=list_tools,
            list_prompts=lambda: empty("prompts"), list_resources=lambda: empty("resources"),
            list_resource_templates=lambda: empty("resourceTemplates"),
        )

    async def transport(*_):
        return None, None

    connection = connection_manager.ServerConnection(ServerSpec("test", "stdio"), load_config())
    monkeypatch.setattr(connection_manager, "ClientSession", client)
    monkeypatch.setattr(connection, "_open_transport", transport)
    await connection.start()
    try:
        assert connection.capabilities.tool("old")
        current = "new"
        await connection.session.notify(ServerNotification(root=change))

        async def wait_for_refresh():
            while not connection.capabilities or not connection.capabilities.tool("new"):
                await asyncio.sleep(0.01)

        await asyncio.wait_for(wait_for_refresh(), 1)
        assert connection.capabilities.tool("old") is None
    finally:
        await connection.stop()
