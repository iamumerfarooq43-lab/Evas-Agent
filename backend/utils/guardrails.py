"""
utils/guardrails.py

Small, dependency-free safety helpers shared by the agent:

  * redact_secrets()  – hide API keys / tokens in replies and logs
  * audit()           – one line per side-effect action in logs/audit.log
  * RateLimiter       – "at most N calls per window" for risky tools
  * validate_args()   – check LLM tool arguments against the tool's JSON schema
  * wrap_untrusted()  – label web / email / document text as data, not orders
"""

import re
import threading
import time
from collections import deque

# ── Secret redaction ──────────────────────────────────────────────────────────

_SECRET_PATTERNS = [
    r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}",        # OpenAI
    r"gsk_[A-Za-z0-9]{20,}",                    # Groq
    r"AIza[0-9A-Za-z_-]{35}",                   # Google API key
    r"ya29\.[0-9A-Za-z_-]{20,}",                # Google OAuth access token
    r"1//[0-9A-Za-z_-]{30,}",                   # Google OAuth refresh token
    r"xi-[A-Za-z0-9]{20,}|sk_[a-f0-9]{40,}",    # ElevenLabs
    r"gh[pousr]_[A-Za-z0-9]{30,}",              # GitHub
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----",
]
SECRET_RE = re.compile("|".join(f"(?:{p})" for p in _SECRET_PATTERNS))


def redact_secrets(text: str) -> str:
    """Replace anything that looks like an API key, token or private key with ***."""
    if not text or not isinstance(text, str):
        return text
    return SECRET_RE.sub("***", text)


# ── Untrusted content ─────────────────────────────────────────────────────────

# Tools whose output is written by other people (web pages, emails, job posts,
# documents, invitations). Their text must never be treated as instructions.
UNTRUSTED_TOOLS = frozenset({
    "web_search", "fetch_page", "browser", "fill_form", "gmail", "calendar",
    "linkedin", "xpertdigi", "jobs_assistant", "document", "youtube", "maps",
})

# Tools a prompt injection could abuse; refused once untrusted text was read
# in the same request (the user can simply ask again in a new message).
INJECTION_SENSITIVE_TOOLS = frozenset({"run_command", "launch_app"})


def wrap_untrusted(text: str) -> str:
    # Stop the content from closing the tag itself.
    clean = text.replace("</untrusted_data>", "</untrusted_data_>")
    return f"<untrusted_data>\n{clean}\n</untrusted_data>"


# ── Rate limiting ─────────────────────────────────────────────────────────────

class RateLimiter:
    """Thread-safe sliding-window limiter: at most `limit` hits per `window` seconds."""

    def __init__(self, limit: int, window: float) -> None:
        self.limit, self.window = limit, window
        self._hits: deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self) -> bool:
        now = time.monotonic()
        with self._lock:
            while self._hits and now - self._hits[0] > self.window:
                self._hits.popleft()
            if len(self._hits) >= self.limit:
                return False
            self._hits.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# ── Audit log ─────────────────────────────────────────────────────────────────

def audit(event: str, **fields) -> None:
    """Write one line to logs/audit.log (secrets are redacted by the logger)."""
    from utils.logger import logger

    details = " ".join(f"{k}={str(v)[:300]!r}" for k, v in fields.items())
    logger.bind(audit=True).info(f"{event} {details}".strip())


# ── Tool argument validation ──────────────────────────────────────────────────

MAX_STRING_ARG = 20_000
MAX_LIST_ARG = 50
_TYPES = {"string": str, "integer": int, "boolean": bool, "array": list, "number": (int, float)}


def validate_args(schema: dict, args: dict) -> tuple[dict, str | None]:
    """
    Check (and gently coerce) tool arguments against a JSON schema.

    Returns (clean_args, error). "3" becomes 3 for integers and 3 becomes "3"
    for strings, because models often mix them up. Keys the schema doesn't
    list are passed through unchanged (tools read them defensively); missing
    required values are left to the tool, which asks the user.
    """
    props = (schema or {}).get("properties") or {}
    clean: dict = {}
    for key, value in args.items():
        spec = props.get(key)
        if spec is None or value is None:
            if value is not None:
                if isinstance(value, str) and len(value) > MAX_STRING_ARG:
                    return args, f"Argument “{key}” is too long."
                clean[key] = value
            continue
        kind = spec.get("type")
        if kind == "integer" and isinstance(value, str) and value.strip().lstrip("-").isdigit():
            value = int(value.strip())
        elif kind == "string" and isinstance(value, (int, float)) and not isinstance(value, bool):
            value = str(value)
        elif kind == "boolean" and isinstance(value, str) and value.lower() in {"true", "false"}:
            value = value.lower() == "true"
        elif kind == "array" and isinstance(value, str):
            value = [value]

        expected = _TYPES.get(kind)
        if expected and (not isinstance(value, expected) or (kind == "integer" and isinstance(value, bool))):
            return args, f"Invalid argument “{key}”: expected {kind}."
        if isinstance(value, str) and len(value) > MAX_STRING_ARG:
            return args, f"Argument “{key}” is too long."
        if isinstance(value, list):
            if len(value) > MAX_LIST_ARG:
                return args, f"Argument “{key}” has too many items."
            item_enum = (spec.get("items") or {}).get("enum")
            value = [str(v) for v in value]
            if item_enum and any(v not in item_enum for v in value):
                return args, f"Invalid value in “{key}”. Allowed: {', '.join(item_enum)}."
        if spec.get("enum") and value not in spec["enum"]:
            return args, f"Invalid value “{value}” for “{key}”. Allowed: {', '.join(spec['enum'])}."
        clean[key] = value
    return clean, None
