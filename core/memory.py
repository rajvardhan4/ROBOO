"""Long-term memory: a list of facts in data/memory.json."""
from __future__ import annotations

import json
import re
import threading
import time

from core.config import DATA_DIR, write_json

_FILE = DATA_DIR / "memory.json"
_lock = threading.Lock()


def _load() -> list[dict]:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save(items: list[dict]) -> None:
    write_json(_FILE, items)


def facts() -> list[dict]:
    with _lock:
        return _load()


def add(fact: str, rule: bool = False) -> None:
    """`rule`: how to behave from now on ("reply in English", "never open a new tab")."""
    fact = fact.strip()
    with _lock:
        items = _load()
        if any(i["fact"].lower() == fact.lower() for i in items):
            return
        items.append({"fact": fact, "at": time.strftime("%Y-%m-%d"), **({"rule": True} if rule else {})})
        _save(items)


def remove(text: str) -> int:
    with _lock:
        items = _load()
        keep = [i for i in items if text.lower() not in i["fact"].lower()]
        _save(keep)
        return len(items) - len(keep)


def delete_index(i: int) -> None:
    with _lock:
        items = _load()
        if 0 <= i < len(items):
            items.pop(i)
            _save(items)


def as_prompt() -> str:
    items = [i for i in facts() if not i.get("rule")]
    return "\n".join(f"- {i['fact']}" for i in items[-80:]) or "(nothing yet)"


def rules() -> list[str]:
    return [i["fact"] for i in facts() if i.get("rule")]


def rules_prompt() -> str:
    return "\n".join(f"- {r}" for r in rules()[-40:]) or "(none yet)"


# Words that say what a tool is about, to see whether a standing instruction concerns it.
_ABOUT = {"play_youtube": "youtube song gaana gaane gana video music", "media_control": "song gaana gaane gana video music",
          "set_volume": "volume awaaz awaz sound", "open_url": "browser chrome firefox edge brave tab website link",
          "open_app": "app apps open kholna kholo"}
_WORDS = re.compile(r"[a-z\u0900-\u097f]{4,}|tab|app")


def concerned(text: str, tool: str) -> bool:
    """Does a standing instruction touch this command? Then the AI, which knows them, decides."""
    words = set(_WORDS.findall(text.lower())) | set(_ABOUT.get(tool, "").split())
    return any(words & set(_WORDS.findall(r.lower())) for r in rules())
