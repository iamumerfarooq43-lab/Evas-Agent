"""
config/settings.py

Loads all environment variables and exposes typed constants
for use throughout the application.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# ── Resolve project root and load .env ────────────────────────────────────────
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


# ── LLM provider ──────────────────────────────────────────────────────────────
LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "openai").strip().lower()
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
LLM_API_KEY: str = (
    GROQ_API_KEY if LLM_PROVIDER == "groq" else OPENAI_API_KEY
)
LLM_DEFAULT_MODELS = {
    "openai": "gpt-4o",
    "groq": "openai/gpt-oss-20b",
}
LLM_MODEL: str = os.getenv("LLM_MODEL") or LLM_DEFAULT_MODELS.get(
    LLM_PROVIDER, "gpt-4o"
)
LLM_MAX_TOKENS: int = int(os.getenv("LLM_MAX_TOKENS", "1024"))
LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.3"))


def _bool(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


# ── Whisper STT ───────────────────────────────────────────────────────────────
WHISPER_MODEL: str = os.getenv("WHISPER_MODEL", "base")
# "faster" (faster-whisper, 3-4x quicker on CPU) or "openai" (original Whisper)
STT_ENGINE: str = os.getenv("STT_ENGINE", "faster").strip().lower()
# Spoken language code ("en", "ur", …) or "auto" to detect it
STT_LANGUAGE: str = os.getenv("STT_LANGUAGE", "en").strip().lower()
ASSISTANT_NAME: str = os.getenv("ASSISTANT_NAME", "Umer Farooq").strip()


# ── Wake word & interruption ──────────────────────────────────────────────────
WAKE_WORD_ENABLED: bool = _bool("WAKE_WORD_ENABLED", "true")
WAKE_WORDS: list[str] = [
    w.strip().lower()
    for w in os.getenv("WAKE_WORDS", "hey agent,hi agent,ok agent,okay agent,agent").split(",")
    if w.strip()
]
# Common mis-hearings of the wake phrase that should also wake the agent
WAKE_ALIASES: list[str] = [
    w.strip().lower()
    for w in os.getenv(
        "WAKE_ALIASES",
        "hey adrian,hey aidan,hey asian,hey aging,hey ajent,hey a gent,hey gent,"
        "hey jent,hey regent,hey urgent,hey agents,hey agen,hey eugene,hydrogen,"
        "hey agent's,hey asia",
    ).split(",")
    if w.strip()
]
# In voice mode, press Enter (or type a command) in the terminal to wake the agent
KEYBOARD_WAKE: bool = _bool("KEYBOARD_WAKE", "true")
# After a reply, keep listening without the wake word for this many seconds
WAKE_FOLLOWUP_SECONDS: float = float(os.getenv("WAKE_FOLLOWUP_SECONDS", "20"))
# Stop talking when you start speaking (best with headphones)
BARGE_IN_ENABLED: bool = _bool("BARGE_IN_ENABLED", "true")
BARGE_IN_THRESHOLD: float = float(os.getenv("BARGE_IN_THRESHOLD", "0.04"))
BARGE_IN_RATIO: float = float(os.getenv("BARGE_IN_RATIO", "3.0"))
BARGE_IN_MIN_SECONDS: float = float(os.getenv("BARGE_IN_MIN_SECONDS", "0.35"))


# ── Audio Recording ───────────────────────────────────────────────────────────
SAMPLE_RATE: int = int(os.getenv("SAMPLE_RATE", "16000"))
MAX_RECORD_SECONDS: int = int(os.getenv("MAX_RECORD_SECONDS", "20"))
SILENCE_SECONDS: float = float(os.getenv("SILENCE_SECONDS", "1.0"))
VOICE_THRESHOLD: float = float(os.getenv("VOICE_THRESHOLD", "0.003"))
MICROPHONE_DEVICE: str = os.getenv("MICROPHONE_DEVICE", "").strip()


# ── TTS ───────────────────────────────────────────────────────────────────────
TTS_ENABLED: bool = os.getenv("TTS_ENABLED", "true").lower() == "true"
# "edge" (free neural voices, needs internet), "elevenlabs" (API key), or "sapi"
# (offline Windows voice). Online engines fall back to SAPI automatically.
TTS_ENGINE: str = os.getenv("TTS_ENGINE", "edge").strip().lower()
EDGE_VOICE: str = os.getenv("EDGE_VOICE", "en-US-AriaNeural").strip()
EDGE_RATE: str = os.getenv("EDGE_RATE", "+0%").strip()
ELEVENLABS_API_KEY: str = os.getenv("ELEVENLABS_API_KEY", "").strip()
ELEVENLABS_VOICE_ID: str = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM").strip()


# ── Agent (tool calling) ──────────────────────────────────────────────────────
MAX_TOOL_STEPS: int = int(os.getenv("MAX_TOOL_STEPS", "8"))
# Safety: allow the run_command tool at all (each command is still allow-listed
# and needs your "yes"). Set to false to switch shell commands off completely.
SYSTEM_COMMANDS_ENABLED: bool = _bool("SYSTEM_COMMANDS_ENABLED", "true")
# "auto" sends only tools relevant to each request (saves tokens on rate-limited
# plans like Groq free); "all" always sends every tool.
TOOL_SELECTION: str = os.getenv("TOOL_SELECTION", "auto").strip().lower()


# ── Google APIs (Gmail + Calendar) ────────────────────────────────────────────
GOOGLE_CREDENTIALS_FILE: Path = Path(
    os.getenv("GOOGLE_CREDENTIALS_FILE", "") or ROOT_DIR / "config" / "google_credentials.json"
)
GOOGLE_TOKEN_FILE: Path = Path(
    os.getenv("GOOGLE_TOKEN_FILE", "") or ROOT_DIR / "config" / "google_token.json"
)

# Optional: exact distance/time via the Google Routes API (map works without it)
GOOGLE_MAPS_API_KEY: str = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()


# ── Coding with VS Code ───────────────────────────────────────────────────────
# Folders the agent may write code into (";"-separated). Default: D:\ and Desktop.
CODE_ROOTS: list[Path] = [
    Path(os.path.expandvars(p.strip())).expanduser()
    for p in (os.getenv("CODE_ROOTS", "") or "D:\\;~/Desktop;~/OneDrive/Desktop").split(";")
    if p.strip()
]
CODE_EDITOR: str = os.getenv("CODE_EDITOR", "code").strip() or "code"
CODE_MAX_TOKENS: int = int(os.getenv("CODE_MAX_TOKENS", "4096"))


# ── Productivity, proactive features & job assistant ──────────────────────────
DATA_DIR: Path = Path(os.getenv("DATA_DIR", "") or ROOT_DIR / "data")
OUTPUT_DIR: Path = Path(os.getenv("OUTPUT_DIR", "") or ROOT_DIR / "output")
# ChromaDB vector index for searching notes by meaning (falls back to keywords)
VECTOR_DB_ENABLED: bool = _bool("VECTOR_DB_ENABLED", "true")
CHROMA_DIR: Path = Path(os.getenv("CHROMA_DIR", "") or DATA_DIR / "chroma")
CV_PATH: str = os.getenv("CV_PATH", "").strip()
BRIEFING_ENABLED: bool = _bool("BRIEFING_ENABLED", "true")
BRIEFING_TIME: str = os.getenv("BRIEFING_TIME", "09:00").strip()
JOB_ALERT_INTERVAL_MINUTES: int = int(os.getenv("JOB_ALERT_INTERVAL_MINUTES", "60"))


# ── Browser & integrations ────────────────────────────────────────────────────
# Dedicated Chrome profile for the agent. Logins (Gmail, LinkedIn, …) are kept
# here so you only sign in once. It is separate from your normal Chrome profile.
BROWSER_PROFILE_DIR: Path = Path(
    os.getenv("BROWSER_PROFILE_DIR", "") or ROOT_DIR / "browser_profile"
)
XPERTDIGI_URL: str = os.getenv("XPERTDIGI_URL", "https://xpertdigi.com").rstrip("/")
# Which signed-in Google account Gmail uses (0 = first account).
GMAIL_ACCOUNT_INDEX: int = int(os.getenv("GMAIL_ACCOUNT_INDEX", "0"))
# Optional name → email address book used when you say "email Ali …".
CONTACTS_FILE: Path = Path(
    os.getenv("CONTACTS_FILE", "") or ROOT_DIR / "config" / "contacts.json"
)


# ── Paths ─────────────────────────────────────────────────────────────────────
LOGS_DIR: Path = ROOT_DIR / "logs"
LOGS_DIR.mkdir(exist_ok=True)


# ── Validation ────────────────────────────────────────────────────────────────
def validate():
    """Raise early if critical config is missing."""
    if LLM_PROVIDER not in LLM_DEFAULT_MODELS:
        raise EnvironmentError(
            f"[settings] Unsupported LLM_PROVIDER: {LLM_PROVIDER!r}. "
            "Choose 'openai' or 'groq'."
        )
    if not LLM_API_KEY:
        key_name = "GROQ_API_KEY" if LLM_PROVIDER == "groq" else "OPENAI_API_KEY"
        raise EnvironmentError(
            f"[settings] {key_name} is not set for LLM_PROVIDER={LLM_PROVIDER!r}.\n"
            "Add your provider's API key to the .env file."
        )

