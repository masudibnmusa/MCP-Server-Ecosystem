from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agent.mcp_client.capability_loader import Capabilities, ToolInfo
from agent.mcp_client.tool_router import ToolPermissionError, ToolRouter
from security.permissions import Permissions


@pytest.mark.asyncio
async def test_router_requires_fresh_selection_when_tool_metadata_changes():
    selected = ToolInfo("calendar", "list_events", "calendar__list_events", "", {}, True, False, True, True)
    current = replace(selected, input_schema={"type": "object"})
    session = SimpleNamespace(call_tool=AsyncMock())
    connection = SimpleNamespace(state="up", capabilities=Capabilities(tools=[current]), session=session)
    manager = SimpleNamespace(connections={"calendar": connection})
    router = ToolRouter(manager, Permissions({"calendar": ((), ())}), cfg=None)

    with pytest.raises(ToolPermissionError, match="changed since it was selected"):
        await router.call(selected, {})
    session.call_tool.assert_not_called()
