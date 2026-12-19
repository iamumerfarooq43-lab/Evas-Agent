"""
actions/productivity.py

Reminders (one-off or repeating, announced by the proactive scheduler),
to-do list, and quick notes. Stored as JSON/Markdown under DATA_DIR.
"""

import re
from datetime import date, datetime, timedelta

from actions import confirmation
from config import settings
from utils import storage, vector_store

REMINDERS = "reminders.json"
TODOS = "todos.json"


def _now() -> datetime:
    return datetime.now().astimezone()


def parse_time(value: str) -> datetime:
    value = str(value).strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=_now().tzinfo)


def _fmt_time(when: datetime) -> str:
    when = when.astimezone(_now().tzinfo)
    day = "today" if when.date() == date.today() else (
        "tomorrow" if when.date() == date.today() + timedelta(days=1)
        else when.strftime("%a %d %b")
    )
    return f"{day} at {when.strftime('%I:%M %p').lstrip('0')}"


# ── Reminders ─────────────────────────────────────────────────────────────────

def next_occurrence(when: datetime, repeat: str) -> datetime | None:
    if repeat == "daily":
        return when + timedelta(days=1)
    if repeat == "weekly":
        return when + timedelta(weeks=1)
    if repeat == "weekdays":
        nxt = when + timedelta(days=1)
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
        return nxt
    return None


def due_reminders(now: datetime | None = None) -> list[dict]:
    """Pop reminders that are due (rescheduling repeating ones)."""
    now = now or _now()
    fired: list[dict] = []

    def mutate(items: list[dict]) -> None:
        for item in list(items):
            when = parse_time(item["when"])
            if when > now:
                continue
            fired.append(dict(item))
            nxt = next_occurrence(when, item.get("repeat", "none"))
            while nxt is not None and nxt <= now:
                nxt = next_occurrence(nxt, item["repeat"])
            if nxt is None:
                items.remove(item)
            else:
                item["when"] = nxt.isoformat()

    storage.update_json(REMINDERS, [], mutate)
    return fired


def reminders_action(args: dict) -> str:
    """args: action add|list|cancel, text, when (ISO), repeat none|daily|weekly|weekdays, id"""
    action = str(args.get("action") or "list").lower()
    if action in {"add", "set", "create"}:
        text = str(args.get("text") or "").strip()
        if not text or not args.get("when"):
            return "Tell me what to remind you about and when."
        when = parse_time(args["when"])
        if when <= _now():
            return "That time has already passed. When should I remind you?"
        repeat = str(args.get("repeat") or "none").lower()
        if repeat not in {"none", "daily", "weekly", "weekdays"}:
            repeat = "none"

        def mutate(items: list[dict]) -> int:
            new_id = storage.next_id(items)
            items.append({"id": new_id, "text": text, "when": when.isoformat(), "repeat": repeat})
            return new_id

        new_id = storage.update_json(REMINDERS, [], mutate)
        every = "" if repeat == "none" else f", repeating {repeat}"
        return f"Reminder #{new_id} set for {_fmt_time(when)}{every}: {text}."

    if action in {"cancel", "delete", "remove"}:
        target = str(args.get("id") or args.get("text") or "").strip().lower()
        match = next(
            (i for i in storage.load_json(REMINDERS, [])
             if str(i["id"]) == target or (target and target in i["text"].lower())),
            None,
        )
        if match is None:
            return "I couldn't find that reminder."

        def cancel() -> str:
            def mutate(items: list[dict]) -> dict | None:
                for item in items:
                    if item["id"] == match["id"]:
                        items.remove(item)
                        return item
                return None

            removed = storage.update_json(REMINDERS, [], mutate)
            return f"Cancelled reminder: {removed['text']}." if removed else "That reminder was already gone."

        return confirmation.request(f"Cancel the reminder “{match['text']}”?", execute=cancel)

    items = sorted(storage.load_json(REMINDERS, []), key=lambda r: r["when"])
    if not items:
        return "You have no reminders."
    lines = [
        f"#{r['id']} {_fmt_time(parse_time(r['when']))} — {r['text']}"
        + ("" if r.get("repeat", "none") == "none" else f" ({r['repeat']})")
        for r in items
    ]
    return "Your reminders:\n" + "\n".join(lines)


def reminders_today() -> list[str]:
    today = date.today()
    return [
        f"{parse_time(r['when']).strftime('%I:%M %p').lstrip('0')} {r['text']}"
        for r in storage.load_json(REMINDERS, [])
        if parse_time(r["when"]).astimezone().date() == today
    ]


# ── To-dos ────────────────────────────────────────────────────────────────────

def todos_action(args: dict) -> str:
    """args: action add|list|complete|remove|clear_done, text, due (YYYY-MM-DD), priority, id"""
    action = str(args.get("action") or "list").lower()

    def find(items: list[dict]) -> dict | None:
        target = str(args.get("id") or args.get("text") or "").strip().lower()
        for item in items:
            if str(item["id"]) == target:
                return item
        for item in items:
            if target and target in item["text"].lower():
                return item
        return None

    if action in {"add", "create"}:
        text = str(args.get("text") or "").strip()
        if not text:
            return "What should I add to your to-do list?"

        def mutate(items: list[dict]) -> int:
            new_id = storage.next_id(items)
            items.append({
                "id": new_id, "text": text, "done": False,
                "due": str(args.get("due") or "") or None,
                "priority": str(args.get("priority") or "normal").lower(),
                "created": _now().isoformat(),
            })
            return new_id

        new_id = storage.update_json(TODOS, [], mutate)
        due = f" (due {args['due']})" if args.get("due") else ""
        return f"Added to-do #{new_id}: {text}{due}."

    if action in {"complete", "done", "finish"}:
        def mutate(items: list[dict]) -> dict | None:
            item = find(items)
            if item:
                item["done"] = True
            return item

        item = storage.update_json(TODOS, [], mutate)
        return f"Marked done: {item['text']}." if item else "I couldn't find that to-do."

    if action in {"remove", "delete"}:
        match = find(storage.load_json(TODOS, []))
        if match is None:
            return "I couldn't find that to-do."

        def remove() -> str:
            def mutate(items: list[dict]) -> dict | None:
                for item in items:
                    if item["id"] == match["id"]:
                        items.remove(item)
                        return item
                return None

            item = storage.update_json(TODOS, [], mutate)
            return f"Removed: {item['text']}." if item else "That to-do was already gone."

        return confirmation.request(f"Delete the to-do “{match['text']}”?", execute=remove)

    if action == "clear_done":
        done = sum(1 for i in storage.load_json(TODOS, []) if i["done"])
        if not done:
            return "There are no completed to-dos to clear."

        def clear() -> str:
            def mutate(items: list[dict]) -> int:
                before = len(items)
                items[:] = [i for i in items if not i["done"]]
                return before - len(items)

            return f"Cleared {storage.update_json(TODOS, [], mutate)} completed to-dos."

        return confirmation.request(f"Delete {done} completed to-do{'s' if done != 1 else ''}?", execute=clear)

    items = storage.load_json(TODOS, [])
    open_items = [i for i in items if not i["done"]]
    if not open_items:
        return "Your to-do list is empty."
    order = {"high": 0, "normal": 1, "low": 2}
    open_items.sort(key=lambda i: (order.get(i.get("priority"), 1), i.get("due") or "9999"))
    lines = [
        f"#{i['id']} {'❗' if i.get('priority') == 'high' else ''}{i['text']}"
        + (f" (due {i['due']})" if i.get("due") else "")
        for i in open_items
    ]
    return f"You have {len(open_items)} open to-dos:\n" + "\n".join(lines)


def todos_due_today() -> list[str]:
    today = date.today().isoformat()
    return [
        i["text"] + (" (overdue)" if i["due"] < today else "")
        for i in storage.load_json(TODOS, [])
        if not i["done"] and i.get("due") and i["due"] <= today
    ]


# ── Notes ─────────────────────────────────────────────────────────────────────

def _notes_dir():
    folder = settings.DATA_DIR / "notes"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _all_notes():
    return sorted(_notes_dir().glob("*.md"), reverse=True)


# Cosine distance above this means "not really related" (0 = identical meaning).
MAX_NOTE_DISTANCE = 0.8


def _note_title(path) -> str:
    return path.read_text(encoding="utf-8").splitlines()[0].lstrip("# ")


def _semantic_search(query: str, notes: list) -> str | None:
    """Search notes by meaning with ChromaDB; None means use keyword search."""
    if not query or not notes or not vector_store.available():
        return None
    vector_store.sync_notes(notes)
    results = vector_store.search_notes(query)
    if not results:
        return None
    by_id = {p.stem: p for p in notes}
    lines = [
        f"{notes.index(by_id[note_id]) + 1}. {_note_title(by_id[note_id])} "
        f"({round((1 - distance) * 100)}% match)"
        for note_id, distance in results
        if note_id in by_id and distance <= MAX_NOTE_DISTANCE
    ]
    if not lines:
        return None
    return "Notes related to “" + query + "” (best match first):\n" + "\n".join(lines)


def notes_action(args: dict) -> str:
    """args: action add|list|search|read|delete, title, text, query, id (list number)"""
    action = str(args.get("action") or "list").lower()

    if action in {"add", "create", "take", "save"}:
        text = str(args.get("text") or "").strip()
        if not text:
            return "What should the note say?"
        title = str(args.get("title") or text[:40]).strip()
        slug = re.sub(r"[^\w-]+", "-", title.lower()).strip("-")[:40] or "note"
        path = _notes_dir() / f"{_now().strftime('%Y-%m-%d_%H%M%S')}_{slug}.md"
        path.write_text(f"# {title}\n\n{text}\n", encoding="utf-8")
        vector_store.upsert_note(path.stem, f"# {title}\n\n{text}", title, _now().isoformat())
        return f"Saved note “{title}”."

    notes = _all_notes()
    if action == "search":
        query = str(args.get("query") or args.get("text") or "").lower().strip()
        semantic = _semantic_search(query, notes)
        if semantic:
            return semantic
        hits = [p for p in notes if query and query in p.read_text(encoding="utf-8").lower()]
        if not hits:
            return f"No notes mention “{query}”."
        return "Matching notes:\n" + "\n".join(
            f"{notes.index(p) + 1}. {p.read_text(encoding='utf-8').splitlines()[0].lstrip('# ')}"
            for p in hits[:10]
        )

    if action in {"read", "delete", "remove"}:
        target = str(args.get("id") or args.get("title") or "").strip().lower()
        note = None
        if target.isdigit() and 1 <= int(target) <= len(notes):
            note = notes[int(target) - 1]
        else:
            note = next((p for p in notes if target and target in p.name.lower()), None)
        if note is None:
            return "I couldn't find that note. Say “list my notes” to see them."
        if action == "read":
            return note.read_text(encoding="utf-8")

        def delete() -> str:
            note.unlink(missing_ok=True)
            vector_store.delete_note(note.stem)
            return f"Deleted the note {note.stem}."

        return confirmation.request(f"Delete the note “{_note_title(note)}”?", execute=delete)

    if not notes:
        return "You have no notes yet."
    lines = [
        f"{i}. {p.read_text(encoding='utf-8').splitlines()[0].lstrip('# ')} ({p.name[:10]})"
        for i, p in enumerate(notes[:15], 1)
    ]
    return "Your notes (newest first):\n" + "\n".join(lines)
