"""
utils/helpers.py

Shared utility functions used across the project.
"""

import re
import time
import functools
from typing import Callable, Any

from utils.logger import logger


# ── Text Cleaning ──────────────────────────────────────────────────────────────

def clean_text(text: str) -> str:
    """Strip extra whitespace and normalize a transcribed string."""
    text = text.strip()
    text = re.sub(r"\s+", " ", text)
    return text


def truncate(text: str, max_chars: int = 500) -> str:
    """Truncate long text for display purposes."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + " …"


# ── Retry Decorator ───────────────────────────────────────────────────────────

def retry(times: int = 3, delay: float = 1.0, exceptions: tuple = (Exception,)):
    """
    Decorator to retry a function up to `times` attempts on failure.

    Usage:
        @retry(times=3, delay=2.0)
        def fragile_call(): ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            last_exc = None
            for attempt in range(1, times + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:
                    last_exc = exc
                    logger.warning(
                        f"[retry] {func.__name__} attempt {attempt}/{times} failed: {exc}"
                    )
                    if attempt < times:
                        time.sleep(delay)
            raise last_exc  # type: ignore
        return wrapper
    return decorator


# ── Formatting ────────────────────────────────────────────────────────────────

def format_list(items: list[str], bullet: str = "•") -> str:
    """Format a list of strings into a bulleted multiline string."""
    if not items:
        return "  (none)"
    return "\n".join(f"  {bullet} {item}" for item in items)

