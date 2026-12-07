"""One JSON line per event with tool-call metadata."""
import json
import os
from datetime import datetime
from pathlib import Path
from uuid import uuid4


class CallLogger:
    def __init__(self, log_dir: Path, session_id: str | None = None):
        log_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.session_id = session_id or f"{timestamp}-{uuid4().hex[:12]}"
        self.path = log_dir / f"{self.session_id}.jsonl"
        os.close(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))

    def _write(self, record: dict) -> None:
        record = {"ts": datetime.now().isoformat(timespec="seconds"), **record}
        line = json.dumps(record, default=str)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def record_call(
        self,
        *,
        server: str,
        tool: str,
        is_error: bool,
        latency_ms: int,
        approval: str,
        flagged: list[str] | None = None,
    ) -> None:
        self._write(
            {
                "kind": "tool_call",
                "server": server,
                "tool": tool,
                "is_error": is_error,
                "latency_ms": latency_ms,
                "approval": approval,
                "injection_flags": flagged,
            }
        )

    def event(self, kind: str, **fields) -> None:
        self._write({"kind": kind, **fields})