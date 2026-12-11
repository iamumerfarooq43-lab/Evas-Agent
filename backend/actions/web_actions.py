"""
actions/web_actions.py

Handles internet browsing tasks:
  - Searching the web via DuckDuckGo (no API key needed)
  - Fetching and summarising the content of a URL
"""

import requests
from bs4 import BeautifulSoup
from duckduckgo_search import DDGS

from utils.logger import logger
from utils.helpers import truncate, format_list

# Max number of search results to return
MAX_RESULTS = 5
# Request timeout in seconds
FETCH_TIMEOUT = 10


def search_web(query: str) -> str:
    """
    Search DuckDuckGo and return the top results.

    Args:
        query: The search query string.

    Returns:
        Formatted string with top results (title + URL + snippet).
    """
    logger.info(f"[web_actions] Searching: '{query}'")

    try:
        with DDGS() as ddgs:
            raw_results = list(ddgs.text(query, max_results=MAX_RESULTS))
    except Exception as exc:
        logger.error(f"[web_actions] Search failed: {exc}")
        return f"❌ Web search failed: {exc}"

    if not raw_results:
        return f"🔍 No results found for: '{query}'"

    lines = []
    for i, r in enumerate(raw_results, start=1):
        title   = r.get("title", "No title")
        href    = r.get("href", "")
        snippet = truncate(r.get("body", ""), max_chars=150)
        lines.append(f"{i}. **{title}**\n     {href}\n     {snippet}")

    header = f"🌐 Top {len(lines)} results for **'{query}'**:\n"
    return header + "\n\n".join(lines)


def fetch_page(url: str) -> str:
    """
    Fetch a web page and return a cleaned plain-text summary.

    Args:
        url: Full URL to fetch (must start with http/https).

    Returns:
        Extracted page text (truncated), or an error message.
    """
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    logger.info(f"[web_actions] Fetching URL: {url}")

    try:
        resp = requests.get(
            url,
            timeout=FETCH_TIMEOUT,
            headers={"User-Agent": "Mozilla/5.0 (VoiceAgent/1.0)"},
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        logger.error(f"[web_actions] Fetch failed: {exc}")
        return f"❌ Could not fetch `{url}`: {exc}"

    soup = BeautifulSoup(resp.text, "lxml")

    # Remove script / style noise
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()

    text = soup.get_text(separator=" ", strip=True)
    text = " ".join(text.split())  # collapse whitespace
    summary = truncate(text, max_chars=1000)

    return f"🌐 Content from `{url}`:\n\n{summary}"

