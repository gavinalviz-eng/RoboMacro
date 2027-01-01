"""Mechsquitos: finding them on the screen, telling when one takes aim, and which way to step so that its shot misses.

A Mechsquito flies about, then hangs still for a few seconds while it aims, then shoots at the spot where you are at that
moment (bee-swarm-simulator.fandom.com/wiki/Mechsquito, read 2026-12-30; a Mega Mechsquito fires six of them). So walking
across its line of fire is enough. Walking along the line, or standing, isn't: then a step to the side is due.
Positions are tiles right and down of your feet, seen by the camera as a reset leaves it (not the look-down one)."""
import math
import time
from collections import deque

import numpy as np

from .game import DIRS

PITCH, BACK, FOV = 0.52, 28, 70  # the camera: tilted down (radians), studs behind you, degrees of view (as in meteor.py)
SIDE = LOCK_SIDE = 1.75    # studs that shift-lock moves the camera to your right
NEAR = 24      # tiles: farther ones aren't minded
STILL = 0.5    # seconds a Mechsquito has to hang still to count as aiming
WOBBLE = 1.6   # tiles it may seem to move meanwhile (your own walking is taken out, but not perfectly)
STEP = 3.5     # tiles to the side
REST = 1.0     # seconds between two such steps


def flat(sx, sy, w, h, below=1.0):
    """Screen point -> (tiles right, tiles down) from you, for something `below` studs under your head. None: too near the
    horizon to tell."""
    f = h / 2 / math.tan(math.radians(FOV / 2))
    up, right = (h / 2 - sy) / f, (sx - w / 2) / f
    ahead, drop = math.cos(PITCH) + up * math.sin(PITCH), math.sin(PITCH) - up * math.cos(PITCH)
    if drop < 0.12:
        return None
    k = (BACK * math.sin(PITCH) + below) / drop  # from the camera's eye down to that height
    return (k * right + SIDE) / 4, (BACK * math.cos(PITCH) - k * ahead) / 4


def _spread(m, n):
    """The mask, grown by n cells to every side."""
    t = np.pad(m, n + 1).astype(np.int32).cumsum(0).cumsum(1)
    k = 2 * n + 1
    return (t[k:, k:] - t[:-k, k:] - t[k:, :-k] + t[:-k, :-k])[:m.shape[0], :m.shape[1]] > 0


def find(img):
    """[(x, y)] of the Mechsquitos in a picture: pure red eyes on a dark body with a lime-green gear."""
    s = max(1, round(img.shape[0] / 500))
    a = img[::s, ::s, :3].astype(np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    red = (r > 215) & (g < 45) & (b < 45)
    if red.sum() < 4:
        return []
    lime = (r > 85) & (r < 160) & (g > 225) & (b < 100) & (g - r > 85)
    dark = a.max(-1) < 85
    n = max(8, round(a.shape[0] * 0.07))
    red &= _spread(lime, n) & _spread(dark, max(2, n // 5))
    ys, xs = np.nonzero(red)
    out, left = [], np.ones(len(ys), bool)
    while left.any():  # one Mechsquito's two eyes lie close together
        i = int(np.argmax(left))
        near = left & (np.hypot(xs - xs[i], ys - ys[i]) < n)
        x, y = float(xs[near].mean()), float(ys[near].mean())
        near |= left & (np.hypot(xs - x, ys - y) < n)
        left &= ~near
        x0, x1, y0, y1 = int(max(0, x - n)), int(x + n), int(max(0, y - n)), int(y + n)
        if near.sum() >= 4 and lime[y0:y1, x0:x1].sum() >= 6 and dark[y0:y1, x0:x1].sum() >= 6:
            out.append((float(xs[near].mean()) * s, float(ys[near].mean()) * s))
    return out


def heading(keys):
    """The keys' direction as a unit vector (right, down), (0, 0) for none."""
    x, y = (sum(DIRS[k][i] for k in keys or () if k in DIRS) for i in (0, 1))
    n = math.hypot(x, y)
    return (x / n, y / n) if n else (0.0, 0.0)


class Dodger:
    """Remembers where the Mechsquitos were and says when to step aside."""

    def __init__(self, room=(6.0, 6.0)):
        self.room = room  # tiles from the middle of the field you may step to: right-left, up-down
        self.seen, self.rest, self.count, self.off = deque(maxlen=12), 0.0, 0, [0.0, 0.0]

    def look(self, img, me, now=None, down=flat):
        """A new picture, taken while you stood at `me` (tiles, on any fixed grid)."""
        h, w = img.shape[:2]
        spots = [p for p in (down(x, y, w, h, -4) for x, y in find(img)) if p and math.hypot(*p) <= NEAR]  # (they fly a bit above you)
        self.seen.append((now or time.time(), [(p[0] + me[0], p[1] + me[1]) for p in spots]))

    def aiming(self, me, now=None):
        """[(right, down)] unit vectors to the Mechsquitos that hang still."""
        now, out = now or time.time(), []
        looks = [x for x in self.seen if now - x[0] <= STILL + 0.35]
        if len(looks) < 3 or now - looks[-1][0] > 0.4 or looks[-1][0] - looks[0][0] < STILL:
            return []
        for p in looks[-1][1]:
            near = [min((math.dist(p, q) for q in spots), default=99) for _, spots in looks[:-1]]
            if sum(d <= WOBBLE for d in near) >= len(near) - 1:  # (one look may miss it: a bee in front)
                d = math.dist(p, me)
                if d > 1:
                    out.append(((p[0] - me[0]) / d, (p[1] - me[1]) / d))
        return out

    def step(self, keys, pos, me, now=None):
        """The key to step to the side with, or None. keys = what you walk with now, pos = tiles from the field's middle."""
        now = now or time.time()
        if now < self.rest:
            return None
        way = heading(keys)
        cross = lambda a, b: abs(a[0] * b[1] - a[1] * b[0])
        shots = [u for u in self.aiming(me, now) if cross(way, u) < 0.6]  # 0.6: 37 degrees across the line is enough
        if not shots:
            return None
        at = pos or (0.0, 0.0)

        def worth(k):
            x, y = DIRS[k][0] * STEP, DIRS[k][1] * STEP
            inside = abs(at[0] + x) <= max(self.room[0], abs(at[0])) and abs(at[1] + y) <= max(self.room[1], abs(at[1]))
            back = math.hypot(*self.off) - math.hypot(self.off[0] + x, self.off[1] + y)  # makes up for the last one
            return inside, min(cross(DIRS[k], u) for u in shots) > 0.6, sum(cross(DIRS[k], u) for u in shots) + 0.1 * back
        k = max(DIRS, key=worth)
        return k if worth(k)[0] else None

    def did(self, key, tiles, now=None, count=True):
        self.off[0] += DIRS[key][0] * tiles
        self.off[1] += DIRS[key][1] * tiles
        self.rest, self.count = (now or time.time()) + REST, self.count + count
