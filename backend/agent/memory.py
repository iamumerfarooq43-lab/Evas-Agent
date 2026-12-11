"""
agent/memory.py

Simple conversation memory that keeps the last N turns.
Provides the message list that the LLM receives on each call.
"""

from dataclasses import dataclass, field
from typing import Literal

from utils.logger import logger


Role = Literal["system", "user", "assistant"]


@dataclass
class Message:
    role: Role
    content: str


class ConversationMemory:
    """
    Stores the conversation history as a list of messages.

    Args:
        system_prompt: The system instruction given to the LLM.
        max_turns:     Keep only the last N user+assistant pairs
                       (plus the system message) to stay within token limits.
    """

    def __init__(self, system_prompt: str, max_turns: int = 10) -> None:
        self._system = Message(role="system", content=system_prompt)
        self._history: list[Message] = []
        self._max_turns = max_turns

    # ── Mutation ──────────────────────────────────────────────────────────────

    def add_user(self, text: str) -> None:
        """Append a user message."""
        self._history.append(Message(role="user", content=text))
        self._trim()

    def add_assistant(self, text: str) -> None:
        """Append an assistant message."""
        self._history.append(Message(role="assistant", content=text))

    def clear(self) -> None:
        """Reset conversation (keeps system prompt)."""
        self._history.clear()
        logger.info("[memory] Conversation cleared.")

    # ── Retrieval ─────────────────────────────────────────────────────────────

    def as_messages(self) -> list[dict]:
        """Return messages in the OpenAI chat format."""
        msgs = [{"role": self._system.role, "content": self._system.content}]
        msgs += [{"role": m.role, "content": m.content} for m in self._history]
        return msgs

    def history(self) -> list[dict]:
        """Return user/assistant turns (no system message) in chat format."""
        return [{"role": m.role, "content": m.content} for m in self._history]

    def __len__(self) -> int:
        return len(self._history)

    # ── Internal ──────────────────────────────────────────────────────────────

    def _trim(self) -> None:
        """Keep only the last max_turns × 2 messages (user+assistant pairs)."""
        cap = self._max_turns * 2
        if len(self._history) > cap:
            self._history = self._history[-cap:]

