"""
agent/proactive.py

Background scheduler for proactive features:
  * reminders — announced when due (repeating ones are rescheduled)
  * morning briefing — once a day at/after BRIEFING_TIME: unread emails,
    today's calendar, reminders, due to-dos, and job-alert status
  * job alerts — flagged when due; the main loop runs the check in the browser
    (browser automation must stay on the main thread)

Announcements go into a queue the main loop speaks between conversations;
`event` is set so a waiting microphone stops early to deliver them.
"""

import queue
import threading
from datetime import date, datetime, time, timedelta
from typing import Callable

from config import settings
from utils import storage
from utils.logger import logger

STATE = "state.json"
TICK_SECONDS = 20
BRIEFING_WINDOW_HOURS = 4     # deliver if the agent starts within 4h of BRIEFING_TIME

notifications: "queue.Queue[str]" = queue.Queue()
event = threading.Event()          # set whenever something is waiting
job_check_requested = threading.Event()

_thread: threading.Thread | None = None
_stop = threading.Event()
_callback: Callable[[str], None] | None = None


def notify(text: str) -> None:
    logger.info(f"[proactive] {text}")
    notifications.put(text)
    event.set()
    if _callback:
        try:
            _callback(text)
        except Exception as exc:
            logger.debug(f"[proactive] Notify callback failed: {exc}")


def drain() -> list[str]:
    items = []
    while True:
        try:
            items.append(notifications.get_nowait())
        except queue.Empty:
            break
    if not job_check_requested.is_set():
        event.clear()
    return items


# ── Morning briefing ──────────────────────────────────────────────────────────

def build_briefing() -> str:
    from actions import calendar_actions, gmail_actions, jobs_assistant, productivity

    now = datetime.now()
    greeting = "Good morning" if now.hour < 12 else ("Good afternoon" if now.hour < 17 else "Good evening")
    parts = [f"{greeting}, {settings.ASSISTANT_NAME}. Here's your briefing for {now:%A, %d %B}."]

    try:
        unread = gmail_actions.unread_summary()
        if unread is None:
            parts.append("Connect the Gmail API to include your emails.")
        elif unread[0] == 0:
            parts.append("Your inbox has no unread emails.")
        else:
            senders = ", ".join(dict.fromkeys(r["sender"] for r in unread[1][:3]))
            more = "at least " if unread[0] >= 5 else ""
            parts.append(f"You have {more}{unread[0]} unread emails, including from {senders}.")
    except Exception as exc:
        logger.warning(f"[proactive] Briefing email step failed: {exc}")
        parts.append("I couldn't check your email.")

    try:
        events = calendar_actions.today_events()
        if events is None:
            pass
        elif events:
            parts.append(f"Today's calendar has {len(events)} event(s): " + "; ".join(events[:4]) + ".")
        else:
            parts.append("Your calendar is clear today.")
    except Exception as exc:
        logger.warning(f"[proactive] Briefing calendar step failed: {exc}")

    reminders = productivity.reminders_today()
    if reminders:
        parts.append("Reminders today: " + "; ".join(reminders[:4]) + ".")
    todos = productivity.todos_due_today()
    if todos:
        parts.append(f"{len(todos)} to-do(s) due: " + "; ".join(todos[:4]) + ".")
    alerts = storage.load_json(jobs_assistant.ALERTS, [])
    if alerts:
        parts.append(f"I'm watching {len(alerts)} job alert(s) and will tell you about new postings.")
    return " ".join(parts)


def _briefing_due(now: datetime) -> bool:
    if not settings.BRIEFING_ENABLED:
        return False
    try:
        hour, minute = (int(x) for x in settings.BRIEFING_TIME.split(":"))
    except ValueError:
        return False
    target = datetime.combine(date.today(), time(hour, minute))
    if not target <= now <= target + timedelta(hours=BRIEFING_WINDOW_HOURS):
        return False
    return storage.load_json(STATE, {}).get("last_briefing") != date.today().isoformat()


def _mark_briefing_done() -> None:
    storage.update_json(STATE, {}, lambda s: s.__setitem__("last_briefing", date.today().isoformat()))


# ── Loop ──────────────────────────────────────────────────────────────────────

def _tick() -> None:
    from actions import jobs_assistant, productivity

    for reminder in productivity.due_reminders():
        notify(f"Reminder: {reminder['text']}")

    now = datetime.now()
    if _briefing_due(now):
        _mark_briefing_done()
        notify(build_briefing())

    if storage.load_json(jobs_assistant.ALERTS, []) and jobs_assistant.alerts_due():
        if not job_check_requested.is_set():
            job_check_requested.set()
            event.set()


def _run() -> None:
    logger.info("[proactive] Scheduler started.")
    while not _stop.is_set():
        try:
            _tick()
        except Exception as exc:
            logger.exception(f"[proactive] Tick failed: {exc}")
        _stop.wait(TICK_SECONDS)


def start(callback: Callable[[str], None] | None = None) -> None:
    global _thread, _callback
    _callback = callback
    if _thread is None or not _thread.is_alive():
        _stop.clear()
        _thread = threading.Thread(target=_run, name="proactive", daemon=True)
        _thread.start()


def stop() -> None:
    _stop.set()


def run_pending_job_checks() -> list[str]:
    """Called by the main loop (main thread) to run browser-based job alerts."""
    if not job_check_requested.is_set():
        return []
    job_check_requested.clear()
    if notifications.empty():
        event.clear()
    from actions import jobs_assistant

    try:
        return jobs_assistant.check_alerts()
    except Exception as exc:
        logger.warning(f"[proactive] Job alert check failed: {exc}")
        return []
