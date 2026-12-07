"""Google Calendar backend. Switch on with CALENDAR_PROVIDER=google."""
from datetime import date, datetime, time

from .. import config
from ..auth import get_credentials
from . import Event, require_free_time


def _parse(d: dict) -> datetime:
    if "dateTime" in d:
        return datetime.fromisoformat(d["dateTime"].replace("Z", "+00:00")).astimezone(config.TZ)
    return datetime.combine(date.fromisoformat(d["date"]), time.min, tzinfo=config.TZ)


class GoogleProvider:
    def __init__(self, calendar_id: str = "primary"):
        from googleapiclient.discovery import build

        self.calendar_id = calendar_id
        self.service = build("calendar", "v3", credentials=get_credentials(), cache_discovery=False)

    def list_events(self, start: datetime, end: datetime) -> list[Event]:
        api = self.service.events()
        request = api.list(
            calendarId=self.calendar_id,
            timeMin=start.isoformat(),
            timeMax=end.isoformat(),
            singleEvents=True,
            orderBy="startTime",
            maxResults=250,
        )
        events = []
        while request is not None:
            response = request.execute()
            events.extend(
                Event(
                    id=item["id"],
                    title=item.get("summary", "(no title)"),
                    start=_parse(item["start"]),
                    end=_parse(item["end"]),
                    attendees=[a["email"] for a in item.get("attendees", [])],
                    description=item.get("description", ""),
                )
                for item in response.get("items", [])
            )
            request = api.list_next(request, response)
        return events

    def create_event(self, title, start, end, attendees, description) -> Event:
        require_free_time(self.list_events(start, end))
        body = {
            "summary": title,
            "description": description,
            "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": end.isoformat()},
            "attendees": [{"email": a} for a in attendees],
        }
        item = self.service.events().insert(calendarId=self.calendar_id, body=body).execute()
        return Event(item["id"], title, start, end, list(attendees), description)