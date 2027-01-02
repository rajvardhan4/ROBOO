"""Jobs the user shows once and ROBOO then does alone (data/routines.json): "ye kaam seekho", do it, "ho gaya".

While it learns, ROBOO notes what was pressed (by its name, not its place), which app or page was in front, and what
stood in a box when the user left it. It does not log the keyboard. Password boxes are never read: at such a place the
routine stops and the user fills it in. What looks like a code, a key or a card number is not kept either."""
from __future__ import annotations

import ctypes
import difflib
import json
import re
import threading
import time
from typing import Callable

from core import hindi, redact, screen, winutil
from core.config import DATA_DIR, write_json

_FILE = DATA_DIR / "routines.json"
_lock = threading.Lock()
LONGEST = 40                                     # steps
BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi"}
_BAR = re.compile(r"address and search|search bar|address bar|or enter address|omnibox", re.I)
_DESK = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW", "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow",
         "TopLevelWindowForOverflowXamlIsland", "NotifyIconOverflowWindow"}        # taskbar, desktop, Start menu: the app that opens is the step


# -- kept -------------------------------------------------------------------------------
def every() -> list[dict]:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def save(name: str, steps: list[dict]) -> None:
    with _lock:
        write_json(_FILE, [r for r in every() if _key(r["name"]) != _key(name)]
                   + [{"name": name.strip()[:60], "steps": steps, "made": time.strftime("%Y-%m-%d")}])


def remove(name: str) -> bool:
    with _lock:
        old = every()
        write_json(_FILE, [r for r in old if r["name"] != name])
        return len(every()) < len(old)


def listed() -> list[dict]:
    """For the settings page."""
    return [{"name": r["name"], "made": r["made"], "steps": [in_words(s) for s in r["steps"]]} for r in every()]


def in_front(app: str) -> bool:
    hwnd = winutil.target()
    if not hwnd:
        return False
    now = winutil.process(hwnd)
    return (winutil.title(hwnd).lower() if now == "applicationframehost" else now) == app


_DO = r"(?: (?:ko|wala kaam|kaam))*(?: (?:karo|kar do|kr do|karna|kar dena|chalao|chala do|shuru karo|shuru kar do|start karo|run karo|kijiye))+$"


def _key(name: str) -> str:
    t = re.sub(r"[^\w\s]", " ", hindi.romanise(name).lower())
    return " ".join("".join(hindi._sound(w)) for w in re.sub(r"\b(?:wala|wali|wale|kaam|mera|meri|the|my)\b", " ", t).split())


def match(text: str) -> dict | None:
    """"Subah wala kaam karo": the routine of that name, or nothing."""
    t = re.sub(r"[.,!?।]", " ", hindi.romanise(text).lower())
    t = re.sub(r"^(?:run|start|do) ", "", " ".join(t.split()))
    if re.search(r"\b(?:mat|nahi|nahin|kya|kaise|kab|don'?t|delete|hatao|bhool)\b", t):
        return None
    said = _key(re.sub(_DO, "", t))
    best = max(every(), key=lambda r: difflib.SequenceMatcher(None, said, _key(r["name"])).ratio(), default=None)
    return best if best and said and difflib.SequenceMatcher(None, said, _key(best["name"])).ratio() >= .86 else None


def in_words(s: dict, hi: bool = True) -> str:
    a = s.get("args", {})
    if s["tool"] == "click":
        return f"{a['target']} {'par double click' if a.get('kind') == 'double' else 'par right click' if a.get('kind') == 'right' else 'dabana'}"
    if s["tool"] == "type_text":
        return f"{a.get('into') or 'box'} mein \"{a['text'][:40]}\" likhna"
    if s["tool"] == "open_url":
        return f"{a['url'][:60]} kholna"
    if s["tool"] == "open_app":
        return f"{a['name']} kholna"
    if s["tool"] == "press_keys":
        return f"{a['keys']} dabana"
    return "aap khud bharoge: " + a.get("what", "password")


# -- watching ---------------------------------------------------------------------------
class Recorder:
    """From start() to stop(). `seen(step)` is called for everything that is noted."""

    def __init__(self, seen: Callable[[dict], None]):
        self.seen, self.steps, self.missed = seen, [], 0
        self._on, self._lock = False, threading.RLock()
        self._box: dict | None = None            # the box being written in: hwnd, name, first, now, page
        self._app, self._known = "", None        # the app in front, and (window, its items) from before the click
        self._last = (0.0, (0, 0))               # the click before, to see a double one
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        self._on = True
        self._front(first=True)
        for f in (self._clicks, self._boxes):
            t = threading.Thread(target=f, daemon=True, name="teach")
            t.start()
            self._threads.append(t)

    def stop(self) -> list[dict]:
        self._on = False
        for t in self._threads:
            t.join(2)
        self._look()
        self._leave()
        return self.steps

    # -- what becomes a step
    def note(self, tool: str, fresh: bool = False, **args) -> None:
        with self._lock:
            if len(self.steps) < LONGEST:
                self.steps.append({"tool": tool, "app": self._app, "args": args, **({"fresh": True} if fresh else {})})
                self.seen(self.steps[-1])

    def _hand(self, what: str) -> None:
        if not (self.steps and self.steps[-1]["tool"] == "hand" and self.steps[-1]["args"]["what"] == what):
            self.note("hand", what=what)

    def _front(self, first: bool = False) -> None:
        """Another app is in front than before: opening it is a step."""
        hwnd = winutil.target() if first else winutil.foreground()
        if not hwnd or winutil.is_ours(hwnd) or _klass(hwnd) in _DESK or not winutil.title(hwnd):
            return
        app = winutil.process(hwnd)
        if app == "applicationframehost":        # a Store app: its window has the name
            app = winutil.title(hwnd).lower()
        if not app or app == self._app or app in ("searchhost", "startmenuexperiencehost", "shellexperiencehost", "lockapp"):
            return
        self._leave()
        self._app = app
        url = screen.address(hwnd) if app in BROWSERS else ""
        if _a_page(url):
            self.note("open_url", url=_whole(url), browser="edge" if app == "msedge" else app)
        else:
            self.note("open_app", name="edge" if app == "msedge" else app)

    def _look(self) -> None:
        """What stands in the box the cursor is in."""
        hwnd = winutil.foreground()
        if not hwnd or winutil.is_ours(hwnd):
            return
        w = screen.writing()
        with self._lock:
            b = self._box
            if w and w[2]:
                self._leave()
                return self._hand("password")
            if not w:
                return                           # the box keeps what it had until the user is in another one
            name, text, _, page = w
            if b and b["hwnd"] == hwnd and b["name"] == name:
                b["now"] = text
                return
            self._leave()
            self._box = {"hwnd": hwnd, "name": name, "first": text, "now": text, "page": page}

    def _leave(self, enter: bool = False) -> None:
        """The user is done with the box: what was written is one step."""
        with self._lock:
            b, self._box = self._box, None
            if not b or _BAR.search(b["name"]):
                return
            text = b["now"]
            if b["page"] and b["first"] and text.startswith(b["first"]):
                text = text[len(b["first"]):]    # only what was added to an open document
            if text == b["first"] or not text.strip():
                return
            if redact.hide(text) != text:
                return self._hand(b["name"] or "ek private cheez")
            self.note("type_text", b["page"] and not b["first"].strip(), text=text[:4000], **({} if b["page"] or not b["name"] else {"into": b["name"]}), **({"enter": True} if enter else {}))

    def _pressed(self, x: int, y: int, right: bool) -> None:
        hwnd = winutil._u.GetAncestor(winutil._u.WindowFromPoint(ctypes.wintypes.POINT(x, y)), 2)
        if not hwnd or winutil.is_ours(hwnd):
            return
        now, (before, at) = time.time(), self._last
        self._last = now, (x, y)
        if _klass(hwnd) in _DESK or winutil.process(hwnd) in ("searchhost", "startmenuexperiencehost"):
            return                               # the app that comes up is the step
        if not right and now - before < .45 and abs(x - at[0]) < 6 and abs(y - at[1]) < 6 and self.steps and self.steps[-1]["tool"] == "click":
            self.steps[-1]["args"]["kind"] = "double"
            return
        it = screen.under(x, y)                  # asked at once: after the click the page may be another one
        if not it and self._known and self._known[0] == hwnd:       # too late: what was there a moment ago
            at = [i for i in self._known[1] if i.box[0] <= x <= i.box[2] and i.box[1] <= y <= i.box[3]]
            it = min(at, key=lambda i: (i.box[2] - i.box[0]) * (i.box[3] - i.box[1]), default=None)
        self._look_after(it)
        self._front()
        if it and it.role == "text box":
            return                               # what is written there is the step
        if not it or redact.hide(it.name) != it.name:
            self.missed += 1
            return
        same = screen.find(it.name, self._known[1]) if self._known and self._known[0] == hwnd else []
        nth = next((n for n, i in enumerate(same, 1) if i.box[0] <= x <= i.box[2] and i.box[1] <= y <= i.box[3]), 1)
        self.note("click", target=it.name, **({"nth": nth} if nth > 1 else {}), **({"kind": "right"} if right else {}))

    def _look_after(self, it) -> None:
        b = self._box
        if b and not (it and it.role == "text box" and it.name == b["name"]):
            self._look() if (screen.writing() or ("",))[0] == b["name"] else None        # the last letters, if it still has the cursor
            self._leave()

    def _keys(self, key: str) -> None:
        hwnd = winutil.foreground()
        if not hwnd or winutil.is_ours(hwnd):
            return
        if key != "enter":
            self._look()
            self._leave()
            return self.note("press_keys", keys=key)
        b, old = self._box, self._box and self._box["now"]
        if b and _BAR.search(b["name"]):         # an address: where it led to is the step
            self._box = None
            end = time.time() + 6
            time.sleep(.8)
            url = screen.address(hwnd)
            while time.time() < end and not _a_page(url):
                time.sleep(.25)
                url = screen.address(hwnd)
            return self.note("open_url", url=_whole(url), browser="edge" if self._app == "msedge" else self._app) if _a_page(url) else None
        time.sleep(.06)
        w = screen.writing()
        if b and w and w[0] == b["name"] and w[1].count("\n") + w[1].count("\r") > old.count("\n") + old.count("\r"):
            b["now"] = w[1]                      # a new line in a text
            return
        if b and b["now"] != b["first"]:
            return self._leave(enter=True)
        self.note("press_keys", keys="enter")

    # -- the two watchers
    def _clicks(self) -> None:
        down = lambda k: bool(ctypes.windll.user32.GetAsyncKeyState(k) & 0x8000)
        was = {k: ctypes.windll.user32.GetAsyncKeyState(k) and down(k) for k in (1, 2, 13, 0x53, 0x4E, 0x50)}
        while self._on:
            time.sleep(.004)
            for k in was:
                state = ctypes.windll.user32.GetAsyncKeyState(k)
                now = bool(state & 0x8000)
                if not was[k] and state & 0x8001:             # 1: pressed and let go between two looks
                    was[k] = True
                    try:
                        if k in (1, 2):
                            at = ctypes.wintypes.POINT()
                            ctypes.windll.user32.GetCursorPos(ctypes.byref(at))
                            self._pressed(at.x, at.y, k == 2)
                        elif k == 13:
                            self._keys("enter")
                        elif down(0x11) and not down(0x12):
                            self._keys("ctrl+" + chr(k).lower())
                    except Exception as e:       # a window that just closed
                        print(f"[teach] {type(e).__name__}: {e}", flush=True)
                was[k] = now

    def _boxes(self) -> None:
        turn = 0
        while self._on:
            time.sleep(.12)
            try:
                self._front()
                self._look()
                turn += 1
                hwnd = winutil.foreground()
                if turn % 5 == 1 and hwnd and not winutil.is_ours(hwnd):
                    self._known = hwnd, screen.items(hwnd)
            except Exception as e:
                print(f"[teach] {type(e).__name__}: {e}", flush=True)


def _klass(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(120)
    ctypes.windll.user32.GetClassNameW(hwnd, buf, 120)
    return buf.value


def _whole(url: str) -> str:
    """The browsers leave "https://" out of what they show."""
    return url if "://" in url else ("http://" if re.match(r"localhost\b|[\d.]+[:/]", url) else "https://") + url


def _a_page(url: str) -> bool:
    return bool(re.match(r"(?:https?://)?[\w-]+(?:\.[\w-]+)+(?:[/:?#]|$)|(?:https?://)?localhost\b|file:///", url)) and redact.hide(url) == url
