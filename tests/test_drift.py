"""Staying on the pattern: a drawn field in the game's perspective, where steps to one side come out short."""
import functools
import math
import random
import types

import numpy as np
import pytest

from tests import fakes

fakes.install()
from hivemind import chain, drift, game, lookout, mechs, rbc, win  # noqa: E402
from tests.test_challenge import walker  # noqa: E402,F401

W, H = 1920, 1009


@functools.lru_cache(1)
def _ground():
    """Every 2nd pixel's tiles right and down from you (mechs.flat), NaN above the horizon."""
    f = H / 2 / math.tan(math.radians(mechs.FOV / 2))
    sy, sx = np.mgrid[:H:2, :W:2].astype(np.float32)
    up, right = (H / 2 - sy) / f, (sx - W / 2) / f
    ahead, drop = math.cos(mechs.PITCH) + up * math.sin(mechs.PITCH), math.sin(mechs.PITCH) - up * math.cos(mechs.PITCH)
    k = np.where(drop > 0.12, (mechs.BACK * math.sin(mechs.PITCH) + 1) / np.maximum(drop, 0.12), np.nan)
    return (k * right + mechs.SIDE) / 4, (mechs.BACK * math.cos(mechs.PITCH) - k * ahead) / 4


PETALS = np.array([[235, 235, 230], [225, 40, 40], [40, 80, 230], [235, 235, 230]], np.uint8)
KINDS = np.random.default_rng(5).integers(0, 4, (200, 200))


def on_screen(r, d):
    gx, gy = _ground()
    off = np.nan_to_num((gx - r) ** 2 + (gy - d) ** 2, nan=1e9)
    y, x = np.unravel_index(off.argmin(), off.shape)
    return 2 * int(x), 2 * int(y)


def sprinkler(img, x, y):
    """As in a photo of the game: a cyan body, a yellow cap on top."""
    img[y - 25:y + 45, x - 18:x + 20] = (12, 214, 246)
    img[y - 50:y - 18, x - 12:x + 12] = (225, 205, 30)


def scene(me, sprinklers=(), light=1.0, seed=0):
    gx, gy = _ground()
    wx, wy = np.nan_to_num(gx + me[0]), np.nan_to_num(gy + me[1])
    cx, cy = np.floor(wx).astype(int), np.floor(wy).astype(int)
    img = np.empty(gx.shape + (3,), np.uint8)
    img[:] = (50, 140, 55)
    flower = (np.abs(wx - cx - 0.5) + np.abs(wy - cy - 0.5)) < 0.33
    img[flower] = PETALS[KINDS[cy[flower] % 200, cx[flower] % 200]]
    img[np.isnan(gx)] = (120, 30, 30)
    img = np.clip(img * light, 0, 255).astype(np.uint8).repeat(2, 0).repeat(2, 1)[:H, :W].copy()
    rnd = random.Random(seed)
    for _ in range(14):  # bees and bubbles
        x, y = rnd.randrange(300, 1600), rnd.randrange(250, 800)
        img[y:y + 30, x:x + 30] = rnd.choice([(30, 30, 30), (240, 200, 40), (120, 200, 220)])
    img[H // 2 - 60:H // 2 + 70, W // 2 - 70:W // 2 - 30] = (90, 60, 40)  # you
    for s in sprinklers:
        sprinkler(img, *on_screen(s[0] - me[0], s[1] - me[1]))
    return img


@pytest.fixture
def field(walker, monkeypatch):  # noqa: F811
    """The real walking and gathering code in that field. F.me: where you really are, in tiles."""
    g, ctl, clock = walker
    monkeypatch.setattr(drift, "time", clock)
    monkeypatch.setattr(mechs, "SIDE", mechs.LOCK_SIDE)
    _ground.cache_clear()
    chain.arrive(g, "field:Sunflower")
    g.yaw, g.w, g.h, g.x, g.y, g.tilted = 0, W, H, 0, 0, 0
    g.offset = lambda: 0
    F = types.SimpleNamespace(g=g, ctl=ctl, clock=clock, me=[0.0, 0.0], sprinklers=[(0.0, 0.0)], short=0.85, light=1.0, far=[], n=0)
    count = g._count

    def both(tiles=None):
        before = g.at
        count(tiles)
        if g.at and before:
            r, d = chain.seen_at(g.at, before, g.yaw)
            F.me[0] += r * (F.short if r > 0 else 1)
            F.me[1] += d
    g._count = win.moving = both

    def shot(x, y, w, h):
        g._count()
        F.n += 1
        return scene(F.me, F.sprinklers, F.light, F.n)[y:y + h, x:x + w]
    g.shot = shot
    return F


def test_natros_finder_knows_a_sprinkler_from_other_cyan():
    img = scene((0, 0), [(3, -2)])
    (x, y), = drift.natro(img)
    a = on_screen(3, -2)
    assert abs(x - a[0]) < 25 and abs(y - a[1]) < 25
    img = scene((0, 0))
    img[300:380, 700:740] = (12, 214, 246)  # no cap
    img[300:304, 900:1200] = (12, 214, 246)  # a ring's edge
    assert not drift.natro(img)
    img[:400] = (12, 214, 246)
    assert not drift.natro(img)


@pytest.mark.parametrize("me", [(0, 0), (1.5, 0), (-2, 1), (0, -2), (3, 2), (-3.5, -1.5)])
@pytest.mark.parametrize("light", [1.0, 0.6])
def test_the_picture_of_the_middle_says_how_far_off_you_are(field, me, light):
    F = field
    F.sprinklers, F.me = [], [0.0, 0.0]
    s = drift.Steady(F.g, False)
    s.centre()
    F.me, F.light = list(me), light
    F.clock.t += 60
    off = s.off_middle()
    print(me, off)
    print(drift.compare(drift.picture(F.g.shot(0, 0, W, H)), s.mid))
    assert off and math.dist(off, me) < 0.5 + 0.2 * math.hypot(*me)


def test_another_field_is_not_the_middle(field):
    F = field
    s = drift.Steady(F.g, False)
    s.centre()
    F.me = [60.0, 40.0]
    F.clock.t += 60
    assert s.off_middle() is None


def laps(F, n, supreme=True, steady=True):
    """What gather() does, lap after lap. Returns the furthest you were off the pattern, and off the count, in tiles."""
    g, far, wrong = F.g, 0.0, 0.0
    g.steady = s = drift.Steady(g, supreme) if steady else None
    g.lookout = L = lookout.Lookout(g, F.ctl, dodge=False)
    g.spr = (g.at, g.place, True)
    start = g.at
    if s:
        s.centre()
    for _ in range(n):
        plan = [0.0, 0.0]
        L.begin()
        for _, tiles, keys in rbc.zigzag("Sunflower"):
            for k in keys:
                plan = [p + tiles * d for p, d in zip(plan, game.DIRS[k])]
            left = tiles
            if s:
                s.settle()
                left = s.leg(left, keys)
            while left > 0.05:  # (the lookout's thread looks along)
                left -= g.walk(min(left, 2.0), keys) or 0
                if s:
                    s.look(g.shot(0, 0, W, H), g._where(), F.clock.t)
            g._count()
            far = max(far, math.dist(F.me, plan))
            wrong = max(wrong, math.dist(chain.seen_at(g.at, start, g.yaw), F.me))
        if s:
            g._drift_seen = False
            if supreme:
                g.drift_compensate()
            if not g._drift_seen:
                s.lap()
    g.steady = g.lookout = None
    return far, wrong


def test_drift_is_put_right_on_the_way(field):
    F = field
    off = laps(F, 6, steady=False)
    F.me = [0.0, 0.0]
    chain.arrive(F.g, "field:Sunflower")
    on = laps(F, 6)
    print("off the pattern, off the count; without:", off, "with:", on)
    assert off[0] > 6 and on[0] < 4 and on[1] < 4 and not win.held


@pytest.mark.parametrize("supreme", [True, False])
def test_without_a_sprinkler_in_sight_the_picture_does_it(field, supreme):
    F = field
    F.sprinklers = []
    far, _ = laps(F, 8, supreme)
    print(far, F.me)
    assert far < 6 and math.hypot(*F.me) < 4


def test_somebody_elses_sprinkler_is_left_alone(field):
    F = field
    F.sprinklers = [(0.0, 0.0), (9.0, 1.0)]
    far, _ = laps(F, 6)
    assert far < 4 and math.hypot(*F.me) < 2
    F.me, F.sprinklers = [0.0, 0.0], [(9.0, 1.0)]  # yours is hidden
    chain.arrive(F.g, "field:Sunflower")
    far, _ = laps(F, 6)
    assert far < 6 and math.hypot(*F.me) < 4


def test_one_bad_look_moves_it_little(field):
    F = field
    s = drift.Steady(F.g, True)
    at = F.g.at
    s.seen = (s.spr[0] + 4, s.spr[1])
    s.settle()
    assert s.owed == [2.0, 0.0] and math.dist(at, F.g.at) == pytest.approx(8)
    s.seen = (s.spr[0] - 2, s.spr[1])
    s.settle()
    assert s.leg(6, ["d"]) == pytest.approx(7) and s.leg(6, ["d"]) == 6 and s.leg(6, ["w"]) == 6
    s.pick([])


@pytest.mark.parametrize("kind", ["Supreme", "Diamond"])
def test_the_real_gathering_stays_in_the_middle(field, monkeypatch, kind):
    """Game.gather itself for three minutes."""
    F, t0 = field, field.clock.t
    g, ctl = F.g, F.ctl
    ctl.data["settings"]["sprinkler"] = kind
    F.sprinklers = [(0.0, 0.0)] if kind == "Supreme" else []
    slot = dict(field="Sunflower", pattern="Zigzag", ops=rbc.zigzag("Sunflower"), size="M", width=1, untilBag=90, maxMinutes=3,
                cameraTurns=0, sprinkler="Center", sprinklerDist=0, drift=True, shiftLock=True)
    real = ctl.cfg
    monkeypatch.setattr(ctl, "cfg", lambda k, d=None: slot.get(k[11:], d) if k.startswith("gather.rbc.") else real(k, d))
    g.ctl = rbc._Ctl(ctl, slot, None) if hasattr(rbc._Ctl, "__init__") else ctl
    for name, v in dict(place_sprinkler=None, hotbar=None, pollen_px=None, pollen_text=None, pollen_moving=True, at_hive=False, bear=None,
                        other_speed_buffs=(), _start_capture=None, _watch_night=None, _read_along=None, off_field=False).items():
        setattr(g, name, lambda *a, _v=v, **k: _v)
    import threading
    g._start_capture = threading.Event
    g._read_along = threading.Event
    logs = []
    ctl.log = lambda m, k="": logs.append(m)
    walk = g.walk

    def looking(tiles, keys, **k):  # (in place of the thread, which has no time here)
        out = walk(tiles, keys, **k)
        if g.steady:
            g.steady.look(g.shot(0, 0, W, H), g._where(), F.clock.t)
        F.far.append(math.hypot(*F.me))
        return out
    g.walk = looking
    assert "minutes up" in g.gather("rbc")
    room = max(math.hypot(*p) for p in [rbc.field_room("Sunflower")])
    print(kind, max(F.far), room, logs[-6:])
    assert F.clock.t - t0 > 170 and max(F.far) < room + 4 and g.steady is None
    assert any("Drift" in m for m in logs)
