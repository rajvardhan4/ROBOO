"""The plasma in the glass sphere, computed afresh for every frame and every pixel of the screen it
is on, so it is sharp at any size and never repeats itself. Colours add up like light does."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image

# Silky sheets of light: colour, size, how far off the middle, how it is bent (2 and 3 waves), speed, start.
_SHEETS = (((.02, .80, 1.00), .43, .20, .055, .085, .62, 0.0),
           ((1.00, .16, .82), .36, .17, .060, .050, -.47, 2.1),
           ((.08, .24, 1.00), .47, .19, .045, .070, .38, 4.0),
           ((1.00, .56, .08), .37, .23, .055, .060, -.55, 5.2))
# Thin threads: colour, size, off the middle, bends, speed, start.
_THREADS = (((.30, .80, 1.0), .55, .12, .10, .06, .50, 1.0), ((1.0, .62, .30), .53, .15, .11, .04, -.42, 3.3),
            ((.75, .40, 1.0), .50, .13, .08, .08, .71, 5.1))
_COLOURS = np.array([s[0] for s in _SHEETS] + [s[0] for s in _THREADS] + [(1.0, .74, .96)], np.float32)


class Orb:
    """`size`: pixels of the picture, `radius`: of the sphere in it (the rest is glow)."""

    def __init__(self, size: int, radius: float):
        self.size, self.radius = size, radius
        y, x = (np.mgrid[0:size, 0:size].astype(np.float32) + .5 - size / 2) / radius
        r = np.sqrt(x * x + y * y)
        out = np.clip(r - 1, 0, None) * radius / max(1, size / 2 - radius)
        self.glow = np.clip(1 - out, 0, 1) ** 2.6 * .55                   # around the sphere
        self.at = np.nonzero(r.ravel() < 1 + 1.5 / radius)[0]             # only these pixels are computed
        x, y, r = (v.ravel()[self.at] for v in (x, y, r))
        th = np.arctan2(y, x)
        self.r, self.calm = r, np.clip(r / .30, 0, 1) ** 1.5           # no crease in the very middle
        self.cos = [None] + [np.cos(k * th) for k in (1, 2, 3)]
        self.sin = [None] + [np.sin(k * th) for k in (1, 2, 3)]
        disc = np.clip((1 - r) * radius + .5, 0, 1)                       # smooth edge, one pixel wide
        self.room = np.clip((1 - r) / .16, 0, 1) ** .8                    # the plasma stays off the glass
        line = np.clip(1.25 - np.abs(r - .985) * radius / max(.9, radius * .011), 0, 1)
        rim = line * (.72 + .28 * np.clip(-(x * .5 + y), 0, 1))
        edge = .42 / (1 + ((1 - r) / .055) ** 2) * disc                   # light caught inside the glass
        shine = np.exp(-(((x + .36) / .34) ** 2 + ((y + .66) / .13) ** 2) * 1.6) * .20 * disc
        shade = (.35 + .65 * np.clip(r, 0, 1) ** 2) * disc
        self.tinted = (edge * .8 + rim * .75).astype(np.float32)[:, None]
        self.plain = (shade[:, None] * np.array((.018, .034, .105)) + (shine + rim * .25)[:, None]).astype(np.float32)
        self.disc, self.solid = disc.astype(np.float32), np.maximum(disc * .90, rim).astype(np.float32)
        self.parts = np.empty((len(r), len(_COLOURS)), np.float32)
        self.t = 0.0

    def _wave(self, k: int, phase: float) -> np.ndarray:
        """cos(k * angle - phase), without computing a cosine for every pixel."""
        return self.cos[k] * np.float32(math.cos(phase)) + self.sin[k] * np.float32(math.sin(phase))

    def draw(self, dt: float, level: float, rim: tuple, speed: float = 1.0, power: float = 1.0) -> Image.Image:
        """The next moment. `level` 0..1: the voice, `rim`: colour of the glass."""
        self.t += dt * speed
        t, r, a = self.t, self.r, 1 + 1.3 * level
        p = self.parts
        for i, (_, size, off, two, three, v, at) in enumerate(_SHEETS):
            edge = size * (1 + .20 * level + .05 * math.sin(t * 1.7 + at)) + self.calm * (off * self._wave(1, t * v + at)
                + two * a * self._wave(2, t * v * 1.6 - at) + three * a * self._wave(3, at * 2 - t * v * 1.1))
            d = edge - r
            p[:, i] = np.clip(d * 14, 0, 1) * (.14 + 1.05 / (1 + (d * 7.5) ** 2))      # brightest along its edge
        for i, (_, size, off, two, three, v, at) in enumerate(_THREADS, len(_SHEETS)):
            ring = size * (1 + .14 * level) + off * self._wave(1, at - t * v * .8) + two * self._wave(2, t * v + at) \
                + three * a * self._wave(3, at - t * v * 1.3)
            p[:, i] = (.30 + .70 * np.clip(self._wave(1, t * v * 1.9 + at), 0, 1)) / (1 + ((r - ring) * (self.radius / 1.1)) ** 2)
        x, y = .12 * math.cos(t * .9), .10 * math.sin(t * 1.2)              # the hot middle wanders
        far = r * r - 2 * r * (x * self.cos[1] + y * self.sin[1]) + x * x + y * y
        p[:, -1] = (.42 + .75 * level) / (1 + far / (.028 + .035 * level))
        light = 1 - np.exp(p @ _COLOURS * (self.room * (-1.25 * power * (.95 + .55 * level)))[:, None])
        tint = np.array(rim, np.float32) / 255
        alpha = np.maximum(self.solid, light.max(1) * self.disc)
        rgb = (self.plain + self.tinted * tint + light * self.disc[:, None]) / np.maximum(alpha, .02)[:, None]
        out = np.empty((self.size * self.size, 4), np.uint8)
        out[:, :3] = np.clip(tint * 255, 0, 255)
        glow = self.glow * (.75 + .5 * level)
        out[:, 3] = (glow * 255).ravel()
        under = glow.ravel()[self.at] * (1 - alpha)                         # the glow shows through the smooth edge
        whole = alpha + under
        rgb = (rgb * alpha[:, None] + tint * under[:, None]) / np.maximum(whole, .02)[:, None]
        out[self.at, :3] = np.clip(rgb, 0, 1) * 255
        out[self.at, 3] = np.clip(whole, 0, 1) * 255
        return Image.fromarray(out.reshape(self.size, self.size, 4), "RGBA")
