"""Staying on the pattern while gathering: Natro Macro's and Diamond Bee Macro's drift corrections in one.

- natro(): how Natro Macro 1.2.0 finds a Supreme Saturator (nm_LocateSprinkler, Natro Team, GPL-3.0): cyan body with a yellow cap.
- Steady: from Diamond Bee Macro 1.1 (GPL-3.0). Once a second, while you walk, the sprinkler's place on the screen puts right where
  the steps say you are, by half the error (so one bad look can't throw it), and the next legs make up for it. And a small
  picture of the pattern's middle tells how far off you are when the sprinkler is hidden or isn't a Supreme one (laid flat on the ground first).
Changed for Robo Macro on 2027-01-02: put together, and done with numpy."""
import functools
import math
import time

import numpy as np

CYAN, CAP = np.array([0x12, 0xD6, 0xF5]), 5
EVERY = 1.0    # seconds between looks for the sprinkler while walking
MOST = 6.25    # tiles: a bigger error is somebody else's sprinkler
AGAIN = 20.0   # seconds between two pictures of the middle when the last one said you were in it (else every lap)
SETTLE = 0.35  # seconds to stand still before a picture
FRESH = 15.0   # seconds the count is trusted after the sprinkler was last seen
X, Y, S, REACH = (-13, 13), (-13, 4), 4, 8  # tiles right and down that the picture covers, samples per tile, furthest shift tried
GOOD, CLEAR = 0.3, 0.1  # this much alike (1: identical), and so much more than anywhere else, is the same place


def natro(img):
    """[(x, y)] of the Supreme Saturators in a picture."""
    h, w = img.shape[:2]
    rows = img[::5, :, :3].astype(np.int16)
    on = (np.abs(rows - CYAN) <= 38).all(-1)
    four = on[:, :-3] & on[:, 1:-2] & on[:, 2:-1] & on[:, 3:]
    groups = []  # [left, right, top, bottom, hits]
    for r in np.nonzero(four.any(1))[0]:
        row, start = int(r) * 5, 0
        for col in np.nonzero(four[r])[0].tolist():
            if col < start:
                continue
            start, new = col + 6, [col, col + 3, row, row, 1]
            for i in range(len(groups) - 1, -1, -1):
                o = groups[i]
                if row - o[3] > 15:
                    break
                if col > o[1] + 12 or col + 3 < o[0] - 12:
                    continue
                new = [min(new[0], o[0]), max(new[1], o[1]), min(new[2], o[2]), row, new[4] + o[4]]
                del groups[i]
            groups.append(new)
            if len(groups) > 400:  # (the sky or a wall: nothing to find here)
                return []
    out = []
    for left, right, top, bottom, hits in groups:
        bw, bh = right - left + 1, bottom - top + 5
        if hits < 8 or bh < 15 or bw < 8 or bw > 2 * bh or bh > 4 * bw or hits * 120 < bw * bh:
            continue
        cx, reach, step = (left + right) // 2, max(5, bw // 3), max(2, bh // 16)
        cap = img[max(0, top - bh // 2):bottom + 1:step, max(0, cx - reach):min(w, cx + reach + 1):step, :3].astype(np.int16)
        r, g, b = (cap[..., i] for i in range(3))
        if ((r >= 60) & (r - g <= 35) & (g - r <= 60) & (r - b >= 16) & (g - b >= 42)).sum() >= CAP:
            out.append((cx, (top + bottom) // 2))
    return out


@functools.lru_cache(4)
def _grid(w, h, side):
    """The window's pixel for every sample of the ground around you (mechs.flat the other way round), and which can be seen."""
    from .mechs import BACK, FOV, PITCH
    f, c, s = h / 2 / math.tan(math.radians(FOV / 2)), math.cos(PITCH), math.sin(PITCH)
    tx, ty = np.meshgrid(np.arange(*X, 1 / S), np.arange(*Y, 1 / S))
    ahead, high = BACK * c - 4 * ty, BACK * s + 1
    up = (ahead * s - high * c) / (high * s + ahead * c)
    k = high / (s - up * c)
    ix, iy = np.round(w / 2 + f * (4 * tx - side) / k).astype(int), np.round(h / 2 - f * up).astype(int)
    seen = (ix > w * 0.03) & (ix < w * 0.97) & (iy > h * 0.17) & (iy < h * 0.82)  # (the edges are the game's menus)
    seen &= ~((ix > w * 0.84) & (iy > h * 0.35))  # (the challenge's own)
    seen &= (np.abs(tx) > 1.5) | (np.abs(ty) > 2.5)  # yourself
    return np.clip(ix, 2, w - 3), np.clip(iy, 2, h - 3), seen


def picture(img):
    """The ground around you as from straight above, in two layers: how bright and how red or blue. None: nothing to see."""
    from . import mechs
    h, w = img.shape[:2]
    x, y, seen = _grid(w, h, mechs.SIDE)
    a = sum(img[y + j, x + i, :3].astype(np.float32) for i in (-2, 0, 2) for j in (-2, 0, 2)) / 9
    p = np.stack([a @ np.array([.25, .625, .125], np.float32), (a[..., 0] - a[..., 2]) / 2])
    return (p, seen) if p[:, seen].std(1).max() >= 3 else None


def compare(shot, ref):
    """(likeness, right, down): how many tiles away from `ref` `shot` was taken. Likeness 0: it can't tell."""
    if shot is None or ref is None:
        return 0.0, 0.0, 0.0
    n = int(REACH * S)
    size = [v + n + 1 for v in shot[1].shape]
    ft = lambda a: np.fft.rfft2(a, size)
    m1, m2 = ft(shot[1].astype(float)).conj(), ft(ref[1].astype(float))
    both = lambda a, b: np.fft.irfft2(a * b, size)
    many = np.maximum(both(m1, m2), 1)
    like = 0
    for one, two in zip(shot[0], ref[0]):
        one, two = (np.where(seen, a - a[seen].mean(), 0) for a, seen in ((one, shot[1]), (two, ref[1])))
        f1, f2 = ft(one).conj(), ft(two)
        s1, s2 = both(f1, m2), both(m1, f2)
        v1 = both(ft(one ** 2).conj(), m2) - s1 ** 2 / many
        v2 = both(m1, ft(two ** 2)) - s2 ** 2 / many
        like = like + (both(f1, f2) - s1 * s2 / many) / np.sqrt(np.maximum(v1, many) * np.maximum(v2, many)) / 2
    at = np.arange(-n, n + 1)
    like = np.where(many > 0.35 * ref[1].sum(), like, 0)[np.ix_(at, at)]
    y, x = np.unravel_index(like.argmax(), like.shape)
    best = float(like[y, x])
    yy, xx = np.ogrid[:2 * n + 1, :2 * n + 1]
    # Flowers stand in rows, so every whole tile fits a little: the right spot has to stand out
    other = float(like[(abs(yy - y) > S * 0.6) | (abs(xx - x) > S * 0.6)].max())
    return (best if best - other >= CLEAR else 0.0), at[x] / S, at[y] / S


class Steady:
    """One gather's drift correction. Places are tiles right and down, in the steps' own count (Game._where)."""

    def __init__(self, g, supreme):
        self.g, self.supreme = g, supreme
        self.spr = g._where()        # where the sprinkler stands
        self.seen = None             # where it was just seen, for settle()
        self.sure = self.next = 0.0  # when it was last seen; when to look again
        self.owed = [0.0, 0.0]       # what the next legs have to make up for
        self.fixes, self.most = 0, 0.0
        self.mid, self.mid_at, self.pic_at = None, (0.0, 0.0), 0.0

    def down(self, x, y):
        from . import game, mechs
        g = self.g
        return (game.ground if getattr(g, "tilted", 0) else mechs.flat)(x, y, g.w, g.h)

    def rel(self, p):
        """The sprinkler's place on the screen -> tiles from you. In the middle of the screen: you stand on it (as Natro has it)."""
        a, zero = self.down(*p), self.down(self.g.w / 2, self.g.h / 2)
        return a and (a[0] - zero[0], a[1] - zero[1])

    def pick(self, spots, me=None):
        """Yours among the sprinklers on the screen: the one nearest to where the steps say it is. None: not there."""
        me, best = me or self.g._where(), None
        for p in spots:
            r = self.rel(p)
            off = math.dist((me[0] + r[0], me[1] + r[1]), self.spr) if r else 99
            if off < MOST and (best is None or off < best[0]):
                best = off, p, (me[0] + r[0], me[1] + r[1])
        return best and best[1:]

    def look(self, img, me, t):
        """(The lookout's thread.) Where is it now? me: where you were when the picture was taken."""
        if not self.supreme or t < self.next:
            return
        self.next = t + EVERY
        got = self.pick(self.g.saturators(img), me)
        if got:
            self.seen, self.sure = got[1], t

    def settle(self):
        """Between two legs: put the count right by half the error."""
        seen, self.seen = self.seen, None
        if seen:
            self.shift((seen[0] - self.spr[0]) / 2, (seen[1] - self.spr[1]) / 2)

    def shift(self, x, y):
        from .game import world
        g = self.g
        self.spr = self.spr[0] + x, self.spr[1] + y
        self.owed = [self.owed[0] + x, self.owed[1] + y]
        look = getattr(g, "lookout", None)
        if look:
            look.home = look.home[0] + x, look.home[1] + y
        if getattr(g, "at", None):
            dx, dz = world(-x, -y, g.yaw)
            g.at = g.at[0] + dx, g.at[1] + dz
        self.most = max(self.most, math.hypot(x, y) * 2)

    def leg(self, tiles, keys):
        """A leg's length, with what drifting took off or added along it made up for."""
        from .game import DIRS
        d = [DIRS[k] for k in keys if k in DIRS]
        n = math.hypot(sum(p[0] for p in d), sum(p[1] for p in d))
        if not n:
            return tiles
        x, y = sum(p[0] for p in d) / n, sum(p[1] for p in d) / n
        more = max(-0.6 * tiles, min(3.0, self.owed[0] * x + self.owed[1] * y))
        if abs(more) < 0.4:
            return tiles
        self.owed = [self.owed[0] - more * x, self.owed[1] - more * y]
        self.fixes += 1
        return tiles + more

    def centred(self, p):
        """You were walked back to the sprinkler, which is at p on the screen now."""
        me, r = self.g._where(), self.rel(p) or (0.0, 0.0)
        self.spr, self.seen, self.sure, self.owed = (me[0] + r[0], me[1] + r[1]), None, time.time(), [0.0, 0.0]

    def centre(self):
        """Keep a picture of the pattern's middle: you stand there now."""
        self.g.ctl.sleep(SETTLE)
        self.mid, self.mid_at, self.pic_at = picture(self.g.shot(0, 0, self.g.w, self.g.h)), (0.0, 0.0), 0.0

    def off_middle(self):
        """(right, down) tiles you are off the middle, by its picture; None when it can't tell or isn't due."""
        g = self.g
        if self.mid is None or getattr(g, "tilted", 0) or time.time() < self.pic_at:
            return None
        g.ctl.sleep(SETTLE)
        shot = picture(g.shot(0, 0, g.w, g.h))
        score, x, y = compare(shot, self.mid)
        if score < GOOD:
            return None
        off = x + self.mid_at[0], y + self.mid_at[1]
        off = float(off[0]), float(off[1])
        if math.hypot(*off) < 0.7:
            self.pic_at = time.time() + AGAIN
        if score > 0.6 and math.hypot(*off) < 0.4:
            self.mid, self.mid_at = shot, off  # follow slow changes of light
        return off

    def lap(self):
        """A lap is done and the sprinkler isn't in sight: back to the middle by its picture, else by the count that was put right
        on the way. Returns how, or None."""
        g, me = self.g, self.g._where()
        off, how = self.off_middle(), "the picture of the middle"
        if off is None and self.supreme and time.time() - self.sure < FRESH:
            off, how = (me[0] - self.spr[0], me[1] - self.spr[1]), "where the sprinkler was last seen"
        if off is None or math.hypot(*off) > 10:
            return None
        from .lookout import legs
        for n, k in legs(-off[0], -off[1]) if math.hypot(*off) >= 0.5 else ():
            g.walk(n, k)
        self.spr, self.owed, self.seen = g._where(), [0.0, 0.0], None
        from . import chain
        chain.pin(g)
        return how, math.hypot(*off)
