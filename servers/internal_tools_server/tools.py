"""Demo internal tools. Tickets and chat are written to local JSONL files; swap in your real
ticketing / chat APIs inside these functions without changing the tool signatures."""
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from filelock import FileLock, Timeout
from mcp.server.fastmcp import FastMCP

from servers.shared.annotations import READ_ONLY, WRITE_ADDITIVE
from servers.shared.errors import ToolExecutionError, ToolInputError
from servers.shared.operations import OperationId, require_same_operation, write_atomically

from . import config

_BUILTIN_WIKI = [
    {"title": "Customer review process",
     "text": "Account reviews happen quarterly. Prepare revenue trends, open tickets, and renewal dates."},
    {"title": "Escalation policy",
     "text": "High priority tickets are triaged within 4 hours. Page the on-call engineer for outages."},
    {"title": "Onboarding checklist",
     "text": "Create accounts, schedule a kickoff meeting, share the documentation, assign a buddy."},
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_records(path: Path) -> list[dict]:
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return [json.loads(line) for line in content.splitlines() if line.strip()]


def _find_operation(records: list[dict], operation_id: str) -> dict | None:
    return next((record for record in records if record.get("operation_id") == operation_id), None)


def _store(path: Path, fields: dict, operation_id: str | None, *, ticket: bool = False) -> dict:
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(path.with_name(path.name + ".lock"), timeout=5):
            records = _read_records(path)
            if operation_id:
                previous = _find_operation(records, operation_id)
                if previous is not None:
                    require_same_operation(all(previous.get(key) == value for key, value in fields.items()))
                    return previous

            record = {**fields, "created_at" if ticket else "at": _now()}
            if ticket:
                record = {"id": f"TCK-{len(records) + 1:04d}", **record}
            if operation_id:
                record["operation_id"] = operation_id

            records.append(record)
            content = "".join(json.dumps(item) + "\n" for item in records)
            write_atomically(path, content.encode("utf-8"))
            return record
    except Timeout as e:
        raise ToolExecutionError("The data file is busy.", hint="Try again shortly.") from e


def _wiki_pages() -> list[dict]:
    pages = []
    if config.WIKI_DIR.exists():
        for p in sorted(config.WIKI_DIR.glob("*.md")):
            pages.append({"title": p.stem.replace("_", " "), "text": p.read_text(encoding="utf-8")})
    return pages or _BUILTIN_WIKI


def register(mcp: FastMCP) -> None:
    @mcp.tool(annotations=WRITE_ADDITIVE)
    def create_ticket(
        title: str,
        description: str = "",
        priority: Literal["low", "medium", "high"] = "medium",
        assignee: str | None = None,
        operation_id: OperationId | None = None,
    ) -> dict:
        """Create a ticket. Requires user approval. Reuse operation_id only to retry the same request."""
        if not title.strip():
            raise ToolInputError("'title' must not be empty.")
        return _store(
            config.TICKETS_FILE,
            {"title": title.strip(), "description": description, "priority": priority, "assignee": assignee},
            operation_id,
            ticket=True,
        )

    @mcp.tool(annotations=READ_ONLY)
    def search_wiki(query: str, limit: int = 3) -> list[dict]:
        """Search the internal wiki by keywords. Returns the best-matching pages with snippets."""
        words = [w for w in query.lower().split() if len(w) > 2]
        if not words:
            raise ToolInputError("Query is too short.", hint="Use at least one keyword of 3+ letters.")
        scored = []
        for page in _wiki_pages():
            haystack = f"{page['title']} {page['text']}".lower()
            score = sum(haystack.count(w) for w in words)
            if score:
                scored.append((score, page))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [
            {"title": p["title"], "snippet": p["text"][:300], "score": s}
            for s, p in scored[: max(1, min(limit, 10))]
        ]

    @mcp.tool(annotations=WRITE_ADDITIVE)
    def post_to_chat(channel: str, message: str, operation_id: OperationId | None = None) -> dict:
        """Post a message to a chat channel (e.g. '#sales'). Requires user approval.
        This demo queues the message in a local outbox. Reuse operation_id only for the same request."""
        if not channel.startswith("#"):
            raise ToolInputError("Channel must start with '#'.", hint="Example: #sales")
        if not message.strip():
            raise ToolInputError("Message must not be empty.")
        if len(message) > config.MAX_MESSAGE_CHARS:
            raise ToolInputError(f"Message is longer than {config.MAX_MESSAGE_CHARS} characters.")
        _store(config.CHAT_OUTBOX, {"channel": channel, "message": message}, operation_id)
        return {"status": "queued", "channel": channel}

    @mcp.tool(annotations=READ_ONLY)
    def get_operation_status(operation_id: OperationId, tool: Literal["create_ticket", "post_to_chat"]) -> dict:
        """Find the recorded outcome of a ticket or chat write by operation_id."""
        path = config.TICKETS_FILE if tool == "create_ticket" else config.CHAT_OUTBOX
        record = _find_operation(_read_records(path), operation_id)
        if record is None:
            return {"status": "not_found"}
        if tool == "create_ticket":
            return {"status": "applied", "id": record["id"]}
        return {"status": "applied", "channel": record["channel"]}
