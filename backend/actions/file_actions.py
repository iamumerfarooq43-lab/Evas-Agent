"""
actions/file_actions.py

Handles file and directory operations:
  - Opening a file with the default system application
  - Listing the contents of a directory
"""

import os
import subprocess
from pathlib import Path

from utils.logger import logger
from utils.helpers import format_list


def find_file(filepath: str) -> Path | None:
    """Resolve a path or bare filename, searching the usual user folders."""
    if not filepath:
        return None
    path = Path(str(filepath).strip().strip('"')).expanduser()
    if path.exists():
        return path
    name = path.name
    home = Path.home()
    roots = [
        home / "Desktop", home / "Documents", home / "Downloads",
        home / "OneDrive" / "Desktop", home / "OneDrive" / "Documents", home,
    ]
    for root in roots:
        if not root.exists():
            continue
        direct = root / name
        if direct.exists():
            return direct
    for root in roots[:-1]:            # recursive search, skipping all of home
        if not root.exists():
            continue
        for found in root.rglob(name):
            return found
    return None


def open_file(filepath: str) -> str:
    """
    Open a file or folder using the OS default application.

    Strategy:
      1. Try the path as given.
      2. Search common user directories (Desktop, Documents, Downloads,
         home root) for a matching filename.

    Args:
        filepath: Absolute path, relative path, or just a filename.

    Returns:
        Status message string.
    """
    path = Path(filepath).expanduser()

    # ── If path exists directly, open it ──────────────────────────────────────
    if path.exists():
        _os_open(path)
        return f"✅ Opened: `{path}`"

    # ── Otherwise, search common locations ────────────────────────────────────
    name = path.name  # just the filename component
    search_roots = [
        Path.home(),
        Path.home() / "Desktop",
        Path.home() / "Documents",
        Path.home() / "Downloads",
        Path("C:/Users") / os.getenv("USERNAME", ""),
    ]

    for root in search_roots:
        if not root.exists():
            continue
        for found in root.rglob(name):
            logger.info(f"[file_actions] Found file at: {found}")
            _os_open(found)
            return f"✅ Found and opened: `{found}`"

    return f"❌ File not found: `{filepath}`. Please check the name or path."


def list_directory(dirpath: str = ".") -> str:
    """
    List the contents of a directory.

    Args:
        dirpath: Path to the directory (defaults to current directory).

    Returns:
        Formatted string listing files and sub-folders.
    """
    path = Path(dirpath).expanduser()

    if not path.exists():
        return f"❌ Directory not found: `{dirpath}`"

    if not path.is_dir():
        return f"❌ `{dirpath}` is a file, not a directory."

    try:
        entries = sorted(path.iterdir(), key=lambda e: (e.is_file(), e.name.lower()))
        folders = [f"📁 {e.name}/" for e in entries if e.is_dir()]
        files   = [f"📄 {e.name}" for e in entries if e.is_file()]
        all_items = folders + files
        result = f"📂 Contents of `{path.resolve()}`:\n" + format_list(all_items)
        logger.debug(f"[file_actions] Listed {len(all_items)} items in {path}")
        return result
    except PermissionError:
        return f"❌ Permission denied: cannot read `{dirpath}`"


def create_folder(dirpath: str) -> str:
    """
    Create a folder (and any missing parent folders).

    A bare name like "Projects" is created on the Desktop; a full path like
    "C:\\Reports\\2026" or "D:\\Work" is used as given.
    """
    path = resolve_path(dirpath)
    if path is None:
        return "❌ Please tell me the folder name or path."

    if path.exists():
        if path.is_dir():
            return f"📁 The folder already exists: `{path}`"
        return f"❌ A file with that name already exists: `{path}`"
    try:
        path.mkdir(parents=True)
    except PermissionError:
        return (
            f"❌ Windows denied permission to create `{path}`. Try another location "
            "or run the agent as administrator."
        )
    except OSError as exc:
        return f"❌ Could not create `{path}`: {exc}"
    logger.info(f"[file_actions] Created folder: {path}")
    return f"✅ Created folder: `{path}`"


def desktop_dir() -> Path:
    desktop = Path.home() / "Desktop"
    return desktop if desktop.exists() else Path.home() / "OneDrive" / "Desktop"


def resolve_path(raw: str, base: Path | None = None) -> Path | None:
    """
    Normalise a spoken/typed path. A bare name ("Projects") goes under `base`
    (default: Desktop); "D:" or "D:Work" become "D:\\" and "D:\\Work".
    """
    raw = (raw or "").strip().strip('"')
    if not raw:
        return None
    path = Path(os.path.expandvars(raw)).expanduser()
    if not path.is_absolute() and not path.drive:
        path = (base or desktop_dir()) / path
    elif path.drive and not path.root:          # "C:Reports" → "C:\Reports"
        path = Path(path.drive + "\\") / path.relative_to(path.drive)
    return path


# ── Internal ──────────────────────────────────────────────────────────────────

def _os_open(path: Path) -> None:
    """Open a path with the OS default handler (Windows)."""
    logger.info(f"[file_actions] Opening: {path}")
    os.startfile(str(path))  # Windows built-in; works for files and folders

