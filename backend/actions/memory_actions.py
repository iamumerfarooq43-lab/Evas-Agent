"""
actions/memory_actions.py

Long-term memory stored in ChromaDB ("memories" collection), so it survives
restarts:
  * the assistant's own name ("your name is Merry")
  * facts the user asks it to remember ("remember my manager is Sara")

The name is also put into the system prompt on every request (brain.py), so
"what's your name?" is always answered correctly.
"""

import re
import uuid

from actions import confirmation
from utils import vector_store

MAX_FACT_DISTANCE = 0.8


def _clean_name(name: str) -> str:
    name = re.sub(r"[^\w\s'-]", "", name).strip()
    return " ".join(word[:1].upper() + word[1:] for word in name.split())[:40]


def memory_action(args: dict) -> str:
    """args: action set_name|get_name|remember|recall|forget, name, text, query, id"""
    action = str(args.get("action") or "recall").lower()

    if not vector_store.available():
        return "Long-term memory is off (ChromaDB is not installed or VECTOR_DB_ENABLED=false)."

    if action == "set_name":
        name = _clean_name(str(args.get("name") or args.get("text") or ""))
        if not name:
            return "What name would you like to give me?"
        if not vector_store.set_agent_name(name):
            return "I couldn't save my new name to memory."
        return f"Saved. My name is now {name}, and I'll remember it."

    if action == "get_name":
        name = vector_store.get_agent_name()
        return f"My name is {name}." if name else "I don't have a name yet. You can give me one."

    if action == "remember":
        text = str(args.get("text") or "").strip()
        if not text:
            return "What should I remember?"
        fact_id = f"fact_{uuid.uuid4().hex[:10]}"
        if not vector_store.set_fact(fact_id, text, "fact", text):
            return "I couldn't save that to memory."
        return f"I'll remember that: {text}"

    if action in {"recall", "search"}:
        query = str(args.get("query") or args.get("text") or "").strip() or "about the user"
        results = vector_store.search_facts(query) or []
        lines = [
            f"- {text} (id {fact_id})"
            for fact_id, text, distance in results
            if distance <= MAX_FACT_DISTANCE
        ]
        if not lines:
            return f"I don't have anything in memory about “{query}”."
        return "From memory:\n" + "\n".join(lines)

    if action in {"forget", "delete"}:
        fact_id = str(args.get("id") or "").strip()
        if not fact_id:
            query = str(args.get("query") or args.get("text") or "").strip()
            best = (vector_store.search_facts(query, n=1) or []) if query else []
            if not best or best[0][2] > MAX_FACT_DISTANCE:
                return "I couldn't find that in memory."
            fact_id, text, _ = best[0]
        else:
            text = fact_id

        def forget() -> str:
            vector_store.delete_fact(fact_id)
            return f"Forgotten: {text}"

        return confirmation.request(f"Forget “{text}” from my memory?", execute=forget)

    return f"Unknown memory action “{action}”."
