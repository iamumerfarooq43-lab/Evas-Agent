"""
actions/jobs_assistant.py

Job assistant on top of LinkedIn, Indeed and Rozee.pk (see actions/job_sites.py):
  * score  — search the chosen platforms and rank jobs against your CV (match %, strengths, gaps)
  * cover_letter — draft a tailored cover letter, saved as .docx
  * job alerts — saved searches checked periodically; new postings are announced

It never applies to jobs; you review and apply yourself.
"""

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from actions import job_sites, linkedin_actions
from actions.documents import load_document
from agent.llm_client import complete
from config import settings
from utils import storage
from utils.helpers import truncate
from utils.logger import logger

ALERTS = "job_alerts.json"
_scored: list[dict] = []


def _cv_text(cv_path: str = "") -> str:
    from actions import cv_store

    # Order: a file named in the request → the resume dropped in the app → CV_PATH.
    name = cv_path or cv_store.active_path() or settings.CV_PATH
    if not name:
        raise FileNotFoundError(
            "I need your CV. Drop it in the Jobs panel, tell me its file name, or set CV_PATH in .env."
        )
    _path, text = load_document(name)
    if not text.strip():
        raise ValueError("Your CV has no extractable text (is it a scanned image?).")
    return text


_search_notes: list[str] = []      # platforms that failed in the last search (shown under the results)


def _jobs_for(args: dict, count: int) -> list[dict] | str:
    """One search per platform × location, mixed round-robin so every platform shows up."""
    global _search_notes
    if not args.get("keywords"):
        jobs = linkedin_actions.last_jobs()
        return jobs[:count] if jobs else "Search for jobs first, or tell me what jobs to look for."

    platforms = job_sites.normalize_platforms(args.get("platforms")) or job_sites.DEFAULT_PLATFORMS
    locations = [str(l).strip() for l in args.get("locations") or [] if str(l).strip()][:4] \
        or [str(args.get("location") or "").strip()]
    searches = [(p, loc) for p in platforms for loc in locations]
    per = max(2, -(-count // len(searches)))
    total = count if len(searches) == 1 else max(count, min(8, 2 * len(searches)))

    results, errors = [], []
    for platform, location in searches:
        found = job_sites.fetch_jobs(platform, {**args, "location": location}, limit=per)
        if isinstance(found, str):
            errors.append(found)
        else:
            results.append(found)

    merged: dict[str, dict] = {}
    for rank in range(per):                                # round-robin across the searches
        for found in results:
            if rank < len(found):
                merged.setdefault(found[rank].get("id") or found[rank]["href"], found[rank])
    jobs = list(merged.values())[:total]
    _search_notes = list(dict.fromkeys(errors)) if jobs else []
    linkedin_actions._last_jobs = jobs                     # so "open job 2" works afterwards
    if jobs:
        return jobs
    return "\n".join(dict.fromkeys(errors)) or "I didn't find any jobs for that search."


def _parse_json_list(raw: str) -> list[dict]:
    match = re.search(r"\[.*\]", raw, flags=re.DOTALL)
    if not match:
        return []
    try:
        value = json.loads(match.group(0))
        return value if isinstance(value, list) else []
    except json.JSONDecodeError:
        return []


def _score(args: dict) -> str:
    global _scored
    try:
        cv = _cv_text(str(args.get("cv_path") or ""))
    except (FileNotFoundError, ValueError) as exc:
        return str(exc)
    count = max(1, min(int(args.get("count") or 5), 10))
    jobs = _jobs_for(args, count)
    if isinstance(jobs, str):
        return jobs

    for job in jobs:
        if not job.get("description"):
            job["description"] = truncate(job_sites.job_description(job), 1800)

    listing = "\n\n".join(
        f"JOB {i}: {job['title']} — {job['details']}\n{job['description']}"
        for i, job in enumerate(jobs, 1)
    )
    raw = complete([
        {
            "role": "system",
            "content": (
                "You are a career coach. Score how well the candidate's CV fits each job "
                "(0-100, be realistic). Return ONLY a JSON array of objects: "
                '{"job": <number>, "score": <0-100>, "strengths": "<short>", "gaps": "<short>"}.'
            ),
        },
        {"role": "user", "content": f"CANDIDATE CV:\n{truncate(cv, 6000)}\n\nJOBS:\n{listing}"},
    ], max_tokens=3000, temperature=0.1)

    scores = {int(s.get("job", 0)): s for s in _parse_json_list(raw) if str(s.get("job", "")).isdigit()}
    _scored = []
    for i, job in enumerate(jobs, 1):
        result = scores.get(i, {})
        _scored.append({**job, "score": int(result.get("score", 0) or 0),
                        "strengths": result.get("strengths", ""), "gaps": result.get("gaps", "")})
    _scored.sort(key=lambda j: -j["score"])
    if not scores:
        return "I couldn't score the jobs this time. Please try again."

    lines = [
        f"{i}. {j['score']}% — {j['title']} — {j['details']}\n"
        f"   ✔ {j['strengths']}\n   ✘ {j['gaps']}"
        for i, j in enumerate(_scored, 1)
    ]
    notes = "".join(f"\nNote: {n}" for n in _search_notes)
    return (
        "Jobs ranked by fit with your CV:\n\n" + "\n".join(lines) + "\n" + notes
        + "\n\nSay “write a cover letter for job 1” to draft one. I never apply automatically."
    )


def _cover_letter(args: dict) -> str:
    try:
        cv = _cv_text(str(args.get("cv_path") or ""))
    except (FileNotFoundError, ValueError) as exc:
        return str(exc)
    jobs = _scored or linkedin_actions.last_jobs()
    try:
        index = int(args.get("index") or 1)
    except (TypeError, ValueError):
        index = 1
    if not jobs or not 1 <= index <= len(jobs):
        return "Search or score jobs first, then tell me which job number."
    job = jobs[index - 1]
    description = job.get("description") or truncate(job_sites.job_description(job), 2500)
    notes = str(args.get("notes") or "").strip()
    letter = complete([
        {
            "role": "system",
            "content": (
                "Write a concise, specific, professional cover letter (250-350 words) for this job, "
                "using only facts from the candidate's CV — never invent experience. "
                f"Sign it as {settings.ASSISTANT_NAME}. Output the letter text only."
            ),
        },
        {
            "role": "user",
            "content": (
                f"JOB: {job['title']} — {job['details']}\n{description}\n\n"
                f"CV:\n{truncate(cv, 6000)}\n\nExtra instructions: {notes or 'none'}"
            ),
        },
    ], max_tokens=2000, temperature=0.4)

    folder = settings.OUTPUT_DIR / "cover_letters"
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^\w-]+", "_", f"{job['title']}_{job['details'].split(' · ')[0]}")[:70]
    path = folder / f"{datetime.now():%Y%m%d}_{slug}.docx"
    try:
        import docx

        document = docx.Document()
        for paragraph in letter.split("\n"):
            document.add_paragraph(paragraph)
        document.save(str(path))
    except Exception as exc:
        logger.warning(f"[jobs] Could not save .docx ({exc}); saving .txt")
        path = path.with_suffix(".txt")
        path.write_text(letter, encoding="utf-8")
    return (
        f"Cover letter for {job['title']} saved to {path}\n"
        f"Job link: {job['href']}\n\n{letter}"
    )


# ── Job alerts ────────────────────────────────────────────────────────────────

def _alert_args(alert: dict) -> dict:
    return {k: alert.get(k) for k in ("keywords", "location", "work_type", "posted_within", "experience")}


def _add_alert(args: dict) -> str:
    keywords = str(args.get("keywords") or "").strip()
    if not keywords:
        return "What jobs should I watch for?"
    alert = {
        "keywords": keywords,
        "location": str(args.get("location") or ""),
        "work_type": str(args.get("work_type") or ""),
        "posted_within": str(args.get("posted_within") or "day"),
        "experience": str(args.get("experience") or ""),
        "seen": [],
        "last_checked": None,
    }
    # Mark current postings as seen so only NEW ones are announced.
    jobs = linkedin_actions.fetch_jobs(_alert_args(alert), limit=15)
    if isinstance(jobs, list):
        alert["seen"] = [j["id"] for j in jobs]
        alert["last_checked"] = datetime.now().isoformat()

    def mutate(items: list[dict]) -> int:
        alert["id"] = storage.next_id(items)
        items.append(alert)
        return alert["id"]

    new_id = storage.update_json(ALERTS, [], mutate)
    where = f" in {alert['location']}" if alert["location"] else ""
    return (
        f"Job alert #{new_id} saved for “{keywords}”{where}. I'll check every "
        f"{settings.JOB_ALERT_INTERVAL_MINUTES} minutes while I'm running and tell you about new postings."
    )


def _list_alerts() -> str:
    alerts = storage.load_json(ALERTS, [])
    if not alerts:
        return "You have no job alerts."
    return "Your job alerts:\n" + "\n".join(
        f"#{a['id']} {a['keywords']}" + (f" in {a['location']}" if a.get("location") else "")
        + (f" ({a['work_type']})" if a.get("work_type") else "")
        for a in alerts
    )


def _remove_alert(args: dict) -> str:
    target = str(args.get("id") or args.get("keywords") or "").strip().lower()

    def mutate(items: list[dict]) -> dict | None:
        for item in items:
            if str(item["id"]) == target or (target and target in item["keywords"].lower()):
                items.remove(item)
                return item
        return None

    removed = storage.update_json(ALERTS, [], mutate)
    return f"Removed the alert for {removed['keywords']}." if removed else "I couldn't find that alert."


def alerts_due() -> bool:
    interval = timedelta(minutes=settings.JOB_ALERT_INTERVAL_MINUTES)
    for alert in storage.load_json(ALERTS, []):
        last = alert.get("last_checked")
        if not last or datetime.now() - datetime.fromisoformat(last) >= interval:
            return True
    return False


def check_alerts(force: bool = False) -> list[str]:
    """Check due alerts in the browser (main thread). Returns announcements."""
    interval = timedelta(minutes=settings.JOB_ALERT_INTERVAL_MINUTES)
    announcements: list[str] = []
    alerts = storage.load_json(ALERTS, [])
    for alert in alerts:
        last = alert.get("last_checked")
        if not force and last and datetime.now() - datetime.fromisoformat(last) < interval:
            continue
        jobs = linkedin_actions.fetch_jobs(_alert_args(alert), limit=15)
        alert["last_checked"] = datetime.now().isoformat()
        if not isinstance(jobs, list):
            continue
        new = [j for j in jobs if j["id"] not in alert["seen"]]
        alert["seen"] = (alert["seen"] + [j["id"] for j in new])[-300:]
        if new:
            top = "; ".join(f"{j['title']} — {j['details'].split(' · ')[0]}" for j in new[:3])
            announcements.append(
                f"New job alert: {len(new)} new “{alert['keywords']}” posting"
                f"{'s' if len(new) > 1 else ''} on LinkedIn. {top}."
            )

    def mutate(items: list[dict]) -> None:
        updated = {a["id"]: a for a in alerts}
        for i, item in enumerate(items):
            if item["id"] in updated:
                items[i] = updated[item["id"]]

    storage.update_json(ALERTS, [], mutate)
    return announcements


def jobs_assistant_action(args: dict) -> str:
    """
    args:
      action: score | cover_letter | add_alert | list_alerts | remove_alert | check_alerts
      keywords, location(s), work_type, posted_within, experience (search / alert)
      platforms: any of linkedin, indeed, rozee (score; default linkedin)
      count (score), index (cover_letter), cv_path, notes, id (remove_alert)
    """
    action = str(args.get("action") or "score").lower().strip()
    try:
        if action in {"score", "rank", "match"}:
            return _score(args)
        if action in {"cover_letter", "letter"}:
            return _cover_letter(args)
        if action in {"add_alert", "alert", "watch"}:
            return _add_alert(args)
        if action == "list_alerts":
            return _list_alerts()
        if action in {"remove_alert", "delete_alert"}:
            return _remove_alert(args)
        if action == "check_alerts":
            found = check_alerts(force=True)
            return "\n".join(found) if found else "No new jobs for your alerts right now."
        return f"I don't know the job assistant action “{action}”."
    except Exception as exc:
        logger.exception(f"[jobs] Action failed: {exc}")
        return f"Job assistant failed: {exc}"
