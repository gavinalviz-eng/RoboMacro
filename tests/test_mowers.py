"""Rounds 10 and 20: looking for the Cogmowers, standing beside them, and the pollen after that."""
import itertools
import math
import random
import types

import numpy as np
import pytest
from PIL import Image, ImageDraw

from tests import fakes

fakes.install()
from hivemind import mechs, mowers, rbc  # noqa: E402
from tests.test_challenge import World, no_menu, play, text  # noqa: E402,F401

PLACES = list(itertools.product(*(fs for _, fs in mowers.GROUPS)))


@pytest.mark.parametrize("where", PLACES)
def test_round_ten_is_won_wherever_they_stand(play, where):  # noqa: F811
    W = World({})
    W.mow = dict(zip(where, (4, 3, 3)))
    r = play(W, stopRound=10)
    assert r["ok"] and W.killed == 10 and getattr(W, "won10", 999) < 290, (W.killed, W.fields[-12:], text(r)[-1500:])
    print('TIME', round(W.won10))


def todo(kills, pollen=0.0, n=10):
    return [dict(rbc.objective(f"Defeat {n} Cogmowers."), done=kills / n), dict(rbc.objective("Collect 60,000,000 Blue Pollen."), done=pollen)]


def test_only_in_their_rounds():
    assert mowers.goal(todo(3), 10) == 0 and mowers.goal(todo(3), 20) == 0
    assert mowers.goal(todo(3), 7) is None and mowers.goal(todo(10), 10) is None


def test_a_group_found_rules_its_other_fields_out():
    h, near = mowers.Hunt(10), lambda a, b: 5
    first = h.field(todo(0), 0, near)
    n, group = next(g for g in mowers.GROUPS if first in g[1])
    assert h.field(todo(n - 1), 0, near) == first  # the rest of the group is still there
    f = h.field(todo(n), 0, near)
    assert f not in group
    h.empty()
    assert h.field(todo(n), 0, near) != f
    for _ in range(40):  # nobody anywhere: a second time round, and then the pollen
        if h.field(todo(n), 0, near) is None:
            break
        h.empty()
    assert h.again and h.field(todo(n), 0, near) is None


def test_the_real_chase_walks_to_one_and_ends_when_it_is_gone(monkeypatch):
    from hivemind import lookout
    from hivemind.game import DIRS
    me, clock, steps = [0.0, 0.0], [1000.0], []
    for m in (lookout, mowers, mechs):
        monkeypatch.setattr(m, "time", types.SimpleNamespace(time=lambda: clock[0], sleep=lambda s: None))

    def nap(s):
        clock[0] += s

    def walk(n, keys):
        keys = list(keys)
        for k in keys:
            me[0] += DIRS[k][0] * n / len(keys) ** .5
            me[1] += DIRS[k][1] * n / len(keys) ** .5
        steps.append(n)
        nap(n / 7)
    g = types.SimpleNamespace(w=1920, h=1009, tilted=0, _where=lambda ago=0: tuple(me), walk=walk, shot=lambda *a: np.zeros((1009, 1920, 3), np.uint8))
    mob, end = (4.0, -5.0), 1012.0
    monkeypatch.setattr(mowers, "find", lambda img: [spot_of((mob[0] - me[0], mob[1] - me[1]))] if clock[0] < end else [])
    L = lookout.Lookout(g, types.SimpleNamespace(sleep=nap), room=(8.0, 8.0), dodge=False, hunt=mowers.Hunt(10))
    close = []
    g.bag_sample = lambda: (L.look(), close.append(math.dist(me, mob)))
    L.look()
    assert L.wants(["w"])
    L.act(["w"])
    assert min(close) > 2.4 and sum(c < 6.8 for c in close) > 0.7 * len(close) and len(steps) > 12, close[:20]
    assert clock[0] < end + 5 and not L.wants(["w"]) and math.hypot(*me) < 1.5  # back in the pattern


def test_the_tour_is_the_quickest_on_average():
    """Against every fixed order of looking, in a made-up country."""
    rnd = random.Random(4)
    at = {f: (rnd.random() * 30, rnd.random() * 30) for _, fs in mowers.GROUPS for f in fs} | {None: (0, 0)}
    trip = lambda a, b: math.dist(at[a], at[b])

    def takes(where, choose):
        h, here, t, kills = mowers.Hunt(10), None, 0.0, 0
        while h.left:
            h.at = choose(h)
            t += trip(here, h.at) + 2
            here = h.at
            if h.at in where:
                h._group_done()
            else:
                h.empty()
        return t
    mine = sum(takes(w, lambda h: mowers.tour(h.was, h.left, trip)) for w in PLACES)
    for groups in itertools.permutations(mowers.GROUPS):
        line = [f for _, fs in groups for f in fs]
        assert mine <= 1.01 * sum(takes(w, lambda h: next(f for f in line if any(f in fs for _, fs in h.left))) for w in PLACES)


def test_it_goes_on_when_none_is_left():
    h = mowers.Hunt(10)
    h.field(todo(0), 0, lambda a, b: 1)
    h.arrived(100)
    assert not h.nobody(0, now=105) and h.nobody(0, now=110)
    h.saw(108)
    assert not h.nobody(0, now=115) and h.nobody(0, now=118) and not h.nobody(112, 118)


def picture(spots, w=1920, h=1009, size=70):
    im = Image.new("RGB", (w, h), (52, 140, 60))
    d, rnd = ImageDraw.Draw(im), random.Random(1)
    for _ in range(900):  # flowers
        x, y = rnd.randrange(w), rnd.randrange(h)
        d.rectangle((x, y, x + 9, y + 7), fill=rnd.choice([(190, 40, 50), (230, 240, 225), (60, 90, 200)]))
    for x, y in spots:
        d.ellipse((x - size, y - size * .6, x + size, y + size * .6), fill=(118, 132, 158))
        for i in range(8):
            a = i * math.pi / 4
            tx, ty = x + size * math.cos(a), y + size * .6 * math.sin(a)
            d.rectangle((tx - size * .2, ty - size * .14, tx + size * .2, ty + size * .14), fill=(253, 9, 12))
        d.ellipse((x - size * .55, y - size * .6, x + size * .55, y + size * .25), fill=(196, 204, 212))
    return np.asarray(im)


@pytest.mark.parametrize("w,h", [(1920, 1009), (2560, 1369), (1366, 697)])
def test_cogmowers_are_found_and_flowers_arent(w, h):
    k = h / 1009
    spots = [(int(700 * k), int(400 * k)), (int(1300 * k), int(620 * k))]
    got = sorted(mowers.find(picture(spots, w, h, int(70 * k))))
    assert len(got) == 2 and all(math.dist(a, b) < 45 * k for a, b in zip(got, spots)), got
    assert mowers.find(picture([], w, h)) == []


def spot_of(rel, w=1920, h=1009):
    """Where on the screen something (tiles right, down) from you is: mechs.flat backwards."""
    f = h / 2 / math.tan(math.radians(mechs.FOV / 2))
    right, ahead = rel[0] * 4 - mechs.SIDE, mechs.BACK * math.cos(mechs.PITCH) - rel[1] * 4
    drop = mechs.BACK * math.sin(mechs.PITCH) + 2.0
    c, s = math.cos(mechs.PITCH), math.sin(mechs.PITCH)
    deep = ahead * c + drop * s
    return w / 2 + right / deep * f, h / 2 - (ahead * s - drop * c) / deep * f


@pytest.mark.parametrize("farm", [True, False])
@pytest.mark.parametrize("seed", range(12))
def test_it_farms_round_them_and_is_hardly_hit(monkeypatch, seed, farm):
    """Three Cogmowers roll through a field and bounce off its edges. Walking as the chaser says, 9 tiles a second."""
    rnd = random.Random(seed)
    room, me = (8.0, 6.0), [0.0, 0.0]
    mob = [[rnd.uniform(-7, 7), rnd.uniform(3, 6) * rnd.choice((-1, 1)), *(1.6 * f(a) for f in (math.cos, math.sin))]
           for a in (rnd.uniform(0, 6.28) for _ in range(3))]
    c, t, hits, near, key, until, ticks, safe = mowers.Chaser(mowers.Hunt(10), room), 1000.0, 0, 0, None, 0.0, 0, 0.0
    c.hunt.farm, tiles = farm, set()
    monkeypatch.setattr(mowers, "find", lambda img: [p for p in (spot_of((m[0] - me[0], m[1] - me[1])) for m in mob) if 0 < p[0] < 1920 and 0 < p[1] < 1009])
    img = np.zeros((1009, 1920, 3), np.uint8)
    for i in range(1200):  # 60 s
        t += 0.05
        for m in mob:
            for j in (0, 1):
                m[j] += m[j + 2] * 0.05
                if abs(m[j]) > room[j]:
                    m[j], m[j + 2] = math.copysign(room[j], m[j]), -m[j + 2]
        if i % 3 == 0:
            c.look(img, tuple(me), t, mechs.flat)
            c.known = [k for k in c.known if t - k[2] < 2]
        k = c.danger(tuple(me), t)
        to = c.spot(tuple(me), (0, 0), t)
        if k:
            dx, dy = {"d": (1, 0), "a": (-1, 0), "s": (0, 1), "w": (0, -1)}[k]
        elif to and math.dist(to, me) > 1.3:
            d = math.dist(to, me)
            dx, dy = (to[0] - me[0]) / d, (to[1] - me[1]) / d
        else:
            dx = dy = 0
        me[0] += dx * 7 * 0.05
        me[1] += dy * 7 * 0.05
        gap = min(math.dist(me, m[:2]) for m in mob)
        near, ticks = near + (gap < 8), ticks + (gap < 2)
        tiles.add((round(me[0] / 2), round(me[1] / 2)))
        for m in mob:
            v = math.hypot(*m[2:])
            x, y = me[0] - m[0], me[1] - m[1]
            ahead, side = (x * m[2] + y * m[3]) / v, abs(-x * m[3] + y * m[2]) / v
            if 0.6 < ahead < 1.7 and side < 1.2 and t > safe:  # its teeth are in front of it
                hits, safe = hits + 1, t + 1.0
    assert gap > 0
    print('SIM', farm, 'near', round(near / 1200, 2), 'too near', round(ticks / 1200, 3), 'hits', hits, 'spots', len(tiles))
    assert near > 0.85 * 1200 and hits <= 2 and ticks < 0.06 * 1200 and (not farm or len(tiles) >= 20), (near / 1200, hits, ticks, len(tiles))


def test_out_of_their_way_in_every_other_round(monkeypatch):
    """Without a hunt it only steps aside from one that comes at you, and goes on with its pattern."""
    from hivemind import lookout
    walked = []
    g = types.SimpleNamespace(w=1920, h=1009, tilted=0, _where=lambda ago=0: (0.0, 0.0), walk=lambda n, k: walked.append((n, k)))
    L = lookout.Lookout(g, None, room=(8.0, 8.0))
    now = mowers.time.time()
    L.chaser.known = [[5.0, -1.0, now, 2.0, 0.0]]  # going away
    assert not L.wants(["w"])
    L.chaser.known = [[-4.0, 0.5, now, 2.0, 0.0]]  # coming
    assert L.wants(["w"])
    L.act(["w"])
    assert walked == [(2.6, ["w"])] and L.dodger.count == 0 and L.dodger.off != [0.0, 0.0]


def test_looking_for_them_is_quick():
    import time
    img = picture([(700, 400)])
    t0 = time.perf_counter()
    for _ in range(10):
        mowers.find(img)
    assert (time.perf_counter() - t0) / 10 < 0.08


def test_it_comes_closer_when_no_kill_comes():
    c = mowers.Chaser(mowers.Hunt(10), (12.0, 12.0))
    c.known = [[0.0, 0.0, 1000.0, 0.0, 0.0]]
    far = math.hypot(*c.spot((9.0, 0.0), (0, 0), 1000.0))
    c.hunt.slow = True
    assert far == pytest.approx(mowers.BESIDE) and math.hypot(*c.spot((9.0, 0.0), (0, 0), 1000.0)) == pytest.approx(mowers.CLOSER)
