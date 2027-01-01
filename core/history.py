"""The chat, kept in data/chat.json so the AI still knows it after a restart (the window starts
empty). data/open.json holds the requests being worked on right now: whatever is still in it at the
next start was cut off when ROBOO closed. Written text only - tool output (file contents,
screenshots) is never stored. RESET deletes both."""
from __future__ import annotations

import json
import threading
import time

from core import redact
from core.config import DATA_DIR, write_json

_FILE = DATA_DIR / "chat.json"
_KEEP = 60
_lock = threading.RLock()
_session: list[dict] = []                        # what was said since ROBOO was opened


def load() -> list[dict]:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def session() -> list[dict]:
    return list(_session)


def add(user: str, assistant: str) -> None:
    pair = [{"role": "user", "text": user}, {"role": "assistant", "text": assistant}]
    with _lock:
        _session.extend(pair)
        write_json(_FILE, (load() + pair)[-_KEEP:])


def clear() -> None:
    with _lock:
        _session.clear()
        _FILE.unlink(missing_ok=True)
        _open_file().unlink(missing_ok=True)


def as_prompt(n: int = 12) -> str:
    return redact.hide("\n".join(f"{m['role']}: {m['text'][:400]}" for m in load()[-n:])) or "(none)"


# -- requests being worked on ------------------------------------------------------
def _open_file():
    return _FILE.with_name("open.json")


def _open() -> dict:
    try:
        return json.loads(_open_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def begin(key: str, text: str, overheard: bool = False) -> None:
    with _lock:
        write_json(_open_file(), {**_open(), key: {"text": text, "at": time.time(), "overheard": overheard, "steps": {}}})


def step(key: str, what: str, how: str = "started, perhaps not finished") -> None:
    with _lock:
        d = _open()
        if key in d:
            d[key]["steps"][what] = how
            write_json(_open_file(), d)


def end(key: str) -> None:
    with _lock:
        d = _open()
        if d.pop(key, None) is not None:
            write_json(_open_file(), d)


def take_open() -> list[dict]:
    """At the start: what was cut off within the last day. It goes into the chat, so it stays known."""
    with _lock:
        cut = [r for r in _open().values() if time.time() - r["at"] < 86400 and (r["steps"] or not r["overheard"])]
        _open_file().unlink(missing_ok=True)
        for r in cut:
            r["done"] = "; ".join(f"{k}: {v}" for k, v in r["steps"].items()) or "nothing yet"
            pair = [{"role": "user", "text": r["text"]},
                    {"role": "assistant", "text": f"(ROBOO was closed before this was finished. Steps so far: {r['done']})"}]
            write_json(_FILE, (load() + pair)[-_KEEP:])
        return cut
