"""
actions/browser_actions.py

General browser tasks: open/search Google, Amazon, eBay, Alibaba, YouTube;
open a numbered result; read the current page; fill form fields; and submit
a form only after the user confirms by voice or text.
"""

import re
from dataclasses import dataclass
from urllib.parse import quote_plus, urlparse

from playwright.sync_api import (
    Error as PlaywrightError,
    Page,
    TimeoutError as PlaywrightTimeoutError,
)

from actions import confirmation
from actions.browser_session import extract_links, get_page, goto, page_text
from utils.logger import logger

_HOMEPAGES = {
    "google": "https://www.google.com",
    "amazon": "https://www.amazon.com",
    "ebay": "https://www.ebay.com",
    "alibaba": "https://www.alibaba.com",
    "youtube": "https://www.youtube.com",
}
# Searching by URL is faster and avoids racing the site's own search box.
_SEARCH_URLS = {
    "google": "https://www.google.com/search?q={q}",
    "amazon": "https://www.amazon.com/s?k={q}",
    "ebay": "https://www.ebay.com/sch/i.html?_nkw={q}",
    "alibaba": "https://www.alibaba.com/trade/search?SearchText={q}",
    "youtube": "https://www.youtube.com/results?search_query={q}",
}
_RESULT_LINKS = {
    "google": "a:has(h3)",
    "amazon": (
        'div[data-component-type="s-search-result"] a:has(h2), '
        'div[data-component-type="s-search-result"] h2 a'
    ),
    "ebay": 'a[href*="/itm/"]',
    "alibaba": 'a[href*="/product-detail/"]',
    "youtube": (
        'a#video-title[href*="/watch"], '
        'a.yt-lockup-metadata-view-model__title[href*="/watch"], '
        'a.yt-lockup-metadata-view-model-wiz__title[href*="/watch"]'
    ),
}
_SITE_TABS = {"youtube": "youtube"}
_SHOP_SITES = "google|amazon|ebay|alibaba|youtube"
_ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
}
_WRITE_ACTIONS = re.compile(
    r"\b(?:buy|purchase|checkout|check\s+out|add\s+to\s+cart|"
    r"place\s+(?:an?\s+)?order|sign\s+in|log\s+in|submit|send|"
    r"post|comment|upload|delete|edit)\b",
    flags=re.IGNORECASE,
)
_SENSITIVE_FIELD = re.compile(
    r"password|passcode|credit|card|cvv|cvc|security code|"
    r"social security|ssn|bank|routing|iban|otp|pin\b",
    flags=re.IGNORECASE,
)

# Last results per site so "open result 2" / "play video 2" work.
_results: dict[str, list[dict]] = {}
_last_site: str | None = None
_pending_form_fields: list[str] = []
_form_tab = "main"


@dataclass(frozen=True)
class BrowserRequest:
    action: str
    site: str | None = None
    query: str = ""
    result_number: int | None = None
    field_name: str = ""
    field_value: str = ""


def _get_page(tab: str = "main") -> Page:
    return get_page(tab)


# ── Request parsing ───────────────────────────────────────────────────────────

def _extract_query(task: str) -> str:
    search_match = re.search(
        r"\b(?:search|find|look up)\s+(?:for\s+)?(.+)",
        task,
        flags=re.IGNORECASE,
    )
    query = search_match.group(1) if search_match else task
    query = re.sub(
        r"^(?:please\s+)?(?:can you\s+)?(?:open\s+(?:google\s+)?chrome\s+and\s+)?",
        "",
        query,
        flags=re.IGNORECASE,
    )
    query = re.sub(
        rf"^(?:(?:on|in)\s+)?(?:{_SHOP_SITES})\s+(?:for|search)\s+",
        "",
        query,
        flags=re.IGNORECASE,
    )
    query = re.sub(
        rf"\s+(?:on|in|using)\s+(?:{_SHOP_SITES})(?:\.com)?(?:\s+chrome)?\s*$",
        "",
        query,
        flags=re.IGNORECASE,
    )
    query = re.sub(r"\s+", " ", query).strip(" .?!")
    website_search = re.fullmatch(
        r"(?P<query>.+?)\s+(?:on|at)\s+(?P<site>[a-z0-9.-]+)"
        r"\s+(?:website|site)",
        query,
        flags=re.IGNORECASE,
    )
    if website_search:
        site = website_search.group("site").lower().strip(".")
        if "." not in site:
            site = f"{site}.com"
        query = f"site:{site} {website_search.group('query').strip()}"
    return query


def _parse_task(task: str) -> BrowserRequest:
    task = " ".join(task.split()).strip()
    if not task:
        raise ValueError("Tell me what to search for or which result to open.")

    fill_match = re.fullmatch(
        r"(?:please\s+)?(?:fill|enter|type)\s+(?:the\s+)?"
        r"(?P<field>.+?)\s+(?:field\s+)?(?:with|as)\s+"
        r"(?P<value>.+)",
        task,
        flags=re.IGNORECASE,
    )
    if fill_match:
        field_name = re.sub(
            r"\s+field$",
            "",
            fill_match.group("field").strip(),
            flags=re.IGNORECASE,
        )
        field_value = fill_match.group("value").strip().strip("\"'")
        if not field_name or not field_value:
            raise ValueError("Specify a field and the text to enter.")
        return BrowserRequest(
            action="fill_field",
            field_name=field_name,
            field_value=field_value,
        )

    if re.fullmatch(
        r"(?:please\s+)?(?:submit|send)\s+(?:the\s+|this\s+)?form",
        task,
        flags=re.IGNORECASE,
    ):
        return BrowserRequest(action="submit_form")

    bare_url = re.sub(r"^(?:(?:please\s+)?open\s+)?", "", task, flags=re.IGNORECASE)
    url_match = re.fullmatch(
        rf"https?://(?:www\.)?({_SHOP_SITES})\.com/?", bare_url, re.IGNORECASE
    )
    if url_match:
        return BrowserRequest(action="open_homepage", site=url_match.group(1).lower())

    is_search = bool(
        re.search(r"\b(?:search|find|look up)\b", task, flags=re.IGNORECASE)
    )
    if _WRITE_ACTIONS.search(task) and not is_search:
        raise ValueError(
            "I can search, read pages, and fill ordinary text fields, but I "
            "won't perform purchases, account changes, or other risky actions."
        )

    result_match = re.search(
        r"\b(?:open|click|show|play)\s+(?:the\s+)?"
        r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|\d+)"
        r"(?:st|nd|rd|th)?\s+(?:search\s+)?(?:result|video|item|product|link)\b",
        task,
        flags=re.IGNORECASE,
    ) or re.search(
        r"\b(?:open|click|show|play)\s+(?:search\s+)?(?:result|video|item|product)"
        r"\s+(?:number\s+)?(\d+)\b",
        task,
        flags=re.IGNORECASE,
    )
    if result_match:
        ordinal = result_match.group(1).lower()
        number = _ORDINALS.get(ordinal, int(ordinal) if ordinal.isdigit() else 0)
        if number < 1:
            raise ValueError("Result numbers must be positive.")
        return BrowserRequest(action="open_result", result_number=number)

    if re.search(
        r"\b(?:read|summarize|summarise)\b.*\b(?:this|current)\s+page\b",
        task,
        flags=re.IGNORECASE,
    ):
        return BrowserRequest(action="read_page")

    # Prefer a specific site over Google ("open google chrome and search … on amazon").
    sites = [s.lower() for s in re.findall(rf"\b({_SHOP_SITES})\b", task, flags=re.IGNORECASE)]
    site = next((s for s in sites if s != "google"), sites[0] if sites else None)

    if not is_search and re.fullmatch(
        r"(?:please\s+)?(?:open|go to|visit)\s+(?:the\s+)?"
        rf"(google(?:\s+chrome)?|chrome|{_SHOP_SITES})(?:\.com)?(?:\s+for me)?",
        task,
        flags=re.IGNORECASE,
    ):
        homepage = site if site in _HOMEPAGES else "google"
        return BrowserRequest(action="open_homepage", site=homepage)

    if site or is_search:
        query = _extract_query(task)
        if not query:
            raise ValueError("Tell me what to search for.")
        return BrowserRequest(action="search", site=site or "google", query=query)

    raise ValueError(
        "I can open or search Google, Amazon, eBay, Alibaba, or YouTube, open a "
        "numbered result, read the current page, and fill or submit forms."
    )


# ── Actions ───────────────────────────────────────────────────────────────────

def _read_current_page(page: Page) -> str:
    return page_text(page, max_chars=3000)


def search_site(page: Page, site: str, query: str, limit: int = 5) -> list[dict]:
    """Search `site` for `query` and remember the results."""
    global _last_site
    goto(page, _SEARCH_URLS[site].format(q=quote_plus(query)))
    results = [
        r for r in extract_links(page, _RESULT_LINKS[site], limit=limit + 2)
        if r["title"].lower() != "shop on ebay"
    ][:limit]
    _results[site] = results
    _last_site = site
    return results


def last_results(site: str) -> list[dict]:
    return _results.get(site, [])


def _short_url(href: str, max_chars: int = 70) -> str:
    """Domain + path without tracking parameters, for display only."""
    parts = urlparse(href)
    short = parts.netloc.removeprefix("www.") + parts.path
    return short if len(short) <= max_chars else short[: max_chars - 1] + "…"


def _search(page: Page, site: str, query: str) -> str:
    _pending_form_fields.clear()
    results = search_site(page, site, query)
    if not results:
        return (
            f"Chrome opened {site.title()}, but no results were detected. "
            "The site may be showing a consent, sign-in, or verification page."
        )
    lines = [f"{i}. {r['title']}\n   {_short_url(r['href'])}" for i, r in enumerate(results, 1)]
    verb = "play video" if site == "youtube" else "open result"
    return (
        f"Searched {site.title()} for **{query}**. "
        f"Say “{verb} 1” to open one of these:\n\n" + "\n\n".join(lines)
    )


def _open_result(page: Page, number: int) -> str:
    results = _results.get(_last_site or "", [])
    if not results or number > len(results):
        return "Run a search first, then choose a result number from the list."
    result = results[number - 1]
    goto(page, result["href"])
    _pending_form_fields.clear()
    return _read_current_page(page)


def _find_field(page: Page, field_name: str):
    """Locate exactly one visible field by label, placeholder, or name."""
    safe_name = re.sub(r"[^\w -]", "", field_name).strip()
    candidates = [
        page.get_by_label(field_name, exact=False),
        page.get_by_placeholder(field_name, exact=False),
    ]
    if safe_name:
        candidates.append(
            page.locator(
                f'input[name*="{safe_name}" i], textarea[name*="{safe_name}" i]'
            )
        )
    for locator in candidates:
        count = locator.count()
        if count == 0:
            continue
        if count == 1:
            return locator
        visible = [locator.nth(i) for i in range(count) if locator.nth(i).is_visible()]
        if len(visible) == 1:
            return visible[0]
    return None


def _fill_field(page: Page, field_name: str, field_value: str) -> str:
    if _SENSITIVE_FIELD.search(field_name):
        return "For safety, I won't enter passwords, payment, or bank details."

    field = _find_field(page, field_name)
    if field is None:
        return (
            f"Could not identify exactly one visible field named "
            f"“{field_name}”. Try its exact label or placeholder."
        )
    if not field.is_visible() or not field.is_editable():
        return f"The “{field_name}” field is not visible or editable."

    field_type = (field.get_attribute("type") or "text").lower()
    if field_type not in {"text", "search", "email", "url", "tel", "number"}:
        return "I can only fill ordinary text fields, not this field type."

    attributes = " ".join(
        filter(
            None,
            (
                field_type,
                field.get_attribute("name"),
                field.get_attribute("autocomplete"),
                field.get_attribute("aria-label"),
            ),
        )
    )
    if _SENSITIVE_FIELD.search(attributes):
        return "For safety, I won't enter passwords, payment, or bank details."

    field.fill(field_value)
    _pending_form_fields.append(field_name)
    return (
        f"Filled “{field_name}” on the current page. I have not submitted it. "
        "Say “submit the form” when you're ready; I'll ask you to confirm first."
    )


def fill_fields(page: Page, fields: dict[str, str]) -> str:
    """Fill several fields; report what worked and what didn't."""
    filled, problems = [], []
    for name, value in fields.items():
        if value is None or str(value).strip() == "":
            continue
        message = _fill_field(page, str(name), str(value))
        (filled if message.startswith("Filled") else problems).append(
            str(name) if message.startswith("Filled") else f"{name}: {message}"
        )
    parts = []
    if filled:
        parts.append(f"Filled {', '.join(filled)}. Nothing has been submitted yet.")
    if problems:
        parts.append("Problems: " + "; ".join(problems))
    if filled:
        parts.append("Say “submit the form” when you're ready; I'll ask you to confirm.")
    return " ".join(parts) or "No field values were given."


def _submit_form(page: Page) -> str:
    if not _pending_form_fields:
        return "There are no fields filled by me to submit."

    sensitive_page = re.compile(
        r"password|credit card|payment|checkout|bank account|"
        r"place (?:your )?order|purchase",
        flags=re.IGNORECASE,
    )
    page_body = page.locator("body").inner_text()[:10000]
    if sensitive_page.search(page_body):
        _pending_form_fields.clear()
        return (
            "I won't submit forms involving sign-in, payment, checkout, "
            "or purchases."
        )

    buttons = page.locator(
        "form button[type='submit'], form button:not([type]), "
        "form input[type='submit']"
    )
    visible_buttons = [
        buttons.nth(index)
        for index in range(buttons.count())
        if buttons.nth(index).is_visible()
    ]
    if len(visible_buttons) != 1:
        return (
            "I couldn't identify a single visible submit button safely. "
            "Please review the page and submit manually."
        )

    button = visible_buttons[0]
    button_text = " ".join(
        filter(
            None,
            (
                button.inner_text(),
                button.get_attribute("value"),
                button.get_attribute("aria-label"),
            ),
        )
    )
    if re.search(
        r"buy|purchase|checkout|order|payment|delete|unsubscribe",
        button_text,
        flags=re.IGNORECASE,
    ):
        _pending_form_fields.clear()
        return "I won't activate a purchase, payment, deletion, or unsubscribe button."

    fields = ", ".join(_pending_form_fields)

    def _do_submit() -> str:
        button.click()
        _pending_form_fields.clear()
        return f"Submitted the form containing: {fields}."

    def _cancel() -> str:
        _pending_form_fields.clear()
        return "Submission cancelled; the entered text remains on the page."

    return confirmation.request(
        f"Ready to submit the form with {fields} to this website. Shall I submit it?",
        execute=_do_submit,
        on_cancel=_cancel,
    )


def fill_form_action(args: dict) -> str:
    """Structured handler: fill several fields on the current page."""
    fields = args.get("fields") or {}
    if not isinstance(fields, dict) or not fields:
        return "Tell me which fields to fill and with what."
    try:
        return fill_fields(_get_page(_form_tab), fields)
    except PlaywrightError as exc:
        logger.exception(f"[browser_actions] Form fill failed: {exc}")
        return f"Couldn't fill the form: {exc}"


def browser_task(task: str) -> str:
    """Search, read, open results, fill a labeled field, or submit a form."""
    global _form_tab

    try:
        request = _parse_task(task)
    except ValueError as exc:
        return str(exc)

    try:
        if request.action in ("open_homepage", "search"):
            tab = _SITE_TABS.get(request.site or "", "main")
        elif request.action == "open_result":
            tab = _SITE_TABS.get(_last_site or "", "main")
        else:
            tab = _form_tab
        page = _get_page(tab)

        if request.action == "open_homepage":
            _pending_form_fields.clear()
            goto(page, _HOMEPAGES[request.site or "google"])
            _form_tab = tab
            return f"Opened {request.site.title() if request.site else 'Google'} in Chrome."

        if request.action == "search":
            _form_tab = tab
            return _search(page, request.site or "google", request.query)

        if request.action == "open_result":
            _form_tab = tab
            return _open_result(page, request.result_number or 1)

        if request.action == "fill_field":
            return _fill_field(page, request.field_name, request.field_value)

        if request.action == "submit_form":
            return _submit_form(page)

        return _read_current_page(page)
    except PlaywrightTimeoutError:
        logger.warning("[browser_actions] Browser action timed out.")
        return "Chrome opened, but the page did not respond in time. Check the browser window."
    except PlaywrightError as exc:
        logger.exception(f"[browser_actions] Browser action failed: {exc}")
        return f"Chrome browser action failed: {exc}"


def set_form_tab(tab: str) -> None:
    """Let integrations (e.g. XpertDigi) direct fill/submit to their tab."""
    global _form_tab
    _form_tab = tab
