"""
examples/chroma_demo.py

A standalone walk-through of how ChromaDB stores and searches vectors.
It uses a throw-away in-memory database, so your real notes are untouched.

Run:  python examples/chroma_demo.py
"""

import chromadb
from chromadb.utils import embedding_functions

# 1. The embedding model: turns text into a vector (384 numbers). Runs locally.
embed = embedding_functions.DefaultEmbeddingFunction()   # all-MiniLM-L6-v2 (ONNX)
vector = embed(["Budget for March: rent and groceries"])[0]
print(f"An embedding has {len(vector)} numbers. First five: {[round(float(x), 3) for x in vector[:5]]}\n")

# 2. A database + collection (like a table). Use PersistentClient(path=...) to save to disk.
client = chromadb.EphemeralClient()
notes = client.get_or_create_collection("demo_notes", metadata={"hnsw:space": "cosine"})

# 3. Store records: id + text (Chroma embeds it for you) + optional metadata.
notes.add(
    ids=["budget", "dentist", "python"],
    documents=[
        "Budget for March: rent 50k and groceries 20k",
        "Call the dentist on Friday to book a check-up",
        "Learn Python decorators and list comprehensions",
    ],
    metadatas=[{"topic": "finance"}, {"topic": "health"}, {"topic": "study"}],
)

# 4. Search by meaning. None of these queries share words with the matching note.
for query in ["how much money do I spend", "teeth appointment", "coding practice"]:
    result = notes.query(query_texts=[query], n_results=3, include=["distances"])
    ranked = ", ".join(
        f"{note_id} ({distance:.2f})" for note_id, distance in zip(result["ids"][0], result["distances"][0])
    )
    print(f"'{query}' -> {ranked}")

# 5. Filter by metadata while searching.
result = notes.query(query_texts=["anything"], n_results=1, where={"topic": "health"})
print(f"\nOnly health notes: {result['documents'][0]}")
print("\nLower distance = closer meaning (0 = identical, ~1 = unrelated).")
