from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from icalendar import Calendar, Event

from servers.calendar_server import config
from servers.calendar_server.providers.ics_provider import IcsProvider
from servers.shared.errors import ToolInputError


def test_calendar_expands_recurrences_and_uses_implicit_end_times(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "TZ", timezone.utc)
    day = datetime(2026, 12, 8, tzinfo=timezone.utc)
    calendar = Calendar()
    recurring = Event()
    recurring.add("uid", "weekly")
    recurring.add("dtstart", day.replace(hour=10) - timedelta(weeks=1))
    recurring.add("duration", timedelta(hours=1))
    recurring.add("rrule", {"freq": "weekly", "count": 3})
    recurring.add("exdate", day.replace(hour=10) + timedelta(weeks=1))
    calendar.add_component(recurring)

    all_day = Event()
    all_day.add("uid", "all-day")
    all_day.add("dtstart", date(2026, 12, 8))
    calendar.add_component(all_day)
    path = tmp_path / "calendar.ics"
    path.write_bytes(calendar.to_ical())

    provider = IcsProvider(path)
    entries = provider.list_events(day.replace(hour=9), day.replace(hour=12))
    assert [(entry.id, entry.end) for entry in entries] == [
        ("all-day", day + timedelta(days=1)),
        ("weekly", day.replace(hour=11)),
    ]
    assert provider.list_events(day + timedelta(weeks=1), day + timedelta(days=8)) == []


def test_concurrent_calendar_writes_preserve_events_and_reject_conflicts(tmp_path):
    path = tmp_path / "calendar.ics"
    start = datetime(2026, 12, 8, 9, tzinfo=timezone.utc)
    hour = timedelta(hours=1)

    def create(title, offset):
        try:
            IcsProvider(path).create_event(title, start + offset, start + offset + hour, [], "")
        except ToolInputError:
            return False
        return True

    with ThreadPoolExecutor() as pool:
        attempts = [
            pool.submit(create, "first", timedelta()),
            pool.submit(create, "conflict", timedelta()),
            pool.submit(create, "later", hour),
        ]
        assert [attempt.result() for attempt in attempts].count(True) == 2

    events = IcsProvider(path).list_events(start, start + 2 * hour)
    assert len(events) == 2
    assert events[1].title == "later"
