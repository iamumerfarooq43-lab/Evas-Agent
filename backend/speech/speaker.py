"""
speech/speaker.py

Text-to-speech with natural neural voices and barge-in (interruption).

Engines (``TTS_ENGINE``):
  * "edge"       — Microsoft Edge neural voices via edge-tts (free, needs
                   internet). Supports many languages, including Urdu.
  * "elevenlabs" — ElevenLabs API (needs ELEVENLABS_API_KEY).
  * "sapi"       — Offline Windows voice. Also the automatic fallback when an
                   online engine fails.

Barge-in: while speaking, a microphone monitor watches for the user's voice.
When it hears sustained speech above the playback echo, playback stops and the
captured audio is kept so the listener doesn't lose the start of the sentence.
"""

import asyncio
import concurrent.futures
import io
import math
import re
import sys
import threading
import time
from collections import deque

import numpy as np

from config import settings
from utils.logger import logger


# Keep spoken replies reasonably short; the full text is still shown on screen.
MAX_SPOKEN_CHARS = 600

# Edge neural voices per language (override English with EDGE_VOICE).
EDGE_VOICES = {
    "ur": "ur-PK-UzmaNeural",
    "hi": "hi-IN-SwaraNeural",
    "ar": "ar-SA-ZariyahNeural",
    "pa": "pa-IN-VaaniNeural",
    "fr": "fr-FR-DeniseNeural",
    "es": "es-ES-ElviraNeural",
    "de": "de-DE-KatjaNeural",
    "it": "it-IT-ElsaNeural",
    "pt": "pt-BR-FranciscaNeural",
    "tr": "tr-TR-EmelNeural",
    "zh": "zh-CN-XiaoxiaoNeural",
    "ja": "ja-JP-NanamiNeural",
    "ko": "ko-KR-SunHiNeural",
    "ru": "ru-RU-SvetlanaNeural",
    "bn": "bn-BD-NabanitaNeural",
    "fa": "fa-IR-DilaraNeural",
}

_lock = threading.Lock()
_sapi_voices: dict[int, object] = {}   # one SAPI voice per thread (COM apartment)
_sapi_unavailable = False
_barge_in_audio: tuple[np.ndarray, int] | None = None

_URL_RE = re.compile(r"https?://\S+|www\.\S+")
_MARKDOWN_RE = re.compile(r"[*_`#>|\[\]{}]")
_NON_SPEECH_RE = re.compile(r"[^\w\s.,;:!?'\"()\-/%&$@+=؟،]")


def prepare_for_speech(text: str, max_chars: int = MAX_SPOKEN_CHARS) -> str:
    """Strip URLs, emoji, and markdown, then trim to a natural stopping point."""
    text = _URL_RE.sub("", text)
    text = _MARKDOWN_RE.sub("", text)
    text = _NON_SPEECH_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    stop = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if stop > max_chars // 2:
        cut = cut[: stop + 1]
    return cut.rstrip() + " The full details are on your screen."


# ── Barge-in monitor ──────────────────────────────────────────────────────────

class _BargeInMonitor:
    """Listens to the mic during playback and flags when the user talks."""

    BLOCK_SECONDS = 0.05

    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled
        self.triggered = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.audio: tuple[np.ndarray, int] | None = None

    def __enter__(self) -> "_BargeInMonitor":
        if self.enabled:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def _run(self) -> None:
        try:
            import sounddevice as sd
            from speech import mic

            device, rate = mic.resolve_input(settings.SAMPLE_RATE)
            block = max(1, int(rate * self.BLOCK_SECONDS))
            levels = deque(maxlen=int(1.5 / self.BLOCK_SECONDS))
            recent = deque(maxlen=int(2.0 / self.BLOCK_SECONDS))
            needed = max(1, math.ceil(settings.BARGE_IN_MIN_SECONDS / self.BLOCK_SECONDS))
            warmup = int(0.3 / self.BLOCK_SECONDS)   # ignore playback start-up
            hot = 0
            with sd.InputStream(
                device=device, samplerate=rate, channels=1,
                blocksize=block, dtype="float32",
            ) as stream:
                index = 0
                while not self._stop.is_set():
                    chunk, _ = stream.read(block)
                    chunk = chunk.reshape(-1).copy()
                    recent.append(chunk)
                    level = float(np.sqrt(np.mean(np.square(chunk))))
                    index += 1
                    if index <= warmup:
                        levels.append(level)
                        continue
                    baseline = float(np.median(levels)) if levels else 0.0
                    threshold = max(
                        settings.BARGE_IN_THRESHOLD, baseline * settings.BARGE_IN_RATIO
                    )
                    hot = hot + 1 if level >= threshold else 0
                    levels.append(level)
                    if hot >= needed:
                        keep = hot + int(0.3 / self.BLOCK_SECONDS)
                        self.audio = (np.concatenate(list(recent)[-keep:]), rate)
                        self.triggered.set()
                        logger.info("[speaker] Barge-in: user started speaking.")
                        return
        except Exception as exc:
            logger.debug(f"[speaker] Barge-in monitor unavailable: {exc}")


def take_barge_in_audio() -> tuple[np.ndarray, int] | None:
    """Return (and clear) audio captured when the user interrupted."""
    global _barge_in_audio
    audio, _barge_in_audio = _barge_in_audio, None
    return audio


# ── Playback ──────────────────────────────────────────────────────────────────

def _play_array(audio: np.ndarray, rate: int, monitor: _BargeInMonitor) -> bool:
    """Play audio; return True if interrupted by the user."""
    import sounddevice as sd

    sd.play(audio, rate)
    try:
        stream = sd.get_stream()
        while stream.active:
            if monitor.triggered.wait(0.05):
                sd.stop()
                return True
    finally:
        if monitor.triggered.is_set():
            sd.stop()
    return False


def _decode(data: bytes) -> tuple[np.ndarray, int]:
    import soundfile as sf

    audio, rate = sf.read(io.BytesIO(data), dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    return audio, rate


# ── Engines ───────────────────────────────────────────────────────────────────

def _edge_voice(language: str) -> str:
    language = (language or "en").lower()[:2]
    return settings.EDGE_VOICE if language == "en" else EDGE_VOICES.get(language, settings.EDGE_VOICE)


def _synth_edge(text: str, language: str) -> bytes:
    import edge_tts

    async def run() -> bytes:
        data = bytearray()
        communicate = edge_tts.Communicate(text, _edge_voice(language), rate=settings.EDGE_RATE)
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                data.extend(chunk["data"])
        return bytes(data)

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(run())
    # An event loop is already running in this thread (e.g. Playwright's sync
    # API after the browser was used), so asyncio.run() would fail and we'd
    # drop to the Windows voice. Run the synthesis on a separate thread.
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(run())).result()


def _synth_elevenlabs(text: str, _language: str) -> bytes:
    import requests

    if not settings.ELEVENLABS_API_KEY:
        raise RuntimeError("ELEVENLABS_API_KEY is not set")
    response = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{settings.ELEVENLABS_VOICE_ID}",
        headers={"xi-api-key": settings.ELEVENLABS_API_KEY, "accept": "audio/mpeg"},
        json={"text": text, "model_id": "eleven_multilingual_v2"},
        timeout=30,
    )
    response.raise_for_status()
    return response.content


def _get_sapi_voice():
    """Return a SAPI voice for the current thread, or None if unavailable."""
    global _sapi_unavailable
    if _sapi_unavailable or sys.platform != "win32":
        return None
    thread_id = threading.get_ident()
    voice = _sapi_voices.get(thread_id)
    if voice is not None:
        return voice
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        voice = win32com.client.Dispatch("SAPI.SpVoice")
        voice.Volume = 100
        voice.Rate = 0
        # Keep the fallback voice close to the default Edge voice (female),
        # instead of the Windows default (often a male voice, "David").
        try:
            female = voice.GetVoices("Gender=Female")
            if female.Count:
                voice.Voice = female.Item(0)
        except Exception as exc:
            logger.debug(f"[speaker] Could not pick a female SAPI voice: {exc}")
        _sapi_voices[thread_id] = voice
        logger.info("[speaker] Windows SAPI voice initialised ✓")
        return voice
    except Exception as exc:
        _sapi_unavailable = True
        logger.warning(f"[speaker] SAPI unavailable: {exc}")
        return None


def _speak_sapi(text: str, monitor: _BargeInMonitor) -> bool:
    voice = _get_sapi_voice()
    if voice is None:
        _speak_pyttsx3(text)
        return False
    voice.Speak(text, 1)                    # SVSFlagsAsync
    while not voice.WaitUntilDone(50):
        if monitor.triggered.is_set():
            voice.Speak("", 3)              # async + purge = stop now
            return True
    return False


def _speak_pyttsx3(text: str) -> None:
    import pyttsx3

    engine = pyttsx3.init()
    try:
        engine.setProperty("rate", 165)
        engine.say(text)
        engine.runAndWait()
    finally:
        engine.stop()


_SYNTHS = {"edge": _synth_edge, "elevenlabs": _synth_elevenlabs}


# ── Public API ─────────────────────────────────────────────────────────────────

def speak(
    text: str,
    force: bool = False,
    language: str = "en",
    interruptible: bool | None = None,
) -> bool:
    """
    Speak `text` aloud (blocking until finished or interrupted).

    Args:
        text:          The string to speak.
        force:         Speak even when regular TTS replies are disabled.
        language:      Language code of the text ("en", "ur", …).
        interruptible: Allow barge-in; defaults to BARGE_IN_ENABLED.

    Returns:
        True if the user interrupted playback by speaking.
    """
    global _barge_in_audio
    if not settings.TTS_ENABLED and not force:
        return False
    spoken = prepare_for_speech(text or "")
    if not spoken:
        return False
    language = detect_language(spoken, language)
    if interruptible is None:
        interruptible = settings.BARGE_IN_ENABLED

    with _lock:
        _barge_in_audio = None
        try:
            logger.info("[speaker] Starting speech playback.")
            audio: tuple[np.ndarray, int] | None = None
            synth = _SYNTHS.get(settings.TTS_ENGINE)
            if synth is not None:
                try:
                    audio = _decode(synth(spoken, language))
                except Exception as exc:
                    logger.warning(
                        f"[speaker] {settings.TTS_ENGINE} TTS failed ({exc}); using Windows voice."
                    )

            started = time.time()
            with _BargeInMonitor(interruptible) as monitor:
                if audio is not None:
                    interrupted = _play_array(audio[0], audio[1], monitor)
                else:
                    interrupted = _speak_sapi(spoken, monitor)
            if interrupted:
                _barge_in_audio = monitor.audio
            logger.info(
                f"[speaker] Speech playback {'interrupted' if interrupted else 'finished'} "
                f"after {time.time() - started:.1f}s."
            )
            return interrupted
        except Exception as exc:
            logger.warning(f"[speaker] TTS failed (non-fatal): {exc}")
            return False


def synthesize(text: str, language: str = "en") -> bytes:
    """
    Return spoken audio (MP3 bytes) for `text` without playing it.
    Used by the web server so the browser can play the reply itself.
    """
    spoken = prepare_for_speech(text)
    if not spoken:
        return b""
    synth = _SYNTHS.get(settings.TTS_ENGINE) or _synth_edge
    return synth(spoken, detect_language(spoken, language))


# Writing system → voice language. The English voice returns no audio for
# text in another script (e.g. an Urdu reply), so pick a matching voice.
_SCRIPTS = [
    ("ur", ((0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))),  # Arabic script → Urdu
    ("hi", ((0x0900, 0x097F),)),
    ("pa", ((0x0A00, 0x0A7F),)),
    ("ru", ((0x0400, 0x04FF),)),
    ("ja", ((0x3040, 0x30FF),)),
    ("ko", ((0xAC00, 0xD7AF),)),
    ("zh", ((0x4E00, 0x9FFF),)),
]


def detect_language(text: str, language: str = "en") -> str:
    """Keep `language` unless it is English and most letters are another script."""
    if (language or "en").lower()[:2] != "en":
        return language
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return language
    for code, ranges in _SCRIPTS:
        count = sum(1 for c in letters if any(lo <= ord(c) <= hi for lo, hi in ranges))
        if count / len(letters) >= 0.3:
            return code
    return language
