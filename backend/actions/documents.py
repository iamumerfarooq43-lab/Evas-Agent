"""
actions/documents.py

Read PDF, Word (.docx), and text files so the agent can summarise them or
answer questions about them. Long documents are condensed chunk by chunk.
"""

from pathlib import Path

from actions.file_actions import find_file
from agent.llm_client import complete
from utils.logger import logger

DIRECT_LIMIT = 12000      # characters passed straight to the model
CHUNK_SIZE = 8000
TEXT_SUFFIXES = {".txt", ".md", ".csv", ".json", ".log", ".py", ".html", ".xml"}


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        return "\n\n".join((page.extract_text() or "") for page in reader.pages)
    if suffix == ".docx":
        import docx

        document = docx.Document(str(path))
        parts = [p.text for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text.strip() for cell in row.cells))
        return "\n".join(parts)
    if suffix in TEXT_SUFFIXES:
        return path.read_text(encoding="utf-8", errors="replace")
    raise ValueError(f"I can read PDF, Word (.docx) and text files, not {suffix or 'this'} files.")


def load_document(name: str) -> tuple[Path, str]:
    path = find_file(name)
    if path is None or not path.is_file():
        raise FileNotFoundError(f"I couldn't find the file “{name}”.")
    return path, extract_text(path)


def _condense(text: str, question: str) -> str:
    focus = (
        f"Keep everything relevant to this question: {question}"
        if question else "Keep the key points, facts, numbers, names, and dates."
    )
    chunks = [text[i:i + CHUNK_SIZE] for i in range(0, len(text), CHUNK_SIZE)][:12]
    notes = []
    for number, chunk in enumerate(chunks, 1):
        notes.append(f"[Part {number}]\n" + complete([
            {"role": "system", "content": f"Condense this document excerpt into concise bullet notes. {focus}"},
            {"role": "user", "content": chunk},
        ], max_tokens=1500))
    return "\n\n".join(notes)


def document_action(args: dict) -> str:
    """args: path (file path or name), question (optional)"""
    name = str(args.get("path") or "").strip()
    question = str(args.get("question") or "").strip()
    if not name:
        return "Which document should I read?"
    try:
        path, text = load_document(name)
    except (FileNotFoundError, ValueError) as exc:
        return str(exc)
    except Exception as exc:
        logger.exception(f"[documents] Could not read {name}: {exc}")
        return f"I couldn't read that file: {exc}"

    text = text.strip()
    if not text:
        return f"“{path.name}” has no extractable text (it may be a scanned image)."
    header = f"Document: {path}\nLength: {len(text):,} characters\n\n"
    if len(text) <= DIRECT_LIMIT:
        return header + text
    return header + "Condensed notes from the full document:\n\n" + _condense(text, question)
