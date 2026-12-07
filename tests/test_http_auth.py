from unittest.mock import Mock

import pytest

from servers.transport.http_runner import run_http


@pytest.mark.parametrize("token", ["", "change-me"])
def test_http_runner_rejects_unconfigured_tokens_before_startup(monkeypatch, token):
    monkeypatch.setenv("HTTP_SERVER_TOKEN", token)
    server = Mock()
    with pytest.raises(RuntimeError, match="Set HTTP_SERVER_TOKEN"):
        run_http(server)
    server.streamable_http_app.assert_not_called()
