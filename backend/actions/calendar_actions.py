"""
actions/calendar_actions.py

Google Calendar via the official API: list your agenda, find the next event,
create events (with invitations only after confirmation), and delete events
(after confirmation).
"""

from datetime import date, datetime, time, timedelta

from actions import confirmation, google_auth
from utils.logger import logger

_last_events: list[dict] = []


def _local_tz():
    return datetime.now().astimezone().tzinfo


def parse_when(value: str) -> datetime | date:
    """ISO date or datetime; naive datetimes are treated as local time."""
    value = str(value).strip().replace("Z", "+00:00")
    if len(value) == 10:
        return date.fromisoformat(value)
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=_local_tz())


def _service(interactive: bool = True):
    return google_auth.build_service("calendar", "v3", interactive=interactive)


def _event_start(event: dict) -> datetime | date:
    start = event.get("start", {})
    if "dateTime" in start:
        return parse_when(start["dateTime"])
    return date.fromisoformat(start.get("date"))


def _fmt(event: dict) -> str:
    start = _event_start(event)
    when = (
        start.strftime("%a %d %b, all day") if not isinstance(start, datetime)
        else start.astimezone(_local_tz()).strftime("%a %d %b, %I:%M %p")
    )
    extra = f" @ {event['location']}" if event.get("location") else ""
    return f"{when} — {event.get('summary', '(no title)')}{extra}"


def list_events(start: datetime, end: datetime, interactive: bool = True) -> list[dict]:
    service = _service(interactive)
    if service is None:
        raise RuntimeError("Calendar API is not authorised.")
    response = service.events().list(
        calendarId="primary",
        timeMin=start.isoformat(),
        timeMax=end.isoformat(),
        singleEvents=True,
        orderBy="startTime",
        maxResults=25,
    ).execute()
    return response.get("items", [])


def _day_bounds(day: date, days: int) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=_local_tz())
    return start, start + timedelta(days=max(1, days))


def _list(args: dict) -> str:
    global _last_events
    day = parse_when(args["date"]) if args.get("date") else date.today()
    if isinstance(day, datetime):
        day = day.date()
    days = int(args.get("days") or 1)
    start, end = _day_bounds(day, days)
    _last_events = list_events(start, end)
    span = day.strftime("%A %d %B") + (f" (next {days} days)" if days > 1 else "")
    if not _last_events:
        return f"No events on {span}."
    lines = "\n".join(f"{i}. {_fmt(e)}" for i, e in enumerate(_last_events, 1))
    return f"Your calendar for {span}:\n{lines}"


def _next() -> str:
    global _last_events
    now = datetime.now().astimezone()
    _last_events = list_events(now, now + timedelta(days=14))[:1]
    return f"Next event: {_fmt(_last_events[0])}" if _last_events else "No events in the next two weeks."


def _create(args: dict) -> str:
    title = str(args.get("title") or "").strip()
    if not title or not args.get("start"):
        return "Tell me the event title and when it starts."
    start = parse_when(args["start"])
    body: dict = {"summary": title}
    if args.get("location"):
        body["location"] = str(args["location"])
    if args.get("description"):
        body["description"] = str(args["description"])

    if isinstance(start, datetime):
        end = parse_when(args["end"]) if args.get("end") else start + timedelta(
            minutes=int(args.get("duration_minutes") or 60)
        )
        body["start"] = {"dateTime": start.isoformat()}
        body["end"] = {"dateTime": end.isoformat()}
        when = start.strftime("%a %d %b at %I:%M %p")
    else:
        body["start"] = {"date": start.isoformat()}
        body["end"] = {"date": (start + timedelta(days=1)).isoformat()}
        when = start.strftime("%a %d %b (all day)")

    attendees = [a for a in (args.get("attendees") or []) if "@" in str(a)]
    if attendees:
        body["attendees"] = [{"email": a} for a in attendees]

    def _insert() -> str:
        service = _service()
        event = service.events().insert(
            calendarId="primary", body=body,
            sendUpdates="all" if attendees else "none",
        ).execute()
        invited = f" Invitations sent to {', '.join(attendees)}." if attendees else ""
        return f"Added “{title}” on {when}.{invited} Link: {event.get('htmlLink', '')}"

    if attendees:
        return confirmation.request(
            f"Create “{title}” on {when} and send invitations to {', '.join(attendees)}?",
            execute=_insert,
            on_cancel=lambda: "Okay, I didn't create the event.",
        )
    return _insert()


def _delete(args: dict) -> str:
    try:
        index = int(args.get("index") or 0)
    except (TypeError, ValueError):
        index = 0
    if not _last_events or not 1 <= index <= len(_last_events):
        return "List your events first, then tell me which number to delete."
    event = _last_events[index - 1]

    def _do_delete() -> str:
        _service().events().delete(calendarId="primary", eventId=event["id"]).execute()
        return f"Deleted “{event.get('summary', 'the event')}”."

    return confirmation.request(
        f"Delete “{_fmt(event)}” from your calendar?",
        execute=_do_delete,
        on_cancel=lambda: "Okay, I kept the event.",
    )


def calendar_action(args: dict) -> str:
    """
    args:
      action: list | next | create | delete
      date (YYYY-MM-DD), days (list); index (delete)
      title, start, end (ISO 8601), duration_minutes, attendees[], location,
      description (create)
    """
    if not google_auth.is_configured():
        return google_auth.SETUP_HELP
    action = str(args.get("action") or "list").lower().strip()
    try:
        if action in {"list", "agenda", "today", "show"}:
            return _list(args)
        if action == "next":
            return _next()
        if action in {"create", "add", "schedule"}:
            return _create(args)
        if action in {"delete", "remove", "cancel"}:
            return _delete(args)
        return f"I don't know the calendar action “{action}”."
    except Exception as exc:
        logger.exception(f"[calendar] Action failed: {exc}")
        return f"Calendar action failed: {exc}"


def today_events() -> list[str] | None:
    """For the morning briefing (background thread; never opens a browser)."""
    if not google_auth.is_configured():
        return None
    start, end = _day_bounds(date.today(), 1)
    return [_fmt(e) for e in list_events(start, end, interactive=False)]
