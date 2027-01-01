"""The small window: a glass sphere with a silk ribbon in it that floats above all other windows, bars under
it that follow the voice, and beside it, while it works, a card with every step it takes. ROBOO's
answers are spoken; only with its voice switched off are they written here."""
from __future__ import annotations

import ctypes
import math
import re
import threading
import time
from ctypes import wintypes
from functools import lru_cache
from typing import Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from core import layer, winutil
from core.layer import BitmapInfo
from core.orb import Orb

SIZE, WORDS = (190, 176), 62    # units; more height for answers when the voice is off, without the glow around it
UNIT = .7                                        # CSS pixels per unit: how big all of it is on the screen
EDGE = 14                                        # room for the glow
BALL = (94, 68, 62)                              # the sphere: middle and radius
SS = 3                                           # drawn this much bigger, then scaled down
COLOURS = {"LISTENING": (52, 235, 190), "RECOGNISING": (255, 190, 60), "THINKING": (190, 130, 255),
           "PROCESSING": (255, 165, 60), "SPEAKING": (90, 190, 255)}
CALM, MUTED = (60, 130, 255), (255, 70, 80)      # red glass: the microphone is off in Windows
BUSY = ("THINKING", "PROCESSING", "RECOGNISING")
BARS = 25
ROWS, ROW, CARD = 4, 21, 320                     # the card: steps shown, height of one, longest text (CSS pixels)


def _mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


# ── drawing ──────────────────────────────────────────────────────────────────
@lru_cache(64)
def _font(size: int, bold: bool):
    for n in ("segoeuib.ttf" if bold else "segoeui.ttf", "SFNS.ttf", "Helvetica.ttc", "arial.ttf"):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _windows_text(text: str, size: int, colour: tuple, width: int, lines: int, bold: bool) -> Image.Image:
    """Indian scripts join and reorder their letters: Windows knows how, Pillow does not."""
    u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    H = wintypes.HANDLE
    g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [H], H
    g.CreateDIBSection.argtypes = [H, ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, H, wintypes.DWORD]
    g.CreateDIBSection.restype = g.SelectObject.restype = g.CreateFontW.restype = H
    g.SelectObject.argtypes, g.DeleteObject.argtypes, g.DeleteDC.argtypes = [H, H], [H], [H]
    g.SetTextColor.argtypes = g.SetBkColor.argtypes = [H, wintypes.DWORD]
    u.DrawTextW.argtypes = [H, wintypes.LPCWSTR, ctypes.c_int, ctypes.c_void_p, wintypes.UINT]
    w, h = width + 4, round(size * 1.45) * lines + 4
    info, bits = BitmapInfo(40, w, -h, 1, 32), ctypes.c_void_p()
    dc = g.CreateCompatibleDC(None)
    bmp = g.CreateDIBSection(dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
    font = g.CreateFontW(-size, 0, 0, 0, 700 if bold else 400, 0, 0, 0, 1, 0, 0, 4, 0, "Nirmala UI")  # 4 = smooth
    try:
        g.SelectObject(dc, bmp)
        g.SelectObject(dc, font)
        g.SetTextColor(dc, 0xFFFFFF)
        g.SetBkColor(dc, 0)
        # WORDBREAK | NOPREFIX | EDITCONTROL (whole lines only) | END_ELLIPSIS
        u.DrawTextW(dc, text, -1, ctypes.byref(wintypes.RECT(0, 0, w, h)), 0x10 | 0x800 | 0x2000 | 0x8000)
        g.GdiFlush()
        mask = np.frombuffer(ctypes.string_at(bits, w * h * 4), np.uint8).reshape(h, w, 4)[..., 1]
    finally:
        g.DeleteDC(dc)
        g.DeleteObject(bmp)
        g.DeleteObject(font)
    img = Image.new("RGBA", (w, h), (*colour, 0))
    img.putalpha(Image.fromarray(mask.copy()))
    return img


@lru_cache(64)
def text_image(text: str, size: int, colour: tuple, width: int, lines: int = 1, bold: bool = False) -> Image.Image:
    """Text wrapped to `width`; what does not fit in `lines` ends in dots."""
    if winutil.IS_WIN and re.search(r"[\u0900-\u0DFF]", text):
        return _windows_text(text, size, colour, width, lines, bold)
    f = _font(size, bold)
    rows, row = [], ""
    for part in text.split("\n"):
        for word in part.split():
            trial = f"{row} {word}".strip()
            if row and f.getlength(trial) > width:
                rows.append(row)
                row = word
            else:
                row = trial
        rows.append(row)
        row = ""
    cut = len(rows) > lines
    rows = rows[:lines] or [""]
    for i, r in enumerate(rows):
        if f.getlength(r) > width or (cut and i == len(rows) - 1):
            while r and f.getlength(r + "...") > width:
                r = r[:-1]
            rows[i] = r.rstrip() + "..."
    step = round(size * 1.28)
    img = Image.new("RGBA", (width + 4, step * len(rows) + 6), (*colour, 0))
    d = ImageDraw.Draw(img)
    for i, r in enumerate(rows):
        d.text((0, i * step), r, font=f, fill=(*colour, 255))
    return img


@lru_cache(24)
def _plate(w: int, h: int, colour: tuple, k: float, light: bool = False) -> Image.Image:
    """Glass behind the words, so they can be read on any background."""
    img = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], min(h / 2, 15 * k) * SS, fill=(252, 253, 255, 240) if light else (7, 12, 30, 222),
                                          outline=(*colour, 110 if light else 170), width=max(1, round(1.1 * k * SS)))
    return img.resize((w, h), Image.LANCZOS)


@lru_cache(32)
def _steps(rows: tuple, k: float, light: bool = False) -> Image.Image:
    """The card with the steps: (text, "running" | "done" | "warn"). The turning sign is drawn later."""
    px = lambda v: round(v * k)
    tints = {"running": (27, 33, 64), "done": (92, 102, 134), "warn": (178, 62, 30)} if light else \
        {"running": (255, 255, 255), "done": (176, 196, 222), "warn": (255, 196, 150)}
    texts = [text_image(t, px(12.5), tints[s], px(CARD), 1, s == "running") for t, s in rows]
    wide = max((t.getbbox() or (0, 0, 1, 1))[2] for t in texts)
    w, h = wide + px(42), px(ROW * len(rows) + 13)
    img = _plate(w, h, (96, 150, 255), k, light).copy()
    for i, (text, (_, state)) in enumerate(zip(texts, rows)):
        y = px(6.5 + ROW * i)
        img.alpha_composite(text, (px(30), y + px(1)))
        if state == "running":
            continue
        g = px(13) * SS
        sign = Image.new("RGBA", (g, g), (0, 0, 0, 0))
        d, t = ImageDraw.Draw(sign), max(1, round(g * .15))
        if state == "done":
            d.line([(g * .12, g * .55), (g * .40, g * .82), (g * .90, g * .22)], fill=(15, 157, 108, 255) if light else (80, 240, 180, 255), width=t, joint="curve")
        else:
            d.line([(g * .2, g * .2), (g * .8, g * .8)], fill=(255, 120, 100, 255), width=t)
            d.line([(g * .8, g * .2), (g * .2, g * .8)], fill=(255, 120, 100, 255), width=t)
        img.alpha_composite(sign.resize((px(13), px(13)), Image.LANCZOS), (px(11), y + px(4)))
    return img


def _turning(n: int, now: float) -> Image.Image:
    img = Image.new("RGBA", (n * SS, n * SS), (110, 200, 255, 0))
    a = now * 400 % 360
    ImageDraw.Draw(img).arc([SS, SS, n * SS - SS - 1, n * SS - SS - 1], a, a + 250, fill=(110, 200, 255, 255), width=max(2, round(n * SS * .15)))
    return img.resize((n, n), Image.LANCZOS)


def draw_bars(w: int, h: int, values: list[float]) -> Image.Image:
    """The voice: cyan in the middle, violet towards the ends, each bar with a soft light."""
    img = Image.new("RGBA", (w * SS, h * SS), (90, 170, 255, 0))
    d = ImageDraw.Draw(img)
    step = w * SS / len(values)
    for i, v in enumerate(values):
        t = step * .30
        half = max(t, v * h * SS / 2 * .92)
        x, side = step * (i + .5), abs(i / (len(values) - 1) * 2 - 1)
        col = _mix(_mix((30, 170, 255), (132, 104, 255), side), (255, 255, 255), min(.25, v * .3))
        d.rounded_rectangle([x - t, h * SS / 2 - half, x + t, h * SS / 2 + half - 1], t, fill=(*col, round(150 + 105 * min(1, v * 2))))
    img = img.resize((w, h), Image.LANCZOS)
    out = Image.new("RGBA", (w, h), (130, 170, 255, 0))
    out.putalpha(img.getchannel("A").filter(ImageFilter.GaussianBlur(h * .09)).point(lambda v: round(v * .7)))
    out.alpha_composite(img)
    return out


# ── the window ───────────────────────────────────────────────────────────────
class Pill:
    def __init__(self, on: Callable[[str], None], moved: Callable[[int, int], None] = lambda x, y: None):
        self.on, self.moved = on, moved          # "mic", "stop", "full"; dragged to x, y
        self.state, self.line, self.words, self.muted = "IDLE", "", False, False
        self.level, self.open, self.auto = 0.0, False, False
        self.hwnd, self.scale, self.visible = None, 1.0, False
        self.light = True                        # the look chosen in the settings
        self.dense = 1.0                         # a Mac counts in points: pixels drawn for each of them
        self._xy = (0, 0)
        self.text = False                        # write the steps beside the sphere (a switch in the settings)
        self.steps: list[list] = []              # [id, text, "running" | "done" | "warn"] of this request
        self.thinking, self._step_at = "", 0.0
        self.left, self._dx, self._extra = True, 0, (0, 0)       # card on the left; what it adds to the window on each side
        self._bars = [0.0] * BARS
        self._smooth, self._speed, self._colour, self._drawn = 0.0, 1.0, CALM, 0.0
        self._orb: Orb | None = None
        self._grab, self._hot = None, ""
        self._ready = threading.Event()
        if winutil.IS_WIN:
            threading.Thread(target=self._run, daemon=True, name="pill").start()
            self._ready.wait(5)

    # -- where ---------------------------------------------------------------
    @property
    def size(self) -> tuple[int, int]:
        """Of the visible shape, in screen pixels."""
        return tuple(round(v * self.scale) for v in (SIZE[0], SIZE[1] + WORDS * self.words))

    def box(self) -> tuple[int, int, int, int]:
        e, (w, h) = round(EDGE * self.scale), self.size
        x, y = self._xy[0] + e, self._xy[1] + e
        return x, y, x + w, y + h

    def whole(self) -> tuple[int, int, int, int]:
        """box() and the card beside it."""
        l, t, r, b = self.box()
        return l - self._extra[0], t, r + self._extra[1], b

    def place(self, x: int, y: int) -> None:
        """Put the top left corner of the visible shape at x, y."""
        e = round(EDGE * self.scale)
        self._xy = (x - e, y - e)
        self._u.SetWindowPos(self.hwnd, wintypes.HWND(-1), self._xy[0] - self._dx, self._xy[1], 0, 0, 0x0001 | 0x0010)

    # -- the steps ---------------------------------------------------------------
    def step(self, which: str, text: str, state: str) -> None:
        self._step_at = time.time()
        for s in self.steps:
            if s[0] == which:
                s[1:] = text, state
                return
        self.steps = [*self.steps, [which, text, state]][-30:]

    def begin(self, thinking: str) -> None:
        """A new request."""
        self.steps, self.thinking, self._step_at = [], thinking, time.time()

    def _rows(self, now: float) -> tuple:
        if not self.text:
            return ()
        rows = tuple((t, s if s in ("running", "done") else "warn") for _, t, s in self.steps[-ROWS:])
        if self.state in ("THINKING", "PROCESSING"):
            if not rows and self.thinking and now - self._step_at > .35:
                rows = ((self.thinking, "running"),)
            return rows
        return rows if now - self._step_at < 6 else ()       # stays a moment, to be read

    def picture(self, now: float | None = None) -> Image.Image:
        """The sphere, and the card with the steps beside it."""
        now = now or time.time()
        ball, rows, k = self.render(now), self._rows(now), self.scale / UNIT * self.dense
        if not rows:
            self._dx, self._extra = 0, (0, 0)
            return ball
        px = lambda v: round(v * k)
        card = _steps(rows, round(k, 3), self.light)
        over = px(22) if self.left else px(8)            # how far it reaches into the empty rim of the sphere's picture
        add = card.width - over
        img = Image.new("RGBA", (ball.width + add, ball.height), (0, 0, 0, 0))
        x = 0 if self.left else ball.width - over
        img.alpha_composite(ball, (add if self.left else 0, 0))
        y = max(0, px((EDGE + BALL[1]) * UNIT) - card.height // 2)
        img.alpha_composite(card, (x, y))
        for i, (_, state) in enumerate(rows):
            if state == "running":
                img.alpha_composite(_turning(px(13), now), (x + px(11), y + px(10.5 + ROW * i)))
        shift = round(add / self.dense)
        self._dx, self._extra = (shift, (shift, 0)) if self.left else (0, (0, shift))
        return img

    def show(self, on: bool) -> None:
        self.visible = on
        if on:
            self._paint()
        layer.u.ShowWindow(self.hwnd, 4 if on else 0)          # SHOWNOACTIVATE

    def on_top(self) -> None:
        layer.raise_(self.hwnd)

    # -- what it looks like ----------------------------------------------------
    def buttons(self) -> dict[str, tuple[int, int, int, int]]:
        """CSS pixel boxes inside the visible shape; the last one wins where they overlap."""
        x, y, r = BALL
        out = {"mic": (x - r, y - r, x + r, y + r), "full": (156, 0, 188, 32)}
        if self.state in BUSY or self.state == "SPEAKING":
            out["stop"] = (158, 136, 190, 168)
        return out

    def render(self, now: float | None = None) -> Image.Image:
        now = now or time.time()
        k = self.scale * self.dense
        px = lambda v: round(v * k)
        state = self.state if self.state in COLOURS else "IDLE"
        asleep = state == "IDLE" and not self.open
        want = CALM if state == "LISTENING" and self.auto and not self.open else COLOURS.get(state, CALM)
        want = MUTED if self.muted and state in ("IDLE", "LISTENING") else want
        self._colour = tuple(a + (b - a) * .16 for a, b in zip(self._colour, want))
        col = tuple(round(c) for c in self._colour)
        e, w, h = px(EDGE), px(SIZE[0]), px(SIZE[1] + WORDS * self.words)
        img = Image.new("RGBA", (w + 2 * e, h + 2 * e), (*col, 0))
        put = lambda im, x, y: img.alpha_composite(im, (e + px(x), e + px(y)))

        heard = self.level ** .6                     # quiet speech should move it too
        self._smooth += (heard - self._smooth) * (.6 if heard > self._smooth else .20)
        # While ROBOO itself talks: a lively pattern, for the microphone hears nothing then.
        live = self._smooth if state != "SPEAKING" else .35 + .35 * abs(math.sin(now * 7) * math.sin(now * 3.1))
        dt, self._drawn = min(.1, max(0, now - self._drawn)), now
        fast = {"THINKING": 2.6, "PROCESSING": 2.2, "RECOGNISING": 2.2, "SPEAKING": 1.7}.get(state, .55 if asleep else 1.0)
        self._speed += (fast - self._speed) * .12
        x, y, r = BALL
        n = 2 * (px(r) + px(17))
        if not self._orb or self._orb.size != n:
            self._orb = Orb(n, r * k)
        ball = self._orb.draw(dt, live, col, self._speed, .72 if asleep else 1.0)
        img.alpha_composite(ball, (e + px(x) - n // 2, max(0, e + px(y) - n // 2)))

        for i in range(BARS):
            d = abs(i / (BARS - 1) * 2 - 1)
            v = live * (1 - d * .72) * (.55 + .45 * math.sin(now * (9 + i % 4 * 2.3) + i * 1.9)) * 1.6
            if state in BUSY:
                v = .10 + .5 * max(0, math.cos((now * 1.5 % 1.6 - i / (BARS - 1)) * 6)) ** 3
            self._bars[i] += (min(1, max(0, v)) - self._bars[i]) * .5
        put(draw_bars(px(128), px(32), self._bars), x - 64, 136)

        if self.words and self.line:
            words = text_image(self.line, px(17), (27, 33, 64) if self.light else (238, 246, 255), px(166), 2)
            box = words.getbbox() or (0, 0, 1, 1)
            ph = px(57 if box[3] > px(26) else 32)
            words = words.crop((0, 0, box[2], words.height))
            pw = words.width + px(22)
            put(_plate(pw, ph, col, k, self.light), x - pw / k / 2, 174)
            put(words, x - words.width / k / 2, 177)
        for name, (l, t, *_) in self.buttons().items():
            if name != "mic":
                put(self._button_image(name, px(26), col if name == "full" else (255, 84, 104), self._hot == name, self.light), l, t)
        return img

    @staticmethod
    @lru_cache(32)
    def _button_image(name: str, n: int, col: tuple, hot: bool, pale: bool = False) -> Image.Image:
        g = n * SS
        b = Image.new("RGBA", (g, g), (0, 0, 0, 0))
        d = ImageDraw.Draw(b)
        light = _mix(col, (20, 26, 60), .30) if pale else _mix(col, (255, 255, 255), .35)
        d.ellipse([0, 0, g - 1, g - 1], fill=(*_mix((252, 253, 255) if pale else (7, 12, 30), col, .45 if hot else .12), 235), outline=(*col, 200), width=round(g * .045))
        if name == "stop":
            d.rounded_rectangle([g * .35, g * .35, g * .65, g * .65], g * .06, fill=(*light, 255))
        else:
            t = round(g * .07)
            for s in (1, -1):
                x, y = g / 2 + s * g * .20, g / 2 - s * g * .20
                d.line([g / 2 + s * g * .05, g / 2 - s * g * .05, x, y], fill=(*light, 255), width=t)
                d.line([x - s * g * .16, y, x, y, x, y + s * g * .16], fill=(*light, 255), width=t, joint="curve")
        return b.resize((n, n), Image.LANCZOS)

    # -- Windows ---------------------------------------------------------------
    def _paint(self) -> None:
        img = self.picture()
        layer.paint(self.hwnd, layer.pixels(img), (self._xy[0] - self._dx, self._xy[1]))

    def _at(self, lp: int) -> tuple[int, int]:
        return ctypes.c_short(lp & 0xFFFF).value, ctypes.c_short(lp >> 16 & 0xFFFF).value

    def _button(self, lp: int) -> str:
        x, y = self._at(lp)
        x, y = (x - self._dx) / self.scale - EDGE, y / self.scale - EDGE
        return next((n for n, (l, t, r, b) in reversed(self.buttons().items()) if l <= x <= r and t <= y <= b), "")

    def _wndproc(self, hwnd, msg, wp, lp):
        if msg == 0x0021:                                        # MOUSEACTIVATE: never take the keyboard
            return 3
        if msg == 0x0201:                                        # button down
            p = wintypes.POINT()
            self._u.GetCursorPos(ctypes.byref(p))
            self._grab = (p.x, p.y, *self._xy, self._button(lp))
            self._u.SetCapture(hwnd)
        elif msg == 0x0200:                                      # mouse move
            self._hot = self._button(lp)
            if self._grab:
                p = wintypes.POINT()
                self._u.GetCursorPos(ctypes.byref(p))
                x0, y0, wx, wy, _ = self._grab
                if (wx, wy) != self._xy or abs(p.x - x0) + abs(p.y - y0) > 5:
                    self._xy = (wx + p.x - x0, wy + p.y - y0)
                    self._u.SetWindowPos(hwnd, None, self._xy[0] - self._dx, self._xy[1], 0, 0, 0x0001 | 0x0004 | 0x0010)
        elif msg == 0x0202 and self._grab:                       # button up
            x0, y0, wx, wy, name = self._grab
            self._grab = None
            p = wintypes.POINT()
            self._u.GetCursorPos(ctypes.byref(p))
            if (wx, wy) != self._xy:                             # the last bit of the way
                self._xy = (wx + p.x - x0, wy + p.y - y0)
            self._u.ReleaseCapture()
            if (wx, wy) != self._xy:
                l, t, _, _ = self.box()
                threading.Thread(target=self.moved, args=(l, t), daemon=True).start()
            elif name and name == self._button(lp):
                threading.Thread(target=self.on, args=(name,), daemon=True).start()
        elif msg == 0x0215:                                      # capture lost: stop following the mouse
            self._grab = None
        return layer.u.DefWindowProcW(hwnd, msg, wp, lp)

    def _run(self) -> None:
        if winutil.IS_WIN:
            self._u = layer.u
            self.hwnd = layer.create("ROBOO-pill", "ROBOO small window", self._wndproc)
            self.scale = (layer.u.GetDpiForWindow(self.hwnd) or 96) / 96 * UNIT
            self._ready.set()
        last = 0.0
        while True:
            quiet = self.state in ("IDLE", "LISTENING") and self.level < .02 and not self._grab
            wait = 1 / (15 if self.state == "IDLE" and not self.open else 24) if quiet else 1 / 36
            if self.visible and time.time() - last >= wait:
                last = time.time()
                try:
                    self._paint()
                except Exception as e:                           # one bad frame must not end the window
                    print(f"[pill] {type(e).__name__}: {e}", flush=True)
                    time.sleep(1)
            self._rest(max(.001, wait - (time.time() - last)) if self.visible else .1)

    def _rest(self, wait: float) -> None:
        layer.pump(wait)


class MacPill(Pill):
    """The same drawing in a window of macOS, which hands its mouse events to _mouse()."""

    def __init__(self, *a):
        super().__init__(*a)
        from core import mac
        self._mac, self._panel = mac, mac.Panel(self)
        self.scale, self.dense = UNIT, self._panel.dense
        threading.Thread(target=self._run, daemon=True, name="pill").start()

    def place(self, x: int, y: int) -> None:
        e = round(EDGE * self.scale)
        self._xy = (x - e, y - e)

    def show(self, on: bool) -> None:
        self.visible = on
        if on:
            self._paint()
        self._panel.show(on)

    def on_top(self) -> None:
        pass                                     # its level keeps it there

    def _paint(self) -> None:
        img = self.picture()
        self._panel.paint(img, (self._xy[0] - self._dx, self._xy[1]))

    def _rest(self, wait: float) -> None:
        time.sleep(wait)

    def _mouse(self, what: str) -> None:
        x, y = self._mac.position()
        here = next((n for n, (l, t, r, b) in reversed(self.buttons().items())
                     if l <= (x - self._xy[0]) / self.scale - EDGE <= r and t <= (y - self._xy[1]) / self.scale - EDGE <= b), "")
        if what == "down":
            self._grab = (x, y, *self._xy, here)
        elif self._grab:
            x0, y0, wx, wy, name = self._grab
            if (wx, wy) != self._xy or abs(x - x0) + abs(y - y0) > 5:
                self._xy = (wx + x - x0, wy + y - y0)
            if what == "up":
                self._grab = None
                if (wx, wy) != self._xy:
                    threading.Thread(target=self.moved, args=self.box()[:2], daemon=True).start()
                elif name and name == here:
                    threading.Thread(target=self.on, args=(name,), daemon=True).start()
