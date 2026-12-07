import json
import os

from agent.observability.call_logger import CallLogger


def test_call_trace_records_only_metadata_in_a_private_file(tmp_path):
    logger = CallLogger(tmp_path / "logs")
    logger.record_call(
        server="calendar", tool="list_events", is_error=False, latency_ms=5, approval="auto"
    )
    record = json.loads(logger.path.read_text())
    assert record.keys() == {
        "ts", "kind", "server", "tool", "is_error", "latency_ms", "approval", "injection_flags"
    }
    if os.name == "posix":
        assert logger.path.stat().st_mode & 0o777 == 0o600
        assert logger.path.parent.stat().st_mode & 0o777 == 0o700
    assert CallLogger(logger.path.parent).path != logger.path
