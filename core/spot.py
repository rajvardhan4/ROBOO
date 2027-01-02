"""A thin frame around the thing ROBOO is about to press, for half a second: so the user sees what was clicked.
The cursor itself stays as it is. Clicks go through it, and it is in none of the pictures the AI gets."""
from __future__ import annotations

import queue
import threading
import time

from PIL import Image, ImageDraw

from core import winutil

SECONDS = .55
_jobs: queue.Queue = queue.Queue()
_thread: threading.Thread | None = None


def frame(w: int, h: int) -> Image.Image:
    """Drawn four times as large, so the corners are smooth."""
    k = 4
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d, r = ImageDraw.Draw(im), min(12, h // 2, w // 2) * k
    d.rounded_rectangle((2, 2, w * k - 3, h * k - 3), r, outline=(255, 255, 255, 190), width=5 * k)      # seen on dark and on light
    d.rounded_rectangle((k + 2, k + 2, (w - 1) * k - 3, (h - 1) * k - 3), r - k, outline=(52, 92, 246, 255), width=3 * k)
    return im.resize((w, h), Image.LANCZOS)


def area(box: tuple, at: tuple) -> tuple[int, int, int, int]:
    """Around the thing; around the cursor when it has no size or is as big as half the page."""
    l, t, r, b = box
    if r - l < 8 or b - t < 8 or r - l > 900 or b - t > 420:
        return at[0] - 28, at[1] - 28, at[0] + 28, at[1] + 28
    return l - 6, t - 6, r + 6, b + 6


def show(box: tuple, at: tuple) -> None:
    global _thread
    if not winutil.IS_WIN:
        return
    _jobs.put((area(box, at), time.time()))
    if not _thread:
        _thread = threading.Thread(target=_run, daemon=True, name="spot")
        _thread.start()


def _run() -> None:
    from core import layer
    hwnd = layer.create("RobooSpot")
    layer.u.SetWindowLongW(hwnd, -20, layer.u.GetWindowLongW(hwnd, -20) | 0x20)       # clicks go through
    layer.u.SetWindowDisplayAffinity(hwnd, 0x11)                                       # not in screen pictures
    while True:
        (l, t, r, b), began = _jobs.get()
        if time.time() - began > .4:
            continue                             # too late to mean anything
        try:
            px = layer.pixels(frame(r - l, b - t))
            layer.paint(hwnd, px, (l, t))
            layer.u.ShowWindow(hwnd, 8)          # without taking the keyboard
            layer.raise_(hwnd)
            while (left := began + SECONDS - time.time()) > 0 and _jobs.empty():
                if left < .18:
                    layer.paint(hwnd, px, (l, t), round(255 * left / .18))
                layer.pump(.015)
        except Exception as e:
            print(f"[spot] {type(e).__name__}: {e}", flush=True)
        layer.u.ShowWindow(hwnd, 0)
        layer.pump(0)
