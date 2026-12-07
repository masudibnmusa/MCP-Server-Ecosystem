"""Calendar backends are swappable: tools.py only talks to this interface."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from servers.shared.errors import ToolInputError


@dataclass
class Event:
    id: str
    title: str
    start: datetime
    end: datetime
    attendees: list[str] = field(default_factory=list)
    description: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "attendees": self.attendees,
            "description": self.description,
        }


def require_free_time(conflicts: list[Event]) -> None:
    if conflicts:
        names = ", ".join(f"{event.title} ({event.start:%H:%M}-{event.end:%H:%M})" for event in conflicts)
        raise ToolInputError(
            f"That time overlaps existing events: {names}.",
            hint="Call find_free_slots to choose a free time.",
        )


class CalendarProvider(Protocol):
    def list_events(self, start: datetime, end: datetime) -> list[Event]: ...

    def create_event(
        self,
        title: str,
        start: datetime,
        end: datetime,
        attendees: list[str],
        description: str,
        operation_id: str | None = None,
    ) -> Event: ...

    def find_operation(self, operation_id: str) -> str | None: ...


def get_provider() -> CalendarProvider:
    from .. import config

    if config.PROVIDER == "google":
        from .google_provider import GoogleProvider

        return GoogleProvider()
    from .ics_provider import IcsProvider

    return IcsProvider(config.ICS_PATH)