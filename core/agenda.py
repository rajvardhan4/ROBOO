"""The user's calendar, read from its secret iCal link (Google Calendar -> Settings -> Integrate calendar). Nothing can be changed there.

The link is a key to the whole calendar: it is encrypted in the settings and never shown to the AI."""
from __future__ import annotations

import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from core import config

HOW = ("Calendar abhi juda nahi hai. Google Calendar computer par kholo: Settings, apna calendar, Integrate calendar. Wahan se "
       "\"Secret address in iCal format\" copy karke ROBOO ki Settings mein Calendar wale box mein daalo.")
_cache: tuple[float, str, list] = (0.0, "", [])
_lock = threading.Lock()


class Problem(Exception):
    """str() is a sentence for the user."""


def ready() -> bool:
    return bool(config.load()["ical_link"])


def fetch(link: str) -> list[dict]:
    """All events behind the link. Raises Problem."""
    import requests
    link = re.sub(r"^webcal://", "https://", link.strip())
    if urlsplit(link).scheme != "https" or not urlsplit(link).hostname:
        raise Problem("Ye iCal link nahi lagta. Link https:// se shuru hona chahiye.")
    try:
        with requests.get(link, timeout=(8, 20), stream=True) as r:
            if r.status_code != 200 or urlsplit(r.url).scheme != "https":
                raise Problem("Calendar nahi khula. Secret iCal link dobara copy karke daalo.")
            data = b""
            for piece in r.iter_content(1 << 16):
                data += piece
                if len(data) > 20_000_000:
                    raise Problem("Calendar bahut bada hai.")
    except requests.RequestException:            # its text would hold the link
        raise Problem("Calendar tak pahunch nahi paya. Internet check karke dobara bolo.") from None
    text = data.decode("utf-8", "replace")
    if "BEGIN:VCALENDAR" not in text[:2000]:
        raise Problem("Us link par calendar nahi mila. \"Secret address in iCal format\" wala link chahiye.")
    return parse(text)


# ── the iCalendar format (RFC 5545), as far as meetings need it ───────────────
def _lines(text: str):
    for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        m = re.match(r'([A-Za-z-]+)((?:;[^=:;]+=(?:"[^"]*"|[^:;"]*))*):(.*)$', line)
        if m:
            yield m.group(1).upper(), dict((k.upper(), v.strip('"')) for k, v in re.findall(r';([^=:;]+)=("[^"]*"|[^:;"]*)', m.group(2))), m.group(3)


def _zone(name: str):
    try:
        return ZoneInfo(name)
    except Exception:                            # Outlook's own names, or a broken file
        return None


def _time(value: str, params: dict):
    """A date for a whole day, else a datetime that knows its time zone (or the computer's own)."""
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value[:8], "%Y%m%d").date()
    t = datetime.strptime(value.rstrip("Z")[:15], "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        return t.replace(tzinfo=timezone.utc)
    zone = _zone(params.get("TZID", ""))
    return t.replace(tzinfo=zone) if zone else t.astimezone()


def _text(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\\(.)", lambda m: {"n": " ", "N": " "}.get(m.group(1), m.group(1)), value)).strip()


def _duration(value: str) -> timedelta:
    m = re.fullmatch(r"\+?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", value)
    w, d, h, mi, s = (int(x or 0) for x in m.groups()) if m else (0,) * 5
    return timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)


def parse(text: str) -> list[dict]:
    events, e, inside = [], None, 0
    for key, params, value in _lines(text):
        if key == "BEGIN":
            if value.upper() == "VEVENT":
                e, inside = {"skip": [], "uid": "", "title": "", "where": "", "rule": "", "instead": None, "off": False}, 0
            elif e is not None:
                inside += 1                      # an alarm in the event
        elif key == "END":
            if value.upper() == "VEVENT" and e is not None:
                if e.get("start") is not None:
                    whole = not isinstance(e["start"], datetime)
                    e.setdefault("long", (e.pop("end") - e["start"]) if type(e.get("end")) is type(e["start"]) else
                                 timedelta(days=1) if whole else timedelta(0))
                    events.append(e)
                e = None
            elif e is not None:
                inside -= 1
        elif e is not None and not inside:
            try:
                if key == "DTSTART":
                    e["start"] = _time(value, params)
                elif key == "DTEND":
                    e["end"] = _time(value, params)
                elif key == "DURATION":
                    e["long"] = _duration(value)
                elif key == "EXDATE":
                    e["skip"] += [_time(v, params) for v in value.split(",")]
                elif key == "RECURRENCE-ID":
                    e["instead"] = _time(value, params)
                elif key == "RRULE":
                    e["rule"] = value
                elif key == "UID":
                    e["uid"] = value
                elif key == "SUMMARY":
                    e["title"] = _text(value)[:120]
                elif key == "LOCATION":
                    e["where"] = _text(value)[:80]
                elif key == "STATUS":
                    e["off"] = value.upper() == "CANCELLED"
            except ValueError:
                continue                         # one unreadable line
    return events


def _starts(e: dict, a: datetime, b: datetime) -> list:
    """When `e` begins, for everything that touches the time from a to b."""
    first, here = e["start"], a.tzinfo
    whole = not isinstance(first, datetime)
    if not e["rule"]:
        return [first]
    from dateutil.rrule import rrulestr
    zone = None if whole else first.tzinfo
    plain = datetime(first.year, first.month, first.day) if whole else first.replace(tzinfo=None)

    def until(m):                                # in the event's own local time, like everything else here
        t = _time(m.group(1), {})
        t = datetime(t.year, t.month, t.day, 23, 59, 59) if not isinstance(t, datetime) else \
            (t.astimezone(zone) if zone else t).replace(tzinfo=None)
        return "UNTIL=" + t.strftime("%Y%m%dT%H%M%S")
    low, high = ((x.astimezone(zone) if zone else x).replace(tzinfo=None) for x in (a, b))
    try:
        found = rrulestr(re.sub(r"UNTIL=([0-9TZ]+)", until, e["rule"]), dtstart=plain).between(low - e["long"] - timedelta(days=1), high, inc=True)
    except (ValueError, TypeError):
        return [first]
    return [t.date() if whole else t.replace(tzinfo=zone) for t in found]


def _same(a, b) -> bool:
    return type(a) is type(b) and a == b


def between(events: list[dict], a: datetime, b: datetime) -> list[dict]:
    """What happens from a to b (both with a time zone), in order."""
    moved = [(e["uid"], e["instead"]) for e in events if e["instead"] is not None]
    out = []
    for e in events:
        if e["off"]:
            continue
        for s in [e["start"]] if e["instead"] is not None else _starts(e, a, b):
            if e["instead"] is None and (any(_same(s, x) for x in e["skip"]) or any(u == e["uid"] and _same(s, t) for u, t in moved)):
                continue
            whole = not isinstance(s, datetime)
            begin = datetime(s.year, s.month, s.day).astimezone() if whole else s.astimezone(a.tzinfo)
            end = begin + e["long"]
            if begin < b and (end > a or begin >= a):
                out.append({"title": e["title"] or "(no title)", "where": e["where"], "begin": begin, "end": end, "whole": whole})
    return sorted(out, key=lambda x: (not x["whole"], x["begin"], x["title"]))


def day(when: str, now: datetime | None = None) -> tuple[datetime, datetime]:
    """"today", "tomorrow", "week" (the next seven days) or a date like 2027-01-31."""
    now = now or datetime.now()
    first = date(now.year, now.month, now.day)
    w = (when or "today").strip().lower()
    days = 7 if w == "week" else 1
    if w in ("tomorrow", "kal"):
        first += timedelta(days=1)
    elif w not in ("today", "aaj", "week"):
        try:
            first = date.fromisoformat(w)
        except ValueError:
            raise Problem("Ye din samajh nahi aaya.") from None
    last = first + timedelta(days=days)
    return datetime(first.year, first.month, first.day).astimezone(), datetime(last.year, last.month, last.day).astimezone()


def events(when: str) -> list[dict]:
    global _cache
    link = config.load()["ical_link"]
    if not link:
        raise Problem(HOW)
    a, b = day(when)
    with _lock:
        if _cache[1] != link or time.time() - _cache[0] > 180:
            _cache = (time.time(), link, fetch(link))
        return between(_cache[2], a, b)
