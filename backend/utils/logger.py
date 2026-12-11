"""
utils/logger.py

Centralised logger used by every module.
Outputs to both the terminal (rich colours) and a rotating log file.
"""

import sys
from pathlib import Path
from loguru import logger

from config.settings import LOGS_DIR

# Remove the default loguru sink
logger.remove()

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
)

# ── File sink (full debug logs, auto-rotated) ──────────────────────────────────
logger.add(
    LOGS_DIR / "agent.log",
    rotation="5 MB",
    retention="7 days",
    compression="zip",
    level="DEBUG",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{line} — {message}",
)

__all__ = ["logger"]

