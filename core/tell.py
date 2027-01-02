"""What ROBOO says and shows about its own work. Every sentence here is built from a tool call and
the answer it gave, so "maine Chrome khol diya" is only said when Chrome was really opened."""
from __future__ import annotations

import re
import urllib.parse
from pathlib import PurePath

from core import fast

_NAMES = {"youtube": "YouTube", "whatsapp": "WhatsApp", "github": "GitHub", "chatgpt": "ChatGPT", "vs code": "VS Code", "vscode": "VS Code",
          "linkedin": "LinkedIn", "cmd": "Command Prompt", "google": "Google", "mail.google": "Gmail", "msedge": "Edge"}
_WHERE = {"down": "neeche", "up": "upar", "top": "sabse upar", "bottom": "sabse neeche"}
_ON_THE_WAY = {"press_keys", "scroll", "wait"}      # not worth a word when something bigger was done


def _name(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    s = _NAMES.get(s.lower(), s.title() if s.islower() else s)
    return s if len(s) <= 40 else s[:38].rstrip() + "..."


def _site(url: str) -> str:
    p = urllib.parse.urlsplit(url if "://" in url else "https://" + url)
    host = (p.hostname or "").removeprefix("www.")
    if "google." in host and p.path.startswith("/search"):
        q = urllib.parse.parse_qs(p.query).get("q", [""])[0]
        return "?" + q
    return _name(host.rsplit(".", 1)[0] if host.count(".") else host)


def _file(path: str) -> str:
    return PurePath(str(path).replace("\\", "/")).name or str(path)


def _say(name: str, a: dict, out: str) -> tuple | None:
    """(thing, stem, past) in Hinglish and ("-ing", past, verb, thing) in English."""
    get = lambda k: str(a.get(k) or "").strip()
    if name == "open_app":
        x = _name(get("name"))
        if a.get("write"):
            return (f"{x} khol kar text", "likh", "likh diya"), ("Writing in", "wrote it in", "write in", x)
        if "already running" in out:
            return (f"{x} saamne", "la", "la diya"), ("Opening", "brought up", "open", x)
        return (x, "khol", "khol diya"), ("Opening", "opened", "open", x)
    if name == "open_url":
        x = _site(get("url")) if get("url") else ""
        if x.startswith("?"):
            return (f"Google par {_name(x[1:])}", "search kar", "search kar diya"), ("Searching for", "searched for", "search for", _name(x[1:]))
        x = (f"incognito mein {x}" if x else "incognito window") if a.get("private") else x or _name(get("browser")) or "browser"
        if "already open, and its tab" in out:
            return (f"{x} ka khula tab saamne", "la", "la diya"), ("Opening", "went to the open tab of", "open", x)
        return (x, "khol", "khol diya"), ("Opening", "opened", "open", x)
    if name == "play_youtube":
        q = _name(get("query"))
        if out.startswith("Opened YouTube search"):
            return (f"YouTube par {q}", "search kar", "search kar diya"), ("Searching YouTube for", "searched YouTube for", "search YouTube for", q)
        return (f"YouTube par {q}", "chala", "chala diya"), ("Playing", "started", "play", f"{q} on YouTube")
    if name == "close_app":
        x = _name(get("name"))
        return (f"{x} band", "kar", "kar diya"), ("Closing", "closed", "close", x)
    if name == "set_volume":
        if a.get("mute") is not None:
            return (("awaaz band", "kar", "kar di"), ("Muting", "muted", "mute", "the sound")) if a["mute"] else \
                (("awaaz chalu", "kar", "kar di"), ("Unmuting", "unmuted", "unmute", "the sound"))
        m = re.search(r"(\d+)%", out)
        lv = m.group(1) if m else get("level")
        return (f"volume {lv}".strip(), "kar", "kar diya"), ("Setting", "set", "set", f"the volume to {lv}" if lv else "the volume")
    if name == "set_brightness":
        m = re.search(r"(\d+)%", out)
        lv = m.group(1) if m else get("level")
        return (f"brightness {lv}", "kar", "kar di"), ("Setting", "set", "set", f"the brightness to {lv}")
    if name == "media_control":
        hi, en = {"next": ("next", "next"), "previous": ("previous", "previous"), "stop": ("stop", "stop")}.get(get("action"), ("play/pause", "play/pause"))
        return (f"{hi} button", "daba", "daba diya"), ("Pressing", "pressed", "press", en)
    if name == "power":
        what = get("action")
        return {"lock": (("computer lock", "kar", "kar diya"), ("Locking", "locked", "lock", "the computer")),
                "sleep": (("computer sleep", "kar", "kar diya"), ("Putting", "put", "put", "the computer to sleep"))}.get(
            what, ((f"computer {what}", "kar", "kar diya"), ("Starting", "started", "start", f"the {what}")))
    if name == "type_text":
        if get("into"):
            x = _name(get("into"))
            return (f"{x} mein text", "likh", "likh diya"), ("Filling in", "filled in", "fill in", x)
        return ("text", "likh", "likh diya"), ("Typing", "typed", "type", "the text")
    if name == "press_keys":
        k = "+".join(p.strip().capitalize() for p in get("keys").split("+"))
        return (k, "daba", "daba diya"), ("Pressing", "pressed", "press", k)
    if name == "click":
        m = re.search(r"Clicked [\w ]*?'(.+?)' in ", out)
        x = _name(m.group(1) if m else get("target"))
        return (f"{x} par click", "kar", "kar diya"), ("Clicking", "clicked", "click", x)
    if name == "drag":
        m = re.search(r"it stands at (\d+%)", out)
        x = _name(get("what"))
        return (f"{x} {m.group(1)}" if m else x, "kar" if m else "khiska", "kar diya" if m else "khiska diya"), \
            ("Moving", "moved", "move", f"{x} to {m.group(1)}" if m else x)
    if name == "scroll":
        d = get("direction")
        return (f"{_WHERE.get(d, d)} scroll", "kar", "kar diya"), ("Scrolling", "scrolled", "scroll", d)
    if name == "window":
        what, x = get("action"), _name(get("name")) or "window"
        if what == "list":
            return None
        if what == "switch":
            return (f"{x} saamne", "la", "la diya"), ("Switching to", "switched to", "switch to", x)
        size = {"minimize": ("chhota", "minimized", "Minimizing"), "maximize": ("bada", "maximized", "Maximizing")}.get(what, ("normal", "restored", "Restoring"))
        return (f"{x} {size[0]}", "kar", "kar diya"), (size[2], size[1], what, x)
    if name == "manage_files":
        what, x = get("action"), _file(get("path"))
        m = re.match(r"(?:Moved|Copied|Renamed) (.+) to (.+)\.$", out)
        x, to = (m.group(1), _file(m.group(2))) if m else (x, _file(get("to")) if get("to") else "")
        n = re.match(r"Moved to the [\w ]+: (.+?)\.?$", out)
        x = n.group(1) if n else x
        return {"move": ((f"{x} ko {to} mein", "daal", "daal diya"), ("Moving", "moved", "move", f"{x} to {to}")),
                "copy": ((f"{x} ko {to} mein copy", "kar", "kar diya"), ("Copying", "copied", "copy", f"{x} to {to}")),
                "rename": ((f"{x} ka naam {to}", "rakh", "rakh diya"), ("Renaming", "renamed", "rename", f"{x} to {to}")),
                "delete": ((f"{x} ko delete", "kar", "kar diya"), ("Deleting", "deleted", "delete", x)),
                "new_folder": ((f"{x} folder", "bana", "bana diya"), ("Making", "made", "make", f"the folder {x}")),
                "undo": (("pichhla kaam ulta", "kar", "kar diya"), ("Undoing", "undid", "undo", "the last change"))}.get(what)
    if name == "write_file":
        x = _file(get("path"))
        return (f"{x} file", "bana", "bana di"), ("Writing", "wrote", "write", x)
    if name == "open_path":
        x = _file(get("path"))
        return (x, "khol", "khol diya"), ("Opening", "opened", "open", x)
    if name == "send_whatsapp":
        x = _name(get("contact"))
        return (f"{x} ko message", "bhej", "bhej diya"), ("Messaging", "sent the message to", "message", x)
    if name == "write_mail":
        x = get("to")
        return ((f"{x} ko mail", "bhej", "bhej diya"), ("Mailing", "sent the mail to", "mail", x)) if a.get("send") else \
            ((f"{x} ke liye draft", "bana", "bana diya"), ("Drafting a mail to", "saved a draft to", "draft a mail to", x))
    if name == "set_reminder":
        m = get("minutes").removesuffix(".0")
        return (f"{m} minute ka reminder", "laga", "laga diya"), ("Setting", "set", "set", f"a reminder in {m} minutes")
    if name == "tasks":
        x = {"add": ("list mein", "daal", "daal diya", "Adding", "added", "add"), "done": ("poora mark", "kar", "kar diya", "Ticking off", "ticked off", "tick off"),
             "remove": ("list se", "hata", "hata diya", "Removing", "removed", "remove")}.get(get("action"))
        m = re.match(r"(?:Added|Removed|Done for today): (.+?)(?: \((?:once|daily|[a-z,]+)[^)]*\))?\.$", out)
        what = _name(m.group(1) if m else get("task"))
        return x and ((f"'{what}' {x[0]}", x[1], x[2]), (x[3], x[4], x[5], f"'{what}'"))
    if name == "remember":
        return ("ye baat yaad", "rakh", "rakh li"), ("Saving", "saved", "save", "that")
    if name == "forget":
        return ("wo baat memory se", "hata", "hata di"), ("Removing", "removed", "remove", "that from memory")
    if name == "move_yourself":
        return ("apni jagah", "badal", "badal li"), ("Moving", "moved", "move", "")
    return None


# Looking something up: shown while it happens, but the answer is what is said.
_LOOKS = {"web_search": ("{query} internet par dhoondh", "Searching the web for {query}"), "get_weather": ("{city} ka mausam dekh", "Checking the weather in {city}"),
          "system_status": ("computer ka haal dekh", "Checking the computer"), "look_at_screen": ("screen dekh", "Looking at the screen"),
          "screen_items": ("screen ke button padh", "Reading the buttons on screen"), "list_files": ("{folder} ki files dekh", "Looking in {folder}"),
          "check_mail": ("mail dekh", "Checking the mail"), "read_mail": ("mail padh", "Reading the mail"), "calendar": ("calendar dekh", "Checking the calendar"),
          "read_file": ("{path} padh", "Reading {path}"), "wait": ("thoda ruk", "Waiting a moment")}


def _up(s: str) -> str:
    return s[:1].upper() + s[1:]


def doing(name: str, args: dict, hi: bool, female: bool) -> str:
    """For the screen, while it happens: "Chrome khol raha hoon"."""
    raha = "rahi hoon" if female else "raha hoon"
    if name in _LOOKS:
        words = {k: _file(v) if k in ("path", "folder") else _name(v) for k, v in args.items()}
        t = re.sub(r"\{(\w+)\}", lambda m: words.get(m.group(1), ""), _LOOKS[name][0 if hi else 1])
        return _up(re.sub(r"\s+", " ", f"{t} {raha}" if hi else t).strip())
    s = _say(name, args, "")
    if not s:
        return _up(name.replace("_", " "))
    return _up(f"{s[0][0]} {s[0][1]} {raha}" if hi else f"{s[1][0]} {s[1][3]}".strip())


def did(name: str, args: dict, out: str, hi: bool) -> str | None:
    """The same thing done, as it follows "maine ...": "Chrome khol diya"."""
    s = _say(name, args, out)
    if not s or fast.failed(out):
        return None
    if "cannot be seen in the box" in out:
        return f"{s[0][0]} {s[0][2]}, par text box mein dikh nahi raha" if hi else f"{s[1][1]} {s[1][3]}, but the text cannot be seen in the box"
    if "Nothing visible changed" in out:
        return f"{s[0][0]} kiya, par kuch badla nahi" if hi else f"clicked {s[1][3]}, but nothing changed"
    if re.match(r"Nothing changed yet|The folder already exists|It is already in", out):
        return None
    return f"{s[0][0]} {s[0][2]}" if hi else f"{s[1][1]} {s[1][3]}".strip()


_WHY = (("gmail abhi juda", "pehle Settings mein Gmail jodna hoga", "connect Gmail in the Settings first"), ("nobody gave you the address", "mujhe unka email address pata nahi hai", "I do not know that email address"),
        ("connection beech", "connection beech mein toot gaya, Gmail ke Sent mein dekh lo", "the connection broke, look in Gmail's Sent folder"),
        ("not installed", "wo is computer mein install nahi hai", "it is not installed"), ("probably asking to save", "wo save karne ka pooch raha hai", "it is asking to save"),
        ("nothing called", "wo chal hi nahi raha", "it is not running"), ("is not open", "wo khula nahi hai", "it is not open"),
        ("password box", "password aapko khud daalna hoga", "you have to enter passwords yourself"), ("another window covers", "uske upar doosri window hai", "another window covers it"),
        ("is visible", "wo screen par dikh nahi raha", "it is not on the screen"), ("did not ask", "aapne iske liye kaha nahi tha", "you did not ask for it"),
        ("already exists", "us naam ki file pehle se hai", "that name is taken"), ("not found", "wo mila nahi", "it was not found"))


def not_done(name: str, args: dict, out: str, hi: bool, female: bool) -> str:
    """"Chrome nahi khol paya, wo is computer mein install nahi hai"."""
    text = _could_not(name, args, hi, female)
    why = next(((a, b) for key, a, b in _WHY if key in out.lower()), None)
    return text + ((f", {why[0]}" if hi else f", {why[1]}") if why else "")


def _could_not(name: str, args: dict, hi: bool, female: bool) -> str:
    s = _say(name, args, "")
    if not s:
        return "ek step nahi ho paya" if hi else "one step did not work"
    return f"{s[0][0]} nahi {s[0][1]} {'payi' if female else 'paya'}" if hi else f"could not {s[1][2]} {s[1][3]}".strip()


def open_failures(tools: list) -> list:
    """Actions that failed and were not made good later in the same turn."""
    return [(n, a, o) for i, (n, a, o) in enumerate(tools) if fast.failed(o) and n not in fast.READ_ONLY
            and not any(m not in fast.READ_ONLY and not fast.failed(p) for m, _, p in tools[i + 1:])]


def _told_shorter(tools: list, hi: bool) -> list:
    """(tool, sentence part) of everything that worked, the way a person would sum it up: a filled form is one
    thing, and so is a game that was opened and started."""
    good = [(n, a, o, did(n, a, o, hi)) for n, a, o in tools if not fast.failed(o)]
    good = [g for g in good if g[3]]
    boxes = [_name(str(a["into"])) for n, a, o, t in good if n == "type_text" and a.get("into") and "cannot be seen" not in o]
    clicks = [i for i, g in enumerate(good) if g[0] == "click" and "Nothing visible changed" not in g[2]]
    out, filled = [], False
    for i, (n, a, o, t) in enumerate(good):
        if len(boxes) > 1 and n == "type_text" and a.get("into") and "cannot be seen" not in o:
            if not filled:
                both = ", ".join(boxes[:-1]) + (" aur " if hi else " and ") + boxes[-1]
                out.append((n, f"{both} bhar diye" if hi else f"filled in {both}"))
            filled = True
        elif i in clicks and i + 1 in clicks and fast._PLAY.fullmatch(str(good[i + 1][1].get("target") or "").strip()):
            x = _name(str(a.get("target") or ""))
            out.append((n, f"{x} chala diya" if hi else f"started {x}"))
        elif i in clicks and i - 1 in clicks and fast._PLAY.fullmatch(str(a.get("target") or "").strip()):
            continue
        else:
            out.append((n, t))
    return out


def report(tools: list, hi: bool, female: bool, call: str = "", unseen: bool = False) -> str:
    """One spoken sentence about everything that was really done. `unseen`: the window of what was
    opened has not come up."""
    good = _told_shorter(tools, hi)
    if any(n not in _ON_THE_WAY for n, _ in good):
        good = [g for g in good if g[0] not in _ON_THE_WAY]
    said = list(dict.fromkeys(t for _, t in good))[-3:]
    bad = [not_done(n, a, o, hi, female) for n, a, o in open_failures(tools)][:1]
    if unseen:
        bad.append("uski window abhi dikh nahi rahi" if hi else "its window has not shown up yet")
    if not said and not bad:
        return ""
    both = ", ".join(said[:-1]) + (" aur " if hi else " and ") + said[-1] if len(said) > 1 else "".join(said)
    text = f"{'maine' if hi else 'I'} {both}" if both else ""
    if bad:
        text = f"{text}, {'par' if hi else 'but'} {bad[0]}" if text else (bad[0] if hi or bad[0].startswith("its") else f"I {bad[0]}")
    return f"{call}, {text}." if call else _up(text) + "."


_CLAIM = re.compile(r"\b(?:ho gaya|ho gayi|(?:kar|khol|bhej|chala|likh|laga|bana|daal|dal|hata|rakh|daba|badal|play kar|set kar|save kar) (?:diya|diye|di|liya|li|chuka hoon|chuki hoon)|"
                    r"done|i(?:'ve| have)? (?:opened|closed|sent|played|started|typed|written|set|moved|deleted|saved))\b", re.I)


def claims(text: str) -> bool:
    """Does this short sentence say that something was done?"""
    return len(text.split()) <= 12 and bool(_CLAIM.search(text)) and not re.search(r"\b(nahi|nahin|not|couldn't)\b|\?", text, re.I)
