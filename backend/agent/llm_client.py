"""Shared OpenAI-compatible LLM client configuration."""

from openai import OpenAI

from config import settings

_shared: OpenAI | None = None


def create_llm_client() -> OpenAI:
    if settings.LLM_PROVIDER == "groq":
        return OpenAI(
            api_key=settings.LLM_API_KEY,
            base_url="https://api.groq.com/openai/v1",
            max_retries=3,
        )
    return OpenAI(api_key=settings.LLM_API_KEY, max_retries=3)


def complete(
    messages: list[dict],
    max_tokens: int | None = None,
    temperature: float | None = None,
) -> str:
    """One-shot completion used by tools (translation, summaries, cover letters)."""
    global _shared
    if _shared is None:
        _shared = create_llm_client()
    response = _shared.chat.completions.create(
        model=settings.LLM_MODEL,
        messages=messages,
        max_tokens=max_tokens or max(settings.LLM_MAX_TOKENS, 2048),
        temperature=settings.LLM_TEMPERATURE if temperature is None else temperature,
    )
    return (response.choices[0].message.content or "").strip()
