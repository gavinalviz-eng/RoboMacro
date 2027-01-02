"""From one field straight to the next: the map's count stays right while gathering, and an unclear look isn't the end."""
import itertools
import math
import random
import types

import numpy as np
import pytest

from tests import fakes

fakes.install()
from hivemind import chain, fields, game, rbc, win  # noqa: E402
from robo import ways  # noqa: E402
from tests.test_challenge import walker  # noqa: E402,F401

LOOK = chain.look  # (the walker fixture replaces it)
PAIRS = [(a, b) for a, b in itertools.permutations(chain.COLOURS, 2)
         if chain.way(tuple(chain.PLACES[f"field:{a}"][:2]), f"field:{b}", 32, f"field:{a}", 50)]


def start(g, field):
    chain.arrive(g, f"field:{field}")
    g.yaw = 0


@pytest.mark.parametrize("a,b", PAIRS)
def test_every_way_on_the_map_ends_in_its_field(walker, a, b):  # noqa: F811
    g, ctl, _ = walker
    ctl.data["settings"]["beeCount"] = 50
    start(g, a)
    g.patience = 999
    assert chain.go(g, f"field:{b}", game.TO_FIELD[b]) and math.dist(g.at, chain.PLACES[f"field:{b}"][:2]) < 8
    assert g.yaw == chain.path_turns(game.TO_FIELD[b]) % 8 and not win.held & set("wasd")


def real_walk(g, monkeypatch, short):
    """You, in a world where steps to the right come out a little short. The sprinkler's place on the screen follows."""
    me = {"at": g.at}
    count = g._count

    def both(tiles=None):
        before = g.at
        count(tiles)
        dx, dz = (g.at[i] - before[i] for i in (0, 1))
        me["at"] = me["at"][0] + dx * (short if dx > 0 else 1), me["at"][1] + dz
    g._count = win.moving = both
    return me


def test_the_sprinkler_keeps_the_count_right(walker, monkeypatch):  # noqa: F811
    """Ten minutes of back and forth, every lap 1.5 tiles short: without the sprinkler the count is off by far."""
    g, ctl, clock = walker
    start(g, "Sunflower")
    g.w, g.h = 1920, 1009
    me = real_walk(g, monkeypatch, 0.85)
    monkeypatch.setattr(rbc, "sprinkler_near", lambda g: True)
    g._sprinkler_refused = lambda: ""
    game.Game.place_sprinkler(g)
    spot = me["at"]
    assert g.spr[0] == g.at and g.spr[1] == "field:Sunflower"

    def sprinkler(expect=None, near=None):
        g._count()  # (the world moves on while the key is down)
        r, d = chain.seen_at(spot, me["at"], g.yaw)
        return 960 + r * 41, 504 + d * 30
    g.locate_sprinkler = sprinkler
    for _ in range(40):
        g.walk(10, ["d"])
        g.walk(10, ["a"])
        g.drift_compensate()
        assert math.dist(g.at, me["at"]) < 4 * 4, "the count ran away"
    assert math.dist(me["at"], spot) < 4 * 4 and g.pinned


@pytest.mark.parametrize("field", sorted(chain.FLOWERS))
def test_a_field_is_known_by_its_flowers(field):
    at, rnd = tuple(chain.PLACES[f"field:{field}"][:2]), random.Random(3)
    near = [f for f in chain.FLOWERS if f != field and np.abs(np.subtract(chain.FLOWERS[f], chain.FLOWERS[field])).sum() / 2 > 0.35]
    noisy = lambda f: [np.clip(np.array(chain.FLOWERS[f]) + [rnd.uniform(-.04, .04) for _ in "rbw"], 0, 1) for _ in range(4)]
    for f in near:
        assert not chain.same_ground(field, at, noisy(f)), f"{f} passed for {field}"
    assert not chain.same_ground(field, at, [None] * 5)  # a path or a wall: no flowers


def test_most_fields_are_known_by_their_flowers():
    known = [f for f in chain.FLOWERS if chain.same_ground(f, chain.PLACES[f"field:{f}"][:2], [np.array(chain.FLOWERS[f])] * 4)]
    print(len(known), "known;", sorted(set(chain.FLOWERS) - set(known)), "look like a neighbour")
    assert len(known) >= 11


def blind(g, monkeypatch, mix):
    """Look at the ground with the edges never in sight, and these flowers."""
    monkeypatch.setattr(chain, "look", LOOK)
    monkeypatch.setattr(chain, "where", lambda *a: (None, 0.5))
    monkeypatch.setattr(chain, "flowers", lambda m: mix and np.array(mix))
    g.w, g.h, g.tilted = 1920, 1009, 0
    g.shot = lambda *a: np.full((1009, 1920, 3), 90, np.uint8)
    g.save_miss = lambda *a: None
    g.tap = lambda k, n=1, *a: setattr(g, "yaw", (g.yaw + {".": n, ",": -n}.get(k, 0)) % 8)


def test_an_unclear_look_on_arrival_is_no_reset_and_no_black_mark(walker, monkeypatch):  # noqa: F811
    g, *_ = walker
    start(g, "Cactus")
    g.patience = 999
    blind(g, monkeypatch, chain.FLOWERS["Pine Tree"])
    for _ in range(3):
        assert chain.go(g, "field:Pine Tree", game.TO_FIELD["Pine Tree"])
        assert g.at and g.walked >= 60 and not chain._misses()
        start(g, "Cactus")


def test_the_wrong_field_is_still_noticed(walker, monkeypatch):  # noqa: F811
    g, *_ = walker
    start(g, "Cactus")
    g.patience = 999
    blind(g, monkeypatch, chain.FLOWERS["Strawberry"])
    assert not chain.go(g, "field:Pine Tree", game.TO_FIELD["Pine Tree"]) and g.at is None and chain._misses()


def test_leaving_by_where_the_sprinkler_stands(walker, monkeypatch):  # noqa: F811
    g, ctl, clock = walker
    looks = []
    monkeypatch.setattr(chain, "look", lambda g, f, reach=12: looks.append(f) or (setattr(g, "at", None) if f == "Cactus" else True))
    start(g, "Cactus")
    g.patience, g.walked = 999, 300.0
    assert not chain.go(g, "field:Pumpkin", game.TO_FIELD["Pumpkin"])  # no idea where: the usual way
    start(g, "Cactus")
    g.walked, g.spr = 300.0, (g.at, g.place, True)
    chain.pin(g)
    assert chain.go(g, "field:Pumpkin", game.TO_FIELD["Pumpkin"]) and looks[-1] == "Pumpkin"


def test_a_full_bag_stops_the_walk_except_on_the_hunt(walker):  # noqa: F811
    g, *_ = walker
    g.backpack = lambda: 80
    start(g, "Cactus")
    g.patience = 999
    assert not chain.go(g, "field:Pumpkin", game.TO_FIELD["Pumpkin"])
    g.carry = True
    assert chain.go(g, "field:Pumpkin", game.TO_FIELD["Pumpkin"])


def test_the_field_to_field_test(walker, monkeypatch):  # noqa: F811
    from hivemind import pace
    g, ctl, _ = walker
    monkeypatch.setattr(ways, "time", game.time)
    monkeypatch.setattr(pace, "check", lambda *a, **k: None)
    logs, resets = [], []
    ctl.log = lambda m, k="": logs.append(m)
    g.reset = lambda *a, **k: resets.append(1)
    g.goto_field = lambda f: start(g, f)
    real = chain.go
    monkeypatch.setattr(chain, "go", lambda g, place, route: real(g, place, route) if place != "field:Pumpkin" else chain.lost(g))
    said = ways.test_fields(g, ctl)
    order = ways.tour(32, 35)
    assert len(order) == len(set(order)) == sum(fields.FLOWERS[f][0] <= 35 for f in chain.COLOURS)
    assert "Missed:" in said and "to Pumpkin" in said and said.count(" to ") == 2, said
    assert len(resets) < len(order) / 2, (said, len(resets))
