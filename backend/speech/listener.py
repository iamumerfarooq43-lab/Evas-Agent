"""
speech/listener.py

Captures audio from the microphone and transcribes it locally.

STT engines (``STT_ENGINE``):
  * "faster" — faster-whisper (CTranslate2, int8): 3-4x faster on CPU.
  * "openai" — the original openai-whisper package.
If faster-whisper can't be loaded, the original Whisper is used automatically.
"""

import math
import re
import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd
from scipy.signal import resample_poly

from config import settings
from speech import mic
from utils.logger import logger
from utils.helpers import clean_text


_model = None          # faster_whisper.WhisperModel or whisper.Whisper
_engine_in_use = ""
_speech_started_at = 0.0   # time.monotonic() when the last recording's speech began


def speech_started_at() -> float:
    """Monotonic time at which speech began in the most recent recording."""
    return _speech_started_at


class MicrophoneError(RuntimeError):
    """Raised when audio capture cannot use the configured microphone."""


def available_input_devices() -> list[str]:
    """Return microphone device IDs and names for user selection."""
    try:
        devices = sd.query_devices()
    except sd.PortAudioError as exc:
        logger.warning(f"[listener] Could not list microphone devices: {exc}")
        return []
    return [
        f"{index}: {device['name']}"
        for index, device in enumerate(devices)
        if device["max_input_channels"] > 0
    ]


def _load_faster():
    from faster_whisper import WhisperModel

    return WhisperModel(settings.WHISPER_MODEL, device="cpu", compute_type="int8")


def _load_openai():
    import whisper

    return whisper.load_model(settings.WHISPER_MODEL)


def _get_model():
    global _model, _engine_in_use
    if _model is None:
        logger.info(
            f"[listener] Loading speech model '{settings.WHISPER_MODEL}' "
            f"(engine: {settings.STT_ENGINE}) …"
        )
        if settings.STT_ENGINE == "faster":
            try:
                _model, _engine_in_use = _load_faster(), "faster-whisper"
            except Exception as exc:
                logger.warning(f"[listener] faster-whisper unavailable ({exc}); using Whisper.")
        if _model is None:
            _model, _engine_in_use = _load_openai(), "whisper"
        logger.info(f"[listener] {_engine_in_use} model loaded ✓")
    return _model


def engine_name() -> str:
    return _engine_in_use or settings.STT_ENGINE


def prepare_listener() -> None:
    """Load the model before recording so startup is not mistaken for capture."""
    _get_model()


# ── Core Functions ─────────────────────────────────────────────────────────────

def record_audio(
    duration: int | None = None,
    sample_rate: int = settings.SAMPLE_RATE,
    prefix: tuple[np.ndarray, int] | None = None,
    stop_event: threading.Event | None = None,
) -> np.ndarray:
    """
    Record until speech is followed by silence, or the maximum duration expires.

    Args:
        duration:    Optional maximum duration; defaults to MAX_RECORD_SECONDS.
        sample_rate: Target sample rate for Whisper.
        prefix:      (audio, rate) already captured — e.g. the start of a
                     sentence that interrupted the agent — to prepend.
        stop_event:  If set while nobody is speaking, return early (used to
                     deliver reminders/notifications promptly).

    Returns:
        1-D float32 array at `sample_rate`; empty if no speech was detected.
    """
    global _speech_started_at
    max_seconds = duration or settings.MAX_RECORD_SECONDS
    _speech_started_at = time.monotonic()
    try:
        selected_device, input_rate = mic.resolve_input(sample_rate)

        block_size = max(1, int(input_rate * 0.1))
        max_blocks = math.ceil(max_seconds * input_rate / block_size)
        silence_blocks = max(
            1,
            math.ceil(settings.SILENCE_SECONDS * input_rate / block_size),
        )
        pre_roll = deque(maxlen=max(1, math.ceil(0.5 * input_rate / block_size)))
        captured: list[np.ndarray] = []
        speech_started = False
        quiet_blocks = 0
        peak_level = 0.0

        if prefix is not None and prefix[0].size:
            prefix_audio, prefix_rate = prefix
            if prefix_rate != input_rate:
                divisor = math.gcd(prefix_rate, input_rate)
                prefix_audio = resample_poly(
                    prefix_audio, input_rate // divisor, prefix_rate // divisor
                ).astype(np.float32, copy=False)
            captured.append(prefix_audio.reshape(-1).astype(np.float32, copy=False))
            speech_started = True
            peak_level = float(np.max(np.abs(prefix_audio)))

        logger.debug(
            f"[listener] Listening for speech (max {max_seconds}s @ {input_rate} Hz)"
        )
        with sd.InputStream(
            device=selected_device,
            samplerate=input_rate,
            channels=1,
            blocksize=block_size,
            dtype="float32",
        ) as stream:
            for _ in range(max_blocks):
                if stop_event is not None and stop_event.is_set() and not speech_started:
                    return np.array([], dtype=np.float32)

                chunk, overflowed = stream.read(block_size)
                if overflowed:
                    logger.warning("[listener] Microphone input overflowed.")

                chunk = chunk.reshape(-1)
                pre_roll.append(chunk)
                level = float(np.sqrt(np.mean(np.square(chunk))))
                peak_level = max(peak_level, float(np.max(np.abs(chunk))))
                is_voice = level >= settings.VOICE_THRESHOLD

                if is_voice:
                    if not speech_started:
                        captured.extend(list(pre_roll)[:-1])
                        _speech_started_at = time.monotonic()
                    speech_started = True
                    quiet_blocks = 0
                    captured.append(chunk)
                elif speech_started:
                    captured.append(chunk)
                    quiet_blocks += 1
                    if quiet_blocks >= silence_blocks:
                        break

        if not speech_started:
            logger.info(
                f"[listener] No speech detected; peak input level={peak_level:.6f}."
            )
            if peak_level < 0.001 and not (stop_event and stop_event.is_set()):
                raise MicrophoneError(
                    "The selected microphone is receiving almost no audio. "
                    "Check that it is unmuted, its Windows input level is up, "
                    "and desktop apps have microphone permission, or set "
                    "MICROPHONE_DEVICE to another input ID."
                )
            return np.array([], dtype=np.float32)

        audio = np.concatenate(captured).astype(np.float32, copy=False)
        if input_rate != sample_rate:
            divisor = math.gcd(input_rate, sample_rate)
            audio = resample_poly(
                audio,
                sample_rate // divisor,
                input_rate // divisor,
            ).astype(np.float32, copy=False)
        return audio
    except MicrophoneError:
        raise
    except (sd.PortAudioError, OSError) as exc:
        logger.exception(f"[listener] Microphone capture failed: {exc}")
        raise MicrophoneError(
            "Could not record from the microphone. Check that a microphone is "
            "connected, enabled, and selected as the Windows input device."
        ) from exc


# Segments Whisper itself flags as likely non-speech or low confidence are
# usually hallucinations on background noise ("I'm not going to talk to you…").
NO_SPEECH_MAX = 0.6
LOGPROB_MIN = -1.5


def _keep_segment(no_speech_prob: float, avg_logprob: float) -> bool:
    return not (no_speech_prob > NO_SPEECH_MAX and avg_logprob < -0.5) and avg_logprob >= LOGPROB_MIN


def _drop_repeats(text: str) -> str:
    """Collapse hallucination loops: "A. A. A." → "A."."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    kept: list[str] = []
    for sentence in sentences:
        if not kept or sentence.lower() != kept[-1].lower():
            kept.append(sentence)
    return " ".join(kept)


def transcribe(
    audio: np.ndarray,
    sample_rate: int = settings.SAMPLE_RATE,
    hint: str | None = None,
) -> str:
    """
    Transcribe a numpy audio array to text.

    Args:
        hint: Phrase to bias recognition toward (e.g. the wake phrase).

    Returns:
        Cleaned transcription string (empty string if nothing detected).
    """
    if audio.size == 0:
        return ""
    model = _get_model()

    waveform = np.asarray(audio, dtype=np.float32).reshape(-1)
    whisper_sample_rate = 16000
    if sample_rate != whisper_sample_rate:
        divisor = math.gcd(sample_rate, whisper_sample_rate)
        waveform = resample_poly(
            waveform,
            whisper_sample_rate // divisor,
            sample_rate // divisor,
        ).astype(np.float32, copy=False)

    language = None if settings.STT_LANGUAGE == "auto" else settings.STT_LANGUAGE
    waveform = np.ascontiguousarray(waveform, dtype=np.float32)
    if _engine_in_use == "faster-whisper":
        options = dict(
            language=language, beam_size=1, vad_filter=True,
            condition_on_previous_text=False,
        )
        if hint:
            options["hotwords"] = hint
        segments, _info = model.transcribe(waveform, **options)
        raw = " ".join(
            segment.text for segment in segments
            if _keep_segment(segment.no_speech_prob, segment.avg_logprob)
        )
    else:
        options = dict(fp16=False, language=language, condition_on_previous_text=False)
        if hint:
            options["initial_prompt"] = hint
        result = model.transcribe(waveform, **options)
        if isinstance(result, dict) and result.get("segments"):
            raw = " ".join(
                seg.get("text", "") for seg in result["segments"]
                if _keep_segment(seg.get("no_speech_prob", 0.0), seg.get("avg_logprob", 0.0))
            )
        else:
            raw = result.get("text", "") if isinstance(result, dict) else str(result)

    text = _drop_repeats(clean_text(raw))
    logger.debug(f"[listener] Transcribed: '{text}'")
    return text


def listen_once(duration: int | None = None) -> str:
    """Record then transcribe in one call."""
    audio = record_audio(duration=duration)
    if audio.size == 0:
        return ""
    return transcribe(audio)
