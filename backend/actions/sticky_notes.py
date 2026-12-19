"""
actions/sticky_notes.py

Windows Sticky Notes (Microsoft.MicrosoftStickyNotes):
  - list / read / search: read a temporary *copy* of the app's plum.sqlite
    database, so the live database is never locked.
  - write / delete: change plum.sqlite directly. Simulated typing into the app
    can't work from a background server (Windows won't let it take focus), so
    we edit the database instead. The app caches notes in memory, so if it is
    running we close it first and reopen it afterwards. A backup of the
    database is saved to data/sticky_backups/ before every change.
  - open: just bring Sticky Notes to the front.
"""

import ctypes
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from actions import confirmation
from utils.logger import logger

PACKAGE = "Microsoft.MicrosoftStickyNotes_8wekyb3d8bbwe"
APP_ID = rf"shell:AppsFolder\{PACKAGE}!App"
PROCESS = "Microsoft.Notes.exe"
WINDOW_TITLE = "sticky notes"
BACKUP_DIR = Path(__file__).resolve().parent.parent / "data" / "sticky_backups"
KEEP_BACKUPS = 10
_write_lock = threading.Lock()


def _db_path() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "Packages" / PACKAGE / "LocalState" / "plum.sqlite"


# ── Reading ───────────────────────────────────────────────────────────────────

_LINE_ID = re.compile(r"^\\id=[0-9a-fA-F-]+ ?")
_FORMAT = re.compile(r"\\(?:b|i|ul|strike)0? ?")


def clean_text(raw: str | None) -> str:
    """Turn stored note text ('\\id=<guid> \\b Title\\b0') into plain text."""
    if not raw:
        return ""
    if raw.lstrip().startswith("<?xml") or "<?xml" in raw.split("\n", 1)[0]:
        return "(handwritten or rich note)"
    lines = [_FORMAT.sub("", _LINE_ID.sub("", line)).rstrip() for line in raw.splitlines()]
    return "\n".join(lines).strip()


def load_notes() -> list[dict]:
    """Notes newest first: [{'id', 'text', 'updated'}]. Reads a copy of the DB."""
    db = _db_path()
    if not db.exists():
        raise FileNotFoundError("Sticky Notes isn't installed or has never been opened.")
    with tempfile.TemporaryDirectory() as tmp:
        for suffix in ("", "-wal", "-shm"):  # recent edits live in the -wal file
            src = db.with_name(db.name + suffix)
            if src.exists():
                shutil.copy2(src, Path(tmp) / (db.name + suffix))
        conn = sqlite3.connect(Path(tmp) / db.name)
        try:
            rows = conn.execute(
                "SELECT Id, Text, UpdatedAt FROM Note "
                "WHERE DeletedAt IS NULL ORDER BY UpdatedAt DESC"
            ).fetchall()
        finally:
            conn.close()
    return [{"id": r[0], "text": clean_text(r[1]), "updated": r[2] or 0} for r in rows if clean_text(r[1])]


def _first_line(text: str, width: int = 60) -> str:
    line = text.strip().splitlines()[0] if text.strip() else "(empty)"
    return line if len(line) <= width else line[: width - 1] + "…"


def _find(notes: list[dict], target: str) -> dict | None:
    target = target.strip().lower()
    if target.isdigit() and 1 <= int(target) <= len(notes):
        return notes[int(target) - 1]
    return next((n for n in notes if target and target in n["text"].lower()), None)


# ── The Sticky Notes app process ──────────────────────────────────────────────

def _app_running() -> bool:
    if sys.platform != "win32":
        return False
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {PROCESS}", "/NH"],
                         capture_output=True, text=True, creationflags=0x08000000).stdout
    return PROCESS.lower() in out.lower()


def _close_app() -> None:
    subprocess.run(["taskkill", "/F", "/IM", PROCESS], capture_output=True, creationflags=0x08000000)
    for _ in range(30):
        if not _app_running():
            return
        time.sleep(0.1)


def _foreground_title() -> str:
    user32 = ctypes.windll.user32
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(user32.GetForegroundWindow(), buf, 256)
    return buf.value


def open_app(wait: bool = True) -> bool:
    """Launch / focus Sticky Notes; True once its window is in front."""
    os.startfile(APP_ID)
    if not wait:
        return True
    end = time.monotonic() + 8.0
    while time.monotonic() < end:
        if WINDOW_TITLE in _foreground_title().lower():
            return True
        time.sleep(0.2)
    return False


# ── Writing (add / delete) ────────────────────────────────────────────────────

def _ticks_now() -> int:
    """Timestamps in plum.sqlite are .NET ticks (100 ns since 0001-01-01 UTC)."""
    return 621_355_968_000_000_000 + time.time_ns() // 100


def _backup(db: Path) -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"plum-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite"
    src = sqlite3.connect(db)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)                      # consistent copy, WAL included
    finally:
        dst.close()
        src.close()
    for old in sorted(BACKUP_DIR.glob("plum-*.sqlite"))[:-KEEP_BACKUPS]:
        old.unlink(missing_ok=True)


def _edit_db(change) -> None:
    """Run change(conn) on the live database: close the app, back up, commit, reopen the app."""
    db = _db_path()
    if not db.exists():
        raise FileNotFoundError("Sticky Notes isn't installed or has never been opened.")
    with _write_lock:
        was_running = _app_running()
        if was_running:
            _close_app()
        try:
            _backup(db)
            conn = sqlite3.connect(db, timeout=5)
            try:
                with conn:
                    change(conn)
            finally:
                conn.close()
        finally:
            if was_running:
                try:
                    open_app(wait=False)
                except OSError as exc:
                    logger.debug(f"[sticky_notes] Couldn't reopen Sticky Notes: {exc}")


def add_note(text: str) -> dict:
    """Create a new sticky note. Returns {'id', 'text'}."""
    text = text.strip()
    if not text:
        raise ValueError("The sticky note is empty.")
    note_id = str(uuid.uuid4())
    body = "\n".join(f"\\id={uuid.uuid4()} {line.rstrip()}" for line in text.splitlines())

    def change(conn: sqlite3.Connection) -> None:
        row = conn.execute("SELECT ParentId FROM Note WHERE ParentId IS NOT NULL LIMIT 1").fetchone() \
            or conn.execute("SELECT Id FROM User LIMIT 1").fetchone()
        now = _ticks_now()
        conn.execute(
            "INSERT INTO Note (Text, WindowPosition, IsOpen, IsAlwaysOnTop, Theme, IsFutureNote, "
            "PendingInsightsScan, Id, ParentId, CreatedAt, DeletedAt, UpdatedAt) "
            "VALUES (?, 'ManagedPosition=', 0, 0, 'Yellow', 0, 0, ?, ?, ?, NULL, ?)",
            (body, note_id, row[0] if row else None, now, now),
        )

    _edit_db(change)
    logger.info(f"[sticky_notes] Added note {note_id}: {_first_line(text)}")
    return {"id": note_id, "text": text}


def delete_note(note_id: str) -> bool:
    """Delete a sticky note (and its ink/media/tags). False if no such note."""
    found = []

    def change(conn: sqlite3.Connection) -> None:
        if not conn.execute("SELECT 1 FROM Note WHERE Id = ?", (note_id,)).fetchone():
            return
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for child in ("Stroke", "StrokeMetadata", "Media", "Insight", "Tag"):
            if child in tables and "ParentId" in {c[1] for c in conn.execute(f"PRAGMA table_info({child})")}:
                conn.execute(f"DELETE FROM {child} WHERE ParentId = ?", (note_id,))
        conn.execute("DELETE FROM Note WHERE Id = ?", (note_id,))
        found.append(True)

    _edit_db(change)
    if found:
        logger.info(f"[sticky_notes] Deleted note {note_id}")
    return bool(found)


def write_note(text: str) -> str:
    try:
        add_note(text)
    except (FileNotFoundError, ValueError) as exc:
        return str(exc)
    except sqlite3.Error as exc:
        logger.warning(f"[sticky_notes] Couldn't save note: {exc}")
        return f"I couldn't save the sticky note ({exc})."
    return f"Wrote a new sticky note: {_first_line(text)}"


# ── Tool entry point ──────────────────────────────────────────────────────────

def sticky_notes_action(args: dict) -> str:
    """args: action write|list|read|search|delete|open, text, query, id (list number)"""
    action = str(args.get("action") or "list").lower()

    if action in {"write", "add", "create", "new"}:
        text = str(args.get("text") or "").strip()
        if not text:
            return "What should the sticky note say?"
        return write_note(text)

    if action == "open":
        if sys.platform != "win32":
            return "Sticky Notes is only available on Windows."
        return "Opened Sticky Notes." if open_app() else "I asked Windows to open Sticky Notes."

    try:
        notes = load_notes()
    except FileNotFoundError as exc:
        return str(exc)

    if action in {"delete", "remove"}:
        note = _find(notes, str(args.get("id") or args.get("query") or args.get("text") or ""))
        if not note:
            return "I couldn't find that sticky note. Say 'list my sticky notes'."

        def delete() -> str:
            try:
                delete_note(note["id"])
            except sqlite3.Error as exc:
                return f"I couldn't delete the sticky note ({exc})."
            return f"Deleted the sticky note: {_first_line(note['text'])}"

        return confirmation.request(f"Delete the sticky note “{_first_line(note['text'])}”?", execute=delete)

    if action == "read":
        note = _find(notes, str(args.get("id") or args.get("query") or args.get("text") or "1"))
        return note["text"] if note else "I couldn't find that sticky note. Say 'list my sticky notes'."

    if action == "search":
        query = str(args.get("query") or args.get("text") or "").strip().lower()
        words = [w for w in re.findall(r"\w+", query) if len(w) > 2] or [query]
        hits = [(i, n) for i, n in enumerate(notes, 1) if any(w in n["text"].lower() for w in words)]
        if not hits:
            return f"No sticky notes mention “{query}”."
        return "Matching sticky notes:\n" + "\n".join(f"{i}. {_first_line(n['text'])}" for i, n in hits[:10])

    if not notes:
        return "You have no sticky notes."
    lines = [f"{i}. {_first_line(n['text'])}" for i, n in enumerate(notes[:15], 1)]
    return f"You have {len(notes)} sticky notes (newest first):\n" + "\n".join(lines)
