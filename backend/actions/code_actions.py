"""
actions/code_actions.py

Write code with the agent and show it in VS Code:

    create  → make a folder, generate a file from a description, save it,
              open it in VS Code and (optionally) run it
    write   → generate/save one file        edit → change an existing file
    run     → HTML in the agent's Chrome tab (console errors reported);
              Python / Node scripts only after the user says "yes"
    open / read / new_project

Code is written to disk (VS Code reloads changed files by itself) instead of
being typed into the editor, which would break on focus changes and
auto-complete. Generation uses a separate, history-free LLM call, and only a
short summary goes back into the chat, to keep token use low.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError

from actions import confirmation
from actions.file_actions import resolve_path
from agent.llm_client import complete
from config import settings
from utils.helpers import truncate
from utils.logger import logger

TAB = "code"
ALLOWED_EXT = {".html", ".htm", ".css", ".js", ".ts", ".py", ".json", ".md", ".txt"}
MAX_FILE_BYTES = 200_000
RUN_TIMEOUT = 30
# cmd.exe metacharacters: VS Code's CLI is a .cmd file, so never pass these.
_UNSAFE_CHARS = set('&|<>^%!"\n\r')

LANGUAGES = {
    ".html": "HTML", ".htm": "HTML", ".css": "CSS", ".js": "JavaScript", ".ts": "TypeScript",
    ".py": "Python", ".json": "JSON", ".md": "Markdown", ".txt": "plain text",
}

_WRITE_PROMPT = (
    "You are an expert developer. Write ONE complete, working {lang} file named {name}.\n"
    "Output ONLY the raw file contents: no explanation, no markdown fences.\n"
    "{extra}"
)
_HTML_EXTRA = (
    "Make it a single self-contained page (inline <style> and <script>, no build step), "
    "modern, clean and responsive, with a <title> and a viewport meta tag."
)
_EDIT_PROMPT = (
    "You are an expert developer. Apply the requested change to the {lang} file below and "
    "return the COMPLETE updated file. Keep everything else unchanged. "
    "Output ONLY the raw file contents: no explanation, no markdown fences."
)

_last_html: Path | None = None
_errors: list[str] = []


# ── Paths & safety ────────────────────────────────────────────────────────────

def _roots() -> list[Path]:
    return [r.resolve() for r in settings.CODE_ROOTS]


def default_base() -> Path:
    """Where bare names go: D:\\AgentProjects if D: exists, else the first root."""
    d = Path("D:\\")
    if d.exists():
        return d / "AgentProjects"
    return _roots()[0] if _roots() else Path.home() / "Desktop"


def _blocked() -> list[Path]:
    return [
        Path("C:\\Windows"), Path("C:\\Program Files"), Path("C:\\Program Files (x86)"),
        Path("C:\\ProgramData"),
        settings.ROOT_DIR.parent.resolve(),   # the whole project: backend + frontend
    ]


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def check_path(path: Path, is_file: bool = True) -> str | None:
    """Return an error message if the agent must not write/run here."""
    if any(c in _UNSAFE_CHARS for c in str(path)):
        return "That path has special characters I can't use. Please use letters, numbers, spaces, - or _."
    resolved = path.resolve()
    if any(_inside(resolved, b.resolve()) for b in _blocked()):
        return f"For safety I won't write inside {resolved.parent if is_file else resolved}."
    if not any(_inside(resolved, root) for root in _roots()):
        allowed = ", ".join(str(r) for r in _roots())
        return f"I can only write code inside: {allowed}. (Change CODE_ROOTS in .env to allow more.)"
    if is_file and resolved.suffix.lower() not in ALLOWED_EXT:
        return f"I can only create code files ({', '.join(sorted(ALLOWED_EXT))})."
    return None


def _file_path(args: dict) -> Path | None:
    """Path from `path`, or `folder` + `filename`."""
    if args.get("path"):
        return resolve_path(str(args["path"]), default_base())
    if args.get("filename"):
        folder = resolve_path(str(args.get("folder") or ""), default_base()) or default_base()
        return folder / str(args["filename"]).strip()
    return None


# ── VS Code ───────────────────────────────────────────────────────────────────

def _editor() -> str | None:
    found = shutil.which(settings.CODE_EDITOR)
    if found:
        return found
    import os
    fallback = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Microsoft VS Code" / "bin" / "code.cmd"
    return str(fallback) if fallback.exists() else None


def open_in_vscode(target: Path, folder: Path | None = None) -> bool:
    exe = _editor()
    if exe is None:
        logger.warning("[code] VS Code CLI not found.")
        return False
    cmd = [exe, "--reuse-window"]
    if folder is not None:
        cmd.append(str(folder))
    cmd += ["--goto", str(target)] if target.is_file() else [str(target)]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


# ── Code generation ───────────────────────────────────────────────────────────

_FENCE = re.compile(r"```[\w+-]*\s*\n(.*?)\n?```", re.S)


def clean_code(text: str) -> str:
    """Remove markdown fences the model sometimes adds anyway."""
    text = text.strip()
    match = _FENCE.search(text)
    if match and (text.startswith("```") or len(match.group(1)) > len(text) * 0.6):
        text = match.group(1)
    return text.strip() + "\n"


def generate(path: Path, description: str) -> str:
    lang = LANGUAGES.get(path.suffix.lower(), "code")
    extra = _HTML_EXTRA if lang == "HTML" else ""
    code = complete(
        [
            {"role": "system", "content": _WRITE_PROMPT.format(lang=lang, name=path.name, extra=extra)},
            {"role": "user", "content": description},
        ],
        max_tokens=settings.CODE_MAX_TOKENS,
        temperature=0.2,
    )
    return clean_code(code)


def _edit_code(path: Path, instruction: str) -> str:
    lang = LANGUAGES.get(path.suffix.lower(), "code")
    current = path.read_text(encoding="utf-8")
    code = complete(
        [
            {"role": "system", "content": _EDIT_PROMPT.format(lang=lang)},
            {"role": "user", "content": f"Change: {instruction}\n\nCurrent file {path.name}:\n{current}"},
        ],
        max_tokens=settings.CODE_MAX_TOKENS,
        temperature=0.2,
    )
    return clean_code(code)


def _save(path: Path, code: str) -> str:
    data = code.encode("utf-8")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("the generated file is too large")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    logger.info(f"[code] Saved {path} ({len(data)} bytes)")
    lines = code.count("\n")
    opened = open_in_vscode(path, path.parent)
    return f"Saved {path.name} ({lines} lines) in {path.parent}" + (", opened in VS Code." if opened else ". (VS Code CLI not found, so I couldn't open it.)")


# ── Running ───────────────────────────────────────────────────────────────────

def _watch_errors(page) -> None:
    if getattr(page, "_agent_watch", False):
        return
    page.on("console", lambda msg: msg.type == "error" and _errors.append(msg.text))
    page.on("pageerror", lambda exc: _errors.append(str(exc)))
    page._agent_watch = True


def run_html(path: Path) -> str:
    global _last_html
    from actions.browser_session import get_page, goto

    page = get_page(TAB)
    _watch_errors(page)
    _errors.clear()
    goto(page, path.resolve().as_uri())
    page.wait_for_timeout(1200)
    _last_html = path.resolve()
    title = page.title() or path.name
    if _errors:
        listed = "\n".join(f"- {truncate(e, 200)}" for e in _errors[:5])
        return f"Opened “{title}” in the browser, but the page has {len(_errors)} error(s):\n{listed}"
    return f"Opened “{title}” in the browser. No errors."


def _run_script(path: Path) -> str:
    if path.suffix.lower() == ".py":
        cmd = [sys.executable, str(path)]
    else:
        node = shutil.which("node")
        if not node:
            return "Node.js isn't installed, so I can't run JavaScript files."
        cmd = [node, str(path)]
    try:
        result = subprocess.run(cmd, cwd=path.parent, capture_output=True, text=True, timeout=RUN_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"{path.name} was still running after {RUN_TIMEOUT} seconds, so I stopped it."
    output = truncate((result.stdout + result.stderr).strip() or "(no output)", 3000)
    status = "ran successfully" if result.returncode == 0 else f"failed (exit code {result.returncode})"
    return f"{path.name} {status}. Output:\n{output}"


def run(path: Path) -> str:
    if not path.exists():
        return f"I can't find {path}."
    suffix = path.suffix.lower()
    if suffix in {".html", ".htm"}:
        return run_html(path)
    if suffix in {".py", ".js"}:
        if error := check_path(path):
            return error
        return confirmation.request(f"Run {path.name}?", execute=lambda: _run_script(path))
    return f"I can only run HTML, Python or JavaScript files, not {suffix} files."


# ── Tool entry point ──────────────────────────────────────────────────────────

def _write_flow(path: Path, description: str, then_run: bool) -> str:
    """Generate → save → open in VS Code → optionally run."""
    def do() -> str:
        result = _save(path, generate(path, description))
        if then_run and path.suffix.lower() in {".html", ".htm", ".py", ".js"}:
            result += "\n" + run(path)
        return result

    if path.exists():
        return confirmation.request(f"{path.name} already exists in {path.parent}. Overwrite it?", execute=do)
    return do()


def code_action(args: dict) -> str:
    """
    args: action create|new_project|write|edit|run|open|read,
          folder, filename, path, description, content, instruction, run (bool)
    """
    action = str(args.get("action") or "create").lower()
    try:
        if action == "new_project":
            folder = resolve_path(str(args.get("folder") or args.get("path") or ""), default_base())
            if folder is None:
                return "What should the project folder be called?"
            if error := check_path(folder, is_file=False):
                return error
            folder.mkdir(parents=True, exist_ok=True)
            opened = open_in_vscode(folder)
            return f"Created the project folder {folder}" + (" and opened it in VS Code." if opened else ".")

        if action == "create" and not args.get("filename") and not args.get("path"):
            args = {**args, "filename": "index.html"}
        path = _file_path(args)
        if path is None:
            return "Which file? Tell me the folder and file name."
        if error := check_path(path):
            return error

        if action in {"create", "write"}:
            content = args.get("content")
            description = str(args.get("description") or "").strip()
            then_run = action == "create" and args.get("run", True) is not False
            if content and not description:
                def do() -> str:
                    result = _save(path, str(content))
                    return result + ("\n" + run(path) if then_run else "")
                if path.exists():
                    return confirmation.request(f"{path.name} already exists. Overwrite it?", execute=do)
                return do()
            if not description:
                return "What should the file do? Describe it in a sentence or two."
            return _write_flow(path, description, then_run)

        if action == "edit":
            instruction = str(args.get("instruction") or args.get("description") or "").strip()
            if not path.exists():
                return f"I can't find {path}. Create it first."
            if not instruction:
                return "What should I change?"
            if path.stat().st_size > 60_000:
                return "That file is too big for me to edit safely."
            result = _save(path, _edit_code(path, instruction))
            if _last_html is not None and path.resolve() == _last_html:
                result += "\n" + run_html(path)
            return "Updated. " + result

        if action == "run":
            return run(path)

        if action == "open":
            if not path.exists():
                return f"I can't find {path}."
            return f"Opened {path.name} in VS Code." if open_in_vscode(path, path.parent) else "I couldn't find VS Code."

        if action == "read":
            if not path.exists():
                return f"I can't find {path}."
            return f"{path} ({path.stat().st_size} bytes):\n" + truncate(path.read_text(encoding="utf-8"), 5000)

        return f"I don't know the code action “{action}”."
    except PlaywrightError as exc:
        logger.exception(f"[code] Browser failed: {exc}")
        return f"I saved the file, but the browser failed to open it: {exc}"
    except (OSError, ValueError) as exc:
        logger.exception(f"[code] Failed: {exc}")
        return f"Code action failed: {exc}"
