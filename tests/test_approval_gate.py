from agent.mcp_client.capability_loader import ToolInfo
from agent.orchestration.approval_gate import APPROVED, ApprovalGate


def test_approval_displays_the_entire_argument(monkeypatch, capsys):
    tool = ToolInfo("tickets", "post_to_chat", "tickets__post_to_chat", "", {}, False, False, False, True)
    message = "a" * 600 + " end of message"
    monkeypatch.setattr("builtins.input", lambda _: "yes")

    assert ApprovalGate()._ask(tool, {"message": message}) == APPROVED
    assert message in capsys.readouterr().out
