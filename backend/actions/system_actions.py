"""
actions/system_actions.py

Handles system-level operations:
  - Launching applications by name
  - Running allow-listed, read-only shell commands after the user confirms
"""

import re
import subprocess
import shutil

from actions import confirmation
from config import settings
from utils.guardrails import audit
from utils.logger import logger


# ── App name → executable mapping (extend as needed) ──────────────────────────
APP_MAP: dict[str, str] = {
    # Browsers
    "chrome":        "chrome",
    "google chrome": "chrome",
    "firefox":       "firefox",
    "edge":          "msedge",
    # Editors / IDEs
    "notepad":       "notepad",
    "notepad++":     "notepad++",
    "vscode":        "code",
    "vs code":       "code",
    "visual studio code": "code",
    # Office / productivity
    "word":          "winword",
    "excel":         "excel",
    "powerpoint":    "powerpnt",
    # System
    "calculator":    "calc",
    "file explorer": "explorer",
    "explorer":      "explorer",
    "paint":         "mspaint",
    "cmd":           "cmd",
    "terminal":      "wt",        # Windows Terminal
    "powershell":    "powershell",
    "task manager":  "taskmgr",
}

# ── Safety ────────────────────────────────────────────────────────────────────
# Allow-list: only these read-only programs may run, and only after the user
# says "yes". A block-list can never name every dangerous command
# ("cmd /c del", "powershell Remove-Item", …); an allow-list refuses them all.
SAFE_COMMANDS = {
    "ipconfig", "systeminfo", "tasklist", "whoami", "hostname", "ver",
    "ping", "dir", "where", "nslookup", "tracert", "netstat", "getmac",
}

# Characters that chain, redirect or expand commands in cmd.exe.
_SHELL_META = re.compile(r"[&|;<>`^%$()!\r\n\"]")
_SAFE_APP_NAME = re.compile(r"^[\w .+-]{1,60}$")


def _command_problem(command: str) -> str | None:
    """Why a command is refused, or None when it may be offered for confirmation."""
    if not settings.SYSTEM_COMMANDS_ENABLED:
        return "Running commands is switched off (SYSTEM_COMMANDS_ENABLED=false)."
    text = command.strip()
    if not text:
        return "Which command should I run?"
    if _SHELL_META.search(text):
        return "🚫 That command uses special shell characters (& | > etc.), so I won't run it. Please run it yourself in a terminal."
    program = text.split()[0].lower()
    program = program[:-4] if program.endswith(".exe") else program
    if program not in SAFE_COMMANDS:
        return (
            f"🚫 `{program}` is not on my list of safe commands, so please run it yourself in a terminal.\n"
            f"Allowed: {', '.join(sorted(SAFE_COMMANDS))}."
        )
    return None


def launch_app(app_name: str) -> str:
    """
    Launch an application by its common name.

    Known names come from APP_MAP; other names must be a plain program name
    found on PATH (no paths, arguments or shell characters).

    Args:
        app_name: Human-readable app name (case-insensitive).

    Returns:
        Status message.
    """
    key = app_name.strip().lower()
    executable = APP_MAP.get(key)
    if executable is None:
        if not _SAFE_APP_NAME.fullmatch(key) or not shutil.which(key):
            audit("launch_app.refused", name=app_name)
            return f"🚫 I don't know an app called “{app_name}”. Please open it yourself."
        executable = key

    logger.info(f"[system_actions] Launching app: '{executable}'")
    audit("launch_app", name=app_name, executable=executable)

    try:
        # shell=True is safe here: `executable` is a fixed APP_MAP value or a
        # plain name matching _SAFE_APP_NAME (and needed for .cmd shims like `code`).
        subprocess.Popen(
            executable,
            shell=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return f"✅ Launched: **{app_name}**"
    except Exception as exc:
        logger.error(f"[system_actions] Launch failed: {exc}")
        return f"❌ Could not launch `{app_name}`: {exc}"


def run_command(command: str) -> str:
    """
    Prepare a shell command; it runs only after the user says "yes".

    Only allow-listed, read-only programs without shell operators are accepted.

    Args:
        command: Shell command string.

    Returns:
        A confirmation question, or why the command was refused.
    """
    problem = _command_problem(command)
    if problem:
        audit("run_command.refused", command=command, reason=problem)
        return problem
    command = command.strip()
    return confirmation.request(
        f"I'd like to run the command `{command}`. Shall I run it?",
        execute=lambda: _execute_command(command),
    )


def _execute_command(command: str) -> str:
    # Re-check at run time (settings could have changed meanwhile).
    problem = _command_problem(command)
    if problem:
        return problem
    logger.info(f"[system_actions] Running command: '{command}'")
    audit("run_command", command=command)

    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
        output = (result.stdout + result.stderr).strip()
        if not output:
            output = "(Command ran with no output)"
        return f"💻 Output:\n```\n{output}\n```"
    except subprocess.TimeoutExpired:
        return "⏱️ Command timed out after 15 seconds."
    except Exception as exc:
        logger.error(f"[system_actions] Command failed: {exc}")
        return f"❌ Command failed: {exc}"
