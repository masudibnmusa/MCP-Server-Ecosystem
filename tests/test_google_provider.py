from datetime import datetime, timezone
from unittest.mock import Mock

from servers.calendar_server.providers.google_provider import GoogleProvider


def test_google_calendar_follows_next_page_even_when_first_page_is_empty(monkeypatch):
    service = Mock()
    monkeypatch.setattr("googleapiclient.discovery.build", lambda *args, **kwargs: service)
    monkeypatch.setattr("servers.calendar_server.providers.google_provider.get_credentials", Mock())
    api = service.events.return_value
    first = api.list.return_value
    first.execute.return_value = {"items": [], "nextPageToken": "second"}
    second = Mock()
    second.execute.return_value = {"items": [{
        "id": "meeting",
        "start": {"dateTime": "2026-12-08T10:00:00Z"},
        "end": {"dateTime": "2026-12-08T11:00:00Z"},
    }]}
    api.list_next.side_effect = [second, None]

    start = datetime(2026, 12, 8, tzinfo=timezone.utc)
    events = GoogleProvider().list_events(start, start.replace(day=9))
    assert [event.id for event in events] == ["meeting"]
    api.list_next.assert_any_call(first, first.execute.return_value)


def test_google_calendar_reuses_custom_event_id(monkeypatch):
    from uuid import uuid4

    from googleapiclient.errors import HttpError
    from httplib2 import Response

    service = Mock()
    monkeypatch.setattr("googleapiclient.discovery.build", lambda *args, **kwargs: service)
    monkeypatch.setattr("servers.calendar_server.providers.google_provider.get_credentials", Mock())
    provider = GoogleProvider()
    monkeypatch.setattr(provider, "list_events", lambda *args: [])
    api = service.events.return_value
    stored = {}

    def get(**kwargs):
        if stored:
            return Mock(execute=Mock(return_value=stored))
        error = HttpError(Response({"status": "404"}), b"not found")
        return Mock(execute=Mock(side_effect=error))

    def insert(**kwargs):
        stored.update(kwargs["body"])
        return Mock(execute=Mock(return_value=stored))

    api.get.side_effect = get
    api.insert.side_effect = insert
    start = datetime(2026, 12, 8, tzinfo=timezone.utc)
    operation_id = uuid4().hex
    arguments = ("Meeting", start, start.replace(hour=1), [], "", operation_id)

    assert provider.find_operation(operation_id) is None
    first = provider.create_event(*arguments)
    assert first.id == f"mcp{operation_id}"
    assert provider.find_operation(operation_id) == first.id
    assert provider.create_event(*arguments) == first
    assert api.insert.call_count == 1
