"""Words the speech service keeps getting wrong, as the user corrected them: "flood" -> "Claude" (data/words.json).
They are put right before anything else looks at the sentence."""
from __future__ import annotations

import difflib
import json
import re
import threading

from core import hindi, memory
from core.config import DATA_DIR, write_json

_FILE = DATA_DIR / "words.json"
_lock = threading.Lock()


def every() -> dict[str, str]:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def add(heard: str, meant: str) -> str:
    """Returns why not, or ""."""
    heard, meant = (" ".join(re.sub(r"[.,!?।]", " ", x).split()) for x in (heard, meant))
    if not heard or not meant or heard.lower() == meant.lower():
        return "Dono shabd likho: kya sunta hai, aur asal mein kya hai."
    if len(heard) < 3 or all(w in _everyday() for w in hindi.romanise(heard).lower().split()):
        return f"'{heard}' roz ka shabd hai, use badalne se doosre commands bigad jayenge."
    with _lock:
        write_json(_FILE, {**every(), heard.lower(): meant[:60]})
    return ""


def remove(heard: str) -> None:
    with _lock:
        write_json(_FILE, {k: v for k, v in every().items() if k != heard.lower()})


def _everyday() -> set[str]:
    return set(hindi._WORDS.values()) | memory._COMMON


def _swap(text: str, heard: str, meant: str) -> str:
    return re.sub(rf"(?<![\w\u0900-\u097f]){re.escape(heard)}(?![\w\u0900-\u097f])", lambda _: meant, text, flags=re.I)


def fix(text: str) -> str:
    for heard, meant in every().items():
        text = _swap(text, heard, meant)
    return text


_JAB = re.compile(r"^(?:jab |agar )?(?:bhi )?(?:tum(?:ko|he|hein)? |tujhe )?(?P<heard>.+?) (?:suno|sunna|sune|sunai (?:de|aaye)),? (?:to|toh|tab) (?:use |usko )?"
                  r"(?P<meant>.+?) (?:samajhna|samjhna|samjho|samajh lena|samjh lena)$", re.I)
_BOLA = re.compile(r"^(?:(?P<heard>.+?) nahi+n?,? )?(?:maine |mene |main ne |mai ne )?(?P<meant>.+?) (?:bola|kaha) (?:tha|hai|hu|hoon)(?:,? (?P<heard2>.+?) nahi+n?)?$", re.I)
_ENGLISH = re.compile(r"^(?:no,? )?i (?:said|meant) (?P<meant>.+?)(?:,? not (?P<heard>.+))?$", re.I)


def correction(text: str, last: str) -> tuple[str, str] | None:
    """(heard, meant) when the user corrects what was heard in `last`: "maine Claude bola tha, flood nahi"."""
    t = re.sub(r"[.!?।]+$", "", " ".join(text.split())).strip()
    t = t if t.isascii() else hindi.romanise(t)
    m = _JAB.match(t)
    if m:
        return m["heard"].strip(), m["meant"].strip()
    m = _BOLA.match(t) or _ENGLISH.match(t)
    if not m or not last:
        return None
    meant = re.sub(r"^(?:nahi+n?|arre|are|no),? ", "", m["meant"].strip(" ,"), flags=re.I)
    heard = (m["heard"] or m.groupdict().get("heard2") or "").strip(" ,")
    if not meant or len(meant.split()) > 3 or meant.lower().split()[-1] in ("ko", "ki", "ka", "ke", "mat", "nahi", "kya", "karo", "kholo", "na"):
        return None
    if meant.lower() in last.lower():
        return None                              # that was heard: it is not about the hearing
    if heard:
        return (heard, meant) if heard.lower() in last.lower() else None
    said, sound = last.split(), lambda s: "".join(hindi._sound(w.lower()) for w in s.split())
    spans = [" ".join(said[i:i + n]).strip(".,!?।") for n in (1, 2, 3) for i in range(len(said) - n + 1)]
    spans = [s for s in spans if not all(w in _everyday() for w in hindi.romanise(s).lower().split())]
    best = max(spans, key=lambda s: difflib.SequenceMatcher(None, sound(s), sound(meant)).ratio(), default="")
    alone = len([s for s in spans if " " not in s]) == 1     # only one word in it that could be meant
    return (best, meant) if best and difflib.SequenceMatcher(None, sound(best), sound(meant)).ratio() >= (.38 if alone else .5) else None


def corrected(last: str, heard: str, meant: str) -> str:
    return _swap(last, heard, meant)
