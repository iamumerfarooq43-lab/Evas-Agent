import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from actions import confirmation, sticky_notes
from agent.tools import select_tools


def _make_db(folder: Path) -> Path:
    db = folder / "plum.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE Note (Id varchar primary key, Text varchar, DeletedAt bigint, UpdatedAt bigint, "
                 "WindowPosition varchar, IsOpen integer, IsAlwaysOnTop integer, Theme varchar, IsFutureNote integer, "
                 "PendingInsightsScan integer, ParentId varchar, CreatedAt bigint)")
    conn.execute("CREATE TABLE Stroke (Id varchar primary key, ParentId varchar, Data blob)")
    conn.execute("CREATE TABLE User (Id varchar primary key)")
    conn.execute("INSERT INTO Stroke VALUES ('s1', 'b', x'00')")
    conn.executemany("INSERT INTO Note (Id, Text, DeletedAt, UpdatedAt) VALUES (?, ?, ?, ?)", [
        ("a", r"\id=11-22 \b Groceries\b0 " + "\n" + r"\id=33-44 milk, eggs", None, 2),
        ("b", r"\id=55-66 Call Bilal about the invoice", None, 3),
        ("c", r"\id=77-88 deleted one", 99, 4),
    ])
    conn.commit()
    conn.close()
    return db


class StickyNotesTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        db = _make_db(Path(self._tmp.name))
        self.db = db
        for patcher in (patch.object(sticky_notes, "_db_path", return_value=db),
                        patch.object(sticky_notes, "_app_running", return_value=False),
                        patch.object(sticky_notes, "BACKUP_DIR", Path(self._tmp.name) / "backups")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)

    def test_clean_text_strips_ids_and_formatting(self) -> None:
        raw = r"\id=ab-12 \b Title\b0 " + "\n" + r"\id=cd-34 body"
        self.assertEqual(sticky_notes.clean_text(raw), "Title\nbody")

    def test_list_is_newest_first_and_skips_deleted(self) -> None:
        out = sticky_notes.sticky_notes_action({"action": "list"})
        self.assertIn("2 sticky notes", out)
        self.assertLess(out.index("Call Bilal"), out.index("Groceries"))
        self.assertNotIn("deleted", out)

    def test_read_by_number_and_search(self) -> None:
        self.assertEqual(sticky_notes.sticky_notes_action({"action": "read", "id": "2"}), "Groceries\nmilk, eggs")
        self.assertIn("Call Bilal", sticky_notes.sticky_notes_action({"action": "search", "query": "invoice"}))

    def test_write_requires_text(self) -> None:
        self.assertIn("What should", sticky_notes.sticky_notes_action({"action": "write"}))

    def test_add_note_is_listed_first(self) -> None:
        note = sticky_notes.add_note("Buy bread\nand butter")
        notes = sticky_notes.load_notes()
        self.assertEqual(notes[0]["id"], note["id"])
        self.assertEqual(notes[0]["text"], "Buy bread\nand butter")
        self.assertTrue(list((Path(self._tmp.name) / "backups").glob("plum-*.sqlite")))

    def test_write_action_uses_database(self) -> None:
        out = sticky_notes.sticky_notes_action({"action": "write", "text": "Learn ML systems"})
        self.assertIn("Wrote a new sticky note", out)
        self.assertIn("Learn ML systems", sticky_notes.sticky_notes_action({"action": "list"}))

    def test_delete_note_removes_note_and_children(self) -> None:
        self.assertTrue(sticky_notes.delete_note("b"))
        self.assertNotIn("Call Bilal", sticky_notes.sticky_notes_action({"action": "list"}))
        conn = sqlite3.connect(self.db)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM Stroke").fetchone()[0], 0)
        conn.close()
        self.assertFalse(sticky_notes.delete_note("missing"))

    def test_delete_action_by_text(self) -> None:
        out = sticky_notes.sticky_notes_action({"action": "delete", "query": "groceries"})
        self.assertIn("Delete the sticky note", out)
        self.assertIn("Groceries", sticky_notes.sticky_notes_action({"action": "list"}))  # not yet
        self.assertIn("Deleted", confirmation.handle_reply("yes"))
        self.assertNotIn("Groceries", sticky_notes.sticky_notes_action({"action": "list"}))

    def test_keyword_selects_tool(self) -> None:
        names = [t["function"]["name"] for t in select_tools("write this on a sticky note")]
        self.assertIn("sticky_notes", names)


if __name__ == "__main__":
    unittest.main()
