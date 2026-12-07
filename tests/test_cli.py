from argparse import Namespace
from unittest.mock import AsyncMock

import pytest

from agent import main


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("outcome", "expected"),
    [({"return_value": "answer"}, 0), ({"side_effect": RuntimeError("service unavailable")}, 1)],
)
async def test_one_shot_returns_the_task_exit_status(tmp_path, monkeypatch, capsys, outcome, expected):
    monkeypatch.setenv("LOG_DIR", str(tmp_path))
    monkeypatch.setattr(main, "load_registry", lambda _: [])
    monkeypatch.setattr(main, "LLMClient", lambda *args: object())
    monkeypatch.setattr(main.AgentLoop, "run", AsyncMock(**outcome))

    result = await main.amain(Namespace(task=["demo"], auto_approve=False))

    assert result == expected
    captured = capsys.readouterr()
    assert "Trace:" in captured.out
    if expected:
        assert "service unavailable" in captured.err
