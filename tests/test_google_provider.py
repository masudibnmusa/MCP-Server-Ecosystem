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
