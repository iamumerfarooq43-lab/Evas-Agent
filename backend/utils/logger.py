"""
utils/logger.py

Centralised logger used by every module.
Outputs to the terminal (rich colours), a rotating log file, and a separate
audit log (logs/audit.log) for actions that change something.
Anything that looks like an API key or token is replaced with *** everywhere.
"""

import sys
from pathlib import Path
from loguru import logger

from config.settings import LOGS_DIR
from utils.guardrails import redact_secrets

# Remove the default loguru sink
logger.remove()


def _redact(record) -> None:
    record["message"] = redact_secrets(record["message"])


logger.configure(patcher=_redact)


def _not_audit(record) -> bool:
    return not record["extra"].get("audit")


# ── Terminal sink (coloured, human-readable) ───────────────────────────────────
logger.add(
    sys.stderr,
    format=(
        "<green>{time:HH:mm:ss}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{line}</cyan> — "
        "<level>{message}</level>"
    ),
    level="INFO",
    colorize=True,
    filter=_not_audit,
)

# ── File sink (full debug logs, auto-rotated) ──────────────────────────────────
logger.add(
    LOGS_DIR / "agent.log",
    rotation="5 MB",
    retention="7 days",
    compression="zip",
    level="DEBUG",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{line} — {message}",
    filter=_not_audit,
)

# ── Audit sink: who did what, kept longer ──────────────────────────────────────
logger.add(
    LOGS_DIR / "audit.log",
    rotation="5 MB",
    retention="90 days",
    level="INFO",
    format="{time:YYYY-MM-DD HH:mm:ss} | {message}",
    filter=lambda record: bool(record["extra"].get("audit")),
)

__all__ = ["logger"]
