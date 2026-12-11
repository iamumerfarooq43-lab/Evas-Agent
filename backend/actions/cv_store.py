"""
actions/cv_store.py

The "active resume": a CV dropped into the web app's Jobs panel.

* save()   stores the file in DATA_DIR/cv/, reads its text and asks the LLM
           for a short profile (name, title, best job-search keywords,
           experience level, skills, location).
* The job assistant uses this CV automatically when no CV_PATH / cv_path
  is given, so "score these jobs against my CV" just works.
* remove() deletes it again.
"""

import json
import re
from datetime import datetime
from pathlib import Path

from actions.documents import extract_text
from agent.llm_client import complete
from config import settings
from utils import storage
from utils.logger import logger

ALLOWED = {".pdf", ".docx", ".txt"}
MAX_BYTES = 10_000_000
PROFILE = "cv_profile.json"
LEVELS = {"internship", "entry", "associate", "senior", "director"}

_PROMPT = (
    "Read this resume and return ONLY a JSON object with these keys:\n"
    '  "name": the person\'s name or "",\n'
    '  "title": their current or most recent job title,\n'
    '  "roles": 3 short LinkedIn job-search keywords that best fit them, best first '
    '(e.g. "Python Developer"),\n'
    '  "experience": one of "internship", "entry", "associate", "senior", "director",\n'
    '  "years": total years of work experience as a number,\n'
    '  "skills": their 8 most relevant skills,\n'
    '  "location": city/country from the resume or "".\n'
    "No markdown, no explanation."
)


def _folder() -> Path:
    folder = settings.DATA_DIR / "cv"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def get() -> dict | None:
    profile = storage.load_json(PROFILE, None)
    if profile and Path(profile.get("path", "")).is_file():
        return profile
    return None


def active_path() -> str:
    profile = get()
    return profile["path"] if profile else ""


def _load_json(raw: str) -> dict:
    """Parse the model's JSON, repairing a reply that was cut off at the end."""
    start = raw.find("{")
    if start < 0:
        return {}
    end = raw.rfind("}")
    candidates = [raw[start:end + 1]] if end > start else []
    candidates.append(raw[start:])
    for candidate in candidates:
        for suffix in ("", "}", '"}', '"]}', "]}"):
            try:
                value = json.loads(candidate + suffix)
                return value if isinstance(value, dict) else {}
            except json.JSONDecodeError:
                continue
    return {}


def _parse(raw: str) -> dict:
    data = _load_json(raw)
    roles = [str(r).strip() for r in data.get("roles") or [] if str(r).strip()][:3]
    experience = str(data.get("experience") or "").lower().strip()
    try:
        years = round(float(data.get("years") or 0), 1)
    except (TypeError, ValueError):
        years = 0
    return {
        "name": str(data.get("name") or "").strip(),
        "title": str(data.get("title") or "").strip(),
        "roles": roles or ([str(data["title"]).strip()] if data.get("title") else []),
        "experience": experience if experience in LEVELS else "",
        "years": years,
        "skills": [str(s).strip() for s in data.get("skills") or [] if str(s).strip()][:8],
        "location": str(data.get("location") or "").strip(),
    }


def _detect(text: str) -> dict:
    try:
        raw = complete(
            [{"role": "system", "content": _PROMPT}, {"role": "user", "content": text[:12000]}],
            max_tokens=1500, temperature=0,
        )
        return _parse(raw)
    except Exception as exc:                   # the CV is still usable without details
        logger.warning(f"[cv] Profile detection failed: {exc}")
        return _parse("")


def redetect() -> dict | None:
    """Fill in missing details for the stored resume (e.g. an earlier failed detection)."""
    profile = get()
    if not profile or profile.get("roles"):
        return profile
    profile.update(_detect(extract_text(Path(profile["path"]))))
    storage.save_json(PROFILE, profile)
    return profile


def save(filename: str, data: bytes) -> dict:
    """Store an uploaded resume and detect its profile. Raises ValueError for bad files."""
    name = Path(filename or "resume").name
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED:
        raise ValueError("Please drop a PDF, Word (.docx) or .txt resume.")
    if not data or len(data) > MAX_BYTES:
        raise ValueError("The file is empty or larger than 10 MB.")

    remove()                                   # only one active resume
    path = _folder() / f"resume{suffix}"
    path.write_bytes(data)
    try:
        text = extract_text(path)
    except Exception as exc:
        path.unlink(missing_ok=True)
        raise ValueError(f"I couldn't read that file: {exc}")
    if len(text.strip()) < 50:
        path.unlink(missing_ok=True)
        raise ValueError("I couldn't find text in this resume (is it a scanned image?).")

    details = _detect(text)

    profile = {"file": name, "path": str(path), "size": len(data),
               "uploaded": datetime.now().astimezone().isoformat(timespec="seconds"), **details}
    storage.save_json(PROFILE, profile)
    logger.info(f"[cv] Active resume: {name} → roles {details['roles']}")
    return profile


def remove() -> bool:
    removed = False
    for old in _folder().glob("resume.*"):
        old.unlink(missing_ok=True)
        removed = True
    if storage.load_json(PROFILE, None) is not None:
        storage.save_json(PROFILE, None)
        removed = True
    return removed
