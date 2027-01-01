"""The small window's sphere: milky glass with a silk ribbon turning in it. Computed afresh for every
frame and every pixel of the screen it is on, so it is sharp at any size."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image

_VIOLET, _BLUE, _CYAN = (np.array(c, np.float32) / 255 for c in ((126, 120, 214), (38, 112, 255), (60, 214, 255)))


class Orb:
    """`size`: pixels of the picture, `radius`: of the sphere in it (the rest is glow)."""

    def __init__(self, size: int, radius: float):
        self.size, self.radius = size, radius
        y, x = (np.mgrid[0:size, 0:size].astype(np.float32) + .5 - size / 2) / radius
        r = np.sqrt(x * x + y * y)
        out = np.clip(r - 1, 0, None) * radius / max(1, size / 2 - radius)
        self.glow = np.clip(1 - out, 0, 1) ** 2.4 * .50                   # around the sphere
        self.at = np.nonzero(r.ravel() < 1 + 1.5 / radius)[0]             # only these pixels are computed
        x, y, r = (v.ravel()[self.at] for v in (x, y, r))
        self.x, self.y = x, y
        self.wide = np.sqrt(np.clip(1 - x * x, 0, 1))                     # height of the glass at this x
        self.disc = np.clip((1 - r) * radius + .5, 0, 1)                  # smooth edge, one pixel wide
        # The empty glass: white at the top, a cool lavender below, a darker line where it curves away.
        down = np.clip(y * .5 + .5, 0, 1)[:, None]
        milk = np.array((.955, .965, .985)) * (1 - down) + np.array((.66, .74, .965)) * down
        edge = np.clip((r - .70) / .30, 0, 1)[:, None] ** 2.6
        milk = milk * (1 - .20 * edge) + np.array((.70, .78, 1.0)) * .10 * edge
        shine = np.exp(-((x / .50) ** 2 + ((y + .62) / .24) ** 2))[:, None]
        low = np.exp(-(((x - .30) / .34) ** 2 + ((y - .80) / .10) ** 2))[:, None] * .35
        self.glass = np.clip(milk + (1 - milk) * np.clip(shine * .95 + low, 0, 1), 0, 1).astype(np.float32)
        self.rim = (np.clip((r - .84) / .16, 0, 1) ** 2)[:, None].astype(np.float32)
        self.t = 0.0

    def draw(self, dt: float, level: float, rim: tuple, speed: float = 1.0, power: float = 1.0) -> Image.Image:
        """The next moment. `level` 0..1: the voice, `rim`: colour of its state, `power`: how vivid."""
        self.t += dt * speed * 1.5
        t, x, y = self.t, self.x, self.y
        high = (.20 + .20 * level) * self.wide
        ripple = .10 * level * self.wide * np.sin(x * 9 - t * 5)
        a = high * np.sin(x * 2.5 + t) + ripple + .03                     # the ribbon's two edges; they cross where it twists
        b = high * np.sin(x * 2.1 + t * .72 + 1.9 + .7 * math.sin(t * .31)) - ripple + .05
        lo, hi = np.minimum(a, b), np.maximum(a, b)
        px = 1 / self.radius
        inside = np.clip((y - lo) / px + .5, 0, 1) * np.clip((hi - y) / px + .5, 0, 1)
        wide = hi - lo
        s = (y - a) / np.where(np.abs(b - a) < 1e-3, 1e-3, b - a)         # 0 at one edge, 1 at the other
        m = np.clip(x * .75 + .5 + .22 * math.sin(t * .6), 0, 1)[:, None]
        tint = np.array(rim, np.float32) / 255
        col = np.where(m < .5, _VIOLET + (_BLUE - _VIOLET) * m * 2, _BLUE + (_CYAN - _BLUE) * (m * 2 - 1))
        col = col * .62 + tint * .38
        silk = inside * (.30 + .62 * np.clip(s, 0, 1) ** 1.6)             # denser towards one edge
        gap = np.abs((s * 8) % 1 - .5) * wide / 8 * self.radius           # thin threads along it
        threads = inside * np.clip(1.1 - (wide / 16 * self.radius - gap) * 1.3, 0, 1) * np.clip(wide * self.radius / 14, 0, 1) * .45
        line = np.clip(1.3 - np.abs(y - b) * self.radius / max(.8, self.radius * .016), 0, 1)      # its bright edge
        below = np.exp(-np.clip(y - hi, 0, None) / .20) * (y > lo) * (1 - inside) * .42            # its light in the glass under it
        near = np.clip(self.wide * 3, 0, 1)
        amount = np.clip((np.maximum(silk, line * .95) + below) * near * (power * .25 + .75), 0, 1)[:, None]
        rgb = self.glass * (1 - amount) + col * amount
        rgb += (1 - rgb) * (threads * near)[:, None] * .8
        rgb = rgb * (1 - self.rim * (.30 + .25 * level)) + tint * self.rim * (.30 + .25 * level)
        alpha = self.disc * .97
        out = np.empty((self.size * self.size, 4), np.uint8)
        out[:, :3] = np.clip(tint * 255, 0, 255)
        glow = self.glow * (.60 + .6 * level)
        out[:, 3] = (glow * 255).ravel()
        under = glow.ravel()[self.at] * (1 - alpha)                       # the glow shows through the smooth edge
        whole = alpha + under
        rgb = (rgb * alpha[:, None] + tint * under[:, None]) / np.maximum(whole, .02)[:, None]
        out[self.at, :3] = np.clip(rgb, 0, 1) * 255
        out[self.at, 3] = np.clip(whole, 0, 1) * 255
        return Image.fromarray(out.reshape(self.size, self.size, 4), "RGBA")
