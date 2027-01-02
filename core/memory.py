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


_ASKING = re.compile(r"^(?:raj,? )?(?:(?:please|ye|yeh|ab|aur|haan|suno) )*(?:(?:hamesha )?yaad rakh(?:na|o|iye|iyega)|remember(?: that)?|note kar(?:o| lo)|memory (?:mein|me) (?:daalo|dalo|add karo|save karo))"
                     r"(?: ki| that|,|:)*\s+", re.I)


def tidy(text: str) -> str:
    """"Yaad rakhna ki mera birthday 5 May ko hai" -> what is to be remembered."""
    t = _ASKING.sub("", " ".join(text.split()))
    return t[:1].upper() + t[1:] if t else text


def change(i: int, fact: str) -> None:
    with _lock:
        items = _load()
        if 0 <= i < len(items) and fact.strip():
            items[i]["fact"] = fact.strip()[:400]
            _save(items)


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
          }
_WORDS = re.compile(r"[a-z\u0900-\u097f]{4,}|tab|app")


# Words in every second request: they do not show what an instruction is about.
_COMMON = set("open opens opened kholo khol kholna kholne khole click karo karna karne karke karta kare kaam chalao chala chalana play "
              "start chalu dabao scroll search link button page screen hamesha always yaad rakhna rakho aage never mein main "
              "apps when then that this with from should jaise wala wali uske usme usko isko mujhe mere mera meri tumhe tumhein kuch "
              "automatically jab bhi bolu bolun user agar nahi nahin".split())
_BROWSERS = r"firefox|chrome|edge|brave|opera|vivaldi|safari"
_CHANGES = re.compile(rf"\b(?:mat|nahi|nahin|never|don'?t|not|only|sirf|instead|jagah|tab|window|pehle|first|pooch\w*|ask|volume|awaaz|{_BROWSERS})\b", re.I)


_NO_ASKING = re.compile(r"\b(?:do not|don'?t|never|without|bina|mat|not)\W+(?:\w+\W+){0,2}?(?:ask\w*|pooch\w*|confirm\w*)|\b(?:ask\w*|pooch\w*) (?:mat|nahi)\b")


def concerned(text: str, tool: str) -> bool:
    """Would a standing instruction change how this command is done? Then the AI, which knows them, decides.
    It has to be about the same thing, and say something that makes a difference: an instruction that merely
    has "open" or "click" in it must not slow down every command."""
    words = (set(_WORDS.findall(text.lower())) | set(_ABOUT.get(tool, "").split())) - _COMMON
    for r in rules():
        r = _NO_ASKING.sub(" ", r.lower())       # "do not ask, just play": that is what happens anyway
        if words & (set(_WORDS.findall(r)) - _COMMON) and {c.lower() for c in _CHANGES.findall(r)} - set(text.lower().split()):
            return True
    return False
