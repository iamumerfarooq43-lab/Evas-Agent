import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from actions import code_actions, confirmation
from agent.tools import select_tools


class CodeActionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        for p in (
            patch.object(code_actions.settings, "CODE_ROOTS", [self.root]),
            patch.object(code_actions, "default_base", return_value=self.root),
        ):
            p.start()
            self.addCleanup(p.stop)
        vscode = patch.object(code_actions, "open_in_vscode", return_value=True)
        self.vscode = vscode.start()
        self.addCleanup(vscode.stop)
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(confirmation.clear)

    # ── Safety ──
    def test_refuses_outside_roots_blocked_and_bad_extension(self) -> None:
        self.assertIn("only write code inside", code_actions.check_path(Path("C:/Somewhere/else.html")))
        self.assertIn("won't write", code_actions.check_path(Path("C:/Windows/evil.html")))
        self.assertIn("only create code files", code_actions.check_path(self.root / "virus.exe"))
        self.assertIn("special characters", code_actions.check_path(self.root / "a&b.html"))
        self.assertIsNone(code_actions.check_path(self.root / "site" / "index.html"))

    def test_agent_project_folder_is_blocked(self) -> None:
        own = code_actions.settings.ROOT_DIR / "hack.py"
        with patch.object(code_actions.settings, "CODE_ROOTS", [own.anchor and Path(own.anchor)]):
            self.assertIn("won't write", code_actions.check_path(own))

    # ── Generation ──
    def test_clean_code_strips_fences(self) -> None:
        self.assertEqual(code_actions.clean_code("```html\n<p>Hi</p>\n```"), "<p>Hi</p>\n")
        self.assertEqual(code_actions.clean_code("print(1)"), "print(1)\n")

    def test_create_writes_opens_and_runs_html(self) -> None:
        with patch.object(code_actions, "complete", return_value="```html\n<h1>Hello</h1>\n```"), \
             patch.object(code_actions, "run_html", return_value="Opened “Hello” in the browser. No errors.") as run_html:
            out = code_actions.code_action({"action": "create", "folder": "demo", "description": "a hello page"})
        page = self.root / "demo" / "index.html"
        self.assertEqual(page.read_text(encoding="utf-8"), "<h1>Hello</h1>\n")
        self.vscode.assert_called_once()
        run_html.assert_called_once_with(page)
        self.assertIn("No errors", out)

    def test_overwrite_waits_for_yes(self) -> None:
        page = self.root / "index.html"
        page.write_text("old", encoding="utf-8")
        with patch.object(code_actions, "complete", return_value="new") as gen:
            out = code_actions.code_action({"action": "write", "path": str(page), "description": "x"})
            self.assertIn("Overwrite", out)
            self.assertEqual(page.read_text(encoding="utf-8"), "old")
            gen.assert_not_called()
            confirmation.handle_reply("yes")
        self.assertEqual(page.read_text(encoding="utf-8"), "new\n")

    def test_edit_rewrites_file(self) -> None:
        page = self.root / "app.py"
        page.write_text("print('a')\n", encoding="utf-8")
        with patch.object(code_actions, "complete", return_value="print('b')") as gen:
            out = code_actions.code_action({"action": "edit", "path": str(page), "instruction": "print b"})
        self.assertIn("print('a')", gen.call_args.args[0][1]["content"])
        self.assertEqual(page.read_text(encoding="utf-8"), "print('b')\n")
        self.assertTrue(out.startswith("Updated."))

    # ── Running ──
    def test_run_html_uses_file_url(self) -> None:
        page = self.root / "index.html"
        page.write_text("<title>T</title>", encoding="utf-8")
        fake = MagicMock()
        fake.title.return_value = "T"
        with patch("actions.browser_session.get_page", return_value=fake), \
             patch("actions.browser_session.goto") as goto:
            out = code_actions.code_action({"action": "run", "path": str(page)})
        self.assertTrue(goto.call_args.args[1].startswith("file:///"))
        self.assertIn("No errors", out)

    def test_run_python_needs_confirmation(self) -> None:
        script = self.root / "hello.py"
        script.write_text("print('hi from test')\n", encoding="utf-8")
        out = code_actions.code_action({"action": "run", "path": str(script)})
        self.assertIn("Run hello.py?", out)
        self.assertIn("hi from test", confirmation.handle_reply("yes"))

    def test_keyword_selects_tool(self) -> None:
        names = [t["function"]["name"] for t in select_tools("create an html file in vs code and run it")]
        self.assertIn("code", names)


if __name__ == "__main__":
    unittest.main()
