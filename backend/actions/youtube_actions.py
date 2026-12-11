"""
actions/youtube_actions.py

YouTube: search, play a video (by query or result number), and control
playback (pause, resume, next, mute, volume, skip forward/back, fullscreen).
Runs in its own tab so a video keeps playing while you use other sites.
"""

from playwright.sync_api import Error as PlaywrightError, Page

from actions import browser_actions
from actions.browser_session import get_page, goto
from utils.logger import logger

TAB = "youtube"
HOME = "https://www.youtube.com"

_CONTROL_JS = """
(action) => {
  const v = document.querySelector('video');
  if (!v) return null;
  const pct = () => Math.round(v.volume * 100) + ' percent';
  switch (action) {
    case 'pause':       v.pause(); return 'Paused the video.';
    case 'resume':      v.play(); return 'Resumed the video.';
    case 'mute':        v.muted = true; return 'Muted the video.';
    case 'unmute':      v.muted = false; return 'Unmuted the video.';
    case 'volume_up':   v.muted = false; v.volume = Math.min(1, v.volume + 0.2);
                        return 'Volume is now ' + pct() + '.';
    case 'volume_down': v.volume = Math.max(0, v.volume - 0.2);
                        return 'Volume is now ' + pct() + '.';
    case 'forward':     v.currentTime += 10; return 'Skipped forward 10 seconds.';
    case 'rewind':      v.currentTime = Math.max(0, v.currentTime - 10);
                        return 'Went back 10 seconds.';
    case 'restart':     v.currentTime = 0; v.play(); return 'Restarted the video.';
  }
  return null;
}
"""
_CONTROLS = {
    "pause", "resume", "mute", "unmute", "volume_up", "volume_down",
    "forward", "rewind", "restart",
}
_ALIASES = {
    "stop": "pause", "play_pause": "pause", "continue": "resume", "unpause": "resume",
    "louder": "volume_up", "quieter": "volume_down", "skip": "next",
    "back": "rewind", "replay": "restart", "full_screen": "fullscreen",
}


def _index(value) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 1 else None


def _play(page: Page, video: dict) -> str:
    goto(page, video["href"])
    try:
        page.wait_for_selector("video", state="attached", timeout=15000)
        page.evaluate(
            "() => { const v = document.querySelector('video');"
            " if (v && v.paused) v.play().catch(() => {}); }"
        )
    except PlaywrightError:
        pass
    return f"Playing “{video['title']}” on YouTube."


def _search(page: Page, query: str) -> list[dict]:
    return browser_actions.search_site(page, "youtube", query, limit=8)


def youtube_action(args: dict) -> str:
    """
    args:
      action: open | search | play | pause | resume | next | mute | unmute |
              volume_up | volume_down | forward | rewind | restart | fullscreen
      query:  search keywords (search / play)
      index:  result number to play (1 = first)
    """
    action = str(args.get("action") or "search").lower().strip().replace(" ", "_")
    action = _ALIASES.get(action, action)
    query = str(args.get("query") or "").strip()
    index = _index(args.get("index"))

    try:
        page = get_page(TAB)

        if action == "open":
            goto(page, HOME)
            return "Opened YouTube."

        if action == "search":
            if not query:
                return "What should I search for on YouTube?"
            results = _search(page, query)
            if not results:
                return "YouTube didn't show any results. Check the YouTube tab."
            lines = "\n".join(f"{i}. {r['title']}" for i, r in enumerate(results, 1))
            return (
                f"YouTube results for “{query}”:\n{lines}\n\n"
                "Say “play video 2” (or any number) to play one."
            )

        if action == "play":
            if query:
                results = _search(page, query)
                if not results:
                    return f"I couldn't find a YouTube video for “{query}”."
                number = index or 1
                if number > len(results):
                    number = 1
                return _play(page, results[number - 1])
            if index:
                results = browser_actions.last_results("youtube")
                if not results or index > len(results):
                    return "Search YouTube first, then tell me which video number to play."
                return _play(page, results[index - 1])
            action = "resume"

        if action == "next":
            button = page.locator(".ytp-next-button")
            if button.count() == 0:
                return "There's no video playing to skip."
            button.first.click()
            return "Playing the next video."

        if action == "fullscreen":
            button = page.locator(".ytp-fullscreen-button")
            if button.count() == 0:
                return "Open a video first."
            button.first.click()
            return "Toggled full screen."

        if action in _CONTROLS:
            message = page.evaluate(_CONTROL_JS, action)
            return message or "No video is open on YouTube right now."

        return f"I don't know the YouTube action “{action}”."
    except PlaywrightError as exc:
        logger.exception(f"[youtube] Action failed: {exc}")
        return f"YouTube action failed: {exc}"
