"""
actions/xpertdigi_actions.py

XpertDigi website (https://xpertdigi.com): open any page or service, list
what the site offers, read the current page, list the latest blog posts and
careers, and fill the Contact Us / Get a Quote form (submitted only after the
user confirms).
"""

import re

from playwright.sync_api import Error as PlaywrightError, Page

from actions import browser_actions
from actions.browser_session import extract_links, get_page, goto, page_text
from config import settings
from utils.logger import logger

TAB = "xpertdigi"

# Ordered most specific first; matched against the spoken target.
_PAGES: list[tuple[tuple[str, ...], str, str]] = [
    (("ai search", "aio", "geo"), "/ai-search-optimization/", "AI Search Optimization"),
    (("ai", "automation", "agent", "chatbot"), "/ai-automation-solutions/", "AI & Automation Solutions"),
    (("web app", "web application", "website development"), "/custom-web-applications/", "Custom Web Applications"),
    (("software",), "/custom-software-development/", "Custom Software Development"),
    (("mobile", "app development", "android", "ios"), "/mobile-applications/", "Mobile Applications"),
    (("seo", "search engine"), "/search-engine-optimization/", "Search Engine Optimization"),
    (("digital marketing", "marketing", "social media"), "/digital-marketing-solutions/", "Digital Marketing Solutions"),
    (("branding", "brand", "logo"), "/branding/", "Branding"),
    (("bpo", "outsourcing"), "/bpo-outsourcing/", "BPO / Outsourcing"),
    (("about", "company", "team"), "/about-us/", "About Us"),
    (("blog", "insights", "articles", "news"), "/blog/", "Insights (Blog)"),
    (("career", "jobs", "hiring", "vacancies"), "/careers/", "Careers"),
    (("contact", "quote", "consult", "enquiry", "inquiry"), "/contact-us/", "Contact Us"),
    (("privacy",), "/privacy-policy/", "Privacy Policy"),
    (("home", "main", "homepage"), "/", "Home"),
]
_CONTACT_FIELDS = {
    "name": "Your Name",
    "email": "Email",
    "phone": "Phone",
    "subject": "Subject",
    "message": "Message",
}


def resolve_page(target: str) -> tuple[str, str] | None:
    """Map a spoken page/service name to (url, title)."""
    text = target.lower()
    for keywords, path, title in _PAGES:
        if any(re.search(rf"\b{re.escape(k)}s?\b", text) for k in keywords):
            return settings.XPERTDIGI_URL + path, title
    return None


def _site_map() -> str:
    lines = [f"• {title}" for _, _, title in _PAGES]
    return (
        "XpertDigi pages I can open:\n" + "\n".join(lines)
        + "\n\nServices: AI & Automation, Custom Web Applications, Custom Software, "
        "Mobile Apps, AI Search Optimization, SEO, Digital Marketing, Branding, "
        "and BPO/Outsourcing."
    )


def _go_to(page: Page, target: str) -> str:
    resolved = resolve_page(target) if target else (settings.XPERTDIGI_URL + "/", "Home")
    if resolved is None:
        # Fall back to any link on the site whose text matches.
        if settings.XPERTDIGI_URL not in page.url:
            goto(page, settings.XPERTDIGI_URL + "/")
        link = page.get_by_role("link", name=re.compile(re.escape(target), re.IGNORECASE))
        if link.count() == 0:
            return f"I couldn't find “{target}” on XpertDigi.\n\n{_site_map()}"
        link.first.click()
        page.wait_for_load_state("domcontentloaded")
        return page_text(page, max_chars=2500)
    url, title = resolved
    goto(page, url)
    return f"Opened XpertDigi — {title}.\n\n" + page_text(page, max_chars=2500)


def _blog(page: Page) -> str:
    goto(page, settings.XPERTDIGI_URL + "/blog/")
    posts = extract_links(
        page,
        ".elementor-post__title a, article h2 a, article h3 a, h2.entry-title a, h3 a",
        limit=8,
    )
    if not posts:
        return page_text(page, max_chars=2500)
    lines = "\n".join(f"{i}. {p['title']}" for i, p in enumerate(posts, 1))
    return f"Latest XpertDigi insights:\n{lines}"


def _contact(page: Page, args: dict) -> str:
    goto(page, settings.XPERTDIGI_URL + "/contact-us/")
    browser_actions.set_form_tab(TAB)
    browser_actions._pending_form_fields.clear()
    fields = {
        placeholder: args.get(key)
        for key, placeholder in _CONTACT_FIELDS.items()
        if args.get(key)
    }
    if not fields:
        return (
            "Opened the XpertDigi contact form. Tell me your name, email, phone, "
            "subject, and message, and I'll fill it in."
        )
    if "Email" not in fields:
        return "The contact form requires an email address. What email should I use?"
    result = browser_actions.fill_fields(page, fields)
    if not browser_actions._pending_form_fields:
        return result
    # Ask for confirmation straight away.
    return result.split(" Say ")[0] + "\n\n" + browser_actions._submit_form(page)


def xpertdigi_action(args: dict) -> str:
    """
    args:
      action: open | go_to | services | read | blog | careers | contact
      target: page or service name for go_to (e.g. "SEO", "careers", "about")
      name, email, phone, subject, message: contact form values
    """
    action = str(args.get("action") or "open").lower().strip().replace(" ", "_")
    try:
        page = get_page(TAB)
        browser_actions.set_form_tab(TAB)

        if action in {"services", "list", "pages", "site_map", "list_services"}:
            return _site_map()
        if action == "read":
            if settings.XPERTDIGI_URL not in page.url:
                goto(page, settings.XPERTDIGI_URL + "/")
            return page_text(page, max_chars=3000)
        if action in {"blog", "insights"}:
            return _blog(page)
        if action in {"careers", "jobs"}:
            return _go_to(page, "careers")
        if action in {"contact", "quote", "contact_form", "get_quote"}:
            return _contact(page, args)
        if action in {"go_to", "navigate", "open_page", "service"}:
            return _go_to(page, str(args.get("target") or ""))

        goto(page, settings.XPERTDIGI_URL + "/")
        return "Opened the XpertDigi website.\n\n" + _site_map()
    except PlaywrightError as exc:
        logger.exception(f"[xpertdigi] Action failed: {exc}")
        return f"XpertDigi action failed: {exc}"
