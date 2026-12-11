"""
utils/keyboard_input.py

Non-blocking keyboard input for voice mode: press Enter to wake the agent,
or type a command instead of speaking it.
"""

import queue
import sys
import threading


class KeyboardReader:
    """Reads terminal lines on a background thread."""

    def __init__(self) -> None:
        self.lines: "queue.Queue[str]" = queue.Queue()
        self.event = threading.Event()      # set while a typed line is waiting

    def start(self) -> "KeyboardReader":
        threading.Thread(target=self._run, name="keyboard", daemon=True).start()
        return self

    def _run(self) -> None:
        while True:
            try:
                line = sys.stdin.readline()
            except (OSError, ValueError):
                return
            if line == "":                  # EOF (stdin closed)
                return
            self.lines.put(line.rstrip("\r\n"))
            self.event.set()

    def get(self) -> str | None:
        """Return the next typed line, or None if nothing was typed."""
        try:
            line = self.lines.get_nowait()
        except queue.Empty:
            line = None
        if self.lines.empty():
            self.event.clear()
        return line


class AnyEvent:
    """Looks like a threading.Event that is set when any of `events` is set."""

    def __init__(self, *events) -> None:
        self.events = [e for e in events if e is not None]

    def is_set(self) -> bool:
        return any(e.is_set() for e in self.events)
