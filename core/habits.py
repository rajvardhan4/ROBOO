"""What ROBOO learns by being used (data/habits.json, only on this computer, shown and deletable in the settings).

Two things, and the AI model itself is not one of them:
- a request that led to the same steps three times is then done at once, without asking the AI what it means;
- a request made on several days at about the same time: ROBOO asks once whether it should do that by itself.

Only steps that open or play something are learned: nothing that sends, deletes, types or presses, and nothing private.
This is not the memory, which holds only what the user asks to be remembered."""
from __future__ import annotations

import datetime as dt
import difflib
import hashlib
import json
import re
import statistics
import threading

from core import fast, memory, plan, redact
from core.config import DATA_DIR, write_json

_FILE = DATA_DIR / "habits.json"
_lock = threading.RLock()
_cache: tuple | None = None                      # (when the file was written, what is in it)

SAFE = {"open_app", "open_url", "open_path", "play_youtube", "media_control", "set_volume", "set_brightness"}
TIMES = 3                                        # the same steps that often: learned
APART = 300                                      # seconds; the same words again at once mean that it did not work
DAYS, WITHIN, NEAR = 3, 10, 45                   # a habit: on 3 of the last 10 days, each within 45 minutes of the usual time
MOST, KEEP = 200, 45                             # entries; days without use after which one is dropped

_POINTS = re.compile(r"\b(?:is|us|isko|usko|isse|usse|isme|usme|ye|yeh|wo|woh|isi|usi|wahi|yahi|yahan|wahan|aisa|waisa|this|that|these|those|it|here|there|same|"
                     r"dobara|wapas|wapis|again|phir|fir|next|agla|agli|pichla|pichli|last|dusra|dusri|doosra|doosri|pehla|pehli|aaj|kal|parso|today|tomorrow|yesterday|"
                     r"incognito|inprivate|private)\b")
_SECRET = re.compile(r"(?i)(?:token|key|code|auth|session|sid|password|pass|secret|sig|signature)=|//[^/@]*:[^/@]*@")      # in an address
_SAME = ((re.compile(r"\b(?:khol (?:do|de|dena|dijiye|lo)|khol|open (?:karo|kar do|kr do|kro|kar|karna)|open|kholna|kholiye)\b"), "kholo"),
         (re.compile(r"\b(?:chala (?:do|de|dena|dijiye)|chala|play (?:karo|kar do|kr do|kro|kar)|play|chalana|baja do|bajao|laga do|lagao)\b"), "chalao"),
         (re.compile(r"\b(?:kar do|kr do|kar dena|kar de|kro|kar|kr|kijiye)\b"), "karo"))


def _load() -> dict:
    global _cache
    try:
        at = _FILE.stat().st_mtime_ns
        if not _cache or _cache[0] != at:
            _cache = at, json.loads(_FILE.read_text(encoding="utf-8"))
        return _cache[1]
    except Exception:
        return {}


def _save(items: dict) -> None:
    global _cache
    write_json(_FILE, items)
    _cache = None


def key(text: str, nick: str = "") -> str:
    """The same request however it is put: "Raj, zara mail khol do" = "mail kholo". "" when it can mean something else each time."""
    t = " ".join(re.sub(r"[^\w\s]", " ", fast._clean(text, nick)).split())
    if _POINTS.search(t):
        return ""
    for pattern, word in _SAME:
        t = pattern.sub(word, t)
    return " ".join(t.split()) if 2 <= len(t.split()) <= 12 else ""


def _rules() -> str:
    """The user's standing instructions: what was learned under others has to be learned again."""
    return hashlib.sha1("\n".join(memory.rules()).encode()).hexdigest()[:10]


def _alike(a: list, b: list) -> bool:
    """The AI words a search a little differently each time; everything else has to be the same. Quite another
    search means that the AI chose something: that has to stay its choice."""
    asked = lambda steps: " ".join(str(x.get("query") or "").lower() for _, x in steps)
    if difflib.SequenceMatcher(None, asked(a), asked(b)).ratio() < .7:
        return False
    rest = lambda args: {k: str(v).strip().lower() for k, v in args.items() if k != "query" and v not in (None, "", False)}
    return [(n, rest(x)) for n, x in a] == [(n, rest(x)) for n, x in b]


def note(text: str, calls: list, nick: str = "", instant: bool = False, learned: bool = False, now: dt.datetime | None = None) -> bool:
    """A request was done: `calls` are (tool, arguments, result). True when it has just been learned."""
    now, k = now or dt.datetime.now(), key(text, nick)
    steps = [[n, a] for n, a, _ in calls]
    if any(_SECRET.search(str(a.get("url", ""))) for _, a in steps):
        return False
    if (not k or not steps or len(steps) > 4 or any(n not in SAFE or fast.failed(out) or a.get("private") or a.get("write") for n, a, out in calls)
            or redact.hide(f"{text} {json.dumps(steps, ensure_ascii=False)}") != f"{text} {json.dumps(steps, ensure_ascii=False)}"):
        return False
    with _lock:
        items = {**_load()}
        e = dict(items.pop(k, {"n": 0, "at": 0, "days": {}}))
        since, e["text"] = now.timestamp() - e["at"], " ".join(text.split())[:120]
        if not learned:
            if e.get("steps") and (e.get("rules") != _rules() or not _alike(e["steps"], steps)):
                e["n"] = 0                       # it meant something else this time
            elif 0 <= since < APART:
                e["n"] -= 1                      # asked again at once: that was not it
            e["n"], e["steps"], e["rules"] = max(0, e["n"]) + 1, steps, _rules()
        e["instant"], e["at"] = instant, now.timestamp()
        day = now.date().isoformat()
        e["days"] = dict(sorted({**e["days"], day: e["days"].get(day) or now.strftime("%H:%M")}.items())[-WITHIN:])
        items[k] = e                             # the newest is the last one
        items = {a: b for a, b in items.items() if now.timestamp() - b["at"] < KEEP * 86400}
        _save(dict(list(items.items())[-MOST:]))
        return e["n"] == TIMES and not instant and not learned


def known(text: str, nick: str = "", now: dt.datetime | None = None) -> list | None:
    """The steps for this request, when it has been learned."""
    e = _load().get(key(text, nick) or "-")
    if not e or e["n"] < TIMES or e.get("instant") or e.get("rules") != _rules():
        return None
    if 0 <= (now or dt.datetime.now()).timestamp() - e["at"] < 60:
        return None                              # said twice in a row: the AI should see what is wrong
    return [(n, dict(a)) for n, a in e["steps"]]


def forget(what: str, nick: str = "") -> None:
    """One request (its key, or the words), or everything with "*"."""
    with _lock:
        if what == "*":
            return _save({})
        items = {**_load()}
        if items.pop(what, None) or items.pop(key(what, nick), None):
            _save(items)


def offer(text: str, nick: str = "", now: dt.datetime | None = None) -> dict | None:
    """Is this done every day at about this time? Then what to ask: {"key", "text", "at", "repeat"}."""
    now, k = now or dt.datetime.now(), key(text, nick)
    with _lock:
        items = {**_load()}
        e = items.get(k)
        if not e or e.get("no") or e.get("asked", 0) >= 2 or now.timestamp() - e.get("asked_at", 0) < 3 * 86400:
            return None
        if not any(n.startswith(("open", "play")) for n, _ in e["steps"]) or any(now.timestamp() - x.get("asked_at", 0) < 20 * 3600 for x in items.values()):
            return None                          # one such question a day is enough
        minute = lambda c: int(c[:2]) * 60 + int(c[3:])
        days = {d: minute(c) for d, c in e["days"].items() if 0 <= (now.date() - dt.date.fromisoformat(d)).days < WITHIN}
        usual = statistics.median(days.values()) if days else 0
        near = [d for d, m in days.items() if abs(m - usual) <= NEAR]
        if len(near) < DAYS or now.date().isoformat() not in near:
            return None
        if any(t["run"] and key(t["text"], nick) == k for t in plan.every()):
            return None                          # it does that already
        at = min(1425, round(usual / 15) * 15)
        free = all(dt.date.fromisoformat(d).weekday() < 5 for d in near)
        items[k] = {**e, "asked": e.get("asked", 0) + 1, "asked_at": now.timestamp()}
        _save(items)
        return {"key": k, "text": e["text"], "at": f"{at // 60:02d}:{at % 60:02d}", "repeat": "weekdays" if free else "daily"}


def refuse(k: str) -> None:
    """"Nahi": never asked again."""
    with _lock:
        items = {**_load()}
        if k in items:
            items[k] = {**items[k], "no": True}
            _save(items)


def listed() -> list[dict]:
    """For the settings, newest first: everything that is kept."""
    return [{"key": k, "text": e["text"], "n": min(e["n"], TIMES), "of": TIMES, "instant": bool(e.get("instant")), "days": len(e["days"]),
             "ready": e["n"] >= TIMES or bool(e.get("instant"))} for k, e in reversed(list(_load().items()))]
