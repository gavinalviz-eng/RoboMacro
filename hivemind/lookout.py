"""Looks around beside the gathering of a Robo Bear round: steps aside before a Mechsquito shoots (mechs.py) and goes for the
tokens (seek.py). It watches in a thread of its own; Game.gather asks wants() in every step of a leg, and lets act() walk."""
import math
import threading
import time

from . import mechs, mowers, seek
from .game import CAM_LAG, ground

EVERY = 0.12  # seconds between two looks


def legs(dx, dy):
    """[(tiles, keys)] to a spot: the slant first, then straight."""
    both, rest = min(abs(dx), abs(dy)), abs(abs(dx) - abs(dy))
    x, y = "d" if dx > 0 else "a", "s" if dy > 0 else "w"
    return [(n, k) for n, k in ((both * 2 ** 0.5, [x, y]), (rest, [x if abs(dx) > abs(dy) else y])) if n >= 0.3]


class Lookout:
    def __init__(self, g, ctl, hive="Blue", room=(6.0, 6.0), dodge=True, model=None, hunt=None):
        self.g, self.ctl, self.model, self.on = g, ctl, model, False
        self.dodger = mechs.Dodger(room) if dodge else None
        self.seeker = seek.Seeker(hive, room) if model else None
        self.chaser = mowers.Chaser(hunt, room) if hunt or dodge else None  # (without a hunt: only keeps out of their way)
        self.home, self.quiet = g._where(), 0.0

    def start(self):
        self.on = True  # (also with nothing to dodge or fetch: the drift correction looks through it)
        threading.Thread(target=self._watch, daemon=True).start()
        return self

    def stop(self):
        self.on = False

    def _watch(self):
        while self.on:
            t = time.time()
            try:
                self.look()
            except Exception:  # (Roblox minimized, or its window just moved: look again)
                time.sleep(0.3)
            time.sleep(max(0.02, EVERY - (time.time() - t)))

    def look(self):
        g = self.g
        me, t = g._where(CAM_LAG), time.time()
        img = g.shot(0, 0, g.w, g.h)
        if getattr(g, "steady", None):
            g.steady.look(img, me, t)
        down = (lambda x, y, w, h, *_: ground(x, y, w, h)) if g.tilted else mechs.flat  # (Pine Tree is gathered looking down)
        if self.dodger:
            self.dodger.look(img, me, t, down)
        if self.chaser:
            self.chaser.look(img, me, t, down)
        if self.seeker:
            self.seeker.look(self.model(img), me, g.w, g.h, t, down)

    def begin(self):
        """You're in the middle of the field now, where a loop starts."""
        self.home = self.g._where()
        if self.dodger:
            self.dodger.off = [0.0, 0.0]

    def _pos(self, me):
        return me[0] - self.home[0], me[1] - self.home[1]

    def wants(self, keys):
        """Something to do right now? Asked many times a second while a leg is walked."""
        me = self.g._where()
        if self.chaser and self.chaser.known and (self.chaser.hunt or self.chaser.danger(me)):
            return True
        return bool(self.dodger and self.dodger.step(keys, self._pos(me), me)
                    or self.seeker and time.time() > self.quiet and self.seeker.best(me, self._pos(me)))

    def act(self, keys):
        """Step aside, go along with a Cogmower, or fetch tokens. The leg goes on afterwards."""
        if self.chaser and self.chaser.known:
            if self.chaser.hunt:
                self._chase()
                return
            k = self.chaser.danger(self.g._where())
            if k:
                if self.dodger:
                    self.dodger.did(k, 2.6, count=False)
                self.g.walk(2.6, [k])
                return
        if self._aside(keys) or not self.seeker or time.time() <= self.quiet:
            return
        g, start, t0 = self.g, self.g._where(), time.time()
        while time.time() - t0 < 8 and not g._bag_full:
            me = g._where()
            best = self.seeker.best(me, self._pos(me))
            if not best:
                break
            self._fetch(*best[1:])
        me = g._where()
        for n, k in legs(start[0] - me[0], start[1] - me[1]):  # back into the pattern
            g.walk(n, k)
        self.quiet = time.time() + 0.5

    def _chase(self):
        """Farm round the Cogmowers, out of their reach, until none is in sight (watch ends it when the goal or the group is done)."""
        g, start = self.g, self.g._where()
        while self.chaser.known:
            g.bag_sample()
            me = g._where()
            k = self.chaser.danger(me)
            if k:
                g.walk(2.6, [k])
                continue
            if self._aside([]):
                continue
            to = self.chaser.spot(me, self.home)
            way = legs(to[0] - me[0], to[1] - me[1]) if to and math.dist(to, me) > 1.3 else []
            if way:
                g.walk(min(way[0][0], 2.5), way[0][1])  # (short: it may have turned round)
            else:
                self.ctl.sleep(0.1)
        me = g._where()
        for n, k in legs(start[0] - me[0], start[1] - me[1]):
            g.walk(n, k)

    def _aside(self, keys):
        me = self.g._where()
        k = self.dodger and self.dodger.step(keys, self._pos(me), me)
        if not k:
            return False
        self.dodger.did(k, mechs.STEP)
        self.g.walk(mechs.STEP, [k])
        return True

    def _fetch(self, x, y, stay, kind):
        g, t0 = self.g, time.time()
        got = False
        while time.time() - t0 < seek.LONGEST:
            me = g._where()
            now = [k for k in list(self.seeker.known) if k[0] == kind and math.dist(k[1:3], (x, y)) < 2.5]
            if now:
                x, y = min(now, key=lambda k: math.dist(k[1:3], (x, y)))[1:3]
            if math.dist(me, (x, y)) <= seek.REACH:
                got = True
                self.ctl.sleep(stay)
                break
            if not now and time.time() - t0 > 1.0:  # somebody took it, or it's gone
                break
            if self._aside([]):
                continue
            n, k = legs(x - me[0], y - me[1])[0]
            g.walk(min(n, 3), k)
        self.seeker.taken(x, y, got)

    def back(self):
        """The loop is done: what the steps aside left over is walked back."""
        me = self.g._where()
        gone = self._pos(me)
        if self.dodger and math.hypot(*self.dodger.off) >= 1 and math.hypot(*gone) >= 1:
            for n, k in legs(-gone[0], -gone[1]):
                self.g.walk(min(n, 8), k)

    def said(self):
        out = []
        if self.dodger and self.dodger.count:
            out.append(f"stepped aside from Mechsquitos {self.dodger.count} times")
        if self.seeker and self.seeker.got:
            out.append(f"went for {self.seeker.got} tokens")
        return ", ".join(out)
