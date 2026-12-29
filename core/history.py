"""The chat, kept in data/chat.json so it survives a restart. Written text only -
tool output (file contents, screenshots) is never stored. RESET deletes it."""
from __future__ import annotations

import json
import threading

from core.config import DATA_DIR, write_json

_FILE = DATA_DIR / "chat.json"
_KEEP = 60
_lock = threading.Lock()


def load() -> list[dict]:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def add(user: str, assistant: str) -> None:
    with _lock:
        write_json(_FILE, (load() + [{"role": "user", "text": user},
                                     {"role": "assistant", "text": assistant}])[-_KEEP:])


def clear() -> None:
    with _lock:
        _FILE.unlink(missing_ok=True)


def as_prompt(n: int = 12) -> str:
    return "\n".join(f"{m['role']}: {m['text'][:400]}" for m in load()[-n:]) or "(none)"
