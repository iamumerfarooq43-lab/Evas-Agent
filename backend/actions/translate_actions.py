"""
actions/translate_actions.py

Translate text and speak it in a native neural voice (e.g. Urdu).
"""

from agent.llm_client import complete

LANGUAGE_CODES = {
    "english": "en", "urdu": "ur", "hindi": "hi", "arabic": "ar", "punjabi": "pa",
    "french": "fr", "spanish": "es", "german": "de", "italian": "it",
    "portuguese": "pt", "turkish": "tr", "chinese": "zh", "mandarin": "zh",
    "japanese": "ja", "korean": "ko", "russian": "ru", "bengali": "bn",
    "persian": "fa", "farsi": "fa",
}

# Text the brain should read aloud in another language after the reply.
_pending_speech: list[tuple[str, str]] = []


def pop_speech() -> list[tuple[str, str]]:
    items = list(_pending_speech)
    _pending_speech.clear()
    return items


def translate_action(args: dict) -> str:
    """args: text, target_language, roman (bool: Roman Urdu/Hindi instead of script)"""
    text = str(args.get("text") or "").strip()
    language = str(args.get("target_language") or "").strip()
    if not text or not language:
        return "Tell me what to translate and into which language."
    code = LANGUAGE_CODES.get(language.lower(), language.lower()[:2])
    style = (
        " Write it in Roman script (Latin letters)." if args.get("roman")
        else " Use the language's native script."
    )
    translation = complete([
        {
            "role": "system",
            "content": (
                f"Translate the user's text into {language}. Keep the meaning and tone natural."
                f"{style} Reply with the translation only."
            ),
        },
        {"role": "user", "content": text},
    ], max_tokens=1500, temperature=0.2)
    if translation:
        _pending_speech.append((translation, "en" if args.get("roman") else code))
    return f"Translation ({language}):\n{translation}"
