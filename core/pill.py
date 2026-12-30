"""The small window: a see-through layered window drawn here, pixel by pixel, so its edges are
smooth on any background (a web page's window can only be cut out with jagged edges).

The face is ROBOO's logo as a cartoon: a gold ring, a dark visor, the blue triangle on the
forehead. It blinks, looks around while thinking, talks, and the bars follow the microphone."""
from __future__ import annotations

import ctypes
import math
import random
import re
import threading
import time
from ctypes import wintypes
from functools import lru_cache
from typing import Callable

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from core import winutil

SIZE, CARD = (344, 76), (400, 268)               # CSS pixels, without the glow around it
EDGE = 14                                        # room for the glow
SS = 3                                           # drawn this much bigger, then scaled down
COLOURS = {"LISTENING": (52, 245, 160), "RECOGNISING": (255, 190, 60), "THINKING": (255, 190, 60),
           "PROCESSING": (255, 150, 50), "SPEAKING": (90, 190, 255), "ASK": (255, 72, 96)}
CALM = (70, 205, 255)
LABELS = {"RECOGNISING": "Samajh raha hoon", "THINKING": "Soch raha hoon",
          "PROCESSING": "Kaam ho raha hai", "SPEAKING": "Bol raha hoon"}
BUSY = ("THINKING", "PROCESSING", "RECOGNISING")

_LRESULT = ctypes.c_ssize_t
_PROC = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM) \
    if winutil.IS_WIN else None


def _mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("w", wintypes.LONG), ("h", wintypes.LONG), ("planes", wintypes.WORD),
                ("bits", wintypes.WORD), ("compression", wintypes.DWORD), ("image", wintypes.DWORD),
                ("x", wintypes.LONG), ("y", wintypes.LONG), ("used", wintypes.DWORD), ("important", wintypes.DWORD),
                ("colours", wintypes.DWORD * 3)]


# ── drawing ──────────────────────────────────────────────────────────────────
@lru_cache(64)
def _font(size: int, bold: bool):
    for n in ("segoeuib.ttf" if bold else "segoeui.ttf", "arial.ttf"):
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
    info, bits = _BitmapInfo(40, w, -h, 1, 32), ctypes.c_void_p()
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


@lru_cache(48)
def _body(w: int, h: int, edge: int, radius: int, colour: tuple, k: float) -> Image.Image:
    """Glow, dark glass and a lit border."""
    W, H = w + 2 * edge, h + 2 * edge
    shape = Image.new("L", (W * SS, H * SS), 0)
    box = [edge * SS, edge * SS, (edge + w) * SS - 1, (edge + h) * SS - 1]
    ImageDraw.Draw(shape).rounded_rectangle(box, radius * SS, fill=255)
    line = max(2, round(1.6 * k * SS))
    inner = Image.new("L", shape.size, 0)
    ImageDraw.Draw(inner).rounded_rectangle([box[0] + line, box[1] + line, box[2] - line, box[3] - line],
                                            radius * SS - line, fill=255)
    shape, inner = (m.resize((W, H), Image.LANCZOS) for m in (shape, inner))
    out = Image.new("RGBA", (W, H), (*colour, 0))
    out.putalpha(shape.filter(ImageFilter.GaussianBlur(edge * .42)).point(lambda v: round(v * .5)))
    # border: brighter at the top left, like light falling on glass
    yy, xx = np.mgrid[0:H, 0:W]
    t = np.clip(1 - (xx / W * .6 + yy / H * .7), 0, 1)[..., None]
    rim = np.array(colour) * (.62 + .38 * t) + 255 * .35 * t ** 2
    glass = np.array([5, 13, 24]) * (1 - .20 * t) + np.array(colour) * (.05 + .17 * t ** 1.5)
    m = np.asarray(inner)[..., None] / 255
    px = np.clip(rim * (1 - m) + glass * m, 0, 255).astype("uint8")
    face = Image.fromarray(px, "RGB").convert("RGBA")
    face.putalpha(shape)
    out.alpha_composite(face)
    return out


@lru_cache(4)
def _head(n: int) -> Image.Image:
    """The parts of the robot's head that do not move, n x n."""
    q = n * SS
    img = Image.new("RGBA", (q, q), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c, R = q / 2, q * .47
    ring = lambda r, fill: d.ellipse([c - r, c - r, c + r, c + r], fill=fill)
    ring(R, (92, 48, 10, 255))                                   # dark outline: the cartoon look
    ring(R * .955, (255, 196, 74, 255))
    d.pieslice([c - R * .955, c - R * .955, c + R * .955, c + R * .955], 20, 200, fill=(233, 150, 38, 255))
    for i in range(8):                                           # the notches of the logo's ring
        a = math.radians(i * 45 + 22.5)
        x, y = math.cos(a), math.sin(a)
        d.line([c + x * R * .76, c + y * R * .76, c + x * R * .97, c + y * R * .97], fill=(92, 48, 10, 255), width=round(q * .022))
    d.arc([c - R * .87, c - R * .87, c + R * .87, c + R * .87], 200, 285, fill=(255, 240, 190, 255), width=round(q * .026))
    ring(R * .775, (92, 48, 10, 255))
    ring(R * .735, (12, 24, 62, 255))
    d.ellipse([c - R * .60, c - R * .70, c + R * .60, c + R * .12], fill=(26, 48, 112, 255))
    d.ellipse([c - R * .66, c - R * .52, c + R * .66, c + R * .62], fill=(12, 24, 62, 255))
    t = R * .17                                                  # the triangle on the forehead
    y = c - R * .47
    d.polygon([(c - t, y - t * .6), (c + t, y - t * .6), (c, y + t * .95)], fill=(214, 244, 255, 255))
    d.polygon([(c - t * .45, y - t * .28), (c + t * .45, y - t * .28), (c, y + t * .4)], fill=(40, 120, 235, 255))
    return img.resize((n, n), Image.LANCZOS)


def draw_face(n: int, state: str, colour: tuple, level: float, now: float, blink: float, asleep: bool) -> Image.Image:
    """The head with eyes and mouth for this moment. `blink`: 1 = open, 0 = shut."""
    q = n * SS
    lay = Image.new("RGBA", (q, q), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    c, R = q / 2, q * .47
    glow = _mix(colour, (255, 255, 255), .45)
    look = math.sin(now * 2.6) * R * .10 if state in ("THINKING", "PROCESSING") else math.sin(now * .7) * R * .025
    up = -R * .05 if state == "THINKING" else 0
    ey, ew = c - R * .03 + up, R * .135
    eh = R * (.215 if state == "LISTENING" else .19) * (1 + .25 * level)
    for side in (-1, 1):
        ex = c + side * R * .30 + look
        if asleep:
            d.arc([ex - ew, ey - ew * .7, ex + ew, ey + ew * .9], 15, 165, fill=glow, width=round(q * .026))
        elif state == "PROCESSING" and blink > .5:               # busy: determined half-moons
            d.pieslice([ex - ew * 1.1, ey - eh, ex + ew * 1.1, ey + eh], 0, 180, fill=glow)
        else:
            h = max(q * .012, eh * blink)
            d.ellipse([ex - ew, ey - h, ex + ew, ey + h], fill=glow)
            if blink > .7:
                s = ew * .38
                d.ellipse([ex - s * .1 - ew * .3, ey - h * .62, ex - ew * .3 + s, ey - h * .62 + s * 1.1], fill=(255, 255, 255, 255))
    my = c + R * .36
    if state == "SPEAKING":
        o = R * (.05 + .13 * abs(math.sin(now * 9.5) * math.sin(now * 5.3 + 1)))
        d.rounded_rectangle([c - R * .19, my - o, c + R * .19, my + o], o, fill=glow)
    elif state in BUSY:
        d.rounded_rectangle([c - R * .10 + look * .5, my - R * .025, c + R * .10 + look * .5, my + R * .025], R * .025, fill=glow)
    else:
        d.arc([c - R * .20, my - R * .22, c + R * .20, my + R * .08], 25, 155, fill=glow, width=round(q * .028))
    lay = lay.resize((n, n), Image.LANCZOS)
    head = _head(n).copy()
    soft = lay.filter(ImageFilter.GaussianBlur(n * .035))        # the eyes shine
    head.paste(soft, (0, 0), ImageChops.multiply(soft.getchannel("A"), head.getchannel("A")))
    head.alpha_composite(lay)
    return head


def draw_bars(w: int, h: int, values: list[float], colour: tuple) -> Image.Image:
    img = Image.new("RGBA", (w * SS, h * SS), (*colour, 0))
    d = ImageDraw.Draw(img)
    step = w * SS / len(values)
    for i, v in enumerate(values):
        t = step * .29
        half = max(t, v * h * SS / 2)
        x = step * (i + .5)
        d.rounded_rectangle([x - t, h * SS / 2 - half, x + t, h * SS / 2 + half - 1], t,
                            fill=(*_mix(colour, (255, 255, 255), min(.6, v * .7)), round(120 + 135 * min(1, v * 1.6))))
    return img.resize((w, h), Image.LANCZOS)


# ── the window ───────────────────────────────────────────────────────────────
class _Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte)]


class _Class(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("proc", _PROC or ctypes.c_void_p), ("a", ctypes.c_int), ("b", ctypes.c_int),
                ("instance", wintypes.HANDLE), ("icon", wintypes.HANDLE), ("cursor", wintypes.HANDLE),
                ("brush", wintypes.HANDLE), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]


class Pill:
    def __init__(self, on: Callable[[str], None], moved: Callable[[int, int], None] = lambda x, y: None):
        self.on, self.moved = on, moved          # "mic", "stop", "full", "yes", "no"; dragged to x, y
        self.state, self.line, self.nick = "IDLE", "", "ROBOO"
        self.level, self.open, self.auto = 0.0, False, False
        self.ask: tuple[str, str, str] | None = None    # title, detail, number to say
        self.hwnd, self.scale, self.visible = None, 1.0, False
        self._xy = (0, 0)
        self._bars = [0.0] * 13
        self._smooth, self._colour = 0.0, CALM
        self._blink_at, self._grab, self._hot = time.time() + 2, None, ""
        self._ready = threading.Event()
        if winutil.IS_WIN:
            threading.Thread(target=self._run, daemon=True, name="pill").start()
            self._ready.wait(5)

    # -- where ---------------------------------------------------------------
    @property
    def size(self) -> tuple[int, int]:
        """Of the visible shape, in screen pixels."""
        return tuple(round(v * self.scale) for v in (CARD if self.ask else SIZE))

    def box(self) -> tuple[int, int, int, int]:
        e, (w, h) = round(EDGE * self.scale), self.size
        x, y = self._xy[0] + e, self._xy[1] + e
        return x, y, x + w, y + h

    def place(self, x: int, y: int) -> None:
        """Put the top left corner of the visible shape at x, y."""
        e = round(EDGE * self.scale)
        self._xy = (x - e, y - e)
        self._u.SetWindowPos(self.hwnd, wintypes.HWND(-1), *self._xy, 0, 0, 0x0001 | 0x0010)

    def show(self, on: bool) -> None:
        self.visible = on
        if on:
            self._paint()
        self._u.ShowWindow(self.hwnd, 4 if on else 0)          # SHOWNOACTIVATE

    def on_top(self) -> None:
        self._u.SetWindowPos(self.hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    # -- what it looks like ----------------------------------------------------
    def buttons(self, ask="now") -> dict[str, tuple[int, int, int, int]]:
        """CSS pixel boxes inside the visible shape."""
        ask = self.ask if ask == "now" else ask  # a frame being drawn keeps its own question
        w, h = CARD if ask else SIZE
        if ask:
            return {"no": (20, h - 56, 128, h - 18), "yes": (140, h - 56, w - 20, h - 18)}
        out = {"mic": (6, 6, 70, 70), "full": (w - 40, 24, w - 12, 52)}
        if self.state in BUSY or self.state == "SPEAKING":
            out["stop"] = (w - 70, 24, w - 42, 52)
        return out

    def render(self, now: float | None = None) -> Image.Image:
        now, ask = now or time.time(), self.ask
        k, px = self.scale, lambda v: round(v * self.scale)
        state = self.state if self.state in COLOURS else "IDLE"
        asleep = state == "IDLE" and not self.open
        want = COLOURS["ASK"] if ask else COLOURS.get(state, CALM) if not (
            state == "LISTENING" and self.auto and not self.open) else CALM
        self._colour = tuple(round((a + (b - a) * .25) / 3) * 3 if abs(a - b) > 6 else b for a, b in zip(self._colour, want))
        col = tuple(min(255, c) for c in self._colour)
        w, h = (px(v) for v in (CARD if ask else SIZE))
        e = px(EDGE)
        img = _body(w, h, e, px(24) if ask else h // 2, col, k).copy()
        put = lambda im, x, y: img.alpha_composite(im, (e + px(x), e + px(y)))
        heard = self.level ** .6                     # quiet speech should move the bars too
        self._smooth += (heard - self._smooth) * (.6 if heard > self._smooth else .22)
        if ask:
            self._card(ask, put, px, col)
            return img
        blink = 1.0
        if now > self._blink_at:
            t = (now - self._blink_at) / .16
            blink = abs(1 - 2 * t) if t < 1 else 1.0
            if t >= 1:
                self._blink_at = now + random.uniform(1.8, 5)
        put(draw_face(px(64), state, col, self._smooth, now, blink, asleep), 6, 6 + math.sin(now * 2.2) * .8)
        label = LABELS.get(state) or ("Sun raha hoon" if self.open or not self.auto and state == "LISTENING"
                                      else f'"{self.nick.title()}" bolo' if self.auto else "Tap karke bolo")
        buttons = self.buttons(None)
        right = min(b[0] for n, b in buttons.items() if n != "mic")
        put(text_image(label, px(13.5), _mix(col, (255, 255, 255), .25), px(right - 64 - 80), 1, True), 80, 10)
        # Bars: the microphone while listening, a lively pattern while ROBOO itself talks.
        live = self._smooth if state != "SPEAKING" else .35 + .3 * abs(math.sin(now * 7) * math.sin(now * 3.1))
        for i in range(len(self._bars)):
            d = abs(i - 6) / 6
            v = live * (1 - d * .65) * (.55 + .45 * math.sin(now * (9 + i % 4 * 2.3) + i * 1.9)) * 1.5
            if state in ("THINKING", "PROCESSING", "RECOGNISING"):
                v = .12 + .4 * max(0, math.cos((now * 1.6 % 1.5 - i / 12) * 7)) ** 3
            self._bars[i] += (min(1, max(0, v)) - self._bars[i]) * .5
        put(draw_bars(px(54), px(24), self._bars, col), right - 60, 7)
        put(text_image(self.line or "Kaam bolo, main yahin hoon", px(12.5), (222, 238, 248), px(right - 80 - 8), 2), 80, 32)
        d_ = Image.new("RGBA", (px(28) * SS, px(28) * SS), (0, 0, 0, 0))
        for name in ("stop", "full"):
            if name not in buttons:
                continue
            b, g = d_.copy(), px(28) * SS
            d = ImageDraw.Draw(b)
            red = (255, 84, 104)
            tint = red if name == "stop" else col
            d.ellipse([0, 0, g - 1, g - 1], fill=(*tint, 95 if self._hot == name else 38))
            if name == "stop":
                d.rounded_rectangle([g * .34, g * .34, g * .66, g * .66], g * .06, fill=(*red, 255))
            else:
                t = round(g * .07)
                for s in (1, -1):
                    x, y = g / 2 + s * g * .21, g / 2 - s * g * .21
                    d.line([g / 2 + s * g * .05, g / 2 - s * g * .05, x, y], fill=(*col, 255), width=t)
                    d.line([x - s * g * .17, y, x, y, x, y + s * g * .17], fill=(*col, 255), width=t, joint="curve")
            put(b.resize((px(28), px(28)), Image.LANCZOS), buttons[name][0], buttons[name][1])
        return img

    def _card(self, ask, put, px, col) -> None:
        title, detail, code = ask
        w, h = CARD
        now = time.time()
        put(draw_face(px(52), "LISTENING", col, .2, now, 1.0, False), 14, 12)
        put(text_image(title.title() + "?", px(19), (255, 255, 255), px(w - 90), 1, True), 76, 14)
        put(text_image("Ye karun?", px(12.5), _mix(col, (255, 255, 255), .5), px(w - 90)), 76, 40)
        put(text_image(detail, px(13), (238, 226, 232), px(w - 40), 5 if code else 7), 20, 72)
        if code:
            put(text_image("Haan ke liye bolo", px(13), (238, 226, 232), px(130)), 20, h - 88)
            put(text_image(code, px(27), (80, 250, 170), px(44), 1, True), 134, h - 101)
            put(text_image('nahi to "nahi"', px(13), (238, 226, 232), px(130)), 180, h - 88)
        for name, label in (("no", "Nahi"), ("yes", "Haan, karo")):
            l, t, r, b = self.buttons(ask)[name]
            W, H = px(r - l), px(b - t)
            btn = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
            fill = (*col, 255 if self._hot == name else 215) if name == "yes" else (255, 255, 255, 60 if self._hot == name else 28)
            ImageDraw.Draw(btn).rounded_rectangle([0, 0, W * SS - 1, H * SS - 1], H * SS // 2, fill=fill)
            btn = btn.resize((W, H), Image.LANCZOS)
            tx = text_image(label, px(14), (255, 255, 255), W, 1, True)
            used = tx.getchannel("A").getbbox() or (0, 0, 0, 0)
            btn.alpha_composite(tx, ((W - used[2]) // 2, (H - used[3] - used[1]) // 2))
            put(btn, l, t)

    # -- Windows ---------------------------------------------------------------
    def _paint(self) -> None:
        img = self.render()
        a = np.asarray(img).astype(np.uint16)
        rgb = a[..., 2::-1] * a[..., 3:] // 255                  # Windows wants BGR, multiplied by alpha
        data = np.dstack((rgb, a[..., 3])).astype(np.uint8).tobytes()
        u, g, (w, h) = self._u, self._g, img.size
        info = _BitmapInfo(40, w, -h, 1, 32)
        bits = ctypes.c_void_p()
        dc = g.CreateCompatibleDC(None)
        bmp = g.CreateDIBSection(dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        try:
            if not bmp:
                return
            ctypes.memmove(bits, data, len(data))
            old = g.SelectObject(dc, bmp)
            u.UpdateLayeredWindow(self.hwnd, None, None, ctypes.byref(wintypes.SIZE(w, h)), dc,
                                  ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(_Blend(0, 0, 255, 1)), 2)
            g.SelectObject(dc, old)
        finally:
            g.DeleteObject(bmp)
            g.DeleteDC(dc)

    def _at(self, lp: int) -> tuple[int, int]:
        return ctypes.c_short(lp & 0xFFFF).value, ctypes.c_short(lp >> 16 & 0xFFFF).value

    def _button(self, lp: int) -> str:
        x, y = (v / self.scale - EDGE for v in self._at(lp))
        return next((n for n, (l, t, r, b) in self.buttons().items() if l <= x <= r and t <= y <= b), "")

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
                    self._u.SetWindowPos(hwnd, None, *self._xy, 0, 0, 0x0001 | 0x0004 | 0x0010)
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
        return self._u.DefWindowProcW(hwnd, msg, wp, lp)

    def _run(self) -> None:
        self._u, self._g = u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        H, I = wintypes.HANDLE, ctypes.c_int
        u.DefWindowProcW.argtypes, u.DefWindowProcW.restype = [H, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], _LRESULT
        u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, I, I, I, I, H, H, H, H]
        u.CreateWindowExW.restype = u.LoadCursorW.restype = H
        u.LoadCursorW.argtypes = [H, ctypes.c_void_p]
        u.SetWindowPos.argtypes = [H, H, I, I, I, I, wintypes.UINT]
        u.SetCapture.argtypes = [H]
        u.ShowWindow.argtypes = [H, I]
        u.UpdateLayeredWindow.argtypes = [H, H, ctypes.c_void_p, ctypes.c_void_p, H, ctypes.c_void_p, wintypes.DWORD,
                                          ctypes.c_void_p, wintypes.DWORD]
        g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [H], H
        g.CreateDIBSection.argtypes = [H, ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, H, wintypes.DWORD]
        g.CreateDIBSection.restype = g.SelectObject.restype = H
        g.SelectObject.argtypes, g.DeleteObject.argtypes, g.DeleteDC.argtypes = [H, H], [H], [H]
        self._proc = _PROC(self._wndproc)                        # kept: Windows calls it as long as we live
        cls = _Class(proc=self._proc, name="ROBOO-pill", cursor=u.LoadCursorW(None, 32649))
        u.RegisterClassW(ctypes.byref(cls))
        # LAYERED | TOPMOST | TOOLWINDOW | NOACTIVATE
        self.hwnd = u.CreateWindowExW(0x00080000 | 0x8 | 0x80 | 0x08000000, "ROBOO-pill", "ROBOO small window",
                                      0x80000000, 0, 0, 10, 10, None, None, None, None)
        self.scale = (u.GetDpiForWindow(self.hwnd) or 96) / 96
        self._ready.set()
        msg, last = wintypes.MSG(), 0.0
        while True:
            while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                u.TranslateMessage(ctypes.byref(msg))
                u.DispatchMessageW(ctypes.byref(msg))
            quiet = self.state in ("IDLE", "LISTENING") and self.level < .02 and not self._grab
            wait = 1 / 15 if quiet else 1 / 30
            if self.visible and time.time() - last >= wait:
                last = time.time()
                try:
                    self._paint()
                except Exception as e:                           # one bad frame must not end the window
                    print(f"[pill] {type(e).__name__}: {e}", flush=True)
                    time.sleep(1)
            u.MsgWaitForMultipleObjects(0, None, False, 15 if self.visible else 100, 0x04FF)
