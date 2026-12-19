"""
actions/confirmation.py

Spoken (or typed) confirmation for actions with side effects, such as sending
an email or submitting a form.

An action calls ``request()`` instead of acting immediately. The brain checks
``handle_reply()`` with the user's *next* words before asking the LLM, so only
the user's own "yes" — never the model's output or text from a web page — can
trigger the action.
"""

import re
from dataclasses import dataclass
from typing import Callable

from utils.guardrails import RateLimiter, audit
from utils.logger import logger


@dataclass
class PendingAction:
    prompt: str                       # short question spoken to the user
    execute: Callable[[], str]        # runs the action, returns a result message
    on_cancel: Callable[[], str] | None = None


_pending: PendingAction | None = None

_AFFIRMATIVE = re.compile(
    r"(?:(?:yes|yeah|yep|yup|sure|ok|okay|confirm|confirmed|correct|"
    r"go ahead|do it|send it|send|submit it|submit|please|proceed|"
    r"that's right|thats right|it|now)\s*)+"
)
# Words that only soften a reply: "please", "it" or "now" alone is not a yes.
_FILLER = {"please", "it", "now"}

# At most this many confirmed actions (emails, deletes, commands…) per hour,
# so a runaway loop can't e.g. send hundreds of emails.
_confirmed_limit = RateLimiter(limit=20, window=3600)
_NEGATIVE = re.compile(
    r"(?:no|nope|cancel|stop|abort|don't|dont|do not|never ?mind|wait|discard)\b"
)


def _normalise(text: str) -> str:
    text = re.sub(r"[^\w\s']", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def request(
    prompt: str,
    execute: Callable[[], str],
    on_cancel: Callable[[], str] | None = None,
) -> str:
    """Register an action that runs only after the user confirms it."""
    global _pending
    _pending = PendingAction(prompt=prompt, execute=execute, on_cancel=on_cancel)
    logger.info(f"[confirmation] Awaiting confirmation: {prompt}")
    audit("confirmation.requested", prompt=prompt)
    return f"{prompt} Say “yes” to confirm, or “cancel”."


def has_pending() -> bool:
    return _pending is not None


def pending_prompt() -> str:
    return _pending.prompt if _pending else ""


def clear() -> None:
    global _pending
    _pending = None


def handle_reply(user_input: str) -> str | None:
    """
    Resolve a pending action from the user's reply.

    Returns the action/cancel message when the reply confirmed or cancelled
    it, or None when there is nothing pending or the reply was about
    something else (the stale pending action is then dropped for safety).
    """
    global _pending
    if _pending is None:
        return None

    pending, text = _pending, _normalise(user_input)

    if _NEGATIVE.match(text):
        _pending = None
        logger.info("[confirmation] Cancelled by user.")
        audit("confirmation.cancelled", prompt=pending.prompt)
        if pending.on_cancel:
            return pending.on_cancel()
        return "Okay, cancelled. Nothing was changed."

    if is_affirmative(text):
        _pending = None
        logger.info("[confirmation] Confirmed by user.")
        if not _confirmed_limit.allow():
            audit("confirmation.rate_limited", prompt=pending.prompt)
            return "I've already done a lot of confirmed actions this hour, so I stopped for safety. Please try later."
        audit("confirmation.confirmed", prompt=pending.prompt)
        try:
            result = pending.execute()
        except Exception as exc:
            logger.exception(f"[confirmation] Confirmed action failed: {exc}")
            audit("confirmation.failed", prompt=pending.prompt, error=exc)
            return f"Sorry, that failed: {exc}"
        audit("confirmation.done", prompt=pending.prompt, result=result)
        return result

    # Any other request: drop the pending action so a later "yes" can't fire it.
    _pending = None
    logger.info("[confirmation] Unrelated reply; pending action dropped.")
    audit("confirmation.dropped", prompt=pending.prompt)
    return None


def is_affirmative(text: str) -> bool:
    """A clear yes: only confirm-words, and not just filler like "please"."""
    text = _normalise(text)
    return bool(text and _AFFIRMATIVE.fullmatch(text) and set(text.split()) - _FILLER)
