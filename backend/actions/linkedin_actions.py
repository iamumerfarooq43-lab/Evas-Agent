"""
actions/linkedin_actions.py

LinkedIn: open sections (feed, jobs, messages, notifications, network,
profile), search jobs with filters, open and read a job posting, and search
people. Read-only by design: it never applies, messages, posts, or connects.

Sign in once in the agent's Chrome window; the session is remembered.
"""

import re
from urllib.parse import urlencode

from playwright.sync_api import Error as PlaywrightError, Page

from actions.browser_session import extract_links, get_page, goto, page_text
from utils.helpers import truncate
from utils.logger import logger

TAB = "linkedin"
BASE = "https://www.linkedin.com"

_SECTIONS = {
    "home": "/feed/", "feed": "/feed/", "jobs": "/jobs/",
    "messages": "/messaging/", "messaging": "/messaging/",
    "notifications": "/notifications/", "network": "/mynetwork/",
    "my network": "/mynetwork/", "profile": "/in/me/", "my profile": "/in/me/",
}
_POSTED = {
    "day": "r86400", "24h": "r86400", "today": "r86400",
    "week": "r604800", "month": "r2592000",
}
_EXPERIENCE = {
    "internship": "1", "entry": "2", "entry level": "2", "junior": "2",
    "associate": "3", "mid": "4", "senior": "4", "mid-senior": "4",
    "director": "5", "executive": "6",
}
_WORK_TYPE = {"onsite": "1", "on-site": "1", "remote": "2", "hybrid": "3"}

_JOB_CARDS_JS = """
(limit) => {
  const out = [];
  const seen = new Set();
  for (const a of document.querySelectorAll('a[href*="/jobs/view/"]')) {
    const href = a.href.split('?')[0];
    if (seen.has(href)) continue;
    const card = a.closest('li, [data-job-id], [data-occludable-job-id], .job-card-container, .base-card') || a.parentElement;
    const lines = (card ? card.innerText : a.innerText)
      .split('\\n').map(s => s.trim()).filter(Boolean)
      .filter((s, i, arr) => s !== arr[i - 1] && !s.endsWith(' with verification'));
    if (!lines.length) continue;
    seen.add(href);
    out.push({title: lines[0], details: lines.slice(1, 4).join(' · '), href});
    if (out.length >= limit) break;
  }
  return out;
}
"""
_JOB_DESCRIPTION_SELECTORS = (
    "#job-details, .jobs-description__content, .jobs-box__html-content, "
    ".show-more-less-html__markup, .description__text"
)

_last_jobs: list[dict] = []


def _needs_login(page: Page) -> bool:
    return bool(re.search(r"/(?:login|authwall|checkpoint|uas/login)", page.url))


def _login_message() -> str:
    return (
        "LinkedIn needs you to sign in. Please log in once in the LinkedIn tab "
        "of the agent's Chrome window; I'll remember the session after that."
    )


def jobs_url(args: dict) -> str:
    params = {"keywords": str(args.get("keywords") or args.get("query") or "").strip()}
    location = str(args.get("location") or "").strip()
    work_types = _values(args.get("work_type"))
    if location.lower() in {"remote", "anywhere", "worldwide", "work from home", "wfh"}:
        location, work_types = "", ["remote"]
    if location:
        params["location"] = location
    if args.get("remote") is True and not work_types:
        work_types = ["remote"]
    if codes := _codes(work_types, _WORK_TYPE):
        params["f_WT"] = codes
    posted = str(args.get("posted_within") or "").lower().strip()
    if posted in _POSTED:
        params["f_TPR"] = _POSTED[posted]
    if codes := _codes(_values(args.get("experience")), _EXPERIENCE):
        params["f_E"] = codes
    return f"{BASE}/jobs/search/?{urlencode(params)}"


def _values(value) -> list[str]:
    """'entry', 'entry, associate' or ['entry', 'associate'] → ['entry', 'associate']."""
    items = value if isinstance(value, (list, tuple)) else str(value or "").split(",")
    return [str(v).lower().strip() for v in items if str(v).strip()]


def _codes(values: list[str], table: dict[str, str]) -> str:
    """LinkedIn filter codes, comma-separated (LinkedIn accepts several, e.g. f_E=2,3)."""
    return ",".join(dict.fromkeys(table[v] for v in values if v in table))


def job_id(href: str) -> str:
    match = re.search(r"(\d{6,})/?$", href.split("?")[0])
    return match.group(1) if match else href


def fetch_jobs(args: dict, limit: int = 10) -> list[dict] | str:
    """Search LinkedIn jobs in the browser; return job dicts or an error message."""
    global _last_jobs
    page = get_page(TAB)
    goto(page, jobs_url(args))
    if _needs_login(page):
        return _login_message()
    try:
        page.wait_for_selector('a[href*="/jobs/view/"]', state="attached", timeout=15000)
    except PlaywrightError:
        return "LinkedIn didn't show any job results. Check the LinkedIn tab."
    jobs = page.evaluate(_JOB_CARDS_JS, limit)
    for job in jobs:
        job["id"] = job_id(job["href"])
    _last_jobs = jobs
    return jobs or "LinkedIn didn't show any job results. Check the LinkedIn tab."


def last_jobs() -> list[dict]:
    return _last_jobs


def job_description(href: str) -> str:
    """Open a job posting in the LinkedIn tab and return its description text."""
    page = get_page(TAB)
    goto(page, href)
    if _needs_login(page):
        return ""
    try:
        page.wait_for_selector(_JOB_DESCRIPTION_SELECTORS, timeout=10000)
        return page.locator(_JOB_DESCRIPTION_SELECTORS).first.inner_text().strip()
    except PlaywrightError:
        return page.locator("body").inner_text().strip()


def _search_jobs(page: Page, args: dict) -> str:
    keywords = str(args.get("keywords") or args.get("query") or "").strip()
    if not keywords:
        return "What kind of jobs should I search for on LinkedIn?"
    jobs = fetch_jobs(args)
    if isinstance(jobs, str):
        return jobs
    where = f" in {args['location']}" if args.get("location") else ""
    lines = "\n".join(
        f"{i}. {job['title']} — {job['details']}" for i, job in enumerate(_last_jobs, 1)
    )
    return (
        f"LinkedIn jobs for “{keywords}”{where}:\n{lines}\n\n"
        "Say “open job 2” to read the full posting."
    )


def _open_job(page: Page, index: int | None) -> str:
    if not _last_jobs:
        return "Search for jobs first, then tell me which one to open."
    number = index or 1
    if number > len(_last_jobs):
        return f"I only found {len(_last_jobs)} jobs. Pick a number from the list."
    job = _last_jobs[number - 1]
    goto(page, job["href"])
    if _needs_login(page):
        return _login_message()
    try:
        page.wait_for_selector(_JOB_DESCRIPTION_SELECTORS, timeout=10000)
        description = page.locator(_JOB_DESCRIPTION_SELECTORS).first.inner_text()
    except PlaywrightError:
        description = page.locator("body").inner_text()
    return (
        f"Job: {job['title']} — {job['details']}\nLink: {job['href']}\n\n"
        f"{truncate(description.strip(), 2500)}\n\n"
        "I won't apply automatically; review it and apply in the browser if you like."
    )


def _search_people(page: Page, query: str) -> str:
    if not query:
        return "Who should I search for on LinkedIn?"
    goto(page, f"{BASE}/search/results/people/?{urlencode({'keywords': query})}")
    if _needs_login(page):
        return _login_message()
    people = extract_links(page, 'a[href*="/in/"]', limit=8)
    people = [p for p in people if p["title"].lower() not in {"", "view my profile"}]
    if not people:
        return "No people results were found. Check the LinkedIn tab."
    lines = "\n".join(f"{i}. {p['title']}" for i, p in enumerate(people, 1))
    return f"LinkedIn people matching “{query}”:\n{lines}"


def linkedin_action(args: dict) -> str:
    """
    args:
      action: open | search_jobs | open_job | search_people | read
      section: feed | jobs | messages | notifications | network | profile (open)
      keywords, location, remote, work_type, posted_within, experience (search_jobs)
      index: job number (open_job);  query: name/title (search_people)
    """
    action = str(args.get("action") or "open").lower().strip().replace(" ", "_")
    try:
        page = get_page(TAB)

        if action in {"search_jobs", "jobs_search", "find_jobs"}:
            return _search_jobs(page, args)

        if action in {"open_job", "read_job", "job_details"}:
            try:
                index = int(args.get("index") or 1)
            except (TypeError, ValueError):
                index = 1
            return _open_job(page, index)

        if action in {"search_people", "find_people"}:
            return _search_people(page, str(args.get("query") or "").strip())

        if action == "read":
            return page_text(page, max_chars=3000)

        section = str(args.get("section") or "feed").lower().strip()
        goto(page, BASE + _SECTIONS.get(section, "/feed/"))
        if _needs_login(page):
            return _login_message()
        return f"Opened LinkedIn {section}."
    except PlaywrightError as exc:
        logger.exception(f"[linkedin] Action failed: {exc}")
        return f"LinkedIn action failed: {exc}"
