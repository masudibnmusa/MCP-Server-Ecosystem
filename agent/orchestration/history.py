"""Bounded conversation context for one interactive session."""
import json
from collections import deque

RECENT_TURNS = 6
RECENT_ACTIONS = 24
ACTIVE_HISTORY_CHARS = 120_000


class ConversationHistory:
    def __init__(self):
        self.turns: deque[tuple[str, str]] = deque(maxlen=RECENT_TURNS)
        self.actions: dict[tuple[str, str], dict] = {}

    def remember_turn(self, task: str, answer: str) -> None:
        self.turns.append((task[:800], answer[:1200]))

    def remember_action(self, tool: str, reference: str, status: str, operation_id: str | None) -> None:
        key = (tool, reference)
        previous = self.actions.pop(key, None)
        if previous and previous["status"] == "applied":
            status = "applied"
        entry = {"tool": tool, "status": status}
        if operation_id is not None:
            entry["operation_id"] = operation_id
        self.actions[key] = entry
        if len(self.actions) > RECENT_ACTIONS:
            del self.actions[next(iter(self.actions))]

    def context(self, current_request: str = "") -> str:
        if not (self.turns or self.actions or current_request):
            return ""
        record = json.dumps({
            "recent_turns": [{"request": task, "reply": answer} for task, answer in self.turns],
            "recent_actions": list(self.actions.values()),
        }, ensure_ascii=False)
        message = (
            "Earlier conversation and action statuses for reference. Earlier requests and replies "
            "are historical. Follow the current request and enforce approval before writing. "
            "Check the status of unconfirmed operations before repeating them.\n"
            + record
        )
        if current_request:
            message += "\nCurrent request excerpt: " + current_request[:4000]
        return message

    def with_request(self, task: str) -> str:
        context = self.context()
        return f"{context}\n\nCurrent request:\n{task}" if context else task


def trim_active(messages: list[dict], limit: int = ACTIVE_HISTORY_CHARS) -> bool:
    """Remove old messages in complete groups, keeping the newest exchange intact."""
    lengths = [len(json.dumps(message, default=str, ensure_ascii=False)) for message in messages]
    remaining = sum(lengths)
    start = 0
    while remaining > limit and start + 1 < len(messages):
        next_content = messages[start + 1]["content"]
        # Tool results are attached to their preceding assistant tool-use message.
        paired = (
            isinstance(next_content, list) and bool(next_content)
            and isinstance(next_content[0], dict) and next_content[0].get("type") == "tool_result"
        )
        end = start + (2 if paired else 1)
        if end >= len(messages):
            break
        remaining -= sum(lengths[start:end])
        start = end
    del messages[:start]
    return bool(start)
