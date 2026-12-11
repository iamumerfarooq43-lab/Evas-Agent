"""
agent/planner.py

For complex multi-step tasks the brain delegates here.
The planner asks the LLM to break a request into ordered steps,
then returns that plan as a list of strings.
"""

from agent.llm_client import create_llm_client
from config import settings
from utils.logger import logger
from openai import OpenAI

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = create_llm_client()
    return _client


PLANNER_SYSTEM = """You are a planning assistant. When given a user task, 
break it into a numbered list of clear, atomic sub-steps. 
Return ONLY the numbered list — no intro text, no explanations."""


def plan(task: str) -> list[str]:
    """
    Decompose `task` into an ordered list of sub-steps via GPT.

    Args:
        task: The raw user request.

    Returns:
        List of step strings, e.g. ["1. Search for X", "2. Open file Y"]
    """
    logger.debug(f"[planner] Planning task: '{task}'")
    client = _get_client()

    response = client.chat.completions.create(
        model=settings.LLM_MODEL,
        messages=[
            {"role": "system", "content": PLANNER_SYSTEM},
            {"role": "user", "content": task},
        ],
        max_tokens=512,
        temperature=0.2,
    )

    raw = response.choices[0].message.content or ""
    steps = [line.strip() for line in raw.splitlines() if line.strip()]
    logger.debug(f"[planner] Steps: {steps}")
    return steps

