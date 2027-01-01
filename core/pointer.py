"""Moves the mouse the way a hand does, so the user can see where it goes. The cursor stays the user's own."""
from __future__ import annotations

import math
import time

from core.guard import guard, mouse


last: tuple | None = None                        # where ROBOO left the cursor


def glide(x: int, y: int, seconds: float | None = None) -> None:
    """Off quickly, arriving softly, slightly curved. Stops when the user moves the mouse (core/guard.py)."""
    global last
    x0, y0 = mouse()[0]
    dx, dy = x - x0, y - y0
    far = math.hypot(dx, dy)
    took = seconds or min(.28, .10 + far / 7000)
    bend, began = min(46, far * .07), time.perf_counter()
    while (t := (time.perf_counter() - began) / took) < 1:
        s = t * t * t * (t * (6 * t - 15) + 10)
        b = bend * math.sin(math.pi * s) / (far or 1)
        guard.put(round(x0 + dx * s + dy * b), round(y0 + dy * s - dx * b))
        time.sleep(.006)
    guard.put(x, y)
    last = mouse()[0]
