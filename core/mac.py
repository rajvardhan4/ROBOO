"""macOS: everything the Windows parts of winutil.py, screen.py, files.py and secret.py do, with Apple's
own means. Imported on a Mac only.

A window is named by its number in the window server, like a window handle on Windows. Reading and pressing
things goes through the Accessibility interface, which the user has to allow once for ROBOO (ask_permissions)."""
from __future__ import annotations

import base64
import ctypes
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import AppKit
import ApplicationServices as AX
import objc
import psutil
import Quartz
from PyObjCTools import AppHelper

# ── programs ─────────────────────────────────────────────────────────────────
# The short names the rest of ROBOO uses for programs whose name on a Mac is longer.
SHORT = {"google chrome": "chrome", "microsoft edge": "msedge", "brave browser": "brave", "visual studio code": "code"}
LONG = {v: k for k, v in SHORT.items()}


def _app(pid: int):
    return AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)


def _app_name(app) -> str:
    """By its file, because the name that is shown may be translated."""
    url = app and (app.bundleURL() or app.executableURL())
    n = Path(str(url.path())).name.lower().removesuffix(".app") if url else ""
    return SHORT.get(n, n)


def running(name: str) -> list:
    """The open programs of that name (not background helpers)."""
    return [a for a in AppKit.NSWorkspace.sharedWorkspace().runningApplications()
            if a.activationPolicy() == 0 and _app_name(a).replace(" ", "").startswith(name.replace(" ", ""))
            and a.processIdentifier() != os.getpid() and psutil.pid_exists(a.processIdentifier())]    # the list can lag behind


def quit_app(app) -> None:
    app.terminate()                              # asks it to close: it can still offer to save


def app_files() -> list[dict]:
    """Every installed program: [{"Name", "File"}]."""
    out = []
    for d in ("/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities",
              str(Path.home() / "Applications"), "/System/Library/CoreServices/Finder.app"):
        p = Path(d)
        found = [p] if p.suffix == ".app" else sorted([*p.glob("*.app"), *p.glob("*/*.app")]) if p.is_dir() else []
        out += [{"Name": f.stem, "File": str(f)} for f in found]
    safari = Path("/Applications/Safari.app")    # lives elsewhere and is only shown there
    if safari.exists() and not any(a["Name"] == "Safari" for a in out):
        out.append({"Name": "Safari", "File": str(safari)})
    return list({a["File"]: a for a in out}.values())


def default_browser() -> str:
    url = AppKit.NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(AppKit.NSURL.URLWithString_("https://example.com"))
    n = Path(str(url.path())).stem.lower() if url else ""
    return SHORT.get(n, n)


# ── windows ──────────────────────────────────────────────────────────────────
_system = AX.AXUIElementCreateSystemWide()
AX.AXUIElementSetMessagingTimeout(_system, 1.0)  # a program that hangs must not stop ROBOO for long
try:                                             # the window number of an accessibility element: Apple has no public call
    _numbers: dict = {}
    objc.loadBundleFunctions(objc.loadBundle("HIServices", {}, "/System/Library/Frameworks/ApplicationServices.framework/"
                             "Frameworks/HIServices.framework"), _numbers, [("_AXUIElementGetWindow", b"i^{__AXUIElement=}o^I")])
except Exception:
    _numbers = {}


def _list(number: int = 0) -> list[dict]:
    """Normal windows on the screen, front to back; or just one."""
    how = Quartz.kCGWindowListOptionIncludingWindow if number else \
        Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    out = []
    for w in Quartz.CGWindowListCopyWindowInfo(how, number) or []:
        b = w["kCGWindowBounds"]
        if number or (w["kCGWindowLayer"] == 0 and w.get("kCGWindowAlpha", 1) > 0 and b["Width"] >= 60 and b["Height"] >= 40):
            out.append(w)
    return out


def _windows() -> list[int]:
    return [int(w["kCGWindowNumber"]) for w in _list()]


def _pid(h) -> int:
    w = _list(h) if h else []
    return int(w[0]["kCGWindowOwnerPID"]) if w else 0


def foreground():
    return next(iter(_windows()), None)


def box(h) -> tuple[int, int, int, int]:
    w = _list(h)
    if not w:
        return 0, 0, 0, 0
    b = w[0]["kCGWindowBounds"]
    return round(b["X"]), round(b["Y"]), round(b["X"] + b["Width"]), round(b["Y"] + b["Height"])


def _get(e, name: str):
    err, v = AX.AXUIElementCopyAttributeValue(e, name, None)
    return v if err == 0 else None


def _rect(pos, size) -> tuple[int, int, int, int] | None:
    try:
        ok, p = AX.AXValueGetValue(pos, AX.kAXValueCGPointType, None)
        ok2, s = AX.AXValueGetValue(size, AX.kAXValueCGSizeType, None)
        return (round(p.x), round(p.y), round(p.x + s.width), round(p.y + s.height)) if ok and ok2 else None
    except Exception:
        return None


def _element(h):
    """The accessibility element of a window."""
    w = _list(h)
    if not w:
        return None
    app = AX.AXUIElementCreateApplication(int(w[0]["kCGWindowOwnerPID"]))
    found = list(_get(app, "AXWindows") or [])
    if "_AXUIElementGetWindow" in _numbers:
        for e in found:
            err, n = _numbers["_AXUIElementGetWindow"](e, None)
            if err == 0 and n == h:
                return e
    at = box(h)
    return next((e for e in found if _rect(_get(e, "AXPosition"), _get(e, "AXSize")) == at), None)


def title(h) -> str:
    w = _list(h)
    if not w:
        return ""
    e = _element(h)
    return str((e is not None and _get(e, "AXTitle")) or w[0].get("kCGWindowName") or w[0].get("kCGWindowOwnerName") or "")


def process(h) -> str:
    return _app_name(_app(_pid(h)))


def focus(h) -> bool:
    """Bring a window to the front; True only if it really got there."""
    pid = _pid(h)
    if not pid:
        return False
    if pid == os.getpid():
        come_forward(next((w for w in AppKit.NSApp().windows() if w.windowNumber() == h), None))
        return True
    app = AX.AXUIElementCreateApplication(pid)
    for _ in range(3):
        if foreground() == h and _get(app, "AXFrontmost"):
            return True
        e = _element(h)
        if e is not None:
            AX.AXUIElementSetAttributeValue(e, "AXMinimized", False)
            AX.AXUIElementSetAttributeValue(e, "AXMain", True)
            AX.AXUIElementPerformAction(e, "AXRaise")
        AX.AXUIElementSetAttributeValue(app, "AXFrontmost", True)
        if _app(pid):
            _app(pid).activateWithOptions_(2)
        for _ in range(25):
            if foreground() == h and _get(app, "AXFrontmost"):
                time.sleep(.03)
                return True
            time.sleep(.02)
    return _pid(foreground()) == pid             # a sheet or panel of it lies on top


def show(h, how: int) -> None:
    """The numbers Windows uses: 6 minimise, 3 maximise, 9 restore."""
    e = _element(h)
    if e is None:
        return
    AX.AXUIElementSetAttributeValue(e, "AXMinimized", how == 6)
    if how == 3:
        l, t, r, b = area(*box(h)[:2])
        AX.AXUIElementSetAttributeValue(e, "AXPosition", AX.AXValueCreate(AX.kAXValueCGPointType, Quartz.CGPoint(l, t)))
        AX.AXUIElementSetAttributeValue(e, "AXSize", AX.AXValueCreate(AX.kAXValueCGSizeType, Quartz.CGSize(r - l, b - t)))


def is_at(h, x: int, y: int) -> bool:
    """Would a click at x, y land in this window (or a menu or dialog of its program)?"""
    pid = _pid(h)
    for _ in range(20):
        if y < _menu_height():
            return True                          # the menu bar belongs to the program in front
        for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly
                                                   | Quartz.kCGWindowListExcludeDesktopElements, 0) or []:
            b = w["kCGWindowBounds"]
            if b["X"] <= x < b["X"] + b["Width"] and b["Y"] <= y < b["Y"] + b["Height"] and w.get("kCGWindowAlpha", 1) > 0:
                owner = int(w["kCGWindowOwnerPID"])
                if owner == pid:
                    return True
                if w["kCGWindowLayer"] < 20:     # above that: the Dock and menu bar, which are see-through here
                    break
        time.sleep(.05)
    return False


# ── screens (AppKit counts from the bottom left, everything else from the top left) ──
def _height() -> float:
    return AppKit.NSScreen.screens()[0].frame().size.height


def _menu_height() -> float:
    f, v = AppKit.NSScreen.screens()[0].frame(), AppKit.NSScreen.screens()[0].visibleFrame()
    return f.size.height - v.size.height - v.origin.y


def _screen(x: int, y: int):
    up = _height() - y
    for s in AppKit.NSScreen.screens():
        f = s.frame()
        if f.origin.x <= x < f.origin.x + f.size.width and f.origin.y < up <= f.origin.y + f.size.height:
            return s
    return AppKit.NSScreen.screens()[0]


def area(x: int, y: int) -> tuple[int, int, int, int]:
    """The part of the screen at x, y without menu bar and Dock."""
    v = _screen(x, y).visibleFrame()
    top = _height() - v.origin.y - v.size.height
    return round(v.origin.x), round(top), round(v.origin.x + v.size.width), round(top + v.size.height)


def on_main(fn, wait: bool = True):
    """Windows may only be touched by the main thread."""
    if threading.current_thread() is threading.main_thread():
        return fn()
    done, out = threading.Event(), []

    def job():
        try:
            out.append(fn())
        finally:
            done.set()
    AppHelper.callAfter(job)
    if wait:
        done.wait(3)
    return out[0] if out else None


class own_hidden:
    """Leave ROBOO's own windows out of screen pictures; the user keeps seeing them."""

    def _set(self, kind: int) -> None:
        if AppKit.NSApp():
            on_main(lambda: [w.setSharingType_(kind) for w in AppKit.NSApp().windows()])

    def __enter__(self):
        self._set(0)
        time.sleep(.08)

    def __exit__(self, *_):
        self._set(1)


# ── what is on the screen ────────────────────────────────────────────────────
_ROLES = {"AXButton": "button", "AXMenuButton": "button", "AXCheckBox": "checkbox", "AXPopUpButton": "dropdown",
          "AXComboBox": "dropdown", "AXTextField": "text box", "AXTextArea": "text box", "AXSearchField": "text box",
          "AXLink": "link", "AXRow": "item", "AXCell": "item", "AXImage": "item", "AXMenuItem": "menu item",
          "AXMenuBarItem": "menu item", "AXRadioButton": "option", "AXSlider": "slider", "AXDisclosureTriangle": "button"}
_WANT = ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue", "AXPosition", "AXSize",
         "AXChildren", "AXSelected")
_awake: set[int] = set()


def _wake(pid: int, app) -> None:
    """Chrome and Electron programs describe their pages only when somebody asks for it."""
    if pid not in _awake:
        _awake.add(pid)
        AX.AXUIElementSetAttributeValue(app, "AXManualAccessibility", True)
        if process_of(pid) in ("chrome", "msedge", "brave", "opera", "vivaldi"):
            AX.AXUIElementSetAttributeValue(app, "AXEnhancedUserInterface", True)
            time.sleep(.6)


def process_of(pid: int) -> str:
    return _app_name(_app(pid))


def _many(e) -> dict:
    err, got = AX.AXUIElementCopyMultipleAttributeValues(e, _WANT, 0, None)
    return dict(zip(_WANT, got)) if err == 0 and got else {}


def _children(a: dict) -> list:
    c = a.get("AXChildren")                      # an error value when there are none
    return list(c) if isinstance(c, (list, tuple, objc.lookUpClass("NSArray"))) else []


def _text(v) -> str:
    return re.sub(r"\s+", " ", v).strip() if isinstance(v, str) else ""


_BROWSERS = ("chrome", "msedge", "brave", "opera", "vivaldi", "safari", "firefox")
_asked: set = set()                              # (window, title) whose page was given time to describe itself


def items(h) -> list[tuple]:
    """[(name, role, box, slider position)] of everything visible that can be pressed in this window."""
    out, empty_page = _read(h)
    if empty_page and (h, title(h)) not in _asked:
        _asked.add((h, title(h)))
        end = time.time() + 4                    # a browser begins with that only when it is first asked
        while empty_page and time.time() < end:
            time.sleep(.1)
            out, empty_page = _read(h)
    return out


_secure: dict = {}                               # window -> was there a password box in it when it was last read


def password_box(h) -> bool:
    _read(h)
    return _secure.get(h, False)


def _read(h) -> tuple[list[tuple], bool]:
    pid, root = _pid(h), _element(h)
    if root is None:
        return [], False
    app = AX.AXUIElementCreateApplication(pid)
    _wake(pid, app)
    out, seen, end, pages = [], set(), time.time() + 1.5, [0, 0]     # web pages, and how many have content
    secure = []                                  # password boxes

    def walk(e, clip, page: bool, depth: int, row: bool = False) -> str:
        """Notes what can be pressed below `e`. Returns the first text in it, which names a row or a link."""
        if time.time() > end or depth > 60 or len(out) > 1500:
            return ""
        a = _many(e)
        role, b = a.get("AXRole"), _rect(a.get("AXPosition"), a.get("AXSize"))
        if role == "AXMenuBarItem" and a.get("AXSelected") is not True:
            a["AXChildren"] = ()                 # a closed menu
        if b:
            inside = (max(b[0], clip[0]), max(b[1], clip[1]), min(b[2], clip[2]), min(b[3], clip[3]))
            if (b[2] > b[0] and b[3] > b[1]) and (inside[2] - inside[0] < 4 or inside[3] - inside[1] < 4):
                return ""                        # scrolled out of sight
            if role in ("AXScrollArea", "AXWebArea"):
                clip = inside
        page = page or role == "AXWebArea"
        if role == "AXWebArea":
            pages[0] += 1
            pages[1] += bool(_children(a))
        secure.append(role) if a.get("AXSubrole") == "AXSecureTextField" else None
        name = _text(a.get("AXTitle")) or _text(a.get("AXDescription"))
        below = ""
        for c in _children(a):
            first = walk(c, clip, page, depth + 1, row or role == "AXRow")
            below = below or first
        kind = _ROLES.get(role)
        if role == "AXRadioButton" and a.get("AXSubrole") == "AXTabButton":
            kind = "tab"
        if kind and not (role == "AXImage" and (page or row)):
            if kind == "text box":
                name = name or _text(a.get("AXPlaceholderValue")) or "text box"
            name = name or below or (_text(a.get("AXValue")) if kind in ("dropdown", "button") else "")
            at = None
            if kind == "slider":
                name = name or "slider"
                low, high, now = (_get(e, n) for n in ("AXMinValue", "AXMaxValue", "AXValue"))
                try:
                    at = (float(now) - float(low)) / (float(high) - float(low))
                except (TypeError, ValueError, ZeroDivisionError):
                    pass
            if name and b and b[2] - b[0] > 3 and b[3] - b[1] > 3 and (name[:120], inside) not in seen \
                    and not (kind == "item" and out and out[-1][:2] == (name[:120], "item")):     # a cell and its row
                seen.add((name[:120], inside))
                out.append((name[:120], kind, inside, at))
        return name or below or (_text(a.get("AXValue")) if role in ("AXStaticText", "AXTextField", "AXHeading") else "")

    walk(root, box(h), False, 0)
    _secure[h] = bool(secure)
    bar = _get(app, "AXMenuBar")
    if bar is not None:
        walk(bar, (0, 0, 100000, 100000), False, 0)
    # Before it is asked for the first time, a browser shows no page at all, or an empty one.
    return out, pages[0] > pages[1] or (not pages[0] and process_of(pid) in _BROWSERS)


def _focused():
    e = _get(_system, "AXFocusedUIElement")
    if e is None and foreground():
        e = _get(AX.AXUIElementCreateApplication(_pid(foreground())), "AXFocusedUIElement")
    return e


def focused() -> tuple[str, bool]:
    e = _focused()
    if e is None:
        return "", False
    words = [_text(_get(e, n)) for n in ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXIdentifier", "AXRoleDescription")]
    return " ".join(w for w in words if w), _get(e, "AXSubrole") == "AXSecureTextField"


def focused_text() -> str | None:
    e = _focused()
    v = _get(e, "AXValue") if e is not None else None
    return str(v) if isinstance(v, str) else None


def tabs(h) -> list[tuple[str, bool, object]]:
    """(name, is it the one showing, element) of a browser window's own tabs."""
    out, todo, end = [], [_element(h)], time.time() + 1
    while todo and time.time() < end:
        e = todo.pop(0)
        a = _many(e) if e is not None else {}
        if a.get("AXRole") == "AXRadioButton" and a.get("AXSubrole") == "AXTabButton":
            out.append((_text(a.get("AXTitle")) or _text(a.get("AXDescription")), bool(a.get("AXValue") == 1 or a.get("AXSelected") is True), e))
        elif a.get("AXRole") != "AXWebArea":     # web pages have "tabs" of their own
            todo += _children(a)
    return out


def show_tab(tab) -> None:
    AX.AXUIElementPerformAction(tab[2], "AXPress")


# ── mouse and keyboard ───────────────────────────────────────────────────────
_CODES = dict(zip("asdfhgzxcv", range(10))) | {
    "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23,
    "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34, "p": 35, "enter": 36,
    "return": 36, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46, ".": 47,
    "tab": 48, "space": 49, "`": 50, "backspace": 51, "esc": 53, "escape": 53, "f5": 96, "f6": 97, "f7": 98, "f3": 99,
    "f8": 100, "f9": 101, "f11": 103, "f10": 109, "f12": 111, "home": 115, "pageup": 116, "delete": 117, "del": 117,
    "f4": 118, "end": 119, "f2": 120, "pagedown": 121, "f1": 122, "left": 123, "right": 124, "down": 125, "up": 126}
_MODS = {"ctrl": (59, 1 << 18), "shift": (56, 1 << 17), "alt": (58, 1 << 19), "cmd": (55, 1 << 20)}
_MEDIA = {"playpause": 16, "stop": 16, "nexttrack": 17, "prevtrack": 18, "volumeup": 0, "volumedown": 1, "volumemute": 7}
# What a Windows shortcut is called here. Every other one just has cmd in place of ctrl.
_SAME = {"alt+tab": "cmd+tab", "alt+f4": "cmd+q", "f5": "cmd+r", "ctrl+f5": "cmd+shift+r", "f11": "ctrl+cmd+f",
         "ctrl+y": "cmd+shift+z", "ctrl+h": "cmd+alt+f", "ctrl+home": "cmd+up", "ctrl+end": "cmd+down",
         "alt+left": "cmd+[", "alt+right": "cmd+]", "printscreen": "cmd+shift+3", "win+d": "f11", "win+l": "ctrl+cmd+q",
         "ctrl+tab": "ctrl+tab", "ctrl+shift+tab": "ctrl+shift+tab", "ctrl+shift+esc": "cmd+alt+esc",
         "ctrl+shift+n": "cmd+shift+n", "win+shift+s": "cmd+shift+4", "f2": "enter"}
KEYBOARD_KEYS = {*_CODES, *_MODS, *_MEDIA, "win", "printscreen", "+"}
NAMES = {"command": "ctrl", "cmd": "ctrl", "control": "ctrl", "option": "alt", "opt": "alt", "windows": "win", "super": "win"}


def mac_keys(parts: list[str]) -> list[str]:
    """A shortcut as written for Windows -> the keys to press here."""
    combo = "+".join(parts)
    if combo in _SAME:
        return _SAME[combo].split("+")
    if combo == "delete" and process(foreground()) == "finder":
        return ["cmd", "backspace"]
    return ["cmd" if p in ("ctrl", "win") else p for p in parts]


def _post(ev) -> None:
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
    time.sleep(.008)


def hotkey(*parts: str) -> None:
    if parts[-1] in _MEDIA:
        return _media(_MEDIA[parts[-1]])
    keys = mac_keys(list(parts))
    if keys == ["f11"]:                          # show the desktop
        keys = ["fn", "f11"]
    held, flags = [k for k in keys[:-1] if k in _MODS], 0
    for m in held:                               # programs also look at the keys themselves, not only at the flags
        flags |= _MODS[m][1]
        ev = Quartz.CGEventCreateKeyboardEvent(None, _MODS[m][0], True)
        Quartz.CGEventSetFlags(ev, flags)
        _post(ev)
    key = keys[-1]
    extra = (1 << 23) if key in ("left", "right", "up", "down", "home", "end", "pageup", "pagedown", "delete", "del") or keys[0] == "fn" else 0
    if key == "+":
        key, flags = "=", flags | _MODS["shift"][1]
    for down in (True, False):
        ev = Quartz.CGEventCreateKeyboardEvent(None, _CODES[key] if key in _CODES else _MODS[key][0], down)
        Quartz.CGEventSetFlags(ev, flags | extra)
        _post(ev)
    for m in reversed(held):
        flags &= ~_MODS[m][1]
        ev = Quartz.CGEventCreateKeyboardEvent(None, _MODS[m][0], False)
        Quartz.CGEventSetFlags(ev, flags)
        _post(ev)


def press(key: str, presses: int = 1) -> None:
    for _ in range(presses):
        hotkey(key)


def write(text: str) -> None:
    """Key by key, for programs that take no pasted text."""
    from core.guard import guard
    for c in text:
        guard.check()
        for down in (True, False):
            ev = Quartz.CGEventCreateKeyboardEvent(None, _CODES.get(c.lower(), 0), down)
            Quartz.CGEventKeyboardSetUnicodeString(ev, len(c.encode("utf-16-le")) // 2, c)
            Quartz.CGEventSetFlags(ev, 0)
            _post(ev)
        time.sleep(.02)


def _media(code: int) -> None:
    for state in (0xA, 0xB):
        ev = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            14, (0, 0), state << 8, 0, 0, None, 8, (code << 16) | (state << 8), -1)
        _post(ev.CGEvent())


_held = False


def position() -> tuple[int, int]:
    p = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return round(p.x), round(p.y)


def esc_down() -> bool:
    return bool(Quartz.CGEventSourceKeyState(Quartz.kCGEventSourceStateHIDSystemState, 53))


def moveTo(x: int, y: int, seconds: float = 0) -> None:
    kind = Quartz.kCGEventLeftMouseDragged if _held else Quartz.kCGEventMouseMoved
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(None, kind, (x, y), 0))


def mouseDown() -> None:
    global _held
    _post(Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventLeftMouseDown, position(), 0))
    _held = True


def mouseUp() -> None:
    global _held
    _held = False
    _post(Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventLeftMouseUp, position(), 0))


def click(x: int, y: int, clicks: int = 1, interval: float = .06, button: str = "left") -> None:
    moveTo(x, y)
    time.sleep(.03)
    right = button == "right"
    kinds = (Quartz.kCGEventRightMouseDown, Quartz.kCGEventRightMouseUp) if right else (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp)
    for n in range(1, clicks + 1):
        for k in kinds:
            ev = Quartz.CGEventCreateMouseEvent(None, k, (x, y), 1 if right else 0)
            Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGMouseEventClickState, n)
            _post(ev)
        time.sleep(interval if n < clicks else 0)


def scroll(amount: int) -> None:
    """In the steps Windows uses: 120 is one notch."""
    for _ in range(6):
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateScrollWheelEvent(None, Quartz.kCGScrollEventUnitPixel, 1, round(amount / 6)))
        time.sleep(.012)


# ── the computer ─────────────────────────────────────────────────────────────
def script(text: str, *args: str) -> str:
    """Run a line of AppleScript. `args` reach it as data (item 1 of argv), never as part of the script."""
    r = subprocess.run(["osascript", "-e", f"on run argv\n{text}\nend run", *args], capture_output=True, timeout=15)
    if r.returncode:
        raise OSError(r.stderr.decode("utf-8", "replace").strip()[:200])
    return r.stdout.decode("utf-8", "replace").strip()


def volume(level: float | None = None, mute: bool | None = None) -> tuple[int, bool]:
    if level is not None:
        script(f"set volume output volume {int(level)}")
    if mute is not None:
        script(f"set volume output muted {'true' if mute else 'false'}")
    out = script("set v to get volume settings\nreturn (output volume of v as text) & \" \" & (output muted of v as text)").split()
    return int(out[0]) if out[0].isdigit() else 0, out[-1] == "true"


def mic_muted() -> bool:
    try:                                         # macOS has no mute for the microphone: its level is then zero
        return script("return input volume of (get volume settings)") == "0"
    except Exception:
        return False


def brightness(level: int) -> bool:
    try:
        d = ctypes.CDLL("/System/Library/PrivateFrameworks/DisplayServices.framework/DisplayServices")
        d.DisplayServicesSetBrightness.argtypes = [ctypes.c_uint32, ctypes.c_float]
        return d.DisplayServicesSetBrightness(Quartz.CGMainDisplayID(), level / 100) == 0
    except Exception:
        return False


_down: threading.Timer | None = None


def power(action: str) -> None:
    """lock and sleep at once, shutdown and restart after 15 seconds."""
    global _down
    if action == "lock":
        hotkey("win", "l")
    elif action == "sleep":
        subprocess.Popen(["pmset", "sleepnow"])
    else:
        word = "shut down" if action == "shutdown" else "restart"
        _down = threading.Timer(15, lambda: script(f'tell application "System Events" to {word}'))
        _down.daemon = True
        _down.start()


def cancel_power() -> None:
    if _down:
        _down.cancel()


def trash(files: list[Path]) -> None:
    for f in files:
        AppKit.NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(AppKit.NSURL.fileURLWithPath_(str(f)), None, None)


def reveal(path: Path) -> None:
    subprocess.Popen(["open", "-R", str(path)])


def beep() -> None:
    on_main(AppKit.NSBeep, False)


def message(text: str) -> None:
    try:
        script('display dialog (item 1 of argv) with title "ROBOO" buttons {"OK"} default button 1', text)
    except Exception:
        print(text)


_lock_file = None


def single_instance(name: str) -> bool:
    global _lock_file
    import fcntl
    _lock_file = open(Path.home() / "Library/Caches" / f"{name}.lock", "w")
    try:
        fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


HOTKEY = "Ctrl+Option+Space"


def global_hotkey(callback, ready) -> None:
    """Ctrl+Option+Space from any app. Works once ROBOO has the Accessibility permission."""
    def pressed(ev):
        want = AppKit.NSEventModifierFlagControl | AppKit.NSEventModifierFlagOption
        if ev.keyCode() == 49 and ev.modifierFlags() & want == want and not ev.isARepeat():
            threading.Thread(target=callback, daemon=True).start()
    on_main(lambda: AppKit.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(AppKit.NSEventMaskKeyDown, pressed))
    ready(HOTKEY)


# ── permissions ──────────────────────────────────────────────────────────────
def trusted() -> bool:
    return bool(AX.AXIsProcessTrusted())


def can_see() -> bool:
    return bool(Quartz.CGPreflightScreenCaptureAccess())


def ask_permissions() -> list[str]:
    """macOS shows its own questions. Returns what is still missing, as it is called in the Settings."""
    missing = []
    if not AX.AXIsProcessTrustedWithOptions({AX.kAXTrustedCheckOptionPrompt: True}):
        missing.append("Accessibility")
    if not can_see() and not Quartz.CGRequestScreenCaptureAccess():
        missing.append("Screen & System Audio Recording")
    return missing


# ── the API key, in the user's Keychain ──────────────────────────────────────
_keys: dict[str, str] = {}                       # reference in the settings file -> key


def _security(line: str) -> str:
    # The command goes in through a pipe: arguments of a program can be seen by others.
    r = subprocess.run(["/usr/bin/security", "-i"], input=line.encode() + b"\n", capture_output=True, timeout=15)
    return r.stdout.decode("utf-8", "replace").strip()


def keep_secret(text: str) -> str:
    ref = next((r for r, t in _keys.items() if t == text), "")
    if not ref:
        ref = "keychain:" + uuid.uuid4().hex
        _security(f"add-generic-password -U -s ROBOO -a {ref[9:]} -w {base64.b64encode(text.encode()).decode()}")
        _keys.pop(ref, None)
        if secret(ref) != text:
            return ""                            # no Keychain: the caller keeps the plain text
    return ref


def secret(ref: str) -> str:
    if ref not in _keys and re.fullmatch(r"keychain:[0-9a-f]{32}", ref):
        got = _security(f"find-generic-password -s ROBOO -a {ref[9:]} -w")
        try:
            _keys[ref] = base64.b64decode(got, validate=True).decode()
        except ValueError:
            return ""
    return _keys.get(ref, "")


def drop_secret(ref: str) -> None:
    _keys.pop(ref, None)
    if re.fullmatch(r"keychain:[0-9a-f]{32}", ref):
        _security(f"delete-generic-password -s ROBOO -a {ref[9:]}")


# ── ROBOO's own windows ──────────────────────────────────────────────────────
def fill_screen(window) -> None:
    on_main(lambda: window.setFrame_display_(AppKit.NSScreen.mainScreen().visibleFrame(), True))


def come_forward(window) -> None:
    def job():
        if window:
            window.makeKeyAndOrderFront_(None)
        AppKit.NSApp().activateIgnoringOtherApps_(True)
    on_main(job)


def let_page_listen() -> None:
    """The page hears the user talk over ROBOO. Without this macOS asks again at every start.
    Call it before the window is made."""
    from webview.platforms.cocoa import BrowserView

    def ask(self, view, origin, frame, kind, answer):
        answer(1 if str(origin.host()) in ("127.0.0.1", "localhost") else 2)     # grant ours, deny all others

    name = b"webView:requestMediaCapturePermissionForOrigin:initiatedByFrame:type:decisionHandler:"
    try:
        objc.registerMetaDataForSelector(b"NSObject", name, {"arguments": {6: {"callable": {
            "retval": {"type": b"v"}, "arguments": {0: {"type": b"^v"}, 1: {"type": b"q"}}}}}})
        objc.classAddMethods(BrowserView.BrowserDelegate, [objc.selector(ask, selector=name, signature=b"v@:@@@q@?")])
    except Exception as e:
        print(f"[UI] the page cannot listen: {e}", flush=True)


class RobooPillView(AppKit.NSView):
    """Passes the mouse on to core/pill.py."""

    def acceptsFirstMouse_(self, event):
        return True

    def isFlipped(self):
        return True

    def mouseDown_(self, event):
        self.pill._mouse("down")

    def mouseDragged_(self, event):
        self.pill._mouse("move")

    def mouseUp_(self, event):
        self.pill._mouse("up")


class Panel:
    """A see-through window above all others that never takes the keyboard."""

    def __init__(self, pill):
        def make():
            p = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
                ((0, 0), (10, 10)), AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel, 2, False)
            p.setTitle_("ROBOO small window")
            p.setOpaque_(False)
            p.setBackgroundColor_(AppKit.NSColor.clearColor())
            p.setHasShadow_(False)
            p.setHidesOnDeactivate_(False)
            p.setReleasedWhenClosed_(False)
            p.setLevel_(AppKit.NSStatusWindowLevel)
            # On every desktop, also beside full-screen programs.
            p.setCollectionBehavior_((1 << 0) | (1 << 4) | (1 << 8))
            v = RobooPillView.alloc().initWithFrame_(((0, 0), (10, 10)))
            v.pill = pill
            v.setWantsLayer_(True)
            p.setContentView_(v)
            self.window, self.view = p, v
            self.dense = float(AppKit.NSScreen.mainScreen().backingScaleFactor())
        self.window = self.view = None
        self.dense = 1.0
        on_main(make)

    def paint(self, img, xy: tuple[int, int]) -> None:
        """img: as sharp as the screen, so `dense` picture points for each point on the screen."""
        from PIL import Image
        data = Image.merge("RGBA", img.convert("RGBa").split()).tobytes()       # multiplied by alpha
        w, h = img.size
        pic = Quartz.CGImageCreate(w, h, 8, 32, w * 4, Quartz.CGColorSpaceCreateDeviceRGB(), Quartz.kCGImageAlphaPremultipliedLast,
                                   Quartz.CGDataProviderCreateWithCFData(data), None, False, Quartz.kCGRenderingIntentDefault)

        def put():
            size = (w / self.dense, h / self.dense)
            self.window.setFrame_display_(((xy[0], _height() - xy[1] - size[1]), size), False)
            layer = self.view.layer()
            layer.setContentsScale_(self.dense)
            layer.setContents_(pic)
        on_main(put, False)

    def show(self, on: bool) -> None:
        on_main(self.window.orderFrontRegardless if on else lambda: self.window.orderOut_(None))



# Apple's libraries look up each name on first use, and two threads doing that at once can fail
# (KeyError in objc/_lazyimport.py). So every name used in this file is looked up now, by one thread.
def _names(code):
    yield from code.co_names
    for c in code.co_consts:
        if hasattr(c, "co_names"):
            yield from _names(c)


for _n in {n for n in _names(sys._getframe().f_code) if re.match(r"k?[A-Z]", n)}:
    for _lib in (Quartz, AppKit, AX):
        getattr(_lib, _n, None)
