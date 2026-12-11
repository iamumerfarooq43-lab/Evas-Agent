"""
actions/browser_session.py

One shared Chrome window for every browser integration.

* Uses a dedicated, persistent profile (``BROWSER_PROFILE_DIR``) so sign-ins
  to Gmail, LinkedIn, etc. survive restarts — you log in once, by hand.
* Keeps one tab per integration ("main", "youtube", "gmail", …) so a video
  keeps playing while you check email.
"""

import atexit

from playwright.sync_api import (
    BrowserContext,
    Error as PlaywrightError,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

from config import settings
from utils.helpers import truncate
from utils.logger import logger

NAV_TIMEOUT_MS = 20000

_playwright: Playwright | None = None
_context: BrowserContext | None = None
_tabs: dict[str, Page] = {}


def _on_context_close(_context_obj) -> None:
    global _context
    _context = None
    _tabs.clear()
    logger.info("[browser] Chrome window was closed.")


def get_context() -> BrowserContext:
    """Start (or reuse) Chrome with the agent's persistent profile."""
    global _playwright, _context
    if _context is not None:
        return _context

    if _playwright is None:
        _playwright = sync_playwright().start()

    settings.BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    _context = _playwright.chromium.launch_persistent_context(
        user_data_dir=str(settings.BROWSER_PROFILE_DIR),
        channel="chrome",
        headless=False,
        no_viewport=True,
        args=[
            "--start-maximized",
            # Let YouTube start playback without a manual click.
            "--autoplay-policy=no-user-gesture-required",
            # Without these, Google refuses manual sign-in in an automated
            # window ("This browser may not be secure").
            "--disable-blink-features=AutomationControlled",
        ],
        ignore_default_args=["--enable-automation"],
    )
    _context.on("close", _on_context_close)
    _tabs.clear()
    logger.info(f"[browser] Chrome started with profile {settings.BROWSER_PROFILE_DIR}")
    return _context


def get_page(tab: str = "main") -> Page:
    """Return the tab reserved for `tab`, opening it if needed."""
    context = get_context()
    page = _tabs.get(tab)
    if page is None or page.is_closed():
        used = list(_tabs.values())
        blank = [
            p for p in context.pages
            if p.url in ("about:blank", "") and not p.is_closed() and p not in used
        ]
        page = blank[0] if blank else context.new_page()
        page.set_default_timeout(15000)
        _tabs[tab] = page
    try:
        page.bring_to_front()
    except PlaywrightError:
        pass
    return page


def goto(page: Page, url: str) -> None:
    """Navigate, tolerating sites that immediately redirect elsewhere."""
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
    except PlaywrightError as exc:
        if "interrupted by another navigation" not in str(exc):
            raise
        page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT_MS)


_EXTRACT_LINKS_JS = """
([selector, limit]) => {
  const out = [];
  const seen = new Set();
  for (const a of document.querySelectorAll(selector)) {
    const href = a.href;
    if (!href) continue;
    const key = href.split('#')[0];
    if (seen.has(key)) continue;
    const box = a.getBoundingClientRect();
    if (box.width === 0 && box.height === 0) continue;
    const text = (a.innerText || a.getAttribute('title') ||
                  a.getAttribute('aria-label') || '').trim().split('\\n')[0].trim();
    if (!text) continue;
    seen.add(key);
    out.push({title: text, href: href});
    if (out.length >= limit) break;
  }
  return out;
}
"""


def extract_links(
    page: Page,
    selector: str,
    limit: int = 5,
    wait_ms: int = 10000,
) -> list[dict]:
    """Return up to `limit` visible links ({title, href}) matching `selector`."""
    try:
        page.wait_for_selector(selector, state="attached", timeout=wait_ms)
    except PlaywrightTimeoutError:
        return []
    return page.evaluate(_EXTRACT_LINKS_JS, [selector, limit])


def page_text(page: Page, max_chars: int = 3000, selector: str = "body") -> str:
    """Title plus visible text of the page (or of `selector`)."""
    title = page.title()
    try:
        body = page.locator(selector).first.inner_text(timeout=5000)
    except PlaywrightError:
        body = page.locator("body").inner_text()
    return f"Current page: {title}\n\n{truncate(body, max_chars=max_chars)}"


def shutdown() -> None:
    global _context, _playwright
    try:
        if _context is not None:
            _context.close()
    except Exception:
        pass
    try:
        if _playwright is not None:
            _playwright.stop()
    except Exception:
        pass
    _context = None
    _playwright = None


atexit.register(shutdown)
