"""
actions/registry.py

Maps tool names (called by the LLM) to concrete action functions.
This is the single wiring point between brain.py and the action modules.
"""

from typing import Callable

from utils.logger import logger
from actions.file_actions       import open_file, list_directory, create_folder
from actions.web_actions        import search_web, fetch_page
from actions.browser_actions    import browser_task, fill_form_action
from actions.system_actions     import launch_app, run_command
from actions.youtube_actions    import youtube_action
from actions.linkedin_actions   import linkedin_action
from actions.gmail_actions      import gmail_action
from actions.xpertdigi_actions  import xpertdigi_action
from actions.calendar_actions   import calendar_action
from actions.productivity       import reminders_action, todos_action, notes_action
from actions.documents          import document_action
from actions.translate_actions  import translate_action
from actions.jobs_assistant     import jobs_assistant_action
from actions.memory_actions     import memory_action
from actions.sticky_notes       import sticky_notes_action
from actions.maps_actions       import maps_action
from actions.code_actions       import code_action


def _briefing(_args: dict) -> str:
    from agent.proactive import build_briefing

    return build_briefing()


def _text(func: Callable[[str], str], key: str, default: str = "") -> Callable[[dict], str]:
    return lambda args: func(str(args.get(key) or default))


TOOL_HANDLERS: dict[str, Callable[[dict], str]] = {
    "open_file":      _text(open_file, "path"),
    "list_directory": _text(list_directory, "path", "."),
    "create_folder":  _text(create_folder, "path"),
    "document":       document_action,
    "web_search":     _text(search_web, "query"),
    "fetch_page":     _text(fetch_page, "url"),
    "launch_app":     _text(launch_app, "name"),
    "run_command":    _text(run_command, "command"),
    "browser":        _text(browser_task, "task"),
    "fill_form":      fill_form_action,
    "youtube":        youtube_action,
    "linkedin":       linkedin_action,
    "xpertdigi":      xpertdigi_action,
    "gmail":          gmail_action,
    "calendar":       calendar_action,
    "reminders":      reminders_action,
    "todos":          todos_action,
    "notes":          notes_action,
    "translate":      translate_action,
    "jobs_assistant": jobs_assistant_action,
    "briefing":       _briefing,
    "memory":         memory_action,
    "sticky_notes":   sticky_notes_action,
    "maps":           maps_action,
    "code":           code_action,
}


def execute_tool(name: str, args: dict | None) -> str:
    """Run a tool by name; errors are returned as text for the LLM to explain."""
    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        logger.warning(f"[registry] Unknown tool: '{name}'")
        return f"Unknown tool “{name}”."
    logger.info(f"[registry] Tool {name} args={args}")
    try:
        return handler(args if isinstance(args, dict) else {}) or "Done."
    except Exception as exc:
        logger.exception(f"[registry] Tool '{name}' raised: {exc}")
        return f"❌ Action failed: {exc}"
