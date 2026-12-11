"""
actions/job_sites.py

Job search across several platforms, all in the agent's Chrome window:

  * linkedin — actions/linkedin_actions.py (needs a LinkedIn sign-in)
  * indeed   — Indeed (pk.indeed.com, or the country site for the location)
  * rozee    — ROZEE.PK (Pakistan only)

Every job is a dict: {id, title, details, href, source}. `details` reads like
"Company · City · Rozee.pk" so the platform shows in every list.
Read-only: it never applies to jobs.
"""

import re
from datetime import date, datetime, timedelta
from urllib.parse import quote, urlencode

from playwright.sync_api import Error as PlaywrightError

from actions import linkedin_actions
from actions.browser_session import get_page, goto
from utils.logger import logger

PLATFORMS = {"linkedin": "LinkedIn", "indeed": "Indeed", "rozee": "Rozee.pk"}
DEFAULT_PLATFORMS = ["linkedin"]

_REMOTE = {"remote", "anywhere", "worldwide", "work from home", "wfh"}
_DAYS = {"day": 1, "24h": 1, "today": 1, "week": 7, "month": 30}

# Indeed has one site per country; Pakistan is the default.
_INDEED_SITES = {
    "united arab emirates": ("ae", ""), "uae": ("ae", ""), "dubai": ("ae", "Dubai"), "abu dhabi": ("ae", "Abu Dhabi"),
    "saudi arabia": ("sa", ""), "riyadh": ("sa", "Riyadh"), "jeddah": ("sa", "Jeddah"),
    "qatar": ("qa", ""), "doha": ("qa", "Doha"),
    "united kingdom": ("uk", ""), "uk": ("uk", ""), "london": ("uk", "London"),
    "germany": ("de", ""), "berlin": ("de", "Berlin"),
    "united states": ("www", ""), "usa": ("www", ""), "us": ("www", ""),
    "canada": ("ca", ""), "toronto": ("ca", "Toronto"),
    "australia": ("au", ""), "sydney": ("au", "Sydney"),
    "pakistan": ("pk", ""),
}
_INDEED_FROMAGE = {"day": "1", "24h": "1", "today": "1", "week": "7", "month": "14"}

# ROZEE.PK city filter ids (from its search facets); other cities are matched by name.
_ROZEE_CITIES = {"lahore": "1185", "islamabad": "1180", "karachi": "1184", "rawalpindi": "1190", "faisalabad": "1181"}


def normalize_platforms(value) -> list[str]:
    """'indeed, rozee.pk' or ['LinkedIn', 'Rozee'] → ['indeed', 'rozee'] (known platforms only)."""
    items = value if isinstance(value, (list, tuple)) else str(value or "").split(",")
    out = []
    for item in items:
        key = re.sub(r"[^a-z]", "", str(item).lower()).removesuffix("pk")
        if key in PLATFORMS and key not in out:
            out.append(key)
    return out


def _location_and_remote(args: dict) -> tuple[str, bool]:
    location = str(args.get("location") or "").strip()
    work = args.get("work_type") or []
    work = [str(w).lower() for w in (work if isinstance(work, (list, tuple)) else [work])]
    if location.lower() in _REMOTE:
        return "", True
    return location, "remote" in work or args.get("remote") is True


def _details(*parts: str) -> str:
    return " · ".join(p.strip() for p in parts if p and p.strip())


# ── Indeed ────────────────────────────────────────────────────────────────────

_INDEED_CARDS_JS = """
(limit) => {
  const out = [], seen = new Set();
  for (const a of document.querySelectorAll('a[data-jk]')) {
    const jk = a.dataset.jk;
    if (!jk || seen.has(jk)) continue;
    seen.add(jk);
    const card = a.closest('.job_seen_beacon, .cardOutline, li') || a.parentElement;
    const q = s => (card && card.querySelector(s) ? card.querySelector(s).innerText.trim() : '');
    out.push({
      jk, title: (a.innerText || '').trim(),
      company: q('[data-testid="company-name"]'), location: q('[data-testid="text-location"]'),
      salary: q('[data-testid*="salary-snippet"]'),
    });
    if (out.length >= limit) break;
  }
  return out;
}
"""
_INDEED_DESCRIPTION = '[data-testid="viewjob-job-content"], #jobDescriptionText'


def indeed_url(args: dict) -> str:
    keywords = str(args.get("keywords") or args.get("query") or "").strip()
    location, remote = _location_and_remote(args)
    country, place = _INDEED_SITES.get(location.lower(), ("pk", location))
    params = {"q": keywords, "l": "Remote" if remote else place}
    if fromage := _INDEED_FROMAGE.get(str(args.get("posted_within") or "").lower().strip()):
        params["fromage"] = fromage
    return f"https://{country}.indeed.com/jobs?{urlencode(params)}"


def _blocked(page) -> bool:
    title = (page.title() or "").lower()
    return "just a moment" in title or "security check" in title or "sign in" in title


def fetch_indeed(args: dict, limit: int = 10) -> list[dict] | str:
    url = indeed_url(args)
    page = get_page("indeed")
    goto(page, url)
    try:
        page.wait_for_selector("a[data-jk]", state="attached", timeout=15000)
    except PlaywrightError:
        if _blocked(page):
            return "Indeed is showing a security check. Solve it once in the Indeed tab of the agent's Chrome window."
        return "Indeed didn't show any job results."
    cards = page.evaluate(_INDEED_CARDS_JS, limit)
    # A direct /viewjob link asks for sign-in; the search page with vjk= shows the job in its side panel.
    return [{
        "id": f"indeed:{c['jk']}", "title": c["title"], "source": "indeed",
        "details": _details(c["company"], c["location"], c["salary"], "Indeed"),
        "href": f"{url}&vjk={c['jk']}",
    } for c in cards if c["title"]]


# ── ROZEE.PK ──────────────────────────────────────────────────────────────────

_ROZEE_CARDS_JS = """
(limit) => {
  const out = [];
  for (const job of document.querySelectorAll('.job')) {
    const a = job.querySelector('h3 a');
    if (!a) continue;
    const text = s => (job.querySelector(s) ? job.querySelector(s).innerText.trim() : '');
    const cal = job.querySelector('.rz-calendar');
    out.push({
      title: a.innerText.trim(), href: a.href.split('?')[0],
      where: [...job.querySelectorAll('.cname a')].map(x => x.innerText).join('').replace(/\\s+/g, ' ').trim(),
      posted: cal && cal.parentElement ? cal.parentElement.innerText.trim() : '',
      experience: text('.func-area-drn'), snippet: text('.jbody'),
    });
    if (out.length >= limit) break;
  }
  return out;
}
"""
_ROZEE_DESCRIPTION = ".job-dtl"


def rozee_url(args: dict) -> str:
    keywords = str(args.get("keywords") or args.get("query") or "").strip()
    location, remote = _location_and_remote(args)
    if remote:
        keywords = f"{keywords} remote"
    url = f"https://www.rozee.pk/job/jsearch/q/{quote(keywords)}"
    if code := _ROZEE_CITIES.get(location.lower()):
        url += f"/fc/{code}"
    return url


def _posted_on(text: str) -> date | None:
    try:
        return datetime.strptime(text.strip(), "%b %d, %Y").date()
    except ValueError:
        return None


def fetch_rozee(args: dict, limit: int = 10) -> list[dict] | str:
    location, _remote = _location_and_remote(args)
    if location.lower() in _INDEED_SITES and location.lower() != "pakistan":
        return f"Rozee.pk only lists jobs in Pakistan, so I skipped it for {location}."
    page = get_page("rozee")
    goto(page, rozee_url(args))
    try:
        page.wait_for_selector(".job h3 a", state="attached", timeout=15000)
    except PlaywrightError:
        return "Rozee.pk didn't show any job results."
    cards = page.evaluate(_ROZEE_CARDS_JS, 40)

    city = location.lower()
    if city and city != "pakistan" and city not in _ROZEE_CITIES:      # no city filter id: match by name
        cards = [c for c in cards if city in c["where"].lower()]
    days = _DAYS.get(str(args.get("posted_within") or "").lower().strip())
    if days:
        cutoff = date.today() - timedelta(days=days)
        cards = [c for c in cards if (d := _posted_on(c["posted"])) is None or d >= cutoff]

    jobs = []
    for c in cards[:limit]:
        match = re.search(r"-(\d+)/?$", c["href"])
        company, _, place = c["where"].partition(",")
        jobs.append({
            "id": f"rozee:{match.group(1) if match else c['href']}", "title": c["title"], "source": "rozee",
            "details": _details(company, place.replace(", Pakistan", "").strip(", "), c["experience"], "Rozee.pk"),
            "href": c["href"],
        })
    return jobs or "Rozee.pk didn't show any matching jobs."


# ── Shared ────────────────────────────────────────────────────────────────────

def fetch_jobs(platform: str, args: dict, limit: int = 10) -> list[dict] | str:
    """Search one platform; return job dicts or an error message."""
    try:
        if platform == "indeed":
            return fetch_indeed(args, limit)
        if platform == "rozee":
            return fetch_rozee(args, limit)
        jobs = linkedin_actions.fetch_jobs(args, limit=limit)
        if isinstance(jobs, list):
            for job in jobs:
                job["source"] = "linkedin"
                if "LinkedIn" not in job.get("details", ""):
                    job["details"] = _details(job.get("details", ""), "LinkedIn")
        return jobs
    except PlaywrightError as exc:
        logger.warning(f"[jobs] {PLATFORMS.get(platform, platform)} search failed: {exc}")
        return f"{PLATFORMS.get(platform, platform)} search failed ({exc})."


def job_description(job: dict) -> str:
    """Full description text of a job from any platform ('' if it can't be read)."""
    source = job.get("source") or "linkedin"
    if source == "linkedin":
        return linkedin_actions.job_description(job["href"])
    selector = _INDEED_DESCRIPTION if source == "indeed" else _ROZEE_DESCRIPTION
    page = get_page(source)
    try:
        goto(page, job["href"])
        page.wait_for_selector(selector, timeout=10000)
        return page.locator(selector).first.inner_text().strip()
    except PlaywrightError:
        try:
            return page.locator("body").inner_text().strip()
        except PlaywrightError:
            return ""
