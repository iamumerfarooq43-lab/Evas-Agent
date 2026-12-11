"""
actions/system_actions.py

Handles system-level operations:
  - Launching applications by name
  - Running arbitrary shell commands (with safety checks)
"""

import subprocess
import shutil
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

# Commands that are explicitly blocked for safety
BLOCKED_COMMANDS = {
    "rm", "del", "rmdir", "format",
    "shutdown", "restart", "reboot",
    "reg", "regedit", "net user",
}


def launch_app(app_name: str) -> str:
    """
    Launch an application by its common name.

    Args:
        app_name: Human-readable app name (case-insensitive).

    Returns:
        Status message.
    """
    key = app_name.strip().lower()
    executable = APP_MAP.get(key, key)  # fall back to treating name as executable

    logger.info(f"[system_actions] Launching app: '{executable}'")

    try:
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
    Run a shell command and return its output (stdout + stderr).

    Blocked commands are rejected before execution.

    Args:
        command: Shell command string.

    Returns:
        Command output or error message.
    """
    # Safety check
    first_token = command.strip().split()[0].lower() if command.strip() else ""
    if first_token in BLOCKED_COMMANDS:
        return (
            f"🚫 Command `{first_token}` is blocked for safety reasons.\n"
            "Please run it manually in a terminal."
        )

    logger.info(f"[system_actions] Running command: '{command}'")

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

