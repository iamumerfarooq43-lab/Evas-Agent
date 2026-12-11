"""
utils/storage.py

Tiny thread-safe JSON storage for reminders, to-dos, job alerts, and state.
Files live in DATA_DIR (default ./data) and are written atomically.
"""

import json
import os
import threading
from pathlib import Path
from typing import Any

from config import settings

_lock = threading.RLock()


def data_path(name: str) -> Path:
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return settings.DATA_DIR / name


def load_json(name: str, default: Any) -> Any:
    path = data_path(name)
    with _lock:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return default
        except (OSError, ValueError):
            return default


def save_json(name: str, data: Any) -> None:
    path = data_path(name)
    with _lock:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)


def update_json(name: str, default: Any, mutate) -> Any:
    """Load, mutate in place (mutate(data) may return a value), and save atomically."""
    with _lock:
        data = load_json(name, default)
        result = mutate(data)
        save_json(name, data)
        return result


def next_id(items: list[dict]) -> int:
    return max((int(item.get("id", 0)) for item in items), default=0) + 1
