from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from agent.orchestration.agent_loop import AgentLoop
from agent.orchestration.history import RECENT_ACTIONS, RECENT_TURNS, ConversationHistory, trim_active


def exchange(name, result):
    return [
        {"role": "assistant", "content": [SimpleNamespace(type="tool_use", id=name)]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": name, "content": result}]},
    ]


def test_active_history_evicts_whole_exchanges_and_keeps_the_latest_pair():
    old = exchange("old", "output" * 100)
    new = exchange("new", "latest output")
    messages = [{"role": "user", "content": "request"}, *old, *new]

    assert trim_active(messages, limit=200)
    assert messages == new
    assert not trim_active(messages, limit=10)
    assert messages == new


def test_conversation_history_limits_turns_and_action_records():
    history = ConversationHistory()
    for i in range(RECENT_TURNS + RECENT_ACTIONS + 1):
        history.remember_turn(f"request {i}", "x" * 10_000)
        history.remember_action("tickets__create_ticket", str(i), "unconfirmed", None)
    assert len(history.turns) == RECENT_TURNS
    assert len(history.turns[-1][1]) == 1200
    assert len(history.actions) == RECENT_ACTIONS
    assert ("tickets__create_ticket", "0") not in history.actions
    assert "unconfirmed" in history.with_request("Check that ticket")
    assert history.with_request("Check that ticket").endswith("Current request:\nCheck that ticket")


@pytest.mark.asyncio
async def test_interrupted_turn_drops_protocol_messages_but_keeps_action_status(monkeypatch):
    agent = AgentLoop(cfg=None, llm=None, router=None, planner=None, selector=None, gate=None, policy=None, logger=Mock())
    operation_id = uuid4().hex

    async def interrupted(_):
        agent.messages.extend(exchange("call", ""))
        agent.history.remember_action("calendar__create_event", operation_id, "unconfirmed", operation_id)
        raise RuntimeError("disconnected")

    monkeypatch.setattr(agent, "_run", interrupted)
    with pytest.raises(RuntimeError, match="disconnected"):
        await agent.run("Create meeting")
    assert not agent.messages
    assert not agent.history.turns
    assert operation_id in agent.history.context()

    agent._remember_lookup("calendar", {"operation_id": operation_id}, '{"status": "applied"}')
    assert agent.history.actions["calendar__create_event", operation_id]["status"] == "applied"
