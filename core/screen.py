"""See and press what is on screen, through Windows UI Automation: every app reports
its buttons, links and boxes by name and place. That takes a fraction of a second
and no picture has to go to the AI. Pictures are only the fallback (tools.click)."""
from __future__ import annotations

import difflib
import re
import sys
from dataclasses import dataclass

# UI Automation control types worth pressing, with the word the AI sees.
ROLES = {50000: "button", 50002: "checkbox", 50003: "dropdown", 50004: "text box", 50005: "link",
         50007: "item", 50011: "menu item", 50013: "option", 50019: "tab", 50024: "tree item",
         50031: "button", 50015: "slider"}
_VALUE = (30047, 30049, 30050)                  # of a slider: now, lowest, highest
_NAME, _TYPE, _RECT, _PASSWORD = 30005, 30003, 30001, 30019


@dataclass
class Item:
    name: str
    role: str
    box: tuple[int, int, int, int]              # left, top, right, bottom
    at: float | None = None                     # a slider: where it stands, 0..1

    @property
    def middle(self) -> tuple[int, int]:
        return (self.box[0] + self.box[2]) // 2, (self.box[1] + self.box[3]) // 2


def _uia():
    import comtypes
    import comtypes.client
    comtypes.CoInitialize()                      # tools run on short-lived threads
    mod = comtypes.client.GetModule("UIAutomationCore.dll")
    return mod, comtypes.client.CreateObject(mod.CUIAutomation, interface=mod.IUIAutomation)


def items(hwnd) -> list[Item]:
    """Everything named and visible that can be pressed in this window."""
    mod, ui = _uia()
    kind = None
    for t in ROLES:
        c = ui.CreatePropertyCondition(_TYPE, t)
        kind = c if kind is None else ui.CreateOrCondition(kind, c)
    visible = ui.CreatePropertyCondition(30022, False)          # IsOffscreen
    req = ui.CreateCacheRequest()
    for p in (_NAME, _TYPE, _RECT, *_VALUE):
        req.AddProperty(p)
    found = ui.ElementFromHandle(hwnd).FindAllBuildCache(
        mod.TreeScope_Descendants, ui.CreateAndCondition(kind, visible), req)
    out, seen = [], set()
    for i in range(min(found.Length, 1500)):
        e = found.GetElement(i)
        r, name = e.CachedBoundingRectangle, re.sub(r"\s+", " ", e.CachedName or "").strip()
        it = Item(name[:120], ROLES[e.CachedControlType], (r.left, r.top, r.right, r.bottom))
        if it.role == "slider":
            try:
                now, low, high = (float(e.GetCachedPropertyValue(p)) for p in _VALUE)
                it.at = (now - low) / (high - low) if high > low else None
            except (TypeError, ValueError):
                pass
            name = it.name = name or "slider"
        if name and r.right - r.left > 3 and r.bottom - r.top > 3 and (it.name, it.box) not in seen:
            seen.add((it.name, it.box))
            out.append(it)
    return out


def focused() -> tuple[str, bool]:
    """(name of the box the cursor is in, is it a password box)."""
    try:
        _, ui = _uia()
        e = ui.GetFocusedElement()
        return f"{e.CurrentName} {e.CurrentAutomationId}", bool(e.CurrentIsPassword)
    except Exception:
        return "", False


def password_box(hwnd) -> bool:
    """Is a password box visible in this window? When the window does not say, yes: nothing is sent on a guess."""
    from core import winutil
    try:
        mod, ui = _uia()
        req = ui.CreateCacheRequest()
        req.AddProperty(_RECT)
        found = ui.ElementFromHandle(hwnd).FindAllBuildCache(mod.TreeScope_Descendants, ui.CreateAndCondition(
            ui.CreatePropertyCondition(_PASSWORD, True), ui.CreatePropertyCondition(30022, False)), req)
        for i in range(found.Length):
            r = found.GetElement(i).CachedBoundingRectangle
            if any(winutil.shows(hwnd, r.left + (r.right - r.left) * n // 8, (r.top + r.bottom) // 2) for n in range(1, 8)):
                return True
        return False
    except Exception:
        return bool(winutil.title(hwnd))         # closed meanwhile: then there is nothing to see


def _norm(s: str) -> str:
    return re.sub(r"[^\w\s]", " ", s.lower()).strip()


def find(wanted: str, among: list[Item], role: str = "") -> list[Item]:
    """The items best matching what was asked for, best kind of match only."""
    w = _norm(wanted)
    pool = [i for i in among if not role or i.role == role] or among
    if not w:
        return []
    for ok in (lambda n: n == w, lambda n: n.startswith(w + " "), lambda n: re.search(rf"\b{re.escape(w)}\b", n),
               lambda n: all(p in n.split() for p in w.split())):
        hits = [i for i in pool if ok(_norm(i.name))]
        if hits:
            return hits
    close = [(difflib.SequenceMatcher(None, _norm(i.name), w).ratio(), n, i) for n, i in enumerate(pool)]
    best = max(close, default=None, key=lambda c: c[0])
    return [best[2]] if best and best[0] >= .78 else []


def tabs(hwnd) -> list[tuple[str, bool, object]]:
    """(name, is it the one showing, element) of a browser window's own tabs."""
    mod, ui = _uia()
    req = ui.CreateCacheRequest()
    for p in (_NAME, 30012, 30079):              # name, class, is selected
        req.AddProperty(p)
    found = ui.ElementFromHandle(hwnd).FindAllBuildCache(
        mod.TreeScope_Descendants, ui.CreatePropertyCondition(_TYPE, 50019), req)
    out = []
    for i in range(found.Length):
        e = found.GetElement(i)
        # Web pages have "tabs" of their own; these are the browsers' classes.
        if re.match(r"(Edge|Brave)?Tab(\b|$|[A-Z])|tabbrowser-tab", e.CachedClassName or ""):
            out.append((e.CachedName or "", bool(e.GetCachedPropertyValue(30079)), e))
    return out


def show_tab(tab) -> None:
    mod, _ = _uia()
    tab[2].GetCurrentPattern(10010).QueryInterface(mod.IUIAutomationSelectionItemPattern).Select()


def in_box(it: Item) -> bool:
    """Is the cursor in this text box?"""
    try:
        _, ui = _uia()
        e = ui.GetFocusedElement()
        r = e.CurrentBoundingRectangle
        x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        l, t, rr, b = it.box
        inside = l - 4 <= x <= rr + 4 and t - 4 <= y <= b + 4
        return inside and e.CurrentControlType in (50004, 50003, 50030, 50026, 50025)
    except Exception:
        return False


def no_box() -> bool:
    """In a browser: the page itself has the keyboard, so typing would go nowhere."""
    try:
        _, ui = _uia()
        e = ui.GetFocusedElement()
        return e.CurrentControlType in (50030, 50005, 50000, 50032, 50033) and (
            not e.GetCurrentPropertyValue(30043) or bool(e.GetCurrentPropertyValue(30046)))        # no value, or read only
    except Exception:
        return False


def focused_text() -> str | None:
    """What is written in the box the cursor is in, None when it does not say."""
    try:
        _, ui = _uia()
        e = ui.GetFocusedElement()
        return str(e.GetCurrentPropertyValue(30045) or "") if e.GetCurrentPropertyValue(30043) else None      # ValueValue, IsValuePatternAvailable
    except Exception:
        return None


def under(x: int, y: int) -> Item | None:
    """The thing that can be pressed at this place of the screen."""
    import ctypes.wintypes
    try:
        _, ui = _uia()
        e, walk = ui.ElementFromPoint(ctypes.wintypes.POINT(x, y)), ui.ControlViewWalker
        for _ in range(7):                       # the text on a button belongs to the button
            if not e:
                return None
            role, name = ROLES.get(e.CurrentControlType), re.sub(r"\s+", " ", e.CurrentName or "").strip()
            if role and (name or role == "text box"):
                r = e.CurrentBoundingRectangle
                return Item(name[:120], role, (r.left, r.top, r.right, r.bottom))
            e = walk.GetParentElement(e)
    except Exception:
        pass
    return None


def writing() -> tuple[str, str, bool, bool] | None:
    """(name, what is in it, is it a password box, a page of text?) of the box the cursor is in. A password is never read."""
    try:
        _, ui = _uia()
        e = ui.GetFocusedElement()
        if e.CurrentIsPassword:
            return e.CurrentName or "", "", True, False
        kind = e.CurrentControlType
        if kind not in (50004, 50003, 50030) or not e.GetCurrentPropertyValue(30043) or e.GetCurrentPropertyValue(30046):
            return None                          # no box, does not say, or only for reading
        return re.sub(r"\s+", " ", e.CurrentName or "").strip()[:120], str(e.GetCurrentPropertyValue(30045) or ""), False, kind == 50030
    except Exception:
        return None


def address(hwnd) -> str:
    """What stands in the address bar of a browser window."""
    try:
        mod, ui = _uia()
        found = ui.ElementFromHandle(hwnd).FindAll(mod.TreeScope_Descendants, ui.CreatePropertyCondition(_TYPE, 50004))
        for i in range(min(found.Length, 40)):
            e = found.GetElement(i)
            if re.search(r"address and search|search bar|address bar|or enter address|omnibox", e.CurrentName or "", re.I):
                return str(e.GetCurrentPropertyValue(30045) or "")
    except Exception:
        pass
    return ""


if sys.platform == "darwin":                     # the same questions, answered by the Mac's Accessibility interface
    from core import mac
    from core.mac import focused, focused_text, password_box, show_tab, tabs  # noqa: F401

    def items(hwnd) -> list[Item]:
        return [Item(*i) for i in mac.items(hwnd)]

    def in_box(it: Item) -> bool:
        return it.name in focused()[0]

    def no_box() -> bool:
        return False
