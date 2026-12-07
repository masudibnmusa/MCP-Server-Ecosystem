import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from servers.calendar_server import config, tools
from servers.calendar_server.providers import Event
from servers.calendar_server.server import mcp


@pytest.mark.asyncio
async def test_free_slots_fill_each_gap_up_to_the_limit(monkeypatch):
    monkeypatch.setattr(config, "TZ", timezone.utc)
    start = datetime(2026, 12, 8, 9, tzinfo=timezone.utc)
    busy = Event("busy", "Meeting", start.replace(hour=10), start.replace(hour=11))
    monkeypatch.setattr(tools, "_provider", lambda: SimpleNamespace(list_events=lambda *_: [busy]))

    result = await mcp.call_tool("find_free_slots", {
        "start": start.isoformat(), "end": start.replace(hour=13).isoformat(), "limit": 4,
    })
    data = result[1] if isinstance(result, tuple) else json.loads(result[0].text)
    assert [datetime.fromisoformat(slot["start"]).time().isoformat() for slot in data["slots"]] == [
        "09:00:00", "09:30:00", "11:00:00", "11:30:00",
    ]
