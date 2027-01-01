"""ROBOO has two shapes: the full window, and a small one (core/pill.py) that stays above every
other window while it works. This decides which one is showing, and where the small one sits."""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from typing import Callable

from core import winutil
from core.pill import MacPill, Pill

GAP = 14                                         # CSS pixels to the edge of the screen
SPOTS = ("top-left", "top", "top-right", "left", "center", "right",
         "bottom-left", "bottom", "bottom-right")


class _Monitor(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT),
                ("flags", wintypes.DWORD)]


_user32 = ctypes.WinDLL("user32") if winutil.IS_WIN else None    # own copy: pywebview types the shared one its way


def _u():
    u = _user32
    u.MonitorFromPoint.argtypes, u.MonitorFromPoint.restype = [wintypes.POINT, wintypes.DWORD], wintypes.HANDLE
    u.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    u.IsIconic.argtypes = u.IsWindow.argtypes = [wintypes.HWND]
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    return u


def spot_xy(spot: str, area: tuple, size: tuple, gap: int) -> tuple[int, int]:
    """Top left corner of a box of `size` at a named spot, or at "x,y", kept inside `area`."""
    l, t, r, b = area
    w, h = size
    if "," in spot:
        x, y = (int(v) for v in spot.split(","))
    else:
        x = l + gap if "left" in spot else r - w - gap if "right" in spot else (l + r - w) // 2
        y = t + gap if "top" in spot else b - h - gap if "bottom" in spot else (t + b - h) // 2
    return max(l, min(x, r - w)), max(t, min(y, b - h))


class Dock:
    def __init__(self, title: str, changed: Callable[[bool], None], on: Callable[[str], None],
                 dropped: Callable[[str], None], spot: str = "bottom-right"):
        self.title, self.changed, self.dropped = title, changed, dropped
        self.spot, self.mini, self._away = spot, False, ""       # _away: where it stepped aside to
        self._lock = threading.RLock()
        self._hwnd = None
        self.pill = (MacPill if winutil.IS_MAC else Pill)(on, self._dragged)

    @property
    def hwnd(self):
        """ROBOO's full window."""
        if not self._hwnd or not _u().IsWindow(self._hwnd):
            self._hwnd = next((h for h in winutil._windows() if winutil.is_ours(h) and winutil.title(h) == self.title), None)
        return self._hwnd

    def in_sight(self) -> bool:
        """The user is looking at the full window."""
        return not self.mini and winutil.foreground() == self.hwnd

    # -- geometry ------------------------------------------------------------
    def _area(self, x: int, y: int) -> tuple:
        """The free part (no taskbar) of the monitor at x, y."""
        m = _Monitor()
        m.size = ctypes.sizeof(m)
        _u().GetMonitorInfoW(_u().MonitorFromPoint(wintypes.POINT(x, y), 2), ctypes.byref(m))
        return m.work.left, m.work.top, m.work.right, m.work.bottom

    def _place(self, near=None) -> None:
        l, t, r, b = near or self.pill.box()
        area = self._area((l + r) // 2, (t + b) // 2)
        x, y = spot_xy(self._away or self.spot, area, self.pill.size, round(GAP * self.pill.scale))
        self.pill.left = x + self.pill.size[0] / 2 > (area[0] + area[2]) / 2        # the card goes where there is room
        self.pill.place(x, y)

    # -- shapes --------------------------------------------------------------
    def shrink(self) -> None:
        with self._lock:
            h = self.hwnd
            if self.mini or not h:
                return
            before = winutil.target()            # the window the user was in
            self.mini, self._away = True, ""
            self._place(tuple(int(v) for v in self.spot.split(",")) * 2 if "," in self.spot
                        else winutil.box(before) if before else winutil.box(h))
            self.pill.show(True)
            self.changed(True)
            self._hide(h)
            if before:
                winutil.focus(before)

    def expand(self) -> None:
        with self._lock:
            h = self.hwnd
            if not self.mini or not h:
                return
            self.mini = False
            x, y = self.pill.box()[:2]
            self._unhide(h, self._area(x, y))
            self.pill.show(False)
            self.changed(False)
            winutil.focus(h)

    def _hide(self, h) -> None:
        _u().ShowWindow(h, 0)

    def _unhide(self, h, area: tuple) -> None:
        l, t, r, b = area
        _u().ShowWindow(h, 9 if _u().IsIconic(h) else 5)
        _u().SetWindowPos(h, None, l, t, r - l, b - t, 0x0004 | 0x0040)
        self.repaint()

    # -- places --------------------------------------------------------------
    def move(self, spot: str) -> None:
        with self._lock:
            self.spot, self._away = spot, ""
            if self.mini:
                self._place()
            else:
                self.shrink()

    def _dragged(self, x: int, y: int) -> None:
        with self._lock:
            self.spot, self._away = f"{x},{y}", ""
            self._place()                        # back inside the screen if it was dragged out
        self.dropped(self.spot)

    def clear(self, x: int, y: int) -> None:
        """Step aside when a click is about to land where the pill is."""
        with self._lock:
            if not self.mini:
                return
            l, t, r, b = self.pill.whole()
            m = round(16 * self.pill.scale)      # the glow around it catches clicks too
            if not (l - m <= x <= r + m and t - m <= y <= b + m):
                return
            al, at, ar, ab = self._area(x, y)
            self._away = ("top" if y > (at + ab) // 2 else "bottom") + ("-left" if x > (al + ar) // 2 else "-right")
            self._place()

    def back(self) -> None:
        with self._lock:
            if self.mini and self._away:
                self._away = ""
                self._place()

    # -- what the small window shows -------------------------------------------
    def see(self, ev: dict) -> None:
        """Every event for the page passes by here too."""
        p, kind = self.pill, ev["type"]
        if kind == "state":
            p.state = ev["state"]
        elif kind == "mic":
            p.level = ev["level"]
        elif kind == "talk":
            p.open = ev["open"]
        elif kind in ("chat", "stream"):
            # Never the user's own words: only what ROBOO has to say.
            p.line = ev["text"][-160:] if kind == "stream" else ev["text"] if ev["role"] == "assistant" else ""
        elif kind == "think":
            p.begin(ev["say"])
        elif kind == "task" and ev.get("say"):
            p.step(ev["id"], ev["say"], ev["status"])
        elif kind == "notice":
            p.line = ev["message"]
        elif kind == "reminder":
            p.line = "Reminder: " + ev["message"]
        elif kind == "skip":
            p.line = ""

    # -- upkeep --------------------------------------------------------------
    def watch(self) -> None:
        """Keep the pill on top, and repaint the full window after a minimise: WebView2 often
        comes back from that solid black, and stays black until its size changes."""
        was_down = False
        while True:
            time.sleep(0.4)
            if self.mini:
                self.pill.on_top()
                was_down = False
            elif self.hwnd:
                down = bool(_u().IsIconic(self.hwnd))
                if was_down and not down:
                    self.repaint()
                was_down = down

    def repaint(self) -> None:
        l, t, r, b = winutil.box(self.hwnd)
        for cut in (1, 0):
            _u().SetWindowPos(self.hwnd, None, l, t, r - l, b - t - cut, 0x0004 | 0x0010)
            time.sleep(0.12)


class MacDock(Dock):
    """`window`: ROBOO's full window, as macOS knows it (NSWindow)."""
    window = None

    @property
    def hwnd(self):
        return int(self.window.windowNumber()) if self.window else None

    def _area(self, x: int, y: int) -> tuple:
        return winutil.mac.area(x, y)

    def _hide(self, h) -> None:
        winutil.mac.on_main(lambda: self.window.orderOut_(None))

    def _unhide(self, h, area: tuple) -> None:
        winutil.mac.on_main(lambda: self.window.deminiaturize_(None) if self.window.isMiniaturized() else None)
        winutil.mac.come_forward(self.window)

    def watch(self) -> None:
        pass                                     # nothing to repaint, and the small window stays on top by itself
