"""
Speed path.

instant()     - everyday commands ("chrome kholo", "volume 50", "next song",
                "incognito kholo") are recognised locally and run straight away:
                no AI round trip at all. Anything not clearly matched goes to
                the AI as before, so this can only make simple things faster.
quick_reply() - after the AI picks a simple action tool, the spoken "done" is
                written here instead of asking the AI a second time.
"""
from __future__ import annotations

import re
import time

from core import tools
from core.hindi import romanise

# Tools that only look things up - repeating them changes nothing on the PC.
READ_ONLY = {"web_search", "get_weather", "system_status", "list_files", "read_file",
             "look_at_screen", "wait", "screen_items"}

_FAIL = ("failed", "could not", "not found", "unknown tool", "bad arguments",
         "not done", "not available")


def failed(out: str) -> bool:
    return any(w in out.lower()[:120] for w in _FAIL)


def over(name: str, args: dict, out: str) -> bool:
    """Did this action work, with nothing left to look at or to tell?"""
    if failed(out) or "Nothing visible changed" in out:
        return False
    if name == "manage_files":
        return out.startswith(("Moved", "Copied", "Renamed", "Made", "Undone"))
    if name == "set_volume":
        return any(args.get(k) is not None for k in ("level", "change", "mute"))
    if name == "window":
        return args.get("action") != "list"
    return name == "wait" or name not in READ_ONLY


def aloud(cfg: dict, name: str, args: dict) -> str | None:
    """What the user cannot see on the screen is confirmed in two words."""
    hi = _hinglish(cfg)
    if name == "remember":
        return "Yaad rakh liya." if hi else "Got it."
    if name == "set_reminder":
        return "Theek hai." if hi else "Okay."
    if name == "power" and args.get("action") in ("shutdown", "restart"):
        return quick_reply(cfg, name, args, "")
    return None


def _plain(text: str) -> str:
    """Lower case, no timestamp, Hindi command words in Roman letters."""
    return romanise(re.sub(r"^\[[^\]]*\]\s*", "", text)).lower().strip(" .!?।")


def _hinglish(cfg: dict) -> bool:
    return not str(cfg.get("language", "")).startswith(("en-US", "en-GB"))


def quick_reply(cfg: dict, name: str, args: dict, out: str) -> str | None:
    if failed(out):
        return None                       # let the AI explain what went wrong
    hi = _hinglish(cfg)
    if name == "open_app":
        return "Khol diya." if hi else "It's open."
    if name == "open_url":
        if args.get("private"):
            return "Incognito window khol di." if hi else "Opened a private window."
        return "Khol diya." if hi else "It's open."
    if name == "play_youtube":
        return "Chala diya." if hi else "Playing."
    if name == "set_volume":
        if args.get("mute") is True:
            return "Mute kar diya." if hi else "Muted."
        if args.get("mute") is False:
            return "Unmute kar diya." if hi else "Unmuted."
        m = re.search(r"(\d+)%", out)
        if m and (args.get("level") is not None or args.get("change") is not None):
            lv = int(m.group(1))                # what it really is now
            return f"Volume {lv}."
        return None                       # a volume *reading* needs real phrasing
    if name == "media_control":
        a = args.get("action", "")
        hi_map = {"play_pause": "Ho gaya.", "next": "Agla gaana.", "previous": "Pichla gaana.",
                  "stop": "Band kar diya."}
        en_map = {"play_pause": "Done.", "next": "Next track.", "previous": "Previous track.",
                  "stop": "Stopped."}
        return (hi_map if hi else en_map).get(a)
    if name == "set_brightness":
        lv = int(float(args.get("level", 0)))
        return f"Brightness {lv} percent kar di." if hi else f"Brightness set to {lv} percent."
    if name == "power" and args.get("action") == "lock":
        return "PC lock kar diya." if hi else "Locked."
    if name == "power" and args.get("action") in ("shutdown", "restart"):
        return "15 second mein band ho raha hai, rokna ho to ruko bolo." if hi else "In 15 seconds. Say stop to cancel."
    if name == "manage_files" and args.get("action") != "undo" and hi:
        m = re.match(r"(Moved to the (?:Recycle Bin|Trash):|Moved|Copied|Renamed|Made the folder) ?(.*)", out)
        if not m:
            return None                       # a question or a problem: the AI should say it
        return {"Moved to the Recycle Bin:": "Recycle Bin mein daal di.", "Moved to the Trash:": "Trash mein daal di.", "Moved": "Move kar di.",
                "Copied": "Copy kar di.", "Renamed": "Naam badal diya.", "Made the folder": "Folder bana diya."}[m.group(1)]
    if name == "close_app":
        return "Band kar diya." if hi else "Closed."
    if name == "move_yourself":
        return "Ho gaya." if hi else "Done."
    if name == "click":
        if "Nothing visible changed" in out:
            return None                       # not finished: the AI should look again
        return "Ho gaya." if hi else "Done."
    if name in ("type_text", "press_keys", "scroll", "window", "drag", "quit_yourself"):
        return "Ho gaya." if hi else "Done."
    return None


_ABOUT_SCREEN = re.compile(r"\b(screen|page|yahan|yahaan|ye|yeh|is|isme|ismein|usme|usmein|wala|wali|wale|button|link|tab|icon|box|menu|slider|"
                           r"click|dabao|daba|press|tap|select|chuno|chun|pehla|pehli|dusra|dusri|teesra|agla|last|scroll|neeche|upar|"
                           r"bhar|bharo|fill|khinch\w*|kheench\w*|drag|slide|sarkao|login|search|sheet|video|file|like|subscribe|"
                           r"this|that|here|first|second)\b")


def about_screen(text: str) -> bool:
    """Might this be about something visible now? Then the AI gets the names of what is there."""
    return bool(_ABOUT_SCREEN.search(_plain(text)))


_ASKS = re.compile(r"\b(kya|kaun|kaunsa|kitna|kitne|kitni|kahan|kaisa|batao|bata|padho|padh|dekho|dekh|what|which|read|tell|see|samjhao)\b")
_ACTS = re.compile(r"\b(click|khol\w*|likho|likh do|likhna|band|karo|kar do|theek|fix|dabao|bhej\w*|open|close|type|write|send|save|bana\w*|daal|dal|"
                   r"chala\w*|play|search|dhund\w*|copy|move|yaad)\b")


def only_asks(text: str) -> bool:
    """A question about the screen: what the picture shows is the answer."""
    t = _plain(text)
    return bool(_ASKS.search(t)) and not _ACTS.search(t)


_QUIT = re.compile(r"(?:(?:khud ko|apne aap ko|apne ko|roboo ko|roboo|tum|tu|aap|app ko|ko) )*(?:(?:band|bandh|off|close|exit|quit|shut down|shutdown|"
                   r"switch off|turn off) (?:ho ?ja(?:o|ao|iye|na)?|kar (?:do|lo|dena|lena)|kr (?:do|lo)|karo|karlo|ho)|quit|exit|"
                   r"(?:quit|exit|close|shut down|turn off|switch off) (?:roboo|yourself))(?: ab| abhi| please| now)?")


def quit_command(text: str, nick: str = "") -> bool:
    """"Band ho jao", "khud ko band karo": ROBOO closes itself. "Band karo" alone means stop."""
    t = _clean(text, nick)
    return bool(_QUIT.fullmatch(t)) and bool(re.search(r"\b(ho ?ja\w*|khud|apne|roboo|tum|tu|aap|yourself|quit|exit)\b", t)
                                             or t.startswith("ko "))


_MULTI = re.compile(r",|\b(aur|and|phir|fir|then|also|uske baad|after that|usme|usmein|"
                    r"uspe|us par|ke baad|bhi|likho|type|search karo|dhundo)\b")


def single_step(text: str) -> bool:
    """True for a request that is one action ("chrome kholo"), so the turn may end
    as soon as that action is done. Anything that looks multi-step returns False."""
    t = _plain(text)
    # A script the pattern above cannot read might hide an "and": let the AI finish.
    return t.isascii() and len(t.split()) <= 9 and not _MULTI.search(t)


# "incognito mat kholo", "volume kaise badhaye": never act on these directly.
_NOT_A_COMMAND = re.compile(r"\b(mat|nahi|nahin|na|not|don'?t|never|without|kya|kaise|kyon|kyun|"
                            r"kab|kaun|what|why|how|when|which|who|is|are)\b")
_STOP = re.compile(r"(stop|cancel|stop it|ruko|ruk jao|rok do|bas|bas karo|chup|chup karo|"
                   r"band karo|cancel karo|stop karo)")


def stop_command(text: str, nick: str = "") -> bool:
    return bool(_STOP.fullmatch(_clean(text, nick)))


_DONE = re.compile(r"(?:(?:kya|kaam|wo|woh|ye|yeh|task|sab|mera) )*(?:ho gaya|ho gayi|hua|hui|huwa|kar diya|kar di|khatam hua|complete hua|"
                   r"done|is it done)(?: hai)?(?: (?:kya|ya nahi|ya nahin|ki nahi|ki nahin|nahi hua|nahin hua|na))*")


def asks_done(text: str, nick: str = "") -> bool:
    """"Ho gaya kya?", "hua ya nahi": answered at once, without the AI."""
    t = _clean(text, nick)
    return bool(_DONE.fullmatch(t)) and (bool(re.search(r"\b(kya|ya|ki|na|is it)\b", t)) or t in ("hua", "hui", "huwa", "done"))


_HALT = re.compile(r"\b(ruko|ruk jao|mat karna|mat karo|rehne do|cancel)\b")


def halt(text: str) -> bool:
    """Said while ROBOO works: "ruko ruko mat karna" anywhere in it means stop at once."""
    return bool(_HALT.search(_plain(text)))


_SLEEP = re.compile(r"(?:bas|so jao|chup|chup ho jao|chup raho|ab mat suno|mat suno|sunna band karo|"
                    r"stop listening|go to sleep|bas karo)")


def sleep_command(text: str, nick: str = "") -> bool:
    """The user ends the conversation: from now on the name is needed again."""
    return bool(_SLEEP.fullmatch(_clean(text, nick)))


_X = {"left": "left", "baayein": "left", "bayen": "left", "baye": "left",
      "right": "right", "daayein": "right", "dayen": "right", "daye": "right"}
_Y = {"top": "top", "upar": "top", "uper": "top", "bottom": "bottom", "neeche": "bottom", "niche": "bottom"}
_MID = {"center", "centre", "beech", "bich", "middle"}
_GO = {"jao", "aao", "aajao", "ajao", "aajo", "ajo", "raho", "move", "go", "come", "baitho"}
_YOU = {"tum", "tu", "aap", "khud", "yourself", "corner", "kone", "side", "mein", "me", "main"}
_FILL = {"abhi", "ab", "chale", "chala", "aa", "ho", "to", "the", "screen", "ke", "ki", "ka", "ko", "par", "pe",
         "taraf", "wale", "in", "at", "of", "and", "aur", "thoda"}


def place_command(text: str, nick: str = "") -> str | None:
    """'tum top left mein chale jao' -> 'top-left'; 'bade ho jao' -> 'full'."""
    t = re.sub(r"[-,]", " ", _clean(text, nick))
    if re.fullmatch(r"(?:(?:ab|abhi|tum|aap) )*(?:bade|bada|badi|full screen|fullscreen|full) ho ja(?:o|iye)", t):
        return "full"
    if re.fullmatch(r"(?:(?:ab|abhi|tum|aap) )*(?:chhote|chhota|chote|chota|choti|mini|small) ho ja(?:o|iye)", t):
        return "mini"
    words = t.split()
    where = [w for w in words if w in _X or w in _Y or w in _MID]
    rest = [w for w in words if w not in where]
    if not where or not set(rest) & _GO or not set(rest) <= _GO | _YOU | _FILL:
        return None
    x = next((_X[w] for w in where if w in _X), "")
    y = next((_Y[w] for w in where if w in _Y), "")
    if y and not x and not set(rest) & _YOU and not set(where) & _MID:
        return None                           # "neeche jao" scrolls the page
    return "-".join(p for p in (y, x) if p) or "center"


_KEEP = re.compile(r"\byaad rakh(?!a hai|e ho|i hai)|\bremember (?:this|that)\b|\b(?:aage|aaj) se\b.*\b(?:mat|nahi|na|hamesha|"
                   r"karna|bolna|rakhna|kholna|dena|karo)\b|\bfrom now on\b|याद रख")


def to_keep(text: str) -> bool:
    """The user asks to have something remembered."""
    t = _plain(text)
    return bool(_KEEP.search(t)) and not re.search(r"\byaad mat\b|\bmat yaad\b", t)


def mode_command(text: str) -> str | None:
    """'super fast mode', 'fast mode on', 'medium mode', 'low mode' -> mode name."""
    t = _plain(text)
    if _NOT_A_COMMAND.search(t):
        return None
    if not re.search(r"\bmode\b", t) or len(t.split()) > 6:
        return None
    if re.search(r"super\s*fast|superfast|turbo", t):
        return "superfast"
    for name in ("medium", "fast", "low"):
        if re.search(rf"\b{name}\b", t):
            return name
    if re.search(r"\b(power|deep|smart)\b", t):
        return "low"
    return None


# ── instant commands ────────────────────────────────────────────────────────

_OPEN_TAIL = (r"(?:ko\s+)?(?:kholo|khol do|khol de|khol|open karo|open kar do|open kr do|"
              r"open kro|open kar|open|chalu karo|chalu kar do|start karo|start kar do)")
_KNOWN = set(tools._APP_ALIASES) | set(tools._WEB_APPS) | set(tools._BROWSERS)


_KEYS = {"enter", "escape", "esc", "tab", "space", "backspace", "delete", "ctrl", "alt", "shift", "win", "home",
         "end", "pageup", "pagedown", "up", "down", "left", "right", *(f"f{i}" for i in range(1, 13)),
         *"abcdefghijklmnopqrstuvwxyz0123456789"}


def _clean(text: str, nick: str) -> str:
    t = _plain(text).replace("dabaao", "dabao")
    words = [w for w in (nick.lower(), "please", "plz", "zara", "jaldi", "hey", "ok", "okay",
                         "ab", "abhi", "achha", "acha", "accha", "arre", "are", "haan", "bhai", "to",
                         "meri baat suno", "suno", "dekho", "theek hai", "thik hai")
             if w]
    for _ in range(3):
        for w in words:
            t = re.sub(rf"^{re.escape(w)}[\s,]+|[\s,]+{re.escape(w)}$", "", t).strip()
    return t


_AND = re.compile(r"\s*(?:,|\baur\b|\bphir\b|\bfir\b|\band\b|\bthen\b|\buske baad\b)(?:\s*(?:,|aur\b|phir\b|fir\b|then\b|uske baad\b))*\s*")


# Every word that asks for something to be done. Too many only cost time, too few would end a
# request early, so words that merely look like it ("video", "hello") are counted as well.
_VERB = re.compile(r"\b(?:(?:kar|khol|ja|likh|laga|bana|chala)\w*ke|(?!(?:ko|to|do|so|ho|no|jo|go|who|hello|radio|video|photo|auto|mujhko|tujhko|usko|isko|inko|unko|sabko|"
                   r"kisko|jisko|zoho|rokko)\b)[a-z]{2,}o|kar|kr|khol|likh|bhej|chala|laga|daal|dal|bana|bata|dikha|suna|rakh|"
                   r"hata|baja|badal|dhund|dhoond|band|open|close|play|write|type|send|search|make|create|set|turn|start|"
                   r"stop|run|show|tell|find|delete|move|copy|rename|save|increase|decrease|mute|call|book|kya|kab|kahan|"
                   r"kaun|kitna|kitne|kitni|kaisa|kaise|what|when|where|who|how)\b")
_LIGHT = re.compile(r"\b(kar|kr|khol|likh|bhej|chala|laga|daal|dal|bana|bata|dikha|suna|rakh|hata|badal|dhund|dhoond|band|open|"
                    r"close|play|write|type|send|search|start|stop|delete|move|copy|rename|save|set|mute|call|book) "
                    r"(karo|kro|kar|kr|do|dena|de|dijiye|kijiye|karna|kar do|kar dena|kr do)\b(?: (?:do|dena|de)\b)?")
HELPERS = {"press_keys", "wait", "screen_items"}      # steps on the way, not what was asked for


def parts(text: str, calls: list | tuple = ()) -> int:
    """How many things are asked for, rather one too many than one too few. What was typed, sent
    or searched for in `calls` is content: "call karo" in a message is not a request."""
    t = _plain(re.sub(r"\((?:heard|a new|speech)[^)]*\)", "", re.sub(r"^\[[^\]]*\]\s*", "", text)))
    if not t.isascii():
        return 99                                # cannot be read here: the AI decides
    for _, args, _ in calls:
        for k in ("text", "write", "message", "query", "content"):
            said = str(args.get(k) or "").lower().strip(" .!?")
            if said:
                t = re.sub(rf"\b{re.escape(said)}\b", " x ", t)
    verbs = len(_VERB.findall(_LIGHT.sub("karo", t)))
    return max(1, verbs, len([p for p in _AND.split(t) if p]))


def opening(text: str) -> bool:
    return bool(re.search(r"\b(khol\w*|open|start|launch|run|chalu|chala\w*|play|dikha\w*|show|lao|switch|jao)\b", _plain(text)))


def steps(text: str, cfg: dict) -> list[tuple[str, dict]]:
    """Everything the request asks for, when each part is a clear everyday command
    ("youtube kholo aur arijit ke gaane chalao"), else nothing: then the AI does it."""
    t = _clean(text, cfg.get("nickname", ""))
    pieces = [re.sub(r"^(?:usme|usmein|us mein|uspe|us par|wahan|vahan)\s+", "", p) for p in _AND.split(t) if p]
    if 2 <= len(pieces) <= 5 and not _NOT_A_COMMAND.search(t):
        hits = [instant(p, cfg) if len(p.split()) > 1 else None for p in pieces]
        # A click needs the page to be there first, and someone who looks at what came of it.
        if all(hits) and not any(n == "click" for n, _ in hits):
            for i, (n, a) in enumerate(hits[:-1]):       # the search page opens YouTube anyway
                site = a.get("name") == "youtube" or a.get("url") == tools._WEB_APPS.get("youtube")
                if site and not a.get("private") and hits[i + 1][0] == "play_youtube":
                    if a.get("browser"):
                        hits[i + 1][1].setdefault("browser", a["browser"])
                    hits[i] = None
            return [h for h in hits if h]
        if any(_VERB.search(p) for p in pieces[:-1]):
            return []                                    # several jobs, and not all of them clear
    hit = instant(text, cfg)
    return [hit] if hit else []


def clock(text: str, cfg: dict) -> str | None:
    """The time and the date need no AI."""
    t = _clean(text, cfg.get("nickname", ""))
    now, hi = time.localtime(), _hinglish(cfg)
    if re.fullmatch(r"(?:kya )?(?:time|samay) (?:kya |kitna )?(?:hua|huwa|ho raha|ho gaya|hai|batao)(?: hai)?|"
                    r"(?:time|samay) kya|kitne baje(?: hain| hai)?|what(?:'s| is) the time|what time is it", t):
        h, m = now.tm_hour % 12 or 12, now.tm_min
        return (f"{h} baj kar {m} minute." if m else f"{h} baje hain.") if hi else f"It's {h}:{m:02d}."
    if re.fullmatch(r"aaj (?:kya |kaunsi |konsi |ki )?(?:tarikh|tareekh|date)(?: kya)?(?: hai)?|"
                    r"aaj (?:kaunsa|konsa|kya) din(?: hai)?|what(?:'s| is) the date(?: today)?", t):
        return time.strftime("%A, %d %B.", now).replace(" 0", " ")
    return None


def instant(text: str, cfg: dict) -> tuple[str, dict] | None:
    """Return (tool, args) for a clear everyday command, else None."""
    t = _clean(text, cfg.get("nickname", ""))
    place = place_command(text, cfg.get("nickname", ""))
    if place:
        return "move_yourself", {"to": place}
    if not t or len(t.split()) > 7 or _NOT_A_COMMAND.search(t):
        return None

    private = r"(?:incognito|inprivate|private (?:window|mode|tab))"
    if re.search(private, t) and (
            re.search(r"\b(kholo|khol|open|chalu|start|launch)\b", t)
            or re.fullmatch(rf"(?:\w+ )?{private}(?: mode| window)?", t)):
        b = next((x for x in ("edge", "firefox", "brave") if x in t), "chrome")
        m = re.search(r"(?:mein|me|in)\s+([a-z0-9.]+)\s+(?:kholo|khol|open)", t)
        site = m.group(1) if m and m.group(1) in tools._WEB_APPS else ""
        return "open_url", {"url": tools._WEB_APPS.get(site, ""), "browser": b, "private": True}

    m = re.match(r"^(?:google )?(chrome|firefox|edge|brave|opera|vivaldi) (?:mein|me|main|par|pe) (.+)$", t)
    if m:
        hit = instant(m.group(2), cfg)
        if hit and hit[0] == "open_app" and hit[1]["name"] in tools._WEB_APPS:
            return "open_url", {"url": tools._WEB_APPS[hit[1]["name"]], "browser": m.group(1)}
        if hit and hit[0] == "play_youtube":
            return "play_youtube", {**hit[1], "browser": m.group(1)}
        return None                              # anything else inside a browser needs the AI
    m = (re.match(r"^(?:open|launch|start)\s+(.+)$", t)
         or re.match(rf"^(.+?)\s+{_OPEN_TAIL}$", t))
    if m:
        target = m.group(1).strip()
        target = tools.app_name(re.sub(r"^(?:mera|meri|mere|the|my) ", "", target))
        if target in _KNOWN or tools.installed(target):
            return "open_app", {"name": target}
        return None

    m = (re.fullmatch(r"(?:thoda |page )?(neeche|niche|upar|uper|down|up)(?: (?:ki taraf|ko))?(?: (?:scroll|jao))(?: (?:karo|kar do))?", t)
         or re.fullmatch(r"scroll (?:karo )?(neeche|niche|upar|uper|down|up)(?: (?:karo|kar do))?", t))
    if m:
        return "scroll", {"direction": "up" if m.group(1) in ("upar", "uper", "up") else "down"}
    m = (re.fullmatch(r"(.+?) (?:(?:wala |vala )?(?:button|link|tab|key) )?(?:ko |to |par |pe )?(?:click (?:karo|kar do)|dabao|daba do|press karo)", t)
         or re.fullmatch(r"(?:click|press|tap)(?: on)?(?: the)? (.+?)(?: button| link| tab| key)?", t))
    if m:
        what = m.group(1)
        keys = [k for k in re.split(r"\s*\+\s*|\s+", what)]
        if all(k in _KEYS for k in keys):
            return "press_keys", {"keys": "+".join(keys)}
        return "click", {"target": what}

    # "volume 50" sets it; "volume 20 badha do" changes it by 20.
    m = re.fullmatch(r"(?:volume|awaaz|awaz)\s*(?:ko\s*)?(\d{1,3})?\s*(?:%|percent)?\s*(?:se\s*)?"
                     r"(badhao|badha do|kam karo|kam kar do|up|down|increase|decrease)", t)
    if m:
        by = int(m.group(1) or 10)
        up = m.group(2).startswith(("badha", "up", "increase"))
        return "set_volume", {"change": by if up else -by}
    m = re.fullmatch(r"(?:set )?(?:the )?(?:volume|awaaz|awaz)\s*(?:ko\s*|to\s*)?(\d{1,3})\s*"
                     r"(?:%|percent)?\s*(?:(?:par\s*|pe\s*)?(?:karo|kar do|set karo))?", t)
    if m:
        return "set_volume", {"level": min(100, int(m.group(1)))}
    if re.fullmatch(r"(un\s?mute|unmute karo|unmute kar do|awaaz chalu karo)", t):
        return "set_volume", {"mute": False}
    if re.fullmatch(r"(mute|mute karo|mute kar do|awaaz band karo|awaz band karo)", t):
        return "set_volume", {"mute": True}

    if re.fullmatch(r"(?:next|agla|agli)(?: wala| wali)? (?:song|video|gaana|gana)(?: (?:chalao|play karo|lagao|bajao|karo))?", t):
        return "media_control", {"action": "next"}
    if re.fullmatch(r"(?:song|gaana|gana|music|video)(?: ko)? (?:stop|pause|band|rok)(?: (?:karo|kar do|do))?", t):
        return "media_control", {"action": "play_pause"}
    if re.fullmatch(r"(next|next song|agla gaana|agla gana|agla song|skip|skip karo)", t):
        return "media_control", {"action": "next"}
    if re.fullmatch(r"(previous|previous song|pichla gaana|pichla gana|pichla song)", t):
        return "media_control", {"action": "previous"}
    if re.fullmatch(r"(pause|resume|play|gaana roko|gana roko|song roko|music roko|"
                    r"gaana chalu karo|pause karo|ruko)", t):
        return "media_control", {"action": "play_pause"}

    if re.fullmatch(r"(lock|lock karo|lock kar do|pc lock karo|computer lock karo|"
                    r"screen lock karo|lock the (pc|computer|screen))", t):
        return "power", {"action": "lock"}

    m = (re.fullmatch(r"(.+?) (?:app )?(?:ko )?(?:band karo|band kar do|band kr do|close karo|close kar do)", t)
         or re.fullmatch(r"(?:close|quit) (?:the )?(.+)", t))
    if m:
        target = tools.app_name(m.group(1).strip())
        # A site is a tab, and closing the browser for it would close everything else too.
        if target not in tools._WEB_APPS and (target in _KNOWN or tools.installed(target)):
            return "close_app", {"name": target}
        return None

    m = (re.match(r"^play\s+(.+)$", t)
         or re.match(r"^(.+?)\s+(?:bajao|play karo|play kro|play kar do)$", t)
         or re.match(r"^(.+?(?:gaana|gaane|gana|gane|song|songs|music))\s+(?:chalao|lagao|sunao)$", t))
    if m and not re.search(r"\b(button|dabao|daba|pause|yeh|ye|isko|usko|wala|wali)\b", m.group(1)):
        return "play_youtube", {"query": m.group(1).strip()}
    return None
