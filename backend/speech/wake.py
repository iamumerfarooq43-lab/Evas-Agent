"""
speech/wake.py

Wake-phrase detection on transcribed speech ("Hey Agent, play some music").

Using the transcript (instead of a separate wake-word model) lets you choose
any phrase in WAKE_WORDS, tolerates Whisper's small spelling variations
("hey agents", "Hey, Agent."), and accepts the command in the same breath.
"""

import re
from difflib import SequenceMatcher

from config import settings

_SLEEP_RE = re.compile(
    r"^(?:please\s+)?(?:go to sleep|sleep|stop listening|that's all|thats all|"
    r"that is all|nothing else|never mind|nevermind)[.!]*$",
    re.IGNORECASE,
)
MATCH_RATIO = 0.75


def _norm(token: str) -> str:
    return re.sub(r"[^\w']", "", token.lower())


ALIAS_RATIO = 0.85      # aliases are already mis-hearings: require a close match


def _score(spoken: list[str], phrase: str) -> float:
    spaced = SequenceMatcher(None, " ".join(spoken), phrase).ratio()
    # Also compare without spaces: "hey a gent" / "heyagent" vs "hey agent".
    joined, target = "".join(spoken), phrase.replace(" ", "")
    unspaced = SequenceMatcher(None, joined, target).ratio() if len(target) >= 6 else 0.0
    return max(spaced, unspaced)


def match_wake_phrase(text: str, phrases: list[str] | None = None) -> tuple[bool, str]:
    """
    Return (matched, remainder) when `text` starts with a wake phrase.

    Wake phrases are WAKE_WORDS plus WAKE_ALIASES (common mis-hearings such
    as "hey adrian", matched more strictly). One leading filler word is
    allowed ("okay hey agent …", "um agent …"). The best-scoring candidate
    wins, so "hey agent play music" keeps "play music" as the command.
    """
    if phrases is None:
        candidates = [(p, MATCH_RATIO) for p in settings.WAKE_WORDS]
        candidates += [(p, ALIAS_RATIO) for p in settings.WAKE_ALIASES]
    else:
        candidates = [(p, MATCH_RATIO) for p in phrases]
    tokens = [(tok, _norm(tok)) for tok in text.split()]
    tokens = [(orig, norm) for orig, norm in tokens if norm]
    if not tokens:
        return False, ""

    best: tuple[float, int, int] | None = None   # (score, -consumed, consumed)
    for phrase, threshold in candidates:
        size = len(phrase.split())
        for skip in (0, 1):
            head = tokens[skip: skip + size]
            if len(head) < size:
                continue
            score = _score([norm for _, norm in head], phrase)
            if score < threshold:
                continue
            # Prefer higher score, then fewer leading filler words.
            key = (score - 0.01 * skip, -(skip + size), skip + size)
            if best is None or key[:2] > best[:2]:
                best = key
    if best is None:
        return False, ""
    remainder = " ".join(orig for orig, _ in tokens[best[2]:])
    return True, remainder.strip(" ,.!?;:")


def wake_hint() -> str:
    """Phrase used to bias speech recognition while the agent is asleep."""
    return settings.WAKE_WORDS[0].title() if settings.WAKE_WORDS else ""


def is_sleep_command(text: str) -> bool:
    return bool(_SLEEP_RE.match(text.strip()))
