"""
utils/vector_store.py

ChromaDB vector index for notes, so they can be searched by meaning.

How it works:
  1. Each note's text is turned into an *embedding* (a list of 384 numbers) by a
     small local model (all-MiniLM-L6-v2, run through ONNX, no API key needed).
  2. Chroma stores the embedding with the note's id, text and metadata in
     DATA_DIR/chroma (SQLite + index files), so it survives restarts.
  3. A search embeds the query the same way and returns the stored notes whose
     vectors are closest (smallest cosine distance = most similar meaning).

The Markdown files in data/notes stay the source of truth; this is only an
index. If chromadb is missing or fails, callers fall back to keyword search.
"""

import threading
from pathlib import Path

from config import settings
from utils.logger import logger

_lock = threading.RLock()
_client = None
_collections: dict = {}
_failed = False

NOTES = "notes"
MEMORIES = "memories"      # long-term facts, e.g. the assistant's name
AGENT_NAME_ID = "agent_name"


def available() -> bool:
    """True when the vector DB is enabled and chromadb can be imported."""
    if not settings.VECTOR_DB_ENABLED or _failed:
        return False
    try:
        import chromadb  # noqa: F401
    except ImportError:
        return False
    return True


def _collection(name: str = NOTES):
    """Open (once) a persistent collection: 'notes' or 'memories'."""
    global _client, _failed
    with _lock:
        if name not in _collections:
            try:
                import chromadb

                if _client is None:
                    settings.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
                    _client = chromadb.PersistentClient(path=str(settings.CHROMA_DIR))
                    logger.info(f"[vector] ChromaDB ready at {settings.CHROMA_DIR}")
                # cosine distance: 0 = same meaning, 1 = unrelated, 2 = opposite
                _collections[name] = _client.get_or_create_collection(
                    name, metadata={"hnsw:space": "cosine"}
                )
            except Exception as exc:
                _failed = True
                logger.exception(f"[vector] ChromaDB unavailable: {exc}")
                raise
        return _collections[name]


def reset_cache() -> None:
    """Forget open collections (used by tests that change CHROMA_DIR)."""
    global _client, _failed
    with _lock:
        _client = None
        _collections.clear()
        _failed = False


def upsert_note(note_id: str, text: str, title: str, created: str) -> None:
    """Add or update one note. Chroma embeds `text` automatically."""
    if not available():
        return
    try:
        _collection().upsert(
            ids=[note_id],
            documents=[text],
            metadatas=[{"title": title, "created": created}],
        )
    except Exception as exc:
        logger.warning(f"[vector] Could not index note {note_id}: {exc}")


def delete_note(note_id: str) -> None:
    if not available():
        return
    try:
        _collection().delete(ids=[note_id])
    except Exception as exc:
        logger.warning(f"[vector] Could not remove note {note_id}: {exc}")


def sync_notes(paths: list[Path]) -> None:
    """Index note files missing from Chroma and drop entries whose file is gone."""
    if not available():
        return
    try:
        collection = _collection()
        indexed = set(collection.get(include=[])["ids"])
        on_disk = {p.stem: p for p in paths}
        stale = list(indexed - on_disk.keys())
        if stale:
            collection.delete(ids=stale)
        for note_id in on_disk.keys() - indexed:
            path = on_disk[note_id]
            text = path.read_text(encoding="utf-8")
            title = text.splitlines()[0].lstrip("# ").strip() if text else note_id
            upsert_note(note_id, text, title, note_id[:17])
    except Exception as exc:
        logger.warning(f"[vector] Sync failed: {exc}")


def search_notes(query: str, n: int = 5) -> list[tuple[str, float]] | None:
    """
    Return [(note_id, distance)] closest first, or None if the DB can't be used.
    Distance is cosine distance: lower means more similar.
    """
    if not available():
        return None
    try:
        collection = _collection()
        count = collection.count()
        if count == 0:
            return []
        result = collection.query(
            query_texts=[query], n_results=min(n, count), include=["distances"]
        )
        return list(zip(result["ids"][0], result["distances"][0]))
    except Exception as exc:
        logger.warning(f"[vector] Search failed: {exc}")
        return None


# ── Long-term memory (facts) ──────────────────────────────────────────────────
# Each fact is one record in the "memories" collection. Facts with a fixed id
# (like "agent_name") are overwritten when they change; others get a new id.

def set_fact(fact_id: str, text: str, kind: str, value: str = "") -> bool:
    """Save (or overwrite) one fact. Returns False if the DB can't be used."""
    if not available():
        return False
    try:
        _collection(MEMORIES).upsert(
            ids=[fact_id],
            documents=[text],
            metadatas=[{"kind": kind, "value": value or text}],
        )
        return True
    except Exception as exc:
        logger.warning(f"[vector] Could not save fact {fact_id}: {exc}")
        return False


def get_fact_value(fact_id: str) -> str | None:
    """Exact lookup by id (no vector search), e.g. the agent's name."""
    if not available():
        return None
    try:
        result = _collection(MEMORIES).get(ids=[fact_id], include=["metadatas"])
        if result["ids"]:
            return (result["metadatas"][0] or {}).get("value")
    except Exception as exc:
        logger.warning(f"[vector] Could not read fact {fact_id}: {exc}")
    return None


def delete_fact(fact_id: str) -> None:
    if not available():
        return
    try:
        _collection(MEMORIES).delete(ids=[fact_id])
    except Exception as exc:
        logger.warning(f"[vector] Could not delete fact {fact_id}: {exc}")


def search_facts(query: str, n: int = 5) -> list[tuple[str, str, float]] | None:
    """Return [(fact_id, text, distance)] closest first, or None if unavailable."""
    if not available():
        return None
    try:
        collection = _collection(MEMORIES)
        count = collection.count()
        if count == 0:
            return []
        result = collection.query(
            query_texts=[query], n_results=min(n, count), include=["documents", "distances"]
        )
        return list(zip(result["ids"][0], result["documents"][0], result["distances"][0]))
    except Exception as exc:
        logger.warning(f"[vector] Memory search failed: {exc}")
        return None


def get_agent_name() -> str | None:
    return get_fact_value(AGENT_NAME_ID)


def set_agent_name(name: str) -> bool:
    return set_fact(AGENT_NAME_ID, f"The assistant's name is {name}.", "agent_name", name)
