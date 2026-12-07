"""Local .ics file backend. No OAuth needed."""
import uuid
from datetime import datetime
from pathlib import Path

from filelock import FileLock, Timeout
from icalendar import Calendar
from icalendar import Event as IcsEvent
from recurring_ical_events import of

from servers.shared.errors import ToolExecutionError
from servers.shared.operations import fingerprint, require_same_operation, write_atomically

from .. import config
from . import Event, require_free_time


def _as_datetime(value) -> datetime:
    dt = value if isinstance(value, datetime) else datetime.combine(value, datetime.min.time())
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=config.TZ)
    return dt.astimezone(config.TZ)


def _as_list(value) -> list:
    if value is None:
        return []
    return list(value) if isinstance(value, list) else [value]


class IcsProvider:
    def __init__(self, path: Path):
        self.path = path.resolve()

    def _load(self) -> Calendar:
        if self.path.exists():
            return Calendar.from_ical(self.path.read_bytes())
        cal = Calendar()
        cal.add("prodid", "-//mcp-ecosystem//EN")
        cal.add("version", "2.0")
        return cal

    def list_events(self, start: datetime, end: datetime) -> list[Event]:
        return self._list_events(self._load(), start, end)

    @staticmethod
    def _list_events(cal: Calendar, start: datetime, end: datetime) -> list[Event]:
        events: list[Event] = []
        for comp in of(cal).between(start, end):
            s, e = _as_datetime(comp.start), _as_datetime(comp.end)
            if e > start and s < end:
                attendees = [str(a).replace("mailto:", "") for a in _as_list(comp.get("ATTENDEE"))]
                events.append(
                    Event(
                        id=str(comp.get("UID", "")),
                        title=str(comp.get("SUMMARY", "(no title)")),
                        start=s,
                        end=e,
                        attendees=attendees,
                        description=str(comp.get("DESCRIPTION", "")),
                    )
                )
        return sorted(events, key=lambda ev: ev.start)

    @staticmethod
    def _find_operation(cal: Calendar, operation_id: str):
        uid = f"{operation_id}@mcp-ecosystem"
        return next((event for event in cal.walk("VEVENT") if event.get("UID") == uid), None)

    def find_operation(self, operation_id: str) -> str | None:
        event = self._find_operation(self._load(), operation_id)
        return str(event["UID"]) if event is not None and event.get("X-MCP-OPERATION") else None

    def create_event(self, title, start, end, attendees, description, operation_id=None) -> Event:
        uid = f"{operation_id or uuid.uuid4()}@mcp-ecosystem"
        outcome = Event(uid, title, start, end, list(attendees), description)
        ev = IcsEvent()
        ev.add("uid", uid)
        ev.add("summary", title)
        ev.add("dtstart", start)
        ev.add("dtend", end)
        ev.add("dtstamp", datetime.now(config.TZ))
        if operation_id:
            digest = fingerprint(title, start.isoformat(), end.isoformat(), attendees, description)
            ev.add("X-MCP-OPERATION", digest)
        if description:
            ev.add("description", description)
        for a in attendees:
            ev.add("attendee", f"mailto:{a}")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with FileLock(self.path.with_name(self.path.name + ".lock"), timeout=5):
                cal = self._load()
                if operation_id:
                    previous = self._find_operation(cal, operation_id)
                    if previous is not None:
                        require_same_operation(previous.get("X-MCP-OPERATION") == digest)
                        return outcome
                require_free_time(self._list_events(cal, start, end))
                cal.add_component(ev)
                write_atomically(self.path, cal.to_ical())
        except Timeout as exc:
            raise ToolExecutionError("The calendar is busy.", hint="Try again shortly.") from exc
        return outcome
