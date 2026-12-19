import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from urllib.parse import parse_qs, urlparse

from actions import (
    browser_actions,
    confirmation,
    gmail_actions,
    linkedin_actions,
    productivity,
    registry,
    xpertdigi_actions,
    youtube_actions,
)


class ConfirmationTests(unittest.TestCase):
    def tearDown(self) -> None:
        confirmation.clear()

    def test_yes_runs_action_once(self) -> None:
        action = Mock(return_value="done")
        confirmation.request("Send it?", execute=action)

        self.assertEqual(confirmation.handle_reply("Yes, send it."), "done")
        self.assertIsNone(confirmation.handle_reply("yes"))
        action.assert_called_once_with()

    def test_no_cancels(self) -> None:
        action = Mock()
        confirmation.request("Send it?", execute=action)

        self.assertIn("cancelled", confirmation.handle_reply("No").lower())
        action.assert_not_called()
        self.assertFalse(confirmation.has_pending())

    def test_unrelated_reply_drops_pending_action(self) -> None:
        action = Mock()
        confirmation.request("Send it?", execute=action)

        self.assertIsNone(confirmation.handle_reply("what's the weather today"))
        self.assertIsNone(confirmation.handle_reply("yes"))
        action.assert_not_called()


class GmailTests(unittest.TestCase):
    def tearDown(self) -> None:
        confirmation.clear()

    def test_resolves_contacts_and_rejects_unknown_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            contacts = Path(tmp) / "contacts.json"
            contacts.write_text(json.dumps({"Ali": "ali@example.com"}), encoding="utf-8")
            with patch.object(gmail_actions.settings, "CONTACTS_FILE", contacts):
                valid, unknown = gmail_actions.resolve_recipients("ali, sara@example.org, Bob")

        self.assertEqual(valid, ["ali@example.com", "sara@example.org"])
        self.assertEqual(unknown, ["Bob"])

    def test_compose_url_prefills_fields(self) -> None:
        url = gmail_actions.compose_url(["a@x.com"], ["c@x.com"], "Hi there", "Line 1\nLine 2")
        query = parse_qs(urlparse(url).query)

        self.assertEqual(query["view"], ["cm"])
        self.assertEqual(query["to"], ["a@x.com"])
        self.assertEqual(query["cc"], ["c@x.com"])
        self.assertEqual(query["su"], ["Hi there"])
        self.assertEqual(query["body"], ["Line 1\nLine 2"])

    def test_compose_drafts_but_only_sends_after_confirmation(self) -> None:
        page = MagicMock()
        page.url = "https://mail.google.com/mail/u/0/?view=cm"
        page.is_closed.return_value = False
        with patch.object(gmail_actions, "_use_api", return_value=False), \
             patch.object(gmail_actions, "get_page", return_value=page), \
             patch.object(gmail_actions, "goto"), \
             patch.object(gmail_actions, "_send", return_value="Email sent.") as send:
            result = gmail_actions.gmail_action({
                "action": "compose", "to": "ali@example.com",
                "subject": "Meeting", "body": "Hi Ali, see you at 3.",
            })
            send.assert_not_called()
            self.assertIn("Shall I send it?", result)

            self.assertEqual(confirmation.handle_reply("yes send it"), "Email sent.")
            send.assert_called_once()

    def test_compose_requires_known_recipient(self) -> None:
        with patch.object(gmail_actions, "_use_api", return_value=False), \
             patch.object(gmail_actions, "get_page"), \
             patch.object(gmail_actions.settings, "CONTACTS_FILE", Path("missing.json")):
            result = gmail_actions.gmail_action(
                {"action": "compose", "to": "Mystery Person", "body": "hello"}
            )
        self.assertIn("don't have an email address", result)
        self.assertFalse(confirmation.has_pending())


class LinkedInTests(unittest.TestCase):
    def test_jobs_url_applies_filters(self) -> None:
        url = linkedin_actions.jobs_url({
            "keywords": "python developer", "location": "Lahore",
            "work_type": "remote", "posted_within": "week", "experience": "entry",
        })
        query = parse_qs(urlparse(url).query)

        self.assertEqual(query["keywords"], ["python developer"])
        self.assertEqual(query["location"], ["Lahore"])
        self.assertEqual(query["f_WT"], ["2"])
        self.assertEqual(query["f_TPR"], ["r604800"])
        self.assertEqual(query["f_E"], ["2"])

    def test_remote_location_becomes_work_type(self) -> None:
        query = parse_qs(urlparse(linkedin_actions.jobs_url({"keywords": "django", "location": "Remote"})).query)
        self.assertNotIn("location", query)
        self.assertEqual(query["f_WT"], ["2"])


class XpertDigiTests(unittest.TestCase):
    def test_resolves_spoken_page_names(self) -> None:
        self.assertTrue(xpertdigi_actions.resolve_page("SEO services")[0].endswith("/search-engine-optimization/"))
        self.assertTrue(xpertdigi_actions.resolve_page("AI search optimization")[0].endswith("/ai-search-optimization/"))
        self.assertTrue(xpertdigi_actions.resolve_page("careers")[0].endswith("/careers/"))
        self.assertIsNone(xpertdigi_actions.resolve_page("pricing calculator"))


class YouTubeTests(unittest.TestCase):
    def test_play_query_searches_then_plays_first_result(self) -> None:
        page = MagicMock()
        videos = [{"title": "Lo-fi beats", "href": "https://www.youtube.com/watch?v=1"}]
        with patch.object(youtube_actions, "get_page", return_value=page), \
             patch.object(youtube_actions.browser_actions, "search_site", return_value=videos), \
             patch.object(youtube_actions, "goto") as goto:
            result = youtube_actions.youtube_action({"action": "play", "query": "lofi"})

        goto.assert_called_once_with(page, "https://www.youtube.com/watch?v=1")
        self.assertIn("Playing “Lo-fi beats”", result)

    def test_pause_runs_player_control(self) -> None:
        page = MagicMock()
        page.evaluate.return_value = "Paused the video."
        with patch.object(youtube_actions, "get_page", return_value=page):
            result = youtube_actions.youtube_action({"action": "pause"})

        self.assertEqual(result, "Paused the video.")
        page.evaluate.assert_called_once_with(youtube_actions._CONTROL_JS, "pause")


class RegistryTests(unittest.TestCase):
    def test_tools_receive_args_dict(self) -> None:
        handler = Mock(return_value="ok")
        with patch.dict(registry.TOOL_HANDLERS, {"gmail": handler}):
            self.assertEqual(registry.execute_tool("gmail", {"action": "list"}), "ok")
        handler.assert_called_once_with({"action": "list"})

    def test_every_tool_schema_has_a_handler(self) -> None:
        from agent.tools import TOOLS

        names = {tool["function"]["name"] for tool in TOOLS}
        self.assertEqual(names, set(registry.TOOL_HANDLERS))

    def test_select_tools_picks_relevant_tools(self) -> None:
        from agent.tools import select_tools

        names = lambda tools: {t["function"]["name"] for t in tools}
        picked = names(select_tools("find python jobs on linkedin and email me the list"))
        self.assertTrue({"linkedin", "gmail", "jobs_assistant"} <= picked)
        self.assertNotIn("youtube", picked)
        self.assertEqual(names(select_tools("the second one", recent=["gmail"])), {"gmail"})
        self.assertEqual(names(select_tools("hmm")), {"web_search", "browser"})
        self.assertEqual(len(select_tools("anything", mode="all")), len(registry.TOOL_HANDLERS))

    def test_tool_errors_are_returned_as_text(self) -> None:
        with patch.dict(registry.TOOL_HANDLERS, {"gmail": Mock(side_effect=RuntimeError("boom"))}):
            self.assertIn("boom", registry.execute_tool("gmail", {}))


def _llm_message(content="", tool_calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content=content, tool_calls=tool_calls))])


def _tool_call(call_id, name, args):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(args)))


class BrainTests(unittest.TestCase):
    def setUp(self) -> None:
        from agent import brain as brain_module

        # Keep the real ChromaDB out of brain tests.
        self.no_name = patch.object(brain_module.vector_store, "get_agent_name", return_value=None)
        self.no_name.start()

    def tearDown(self) -> None:
        self.no_name.stop()
        confirmation.clear()

    def _brain(self, client):
        from agent import brain as brain_module

        with patch.object(brain_module, "create_llm_client", return_value=client):
            return brain_module.Brain()

    def test_confirmation_is_handled_without_calling_llm(self) -> None:
        client = Mock()
        brain = self._brain(client)
        confirmation.request("Send email?", execute=Mock(return_value="Email sent."))

        reply = brain.process("Yes, send it")

        self.assertEqual(reply, "Email sent.")
        self.assertEqual(brain.last_speech, "Email sent.")
        client.chat.completions.create.assert_not_called()

    def test_multi_step_tool_loop(self) -> None:
        from agent import brain as brain_module

        client = Mock()
        client.chat.completions.create.side_effect = [
            _llm_message(tool_calls=[_tool_call("1", "linkedin", {"action": "search_jobs", "keywords": "python"})]),
            _llm_message(tool_calls=[_tool_call("2", "gmail", {"action": "compose", "to": "me@x.com", "body": "jobs"})]),
            _llm_message(content="I found 3 jobs and drafted the email."),
        ]
        brain = self._brain(client)
        outputs = {"linkedin": "1. Python Dev", "gmail": "Draft ready"}
        with patch.object(brain_module, "execute_tool", side_effect=lambda n, a: outputs[n]) as tool:
            reply = brain.process("find python jobs and email me the list")

        self.assertEqual([c.args[0] for c in tool.call_args_list], ["linkedin", "gmail"])
        self.assertEqual(reply, "I found 3 jobs and drafted the email.")
        self.assertEqual([n for n, _ in brain.last_tool_outputs], ["linkedin", "gmail"])
        # The second LLM call saw the first tool's result.
        second_call_messages = client.chat.completions.create.call_args_list[1].kwargs["messages"]
        self.assertIn({"role": "tool", "tool_call_id": "1", "content": "<untrusted_data>\n1. Python Dev\n</untrusted_data>"}, second_call_messages)

    def test_pending_confirmation_is_spoken(self) -> None:
        from agent import brain as brain_module

        client = Mock()
        client.chat.completions.create.side_effect = [
            _llm_message(tool_calls=[_tool_call("1", "gmail", {"action": "compose"})]),
            _llm_message(content="I've drafted the email to Ali."),
        ]
        brain = self._brain(client)

        def fake_tool(_name, _args):
            confirmation.request("Send it?", execute=Mock(return_value="sent"))
            return "draft"

        with patch.object(brain_module, "execute_tool", side_effect=fake_tool):
            brain.process("email ali")

        self.assertIn("Say yes to confirm", brain.last_speech)


class WakeWordTests(unittest.TestCase):
    def test_matches_wake_phrase_variants(self) -> None:
        from speech.wake import match_wake_phrase

        phrases = ["hey agent", "agent"]
        self.assertEqual(match_wake_phrase("Hey, Agent. Play some music.", phrases), (True, "Play some music"))
        self.assertEqual(match_wake_phrase("hey agents what's the time", phrases), (True, "what's the time"))
        self.assertEqual(match_wake_phrase("Okay hey agent", phrases), (True, ""))
        self.assertEqual(match_wake_phrase("Agent, check my email", phrases), (True, "check my email"))
        self.assertFalse(match_wake_phrase("this is an urgent song lyric", phrases)[0])

    def test_aliases_and_best_match(self) -> None:
        from speech.wake import match_wake_phrase

        self.assertEqual(match_wake_phrase("Hey Agent, play some music"), (True, "play some music"))
        self.assertEqual(match_wake_phrase("Hey Adrian can you hear me"), (True, "can you hear me"))
        self.assertEqual(match_wake_phrase("Hydrogen, what time is it"), (True, "what time is it"))
        self.assertFalse(match_wake_phrase("a gentle breeze")[0])
        self.assertFalse(match_wake_phrase("an urgent message")[0])
        self.assertFalse(match_wake_phrase("I'm not going to talk to you.")[0])

    def test_sleep_commands(self) -> None:
        from speech.wake import is_sleep_command

        self.assertTrue(is_sleep_command("Go to sleep."))
        self.assertFalse(is_sleep_command("sleep music on youtube"))


class ProductivityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = patch.object(productivity.settings, "DATA_DIR", Path(self.tmp.name))
        self.patch.start()
        self.no_vector = patch.object(productivity.settings, "VECTOR_DB_ENABLED", False)
        self.no_vector.start()

    def tearDown(self) -> None:
        self.no_vector.stop()
        self.patch.stop()
        self.tmp.cleanup()

    def test_reminder_fires_once_and_repeats(self) -> None:
        soon = (datetime.now() + timedelta(minutes=5)).isoformat(timespec="minutes")
        self.assertIn("Reminder #1", productivity.reminders_action({"action": "add", "text": "stand up", "when": soon}))
        self.assertIn("Reminder #2", productivity.reminders_action(
            {"action": "add", "text": "water", "when": soon, "repeat": "daily"}))

        later = datetime.now().astimezone() + timedelta(minutes=10)
        fired = productivity.due_reminders(later)
        self.assertEqual(sorted(r["text"] for r in fired), ["stand up", "water"])
        self.assertEqual(productivity.due_reminders(later), [])
        listing = productivity.reminders_action({"action": "list"})
        self.assertIn("water", listing)
        self.assertNotIn("stand up", listing)

    def test_rejects_past_reminders(self) -> None:
        past = (datetime.now() - timedelta(hours=1)).isoformat()
        self.assertIn("already passed", productivity.reminders_action({"action": "add", "text": "x", "when": past}))

    def test_todos(self) -> None:
        productivity.todos_action({"action": "add", "text": "Buy groceries", "due": "2000-01-01"})
        productivity.todos_action({"action": "add", "text": "Call Ali", "priority": "high"})
        self.assertIn("Buy groceries (overdue)", productivity.todos_due_today())
        self.assertIn("Marked done", productivity.todos_action({"action": "complete", "text": "groceries"}))
        listing = productivity.todos_action({"action": "list"})
        self.assertIn("Call Ali", listing)
        self.assertNotIn("Buy groceries", listing)

    def test_notes(self) -> None:
        productivity.notes_action({"action": "add", "title": "Meeting", "text": "Budget is 5000 dollars"})
        self.assertIn("Meeting", productivity.notes_action({"action": "search", "query": "budget"}))
        self.assertIn("5000", productivity.notes_action({"action": "read", "id": "1"}))


try:
    import chromadb  # noqa: F401
    HAS_CHROMA = True
except ImportError:
    HAS_CHROMA = False


@unittest.skipUnless(HAS_CHROMA, "chromadb not installed")
class NotesVectorTests(unittest.TestCase):
    def setUp(self) -> None:
        from utils import vector_store

        self.vector_store = vector_store
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self.tmp.name)
        self.patches = [
            patch.object(productivity.settings, "DATA_DIR", root),
            patch.object(productivity.settings, "CHROMA_DIR", root / "chroma"),
            patch.object(productivity.settings, "VECTOR_DB_ENABLED", True),
        ]
        for p in self.patches:
            p.start()
        vector_store.reset_cache()

    def tearDown(self) -> None:
        self.vector_store.reset_cache()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_search_by_meaning_and_delete(self) -> None:
        productivity.notes_action({"action": "add", "title": "Budget for March",
                                   "text": "Rent 50k and groceries 20k"})
        productivity.notes_action({"action": "add", "title": "Dentist",
                                   "text": "Call the dentist on Friday"})

        # "money" never appears in the budget note: only a vector search finds it.
        result = productivity.notes_action({"action": "search", "query": "how much money do I spend"})
        self.assertIn("match", result)
        first = result.splitlines()[1]
        self.assertIn("Budget for March", first)

        listing = productivity.notes_action({"action": "list"})
        number = next(line.split(".")[0] for line in listing.splitlines() if "Budget" in line)
        self.assertIn("Delete the note", productivity.notes_action({"action": "delete", "id": number}))
        self.assertIn("Deleted", confirmation.handle_reply("yes"))
        result = productivity.notes_action({"action": "search", "query": "how much money do I spend"})
        self.assertNotIn("Budget for March", result)

    def test_existing_notes_are_indexed_on_first_search(self) -> None:
        notes_dir = productivity.settings.DATA_DIR / "notes"
        notes_dir.mkdir(parents=True)
        (notes_dir / "2026-01-01_000000_teeth.md").write_text(
            "# Teeth\n\nBook a dental check-up\n", encoding="utf-8")
        result = productivity.notes_action({"action": "search", "query": "dentist appointment"})
        self.assertIn("Teeth", result)
        self.assertIn("match", result)


@unittest.skipUnless(HAS_CHROMA, "chromadb not installed")
class MemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        from utils import vector_store

        self.vector_store = vector_store
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.patches = [
            patch.object(productivity.settings, "CHROMA_DIR", Path(self.tmp.name) / "chroma"),
            patch.object(productivity.settings, "VECTOR_DB_ENABLED", True),
        ]
        for p in self.patches:
            p.start()
        vector_store.reset_cache()

    def tearDown(self) -> None:
        self.vector_store.reset_cache()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_agent_name_persists_across_restart(self) -> None:
        from actions.memory_actions import memory_action

        self.assertIn("don't have a name", memory_action({"action": "get_name"}))
        self.assertIn("Merry", memory_action({"action": "set_name", "name": "merry"}))
        self.vector_store.reset_cache()          # simulate restarting the agent
        self.assertEqual(memory_action({"action": "get_name"}), "My name is Merry.")
        memory_action({"action": "set_name", "name": "Luna"})   # renaming overwrites
        self.assertEqual(self.vector_store.get_agent_name(), "Luna")

    def test_system_prompt_uses_saved_name(self) -> None:
        from agent import brain as brain_module

        self.vector_store.set_agent_name("Merry")
        with patch.object(brain_module, "create_llm_client", return_value=Mock()):
            prompt = brain_module.Brain()._system_prompt()
        self.assertIn("Your name is Merry", prompt)

    def test_remember_and_recall_facts_by_meaning(self) -> None:
        from actions.memory_actions import memory_action

        memory_action({"action": "remember", "text": "My manager is Sara"})
        memory_action({"action": "remember", "text": "I am allergic to peanuts"})
        recalled = memory_action({"action": "recall", "query": "who is my boss"})
        self.assertIn("Sara", recalled.splitlines()[1])
        self.assertIn("Forget", memory_action({"action": "forget", "query": "boss"}))
        self.assertIn("Forgotten", confirmation.handle_reply("yes"))
        self.assertNotIn("Sara", memory_action({"action": "recall", "query": "who is my boss"}))


class DocumentTests(unittest.TestCase):
    def test_reads_docx_and_text(self) -> None:
        import docx
        from actions import documents

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.docx"
            document = docx.Document()
            document.add_paragraph("Quarterly revenue grew 12 percent.")
            document.save(str(path))
            result = documents.document_action({"path": str(path)})
        self.assertIn("revenue grew 12 percent", result)

    def test_missing_file(self) -> None:
        from actions import documents

        self.assertIn("couldn't find", documents.document_action({"path": "does-not-exist-xyz.pdf"}))


class CalendarTests(unittest.TestCase):
    def test_parse_when_handles_dates_and_naive_times(self) -> None:
        from actions import calendar_actions

        self.assertEqual(calendar_actions.parse_when("2026-11-18"), date(2026, 11, 18))
        parsed = calendar_actions.parse_when("2026-11-18T15:00")
        self.assertIsNotNone(parsed.tzinfo)
        self.assertEqual(parsed.hour, 15)

    def test_invites_require_confirmation(self) -> None:
        from actions import calendar_actions

        service = MagicMock()
        with patch.object(calendar_actions.google_auth, "is_configured", return_value=True), \
             patch.object(calendar_actions, "_service", return_value=service):
            result = calendar_actions.calendar_action({
                "action": "create", "title": "Demo", "start": "2026-11-20T15:00",
                "attendees": ["ali@example.com"],
            })
            service.events.return_value.insert.assert_not_called()
            self.assertIn("send invitations", result)
            confirmation.handle_reply("yes")
            service.events.return_value.insert.assert_called_once()
        confirmation.clear()


class GmailApiModeTests(unittest.TestCase):
    def tearDown(self) -> None:
        confirmation.clear()
        gmail_actions._current = None

    def test_reply_threads_and_waits_for_confirmation(self) -> None:
        gmail_actions._current = {
            "id": "m1", "threadId": "t1", "sender": "Ali", "email": "ali@x.com", "reply_to": "",
            "to": "me@x.com", "cc": "", "subject": "Project", "message_id": "<abc@x>",
            "references": "", "body": "Hi", "attachments": [],
        }
        with patch.object(gmail_actions, "_use_api", return_value=True), \
             patch.object(gmail_actions.gmail_api, "send") as send:
            result = gmail_actions.gmail_action({"action": "reply", "body": "Thanks Ali!"})
            send.assert_not_called()
            self.assertIn("Re: Project", result)
            confirmation.handle_reply("yes send it")
            message, = send.call_args.args
            self.assertEqual(send.call_args.kwargs["thread_id"], "t1")
        self.assertEqual(message["In-Reply-To"], "<abc@x>")
        self.assertEqual(message["To"], "ali@x.com")

    def test_api_only_actions_explain_setup_without_api(self) -> None:
        with patch.object(gmail_actions, "_use_api", return_value=False):
            self.assertIn("need the Gmail API", gmail_actions.gmail_action({"action": "reply"}))


class SpeakerTests(unittest.TestCase):
    def test_prepare_for_speech_keeps_urdu_and_strips_noise(self) -> None:
        from speech.speaker import prepare_for_speech

        self.assertEqual(prepare_for_speech("**Hi** 🔥 see https://x.com"), "Hi see")
        self.assertEqual(prepare_for_speech("آپ کیسے ہیں؟"), "آپ کیسے ہیں؟")


if __name__ == "__main__":
    unittest.main()
