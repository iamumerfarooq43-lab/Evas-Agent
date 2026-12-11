import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import main


class FakeKeyboard:
    """Returns the given typed lines, then nothing."""

    def __init__(self, lines):
        self.lines = list(lines)
        self.event = threading.Event()

    def get(self):
        return self.lines.pop(0) if self.lines else None


def _run_main(transcripts, brain, wake=False, keyboard=None):
    with (
        patch.object(main.settings, "TTS_ENABLED", False),
        patch.object(main.settings, "WAKE_WORD_ENABLED", wake),
        patch.object(main, "Brain", return_value=brain),
        patch.object(main, "proactive") as proactive,
        patch.object(main, "prepare_listener"),
        patch.object(main, "_start_keyboard", return_value=keyboard),
        patch.object(main, "record_audio", return_value=SimpleNamespace(size=1)),
        patch.object(main, "transcribe", side_effect=transcripts) as transcribe,
        patch.object(main, "speak", return_value=False) as speak,
        patch.object(main.console, "status"),
        patch.object(main.console, "print"),
    ):
        proactive.drain.return_value = []
        proactive.run_pending_job_checks.return_value = []
        main.main()
    speak.transcribe = transcribe
    return speak


class MainVoiceReplyTests(unittest.TestCase):
    def test_voice_mode_forces_replies_when_tts_setting_is_disabled(self):
        brain = SimpleNamespace(process=Mock(return_value="Voice reply."))
        speak = _run_main(["test request", "quit"], brain)

        self.assertIn(call("Voice reply.", force=True), speak.call_args_list)
        self.assertIn(call("Goodbye!", force=True), speak.call_args_list)

    def test_wake_word_gates_requests(self):
        brain = SimpleNamespace(process=Mock(return_value="Playing music."), last_speech="Playing music.")
        _run_main(
            ["play some music", "Hey Agent, play some music", "quit"],
            brain,
            wake=True,
        )

        brain.process.assert_called_once_with("play some music")

    def test_wake_hint_only_while_asleep(self):
        brain = SimpleNamespace(process=Mock(return_value="ok"), last_speech="ok")
        speak = _run_main(["Hey Agent, check my email", "quit"], brain, wake=True)

        hints = [c.kwargs.get("hint") for c in speak.transcribe.call_args_list]
        self.assertEqual(hints, ["Hey Agent", None])

    def test_common_mishearing_wakes_the_agent(self):
        brain = SimpleNamespace(process=Mock(return_value="ok"), last_speech="ok")
        _run_main(["Hey Adrian, what's the time", "quit"], brain, wake=True)

        brain.process.assert_called_once_with("what's the time")

    def test_enter_key_wakes_the_agent(self):
        brain = SimpleNamespace(process=Mock(return_value="ok"), last_speech="ok")
        speak = _run_main(
            ["play some music", "quit"], brain, wake=True, keyboard=FakeKeyboard([""])
        )

        self.assertIn(call("Yes?", force=True), speak.call_args_list)
        brain.process.assert_called_once_with("play some music")

    def test_typed_command_runs_without_wake_word(self):
        brain = SimpleNamespace(process=Mock(return_value="ok"), last_speech="ok")
        _run_main(["quit"], brain, wake=True, keyboard=FakeKeyboard(["check my email"]))

        brain.process.assert_called_once_with("check my email")

    def test_speaks_translations_in_their_language(self):
        brain = SimpleNamespace(
            process=Mock(return_value="Here it is."),
            last_speech="Here it is.",
            last_speech_extra=[("شکریہ", "ur")],
        )
        speak = _run_main(["translate thanks to urdu", "quit"], brain)

        self.assertIn(call("شکریہ", force=True, language="ur"), speak.call_args_list)


if __name__ == "__main__":
    unittest.main()
