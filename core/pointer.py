"""Moves the mouse the way a hand does, so the user can see where it goes. The cursor stays the user's own."""
from __future__ import annotations

import ctypes
import math
import time
from ctypes import wintypes

from core import winutil

if winutil.IS_MAC:
    from core import mac


def _mouse():
    """(where it is, how to put it somewhere)"""
    if winutil.IS_MAC:
        return mac.position(), mac.moveTo
    u, at = ctypes.windll.user32, wintypes.POINT()
    u.GetCursorPos(ctypes.byref(at))
    return (at.x, at.y), u.SetCursorPos


def glide(x: int, y: int, seconds: float | None = None) -> None:
    """Off quickly, arriving softly, slightly curved."""
    (x0, y0), put = _mouse()
    dx, dy = x - x0, y - y0
    far = math.hypot(dx, dy)
    took = seconds or min(.28, .10 + far / 7000)
    bend, began = min(46, far * .07), time.perf_counter()
    while (t := (time.perf_counter() - began) / took) < 1:
        s = t * t * t * (t * (6 * t - 15) + 10)
        b = bend * math.sin(math.pi * s) / (far or 1)
        put(round(x0 + dx * s + dy * b), round(y0 + dy * s - dx * b))
        time.sleep(.006)
    put(x, y)
