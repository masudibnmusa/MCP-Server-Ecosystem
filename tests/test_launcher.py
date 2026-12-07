import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(os.getenv("RUN_MCP_SMOKE") != "1", reason="requires subprocess and loopback access")
def test_launcher_waits_for_its_server_and_reports_a_bind_error(tmp_path):
    root = Path(__file__).resolve().parents[1]
    (tmp_path / "run.sh").write_text((root / "run.sh").read_text())
    (tmp_path / ".env").touch()
    env = {
        **os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": str(root), "HTTP_SERVER_TOKEN": "local-test-token",
    }
    # The launcher only needs its demo paths to exist for --help.
    (tmp_path / "data" / "sample_db").mkdir(parents=True)
    (tmp_path / "data" / "sample_db" / "demo.sqlite").touch()
    (tmp_path / "data" / "sample_calendar.ics").touch()
    command = ["bash", "run.sh", "--help"]

    ready = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=20)
    assert ready.returncode == 0, ready.stderr
    assert "MCP ecosystem agent" in ready.stdout

    with socket.create_server(("127.0.0.1", 8080)):
        occupied = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=20)
    assert occupied.returncode != 0
    assert "exited before it was ready" in occupied.stderr
    assert "MCP ecosystem agent" not in occupied.stdout
