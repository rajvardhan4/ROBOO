"""Reminders in data/reminders.json. They survive a restart: one that came due
while ROBOO was closed is delivered at the next start."""
from __future__ import annotations

import json
import threading
import time
from typing import Callable

from core.config import DATA_DIR, write_json

_FILE = DATA_DIR / "reminders.json"
_lock = threading.Lock()


def _load() -> list[dict]:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def add(minutes: float, message: str) -> None:
    with _lock:
        write_json(_FILE, _load() + [{"due": time.time() + max(0.05, minutes) * 60,
                                      "message": message}])


def take_due(now: float | None = None) -> list[dict]:
    """Remove and return everything that is due."""
    now = now or time.time()
    with _lock:
        items = _load()
        due = [r for r in items if r["due"] <= now]
        if due:
            write_json(_FILE, [r for r in items if r["due"] > now])
        return due


def run(deliver: Callable[[str, bool], None]) -> None:
    """Deliver due reminders forever: deliver(message, was_late)."""
    while True:
        for r in take_due():
            deliver(r["message"], time.time() - r["due"] > 60)
        time.sleep(1)
