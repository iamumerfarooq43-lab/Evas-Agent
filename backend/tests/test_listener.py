import unittest
from unittest.mock import patch

import numpy as np

from speech import listener


class FakeInputStream:
    def __init__(self, chunks):
        self.chunks = iter(chunks)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _block_size):
        return next(self.chunks), False


class ListenerTests(unittest.TestCase):
    def test_record_audio_stops_after_speech_and_pause(self):
        voiced = np.full((100, 1), 0.05, dtype=np.float32)
        quiet = np.zeros((100, 1), dtype=np.float32)
        stream = FakeInputStream(
            [
                quiet,
                voiced,
                voiced,
                quiet,
                quiet,
            ]
        )

        with (
            patch.object(
                listener.sd,
                "query_devices",
                return_value={"default_samplerate": 1000},
            ),
            patch.object(listener.sd, "check_input_settings"),
            patch.object(listener.sd, "InputStream", return_value=stream),
            patch.object(listener.settings, "SILENCE_SECONDS", 0.2),
            patch.object(listener.settings, "VOICE_THRESHOLD", 0.01),
        ):
            audio = listener.record_audio(duration=4, sample_rate=1000)

        self.assertEqual(audio.dtype, np.float32)
        self.assertGreater(audio.size, 0)
        self.assertLess(audio.size, 4 * 1000)

    def test_silent_microphone_raises_actionable_error(self):
        quiet = np.zeros((100, 1), dtype=np.float32)
        stream = FakeInputStream([quiet] * 10)

        with (
            patch.object(
                listener.sd,
                "query_devices",
                return_value={"default_samplerate": 1000},
            ),
            patch.object(listener.sd, "check_input_settings"),
            patch.object(listener.sd, "InputStream", return_value=stream),
        ):
            with self.assertRaisesRegex(listener.MicrophoneError, "almost no audio"):
                listener.record_audio(duration=1, sample_rate=1000)

    def test_empty_audio_does_not_load_whisper(self):
        with patch.object(listener, "_get_model") as get_model:
            self.assertEqual(listener.transcribe(np.array([], dtype=np.float32)), "")

        get_model.assert_not_called()

    def test_transcription_passes_waveform_directly_to_whisper(self):
        class FakeModel:
            def transcribe(self, audio, **_kwargs):
                self.audio = audio
                return {"text": "  hello   there  "}

        model = FakeModel()
        with patch.object(listener, "_get_model", return_value=model):
            text = listener.transcribe(np.ones(100, dtype=np.float32))

        self.assertEqual(text, "hello there")
        self.assertIsInstance(model.audio, np.ndarray)
        self.assertEqual(model.audio.dtype, np.float32)

    def test_transcription_resamples_waveform_for_whisper(self):
        class FakeModel:
            def transcribe(self, audio, **_kwargs):
                self.audio = audio
                return {"text": "test"}

        model = FakeModel()
        with patch.object(listener, "_get_model", return_value=model):
            listener.transcribe(np.ones(80, dtype=np.float32), sample_rate=8000)

        self.assertEqual(model.audio.size, 160)


    def test_drops_low_confidence_segments_and_repeats_and_passes_hint(self):
        class FakeModel:
            def transcribe(self, audio, **kwargs):
                self.kwargs = kwargs
                return {
                    "text": "ignored",
                    "segments": [
                        {"text": " Hey agent.", "no_speech_prob": 0.1, "avg_logprob": -0.3},
                        {"text": " Hey agent.", "no_speech_prob": 0.1, "avg_logprob": -0.3},
                        {"text": " I'm not going to talk to you.", "no_speech_prob": 0.9, "avg_logprob": -0.8},
                    ],
                }

        model = FakeModel()
        with patch.object(listener, "_get_model", return_value=model):
            text = listener.transcribe(np.ones(100, dtype=np.float32), hint="Hey Agent")

        self.assertEqual(text, "Hey agent.")
        self.assertEqual(model.kwargs["initial_prompt"], "Hey Agent")
        self.assertFalse(model.kwargs["condition_on_previous_text"])

    def test_record_audio_returns_early_when_stop_event_set(self):
        import threading

        stop = threading.Event()
        stop.set()
        with (
            patch.object(listener.sd, "query_devices", return_value={"default_samplerate": 1000}),
            patch.object(listener.sd, "check_input_settings"),
            patch.object(listener.sd, "InputStream", return_value=FakeInputStream([])),
        ):
            audio = listener.record_audio(duration=1, sample_rate=1000, stop_event=stop)

        self.assertEqual(audio.size, 0)


if __name__ == "__main__":
    unittest.main()
