import json
from uuid import UUID, uuid4

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from servers.internal_tools_server import config
from servers.internal_tools_server.server import mcp


async def call(name, arguments):
    result = await mcp.call_tool(name, arguments)
    return result[1] if isinstance(result, tuple) else json.loads(result[0].text)


@pytest.mark.asyncio
@pytest.mark.parametrize("tool, config_name, fields, outcome_key", [
    ("create_ticket", "TICKETS_FILE", {"title": "Prepare report"}, "id"),
    ("post_to_chat", "CHAT_OUTBOX", {"channel": "#team", "message": "Report ready"}, "channel"),
])
async def test_write_operation_is_recorded_once(tmp_path, monkeypatch, tool, config_name, fields, outcome_key):
    path = tmp_path / "outbox.jsonl"
    monkeypatch.setattr(config, config_name, path)
    args = {**fields, "operation_id": uuid4().hex}
    lookup = {"operation_id": args["operation_id"], "tool": tool}

    assert await call("get_operation_status", lookup) == {"status": "not_found"}
    initial = await call(tool, args)
    assert await call(tool, args) == initial
    assert await call("get_operation_status", lookup) == {"status": "applied", outcome_key: initial[outcome_key]}
    with pytest.raises(ToolError, match="different request"):
        await call(tool, {**args, next(iter(fields)): "#changed"})
    assert len(path.read_text().splitlines()) == 1


@pytest.mark.asyncio
async def test_agent_assigns_an_operation_id_before_approval():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from agent.mcp_client.capability_loader import ToolInfo
    from agent.mcp_client.tool_router import ToolResult
    from agent.orchestration.agent_loop import AgentLoop

    info = ToolInfo("tickets", "create_ticket", "tickets__create_ticket", "",
                    {"properties": {"operation_id": {}}}, False, False, False, True)
    gate = Mock(request=AsyncMock(return_value="approved"))
    policy = Mock(call=AsyncMock(return_value=ToolResult("Outcome unknown", True)))
    agent = AgentLoop(
        cfg=SimpleNamespace(max_result_chars=500), llm=None, router=Mock(resolve=Mock(return_value=info)),
        planner=None, selector=None, gate=gate, policy=policy, logger=Mock(),
    )
    result = await agent._run_tool_call(SimpleNamespace(id="call", name=info.namespaced, input={"title": "Test"}))

    dispatched = policy.call.await_args.args[1]
    assert UUID(dispatched["operation_id"]).hex == dispatched["operation_id"]
    gate.request.assert_awaited_once_with(info, dispatched)
    assert dispatched["operation_id"] in result["content"]
    assert "tickets__get_operation_status" in result["content"]
