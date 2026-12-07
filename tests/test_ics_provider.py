from datetime import date, datetime, timedelta, timezone

from icalendar import Calendar, Event

from servers.calendar_server import config
from servers.calendar_server.providers.ics_provider import IcsProvider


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
