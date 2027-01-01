"""The user takes over by moving the mouse: while ROBOO clicks, drags, scrolls or types, about 40 pixels of
somebody else's movement, or Esc twice in any window, stop it at once.

ROBOO knows every place it put the cursor itself; a cursor that stands anywhere else was moved by the user.
So nothing has to listen in on the mouse or the keyboard, and it is the same on a Mac."""
from __future__ import annotations

import collections
import contextlib
import ctypes
import math
import threading
import time
from ctypes import wintypes

from core import winutil

if winutil.IS_MAC:
    from core import mac


class Stopped(Exception):
    """The user has taken over. str(): "mouse" or "esc"."""


def mouse():
    """(where it is, how to put it somewhere)"""
    if winutil.IS_MAC:
        return mac.position(), mac.moveTo
    u, at = ctypes.windll.user32, wintypes.POINT()
    u.GetCursorPos(ctypes.byref(at))
    return (at.x, at.y), u.SetCursorPos


def _esc() -> bool:
    return mac.esc_down() if winutil.IS_MAC else bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)


class Guard:
    FAR = 40                                     # pixels that are no accident
    TWICE = .6                                   # seconds between two presses of Esc

    def __init__(self):
        self._lock = threading.RLock()
        self._busy = 0                           # ROBOO's hands are on mouse or keyboard right now
        self._until = 0.0                        # a job on the screen is going on: keep watching till then
        self._thread: threading.Thread | None = None
        self._clear()

    def _clear(self) -> None:
        self._own: collections.deque = collections.deque(maxlen=14)     # where ROBOO put the cursor lately
        self._last, self._drift, self._drift_at = None, (0, 0), 0.0
        self._moved_at = 0.0                     # the user moved it that far (between two steps)
        self._why = ""
        self._down, self._pressed_at, self._deaf = False, 0.0, 0.0

    # -- noticing -------------------------------------------------------------------
    def _look(self) -> None:
        """Called with the lock held."""
        at, now = mouse()[0], time.time()
        if self._last is None:
            self._last = at
        if at != self._last and not any(abs(at[0] - x) < 3 and abs(at[1] - y) < 3 for x, y in self._own):
            x, y = self._drift if now - self._drift_at < .7 else (0, 0)
            self._drift, self._drift_at = (x + at[0] - self._last[0], y + at[1] - self._last[1]), now
            if math.hypot(*self._drift) >= self.FAR:
                self._user("mouse", now)
        self._last = at
        down = _esc()
        if down and not self._down and now > self._deaf:
            if now - self._pressed_at < self.TWICE:
                self._user("esc", now)
            self._pressed_at = now
        self._down = down

    def _user(self, why: str, now: float) -> None:
        self._moved_at = now
        self._why = why

    def _watch(self) -> None:
        while True:
            with self._lock:
                if not self._busy and time.time() > self._until:
                    self._thread = None
                    return
                self._look()
            time.sleep(.008)

    # -- for the tools ----------------------------------------------------------------
    @contextlib.contextmanager
    def hands(self):
        """Around everything that moves, clicks or types. Raises Stopped in there when the user takes over."""
        if not winutil.CONTROL:
            yield
            return
        with self._lock:
            first = not self._busy
            if first and time.time() > self._until:
                self._clear()                    # the first step of a job: what the mouse did before does not count
            elif first and self._why and time.time() - self._moved_at > .3:
                self._why = ""                   # a movement between two steps, and the hand is off the mouse again
            self._busy += 1
            if first:
                self._own.append(mouse()[0]) if not self._why else None
            if not self._thread:
                self._thread = threading.Thread(target=self._watch, daemon=True, name="guard")
                self._thread.start()
        try:
            self.check()
            yield
            self.check()
        finally:
            with self._lock:
                self._busy -= 1
                self._until = time.time() + 20

    @property
    def working(self) -> bool:
        """ROBOO's hands are on the mouse: whatever else can wait should wait, or the cursor moves in jerks."""
        return self._busy > 0

    def check(self) -> None:
        if self._busy and self._why:
            raise Stopped(self._why)

    def sleep(self, seconds: float) -> None:
        end = time.time() + seconds
        while (left := end - time.time()) > 0:
            self.check()
            time.sleep(min(.01, left))

    def put(self, x: int, y: int) -> None:
        """Move the cursor: this was not the user."""
        with self._lock:
            self._look()
            mouse()[1](x, y)
            self._own += [(x, y), mouse()[0]]    # the edge of the screen may have stopped it
            self._last = (x, y)
        self.check()

    @contextlib.contextmanager
    def own(self, at: tuple | None = None, esc: bool = False):
        """ROBOO's own clicks (`at` this place) and keys. The user is still noticed meanwhile."""
        self.check()
        with self._lock:
            if at:
                self._own.append(at)
            if esc:
                self._deaf = time.time() + 5
        try:
            yield
        finally:
            if esc:
                self._deaf, self._pressed_at = time.time() + .15, 0.0

    def rest(self) -> None:
        """The job is over: stop watching."""
        with self._lock:
            self._until = 0.0


guard = Guard()
