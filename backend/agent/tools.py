"""
agent/tools.py

JSON-schema tool definitions for native LLM tool calling. Kept compact to
save tokens; each integration exposes one tool with an "action" field.
"""


def _tool(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required or [],
            },
        },
    }


S = {"type": "string"}
I = {"type": "integer"}
B = {"type": "boolean"}
LIST = {"type": "array", "items": {"type": "string"}}


def enum(*values: str) -> dict:
    return {"type": "string", "enum": list(values)}


TOOLS: list[dict] = [
    _tool("open_file", "Open a file or folder on the computer with its default app.",
          {"path": S}, ["path"]),
    _tool("list_directory", "List files in a folder.", {"path": S}),
    _tool("create_folder",
          "Create a new folder. Use a full path for a specific drive (e.g. 'C:\\Projects', "
          "'D:\\Work\\Reports'); a bare name is created on the Desktop.",
          {"path": S}, ["path"]),
    _tool("document", "Read a PDF, Word (.docx) or text file to summarise it or answer a question about it.",
          {"path": {"type": "string", "description": "file path or file name"},
           "question": S}, ["path"]),
    _tool("web_search", "Quick web search (DuckDuckGo) for facts, news, or answers.",
          {"query": S}, ["query"]),
    _tool("fetch_page", "Fetch and read the text of a web page by URL.", {"url": S}, ["url"]),
    _tool("launch_app", "Launch a desktop application (e.g. notepad, calculator).", {"name": S}, ["name"]),
    _tool("run_command", "Run a shell command on the user's computer.", {"command": S}, ["command"]),
    _tool("browser",
          "Chrome tasks on Google, Amazon, eBay, Alibaba or other websites: open a site, search it, "
          "'open result 2', 'read this page', fill ONE field, or 'submit the form'. "
          "Pass the request in plain words, e.g. 'search for running shoes on ebay'.",
          {"task": S}, ["task"]),
    _tool("fill_form", "Fill several fields of the form on the current page (labels/placeholders → values).",
          {"fields": {"type": "object", "additionalProperties": {"type": "string"}}}, ["fields"]),
    _tool("youtube", "Search and play YouTube videos and control playback.",
          {"action": enum("open", "search", "play", "pause", "resume", "next", "mute", "unmute",
                          "volume_up", "volume_down", "forward", "rewind", "restart", "fullscreen"),
           "query": S, "index": {"type": "integer", "description": "result number to play"}},
          ["action"]),
    _tool("linkedin", "LinkedIn: open sections, search jobs, read a job, search people. Read-only.",
          {"action": enum("open", "search_jobs", "open_job", "search_people", "read"),
           "section": enum("feed", "jobs", "messages", "notifications", "network", "profile"),
           "keywords": S, "location": S, "work_type": enum("remote", "hybrid", "onsite"),
           "posted_within": enum("day", "week", "month"),
           "experience": enum("internship", "entry", "associate", "senior", "director"),
           "index": I, "query": S},
          ["action"]),
    _tool("xpertdigi",
          "The XpertDigi company website (xpertdigi.com; may be heard as 'expert digi'): pages, services, "
          "blog, careers, and the contact/quote form.",
          {"action": enum("open", "go_to", "services", "read", "blog", "careers", "contact"),
           "target": {"type": "string", "description": "page or service, e.g. SEO, AI automation, about"},
           "name": S, "email": S, "phone": S, "subject": S, "message": S},
          ["action"]),
    _tool("gmail",
          "Gmail: list/search/read emails, compose (with attachments), reply, forward, archive, labels, "
          "star, mark read/unread, trash, download attachments. Sending always waits for the user's "
          "confirmation. 'index' = number in the last list; omit to act on the email last opened.",
          {"action": enum("open", "list", "read", "search", "compose", "reply", "forward", "archive",
                          "mark_read", "mark_unread", "star", "unstar", "label", "labels", "trash",
                          "attachments"),
           "folder": enum("inbox", "unread", "starred", "sent", "important", "drafts", "spam"),
           "query": {"type": "string", "description": "Gmail search, e.g. 'from:ali has:attachment'"},
           "index": I, "to": S, "cc": S, "subject": S,
           "body": {"type": "string", "description": "complete email text with greeting and sign-off"},
           "attachments": {**LIST, "description": "file paths or names to attach"},
           "reply_all": B, "labels_add": LIST, "labels_remove": LIST},
          ["action"]),
    _tool("calendar",
          "Google Calendar: list events for a day/range, next event, create an event, delete an event.",
          {"action": enum("list", "next", "create", "delete"),
           "date": {"type": "string", "description": "YYYY-MM-DD (list)"},
           "days": I, "title": S,
           "start": {"type": "string", "description": "ISO 8601 local time, e.g. 2026-11-18T15:00"},
           "end": S, "duration_minutes": I, "attendees": LIST, "location": S, "description": S,
           "index": I},
          ["action"]),
    _tool("reminders", "Set, list, or cancel reminders that I announce at the right time.",
          {"action": enum("add", "list", "cancel"), "text": S,
           "when": {"type": "string", "description": "ISO 8601 local time"},
           "repeat": enum("none", "daily", "weekly", "weekdays"), "id": S},
          ["action"]),
    _tool("todos", "Manage the to-do list.",
          {"action": enum("add", "list", "complete", "remove", "clear_done"), "text": S,
           "due": {"type": "string", "description": "YYYY-MM-DD"},
           "priority": enum("high", "normal", "low"), "id": S},
          ["action"]),
    _tool("notes", "Take, list, read, or delete quick notes, or search them by meaning "
                   "(e.g. query 'money' finds a budget note).",
          {"action": enum("add", "list", "search", "read", "delete"), "title": S, "text": S,
           "query": S, "id": {"type": "string", "description": "note number from the list"}},
          ["action"]),
    _tool("code",
          "Write code with VS Code: create folders and code files (HTML, CSS, JS, Python...), "
          "open them in VS Code, run them (HTML opens in the browser), edit or read them. "
          "For 'make a file and run/show it' use ONE call with action=create (folder, filename, "
          "description, run=true). The tool writes the code itself from 'description', so describe "
          "what to build; don't put the code in the call. Bare folder names go to D:\\AgentProjects.",
          {"action": enum("create", "new_project", "write", "edit", "run", "open", "read"),
           "folder": {"type": "string", "description": "e.g. 'D:\\Portfolio' or a bare name"},
           "filename": {"type": "string", "description": "e.g. index.html, app.py"},
           "path": {"type": "string", "description": "full file path (write/edit/run/open/read)"},
           "description": {"type": "string", "description": "what the file should do / look like"},
           "instruction": {"type": "string", "description": "the change to make (edit)"},
           "run": B},
          ["action"]),
    _tool("maps",
          "Google Maps: show the route from a pick-up (origin) to a drop-off (destination) location "
          "and get the distance and travel time, or find a place on the map. Include the city in "
          "addresses when known. Omit origin to start from the user's current location.",
          {"action": enum("directions", "place", "open"),
           "origin": {"type": "string", "description": "pick-up location"},
           "destination": {"type": "string", "description": "drop-off location"},
           "mode": enum("driving", "walking", "bicycling", "transit", "two_wheeler"),
           "query": {"type": "string", "description": "place to find (action=place)"}},
          ["action"]),
    _tool("sticky_notes",
          "Windows Sticky Notes app (desktop sticky notes): write a NEW sticky note with the given text, "
          "list, read, search or delete existing ones, or just open the app. Use this whenever the user says "
          "'sticky note'; use 'notes' for the assistant's own saved notes.",
          {"action": enum("write", "list", "read", "search", "delete", "open"),
           "text": {"type": "string", "description": "full text to write; put each item on its own line"},
           "query": S, "id": {"type": "string", "description": "sticky note number from the list"}},
          ["action"]),
    _tool("memory",
          "Long-term memory that survives restarts. set_name: the user gives YOU (the assistant) a name, "
          "e.g. 'your name is Merry' or 'I'll call you Merry'. get_name: say your saved name. "
          "remember: save a fact about the user. recall: look facts up by meaning. forget: delete one.",
          {"action": enum("set_name", "get_name", "remember", "recall", "forget"),
           "name": S, "text": S, "query": S, "id": S},
          ["action"]),
    _tool("translate", "Translate text into another language and speak it in a native voice.",
          {"text": S, "target_language": S,
           "roman": {"type": "boolean", "description": "Roman Urdu/Hindi in Latin letters"}},
          ["text", "target_language"]),
    _tool("jobs_assistant",
          "Job assistant: search LinkedIn, Indeed and/or Rozee.pk AND score the jobs against the user's CV "
          "(action=score with keywords), write a tailored cover letter, or manage job alerts. Uses the resume uploaded in "
          "the app automatically; leave cv_path empty. Prefer this over linkedin when the user wants "
          "jobs matched/scored to their CV. Never applies to jobs.",
          {"action": enum("score", "cover_letter", "add_alert", "list_alerts", "remove_alert", "check_alerts"),
           "keywords": S, "location": S,
           "locations": {**LIST, "description": "several locations: one search each, e.g. ['Lahore', 'Remote']"},
           "platforms": {"type": "array", "items": {"type": "string", "enum": ["linkedin", "indeed", "rozee"]},
                         "description": "job sites to search (default linkedin); rozee = Rozee.pk, Pakistan only"},
           "work_type": enum("remote", "hybrid", "onsite"),
           "posted_within": enum("day", "week", "month"),
           "experience": enum("internship", "entry", "associate", "senior", "director"),
           "count": I, "index": I, "cv_path": S, "notes": S, "id": S},
          ["action"]),
    _tool("briefing",
          "Get the user's daily briefing (unread emails, today's calendar, reminders, to-dos). "
          "Relay its text faithfully; don't add anything it doesn't say.", {}),
]

_BY_NAME = {tool["function"]["name"]: tool for tool in TOOLS}

# Keywords that make a tool relevant. Sending only relevant tools keeps each
# request small — important on rate-limited plans (e.g. Groq free: 8K tokens/min).
TOOL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "youtube": ("youtube", "video", "play", "song", "music", "pause", "resume", "volume",
                "mute", "next", "skip", "full screen", "fullscreen", "rewind", "forward", "louder", "quieter"),
    "linkedin": ("linkedin", "job", "people", "network", "hiring", "recruiter", "profile"),
    "jobs_assistant": ("cv", "resume", "résumé", "cover letter", "score", "match", "alert", "job",
                       "indeed", "rozee"),
    "gmail": ("email", "e-mail", "mail", "inbox", "unread", "reply", "forward", "send", "label",
              "archive", "attachment", "star", "trash", "message from"),
    "calendar": ("calendar", "meeting", "event", "schedule", "appointment", "agenda", "invite", "free time"),
    "reminders": ("remind", "reminder", "alarm", "don't let me forget"),
    "todos": ("todo", "to-do", "to do", "task", "checklist"),
    "notes": ("note", "jot", "write down", "remember that", "find my note", "notes about"),
    "code": ("code", "vs code", "vscode", "visual studio", "html", "css", "javascript", ".js", ".py",
             "python file", "script", "web page", "webpage", "landing page", "run the file", "program",
             "create a file", "new file", "edit the file", "the button", "my file"),
    "maps": ("map", "pick up", "pickup", "pick-up", "drop off", "dropoff", "drop-off", "distance",
             "route", "directions", "how far", "how long to", "navigate", "location", "km", "kilomet"),
    "sticky_notes": ("sticky", "stickies", "post-it", "post it"),
    "memory": ("your name", "call you", "name you", "rename you", "who are you", "remember",
               "forget", "what do you know about me", "do you know my"),
    "document": ("document", "pdf", "docx", "word file", "summar", "report", "contract", ".txt"),
    "translate": ("translate", "translation", "urdu", "hindi", "arabic", "punjabi", "french",
                  "spanish", "german", "chinese", "how do you say", "in english"),
    "xpertdigi": ("xpertdigi", "xpert digi", "expert digi", "expert dg", "expertdigi", "xpert"),
    "browser": ("google", "amazon", "ebay", "alibaba", "website", "site", "search", "result",
                "page", "chrome", "browser", "shop", "price", "product", "open"),
    "fill_form": ("form", "fill", "field", "submit"),
    "web_search": ("search", "what is", "who is", "news", "weather", "latest", "look up", "how much"),
    "fetch_page": ("http", "www.", "url", "link"),
    "open_file": ("open", "file", "folder"),
    "list_directory": ("folder", "directory", "files in", "list files"),
    "create_folder": ("folder", "directory", "mkdir", "drive", "disk"),
    "launch_app": ("launch", "open", "start", "app", "notepad", "calculator"),
    "run_command": ("command", "terminal", "cmd", "powershell", "run "),
    "briefing": ("briefing", "brief me", "my day", "morning", "what's new", "catch me up"),
}
DEFAULT_TOOLS = ("web_search", "browser")


def select_tools(text: str, recent: list[str] | None = None, mode: str = "auto") -> list[dict]:
    """Tools relevant to `text` plus those used in the previous turn."""
    if mode == "all":
        return TOOLS
    lowered = text.lower()
    names = {
        name for name, keywords in TOOL_KEYWORDS.items()
        if any(keyword in lowered for keyword in keywords)
    }
    names.update(name for name in (recent or []) if name in _BY_NAME)
    if not names:
        names.update(DEFAULT_TOOLS)
    return [tool for name, tool in _BY_NAME.items() if name in names]
