"""Google Calendar backend. Switch on with CALENDAR_PROVIDER=google."""
from datetime import date, datetime, time

from servers.shared.errors import ToolInputError
from servers.shared.operations import fingerprint, require_same_operation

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

    def _get_operation(self, operation_id: str) -> dict | None:
        from googleapiclient.errors import HttpError

        try:
            return self.service.events().get(calendarId=self.calendar_id, eventId=f"mcp{operation_id}").execute()
        except HttpError as exc:
            if exc.resp.status == 404:
                return None
            raise

    def find_operation(self, operation_id: str) -> str | None:
        event = self._get_operation(operation_id)
        private = (event or {}).get("extendedProperties", {}).get("private", {})
        return event["id"] if private.get("mcpOperation") else None

    def create_event(self, title, start, end, attendees, description, operation_id=None) -> Event:
        from googleapiclient.errors import HttpError

        body = {
            "summary": title,
            "description": description,
            "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": end.isoformat()},
            "attendees": [{"email": a} for a in attendees],
        }
        if operation_id:
            digest = fingerprint(body)
            body["id"] = f"mcp{operation_id}"
            body["extendedProperties"] = {"private": {"mcpOperation": digest}}

        previous = self._get_operation(operation_id) if operation_id else None
        if previous is None:
            try:
                require_free_time(self.list_events(start, end))
            except ToolInputError:
                previous = self._get_operation(operation_id) if operation_id else None
                if previous is None:
                    raise
        if previous is None:
            try:
                item = self.service.events().insert(calendarId=self.calendar_id, body=body).execute()
            except HttpError as exc:
                if not operation_id or exc.resp.status != 409:
                    raise
                previous = self._get_operation(operation_id)
                if previous is None:
                    raise
        if previous is not None:
            private = previous.get("extendedProperties", {}).get("private", {})
            require_same_operation(private.get("mcpOperation") == digest)
            item = previous
        return Event(item["id"], title, start, end, list(attendees), description)
