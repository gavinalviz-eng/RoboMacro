"""Cogmowers: where they stand in rounds 10 and 20, finding them on the screen, and keeping beside one.

Round 10 wants ten of them, round 20 twenty, and those don't come to you: they wait in groups, and a group stays in its field
(bee-swarm-simulator.fandom.com/wiki/Cogmower, read 2027-01-01). They come before the pollen: "Kill all ten before you think
about pollen", and two hits can kill you (cixgaming.com's blue hive guide). A Cogmower doesn't aim; it goes straight on until
the field's edge and only hurts in front of it, so a few tiles beside or behind one is safe and the bees attack it from there."""
import math
import time

import numpy as np

from .mechs import _spread

# One group in one field of each of these: (how many, the fields)
GROUPS = ((4, ("Clover", "Bamboo", "Pineapple")), (3, ("Strawberry", "Dandelion", "Sunflower")), (3, ("Cactus", "Pumpkin", "Pine Tree")))
LATE = 5, tuple(f for _, fs in GROUPS for f in fs) + ("Rose",)  # round 20: five each in four of these
ROUNDS = (10, 20)
UNSEEN = 9.0  # seconds without one in sight and without a kill: none (left) in this field
SCOUT = 2.0  # seconds a look around takes
BESIDE, CLOSER = 5.5, 4.0  # tiles from its middle: near enough for the bees to go for it, out of reach of its teeth
BEHIND = 3.0  # tiles behind you that the camera still shows well
SLOW = 25.0  # seconds without a kill: CLOSER then, in case the bees don't reach it from there
AWAY = 4.0    # never nearer than this to any of them


def goal(todo, rnd):
    """The place in todo of "Defeat 10 Cogmowers" while it isn't done, in a round where they have to be looked for; or None."""
    return next((i for i, o in enumerate(todo) if rnd in ROUNDS and o["kind"] == "kill" and "cogmow" in o["text"].lower()
                 and o.get("done", 0) < 1), None)


def tour(here, groups, trip, last=None):
    """The field to look in first so that finding every group, and then getting to `last`, takes the least time on average: each
    group is as likely in any of its fields that are left, and the other ones needn't be looked at once it's found."""
    seen = {}

    def rest(at, left):
        """(average seconds from here on, the next field)"""
        if not left:
            return (trip(at, last) if last and at != last else 0.0), None
        if (at, left) not in seen:
            seen[at, left] = min((group(at, fs, left - {fs}) for fs in left), key=lambda x: x[0])
        return seen[at, left]

    def group(at, fs, left):
        out = []
        for f in sorted(fs):
            others = tuple(x for x in fs if x != f)
            go_on = group(f, others, left)[0] if others else 0.0
            out.append((trip(at, f) + SCOUT * bool(others) + (rest(f, left)[0] + len(others) * go_on) / len(fs), f))
        return min(out)
    return rest(here, frozenset(tuple(fs) for _, fs in groups if fs))[1]


class Hunt:
    """One round's search: which field next, and when it's done with one."""
    def __init__(self, rnd, usable=lambda f: True):
        self.slow = False  # no kill for a while
        self.farm = True  # pollen the quest wants grows in this field
        self.groups = [[n, [f for f in fs if usable(f)]] for n, fs in GROUPS] if rnd == 10 else [[LATE[0], [f]] for f in LATE[1] if usable(f)]
        self.left = [[n, list(fs)] for n, fs in self.groups]
        self.at, self.was, self.start, self.seen, self.came, self.again = None, None, 0, 0.0, 0.0, 0

    def field(self, todo, place, trip, last=None, now=None):
        """The field to be in now. trip(a, b): seconds from one to the other, a = None: from where
        you are. last: the field the pollen is for afterwards. None: looked everywhere twice."""
        now = time.time() if now is None else now
        o = todo[place]
        total = o["amount"] or 10
        kills = o.get("done", 0) * total
        if self.at:
            n = next((n for n, fs in self.left if self.at in fs), 0)
            if n and kills - self.start >= n - 0.3:
                self._group_done()
            else:
                return self.at
        for _ in range(2):
            options = [(fs, f) for _, fs in self.left for f in fs]
            if options:
                break
            if self.again:
                return None
            self.again, self.left = 1, [[n, list(fs)] for n, fs in self.groups]
        self.at = tour(self.was, self.left, trip, last) if len(self.left) <= 3 else min(options, key=lambda p: trip(self.was, p[1]))[1]
        self.slow = False
        self.start, self.came, self.seen = kills, 0.0, 0.0
        return self.at

    def _group_done(self):
        self.left = [[n, fs] for n, fs in self.left if self.at not in fs]
        self.was, self.at = self.at, None

    def arrived(self, now=None):
        self.came = time.time() if now is None else now

    def saw(self, now=None):
        self.seen = time.time() if now is None else now

    def empty(self):
        """None here (any more): another field."""
        for g in self.left:
            if self.at in g[1]:
                g[1].remove(self.at)
        self.left = [g for g in self.left if g[1]]
        self.was, self.at = self.at, None

    def nobody(self, grew, now=None):
        """Time to go on? grew: when the goal last went up."""
        now = time.time() if now is None else now
        return bool(self.at and self.came and now - max(self.came, self.seen, grew) > UNSEEN)


def find(img):
    """[(x, y)] of the Cogmowers in a picture (the middle of each): big pure red teeth around a steel-grey dome. Flowers are a
    darker red, without steel beside them; a Mechsquito's eyes are far smaller."""
    s = max(1, round(img.shape[0] / 400))
    a = img[::s, ::s, :3].astype(np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    red = (r > 222) & (g < 62) & (b < 62)
    if red.sum() < 12:
        return []
    steel = (a.max(-1) - a.min(-1) < 62) & (a.min(-1) > 78) & (b > g - 8) & (b > r - 30)  # body and dome: pale, never greenish
    u = max(3, round(a.shape[0] * 0.028))  # about half a tooth's place beside the next
    ys, xs = np.nonzero(red & _spread(steel, max(2, u // 2)))
    left, out = np.ones(len(ys), bool), []
    while left.any():
        i = int(np.argmax(left))
        near = np.zeros(len(ys), bool)
        near[i], grow = True, True
        while grow:  # teeth of one Cogmower lie side by side
            cx0, cx1, cy0, cy1 = xs[near].min() - 2 * u, xs[near].max() + 2 * u, ys[near].min() - 2 * u, ys[near].max() + 2 * u
            new = left & (xs >= cx0) & (xs <= cx1) & (ys >= cy0) & (ys <= cy1)
            grow, near = new.sum() > near.sum(), new | near
        left &= ~near
        x0, x1, y0, y1 = int(xs[near].min()), int(xs[near].max()) + 1, int(ys[near].min()), int(ys[near].max()) + 1
        w, h = x1 - x0, y1 - y0
        k = a.shape[0] / 450
        # (measured on pictures of three Cogmowers, and of the ten fields without any: 110+ red and 0.27+ steel against 60 and 0.10)
        if near.sum() >= 80 * k * k and max(w, h) >= 28 * k and steel[y0:y1, x0:x1].mean() >= 0.2:
            out.append((float(np.median(xs[near])) * s, float(np.median(ys[near])) * s))
    return out


class Chaser:
    """Knows where the Cogmowers are and which way they go, and says where to stand so that the bees attack one."""

    def __init__(self, hunt, room=(6.0, 6.0)):
        self.goal, self.been = None, []  # where it's going, and the last spots it farmed
        self.hunt, self.room, self.known = hunt, room, []  # known: [x, y, when, speed x, speed y], tiles in the world of your steps

    def look(self, img, me, t, down):
        h, w = img.shape[:2]
        for x, y in find(img):
            at = down(x, y, w, h, 2.0)
            if at and math.hypot(*at) < 26:
                self._add(me[0] + at[0], me[1] + at[1], t)
        self.known = [k for k in self.known if t - k[2] < 2.0]
        if self.known and self.hunt:
            self.hunt.saw()

    def _add(self, x, y, t):
        old = min((k for k in self.known if math.dist(k[:2], (x, y)) < 3.5), key=lambda k: math.dist(k[:2], (x, y)), default=None)
        if not old:
            self.known.append([x, y, t, 0.0, 0.0])
            return
        dt = t - old[2]
        if dt > 0.05:
            for i, v in ((3, (x - old[0]) / dt), (4, (y - old[1]) / dt)):
                old[i] += (max(-8.0, min(8.0, v)) - old[i]) * 0.4  # (each sight is off a little: smoothed)
            old[:3] = x, y, t

    def _now(self, now):
        """[(x, y, speed x, speed y)] where they should be by now."""
        return [(x + vx * (now - t), y + vy * (now - t), vx, vy) for x, y, t, vx, vy in self.known]

    def spot(self, me, home, now=None):
        """Where to go now: round the nearest one, clear of them all and never in front of one. With pollen to get here each spot is
        a few steps on from the last ones, so that it goes on farming. None: none in sight."""
        if not self.known:
            return None
        mobs = self._now(time.time() if now is None else now)
        mx, my = min(mobs, key=lambda m: math.dist(m[:2], me))[:2]
        close = self.hunt is not None and self.hunt.slow
        beside, away = (CLOSER, AWAY - 1) if close else (BESIDE, AWAY)
        farm = self.hunt is not None and self.hunt.farm
        if farm and self.goal and math.dist(self.goal, me) < 1.3:
            self.been = [*self.been, self.goal][-4:]

        def cost(p):
            c = math.dist(p, me)
            for x, y, vx, vy in mobs:
                v, d = math.hypot(vx, vy), math.dist(p, (x, y))
                c += 40 * max(0.0, away + 0.5 - d)
                if v > 0.4:
                    ahead, side = ((p[0] - x) * vx + (p[1] - y) * vy) / v, abs((p[1] - y) * vx - (p[0] - x) * vy) / v
                    c += 15 * (0 < ahead < 9 and side < 3)
                # (the way there doesn't lead through one)
                mid = (p[0] + me[0]) / 2, (p[1] + me[1]) / 2
                c += 20 * max(0.0, away - math.dist(mid, (x, y)))
            if my - p[1] > BEHIND:
                c += 12  # (it would be off the bottom of the screen there)
            return c + (sum(6 for b in self.been if math.dist(b, p) < 2.5) if farm else 0)
        ring = [(mx + beside * math.cos(a), my + beside * math.sin(a)) for a in (i * math.pi / 8 for i in range(16))]
        ring = [tuple(max(c - r, min(c + r, q)) for q, c, r in zip(p, home, self.room)) for p in ring]
        self.goal = min(ring, key=cost)
        return self.goal

    def danger(self, me, now=None):
        """The key to step aside with when one is coming at you or too near, or None."""
        for x, y, vx, vy in self._now(time.time() if now is None else now):
            v, dx, dy = math.hypot(vx, vy), me[0] - x, me[1] - y
            px = py = 0.0
            if v >= 0.4:
                ahead, side = (dx * vx + dy * vy) / v, (dx * -vy + dy * vx) / v
                if 0 < ahead < 3.0 + v * 1.2 and abs(side) < 2.6:
                    px, py = (-vy / v, vx / v) if side >= 0 else (vy / v, -vx / v)
            if not (px or py) and math.hypot(dx, dy) < 2.9:
                px, py = dx or 0.1, dy
            if px or py:
                return ("d" if px > 0 else "a") if abs(px) > abs(py) else ("s" if py > 0 else "w")
        return None
