"""The user's own tasks (data/tasks.json): said at the first start of a day, kept until they are done, and, with a
time, announced or done by ROBOO itself at that time.

A day ends at four in the morning here: who is still up at one has not begun the next day yet."""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
import uuid
from typing import Callable

from core import hindi
from core.config import DATA_DIR, write_json

_FILE = DATA_DIR / "tasks.json"
_lock = threading.RLock()
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
LATE = 600                                       # seconds after its time in which a task is still started by itself


def _load() -> list[dict]:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def day(now: dt.datetime | None = None) -> dt.date:
    return ((now or dt.datetime.now()) - dt.timedelta(hours=4)).date()


def add(text: str, repeat: str = "once", date: str = "", at: str = "", run: bool = False) -> dict:
    """repeat: once, daily, weekdays, or days like "mon,thu". Raises ValueError with the reason."""
    text, repeat = " ".join(text.split())[:200], (repeat or "once").lower().replace(" ", "")
    if not text:
        raise ValueError("no task given")
    if repeat not in ("once", "daily"):
        days = list(DAYS[:5]) if repeat == "weekdays" else [d[:3] for d in repeat.split(",")]
        if not set(days) <= set(DAYS):
            raise ValueError("repeat must be once, daily, weekdays or days like mon,thu")
        repeat = ",".join(days)
    if at:
        at = dt.datetime.strptime(at.strip(), "%H:%M").strftime("%H:%M")
    if run and not at:
        raise ValueError("a task that runs by itself needs a time")
    date = dt.date.fromisoformat(date).isoformat() if date else day().isoformat()
    new = {"id": uuid.uuid4().hex[:8], "text": text, "repeat": repeat, "date": date, "at": at, "run": bool(run), "done": "", "fired": ""}
    now = dt.datetime.now()
    if at and date <= now.date().isoformat() and at <= now.strftime("%H:%M"):
        new["fired"] = now.date().isoformat()    # that time is over for today: it was not missed
    with _lock:
        items = _load()
        same = next((i for i in items if i["text"].lower() == text.lower() and not _over(i)), None)
        if same:                                 # said again, perhaps with another time
            new["id"] = same["id"]
            items.remove(same)
        write_json(_FILE, [*items, new])
    return new


def _over(t: dict) -> bool:
    return t["repeat"] == "once" and bool(t["done"])


def _on(t: dict, d: dt.date) -> bool:
    if d.isoformat() < t["date"]:
        return False
    return t["repeat"] in ("once", "daily") or DAYS[d.weekday()] in t["repeat"].split(",")


def every() -> list[dict]:
    """All that is not finished for good, by time."""
    with _lock:
        return sorted((t for t in _load() if not _over(t)), key=lambda t: (t["at"] or "99", t["date"]))


def today(now: dt.datetime | None = None) -> list[dict]:
    """What is still to do today; something that was left undone stays until it is done."""
    d = day(now)
    return [{**t, "left": t["repeat"] == "once" and t["date"] < d.isoformat()} for t in every() if _on(t, d) and t["done"] != d.isoformat()]


def _find(what: str, among: list[dict]) -> list[dict]:
    import difflib
    w = what.lower().strip()
    hit = [t for t in among if t["id"] == what] or [t for t in among if w == t["text"].lower()] or [t for t in among if w and w in t["text"].lower()]
    if hit:
        return hit
    words = set(w.split())
    score = [(len(words & set(t["text"].lower().split())) / max(1, len(words)) + difflib.SequenceMatcher(None, w, t["text"].lower()).ratio(), t) for t in among]
    best = max(score, key=lambda s: s[0], default=(0, None))
    return [best[1]] if best[0] >= 1 else []


def done(what: str, now: dt.datetime | None = None) -> list[dict]:
    """Mark as done for today: the ones that match."""
    with _lock:
        hit = _find(what, today(now))
        ids, items = {t["id"] for t in hit[:1]}, _load()
        for t in items:
            if t["id"] in ids:
                t["done"] = day(now).isoformat()
        write_json(_FILE, items)
        return hit


def remove(what: str) -> list[dict]:
    with _lock:
        hit = _find(what, every())[:1]
        write_json(_FILE, [t for t in _load() if t["id"] not in {h["id"] for h in hit}])
        return hit


def take_due(now: dt.datetime | None = None) -> list[tuple[dict, bool]]:
    """[(task, is it late)] for everything whose time has come, each once a day."""
    now = now or dt.datetime.now()
    d, out = now.date().isoformat(), []
    with _lock:
        items = _load()
        for t in items:
            if not t["at"] or t["fired"] == d or _over(t) or t["done"] == day(now).isoformat() or not _on(t, now.date()):
                continue
            since = (now - dt.datetime.combine(now.date(), dt.time.fromisoformat(t["at"]))).total_seconds()
            if since >= 0:
                t["fired"] = d
                out.append((dict(t), since > LATE))
        if out:
            write_json(_FILE, items)
    return out


def run(deliver: Callable[[dict, bool], None]) -> None:
    """Forever. What was due before ROBOO was opened is only in the list it says at the start."""
    for t, late in take_due():
        late or deliver(t, False)
    while True:
        time.sleep(1)
        for t, late in take_due():
            deliver(t, late)


# -- in words ------------------------------------------------------------------------
def clock(at: str, hi: bool) -> str:
    h, m = map(int, at.split(":"))
    if not hi:
        return f"{h % 12 or 12}{f':{m:02d}' if m else ''} {'am' if h < 12 else 'pm'}"
    part = "subah" if 4 <= h < 12 else "dopahar" if 12 <= h < 16 else "shaam" if 16 <= h < 20 else "raat"
    return f"{part} {h % 12 or 12}{f' baj kar {m} minute par' if m else ' baje'}"


def spoken(tasks: list[dict], hi: bool, most: int = 5) -> str:
    """"report bhejna, subah 10 baje sheet kholna aur Anup ko call"."""
    say = [(f"{clock(t['at'], hi)} {t['text']}" if hi else f"{t['text']} at {clock(t['at'], hi)}") if t["at"] else t["text"] for t in tasks[:most]]
    if len(tasks) > most:
        say.append(f"{len(tasks) - most} aur" if hi else f"{len(tasks) - most} more")
    both = " aur " if hi else " and "
    return ", ".join(say[:-1]) + both + say[-1] if len(say) > 1 else "".join(say)


_ASK = re.compile(r"^(?:(?:mere|mera|aaj|ke|ka|mujhe|abhi|sir|my|what are|what's|today's|show|tell me) )*(?:kaam|task|tasks|to do|todo|kaam ki list|task list|to do list)"
                  r"(?: (?:kya|kaun se|kaunse|kaun kaun se|batao|bata do|bataiye|sunao|hai|hain|list|baki|baaki|for|today|aaj|ke))*$|^aaj (?:mujhe )?kya(?: kya)? karna hai$")


def asked(text: str) -> bool:
    """"Aaj ke kaam batao"."""
    return bool(_ASK.match(" ".join(re.sub(r"[^\w\s']", " ", hindi.romanise(text).lower()).split())))

