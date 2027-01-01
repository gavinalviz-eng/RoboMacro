"""A player's screen (2027-01-01): the Beesmas countdown pushed the round's panel down, and the macro stayed in Sunflower."""
import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from tests import fakes

fakes.install()
from robo import ways  # noqa: E402

ways.install()
from hivemind import fields, rbc, vision  # noqa: E402
from hivemind.game import Game  # noqa: E402

GREEN, RED, TITLE = (100, 235, 80), (235, 105, 85), (77, 214, 80)


def screen(top, done, w=1920, h=1009, gap=4):
    """The right side of the game with the panel's title bar at `top`; done = how far each of three goals is."""
    k = h / 1009
    im = Image.new("RGB", (w, h), (52, 140, 48))
    d = ImageDraw.Draw(im)
    X = lambda x: w - int((285 - x) * k)
    Y = lambda y: int((top + y) * k)
    d.rectangle((X(66), Y(0), X(284), Y(37)), fill=TITLE)
    d.rectangle((X(100), Y(12), X(250), Y(24)), fill=(255, 255, 255))
    d.rectangle((X(66), Y(38), X(284), Y(190)), fill=(60, 90, 70))
    for i, share in enumerate(done):
        y = 68 + (26 + gap) * i
        d.rectangle((X(78), Y(y), X(276), Y(y + 26) - 1), fill=RED)
        if share:
            d.rectangle((X(78), Y(y), X(78 + 198 * share), Y(y + 26) - 1), fill=GREEN)
    return np.asarray(im)


def game(img):
    return types.SimpleNamespace(h=img.shape[0], w=img.shape[1], shot=lambda x, y, w, h: img[y:y + h, x:x + w])


@pytest.mark.parametrize("h,w", [(1009, 1920), (1369, 2560), (697, 1366)])
@pytest.mark.parametrize("top", [393, 440, 505, 560, 640])
def test_the_panel_is_found_wherever_it_is(top, h, w):
    g = game(screen(top, (1, 1, 0), w, h))
    img = g.shot(*rbc._panel_box(g))
    assert rbc.panel_up(img) and [d for _, _, d in rbc.goals(img.astype(int))] == pytest.approx([1, 1, 0], abs=0.01)


def photo(name):
    """A player's phone photo of the panel, straightened. A phone changes the colours, so each pixel gets the game's own back;
    where the title, the goals, their gaps and their letters are is as in the photo."""
    a = np.asarray(Image.open(Path(__file__).parent / name).convert("RGB")).astype(int)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    out = a.copy()
    out[(g > r * 1.3) & (g > b * 1.3) & (g > 150)] = GREEN
    out[(r > g * 1.45) & (r > b * 1.1) & (r > 140)] = RED
    top = out[:42]  # the title bar
    top[(top == GREEN).all(-1)] = TITLE
    return out.astype(np.uint8)


@pytest.mark.parametrize("name,done", [("panel_round4.png", (1, 1, 0)), ("panel_round3.png", (1, 0.72))])
@pytest.mark.parametrize("top", [393, 518])
def test_the_players_own_panels(name, done, top):
    img = screen(top, ())
    img = np.array(img)
    panel = photo(name)
    img[top:top + panel.shape[0], 1920 - 219:] = panel
    g = game(img)
    got = [d for _, _, d in rbc.goals(g.shot(*rbc._panel_box(g)).astype(int))]
    assert got == pytest.approx(done, abs=0.03), got


@pytest.mark.parametrize("gap", [2, 3, 4, 6, 12])
@pytest.mark.parametrize("h,w", [(1009, 1920), (1369, 2560), (697, 1366)])
def test_goals_close_together_stay_apart(gap, h, w):
    g = game(screen(450, (1, 0.5, 0), w, h, gap))
    assert [d for _, _, d in rbc.goals(g.shot(*rbc._panel_box(g)).astype(int))] == pytest.approx([1, 0.5, 0], abs=0.02)


def test_a_meadow_isnt_a_panel_and_a_red_flash_keeps_the_place():
    img = screen(505, (1, 0, 0))
    g = game(img)
    box = rbc._panel_box(g)
    g.shot, g.panel_looked = (lambda x, y, w, h: np.full((h, w, 3), TITLE, np.uint8)), 0
    assert rbc._panel_box(g) == box
    fresh = game(np.full((1009, 1920, 3), TITLE, np.uint8))
    assert rbc._panel_box(fresh) == (1635, 375, 285, 275)


def test_their_quest_goes_to_pine_tree():
    o = lambda kind, field, done: dict(kind=kind, field=field, colour=None, text=f"{kind} {field}", amount=1, done=done)
    quest = [o("honey", None, 0), o("pollen", "Sunflower", 0), o("pollen", "Pine Tree", 0)]
    assert rbc.pick_field(quest) == "Sunflower"
    seen = [dict(x, text="", kind=None, field=None, done=d) for x, d in zip(quest, (1, 1, 0))]
    assert rbc.pick_field(rbc.merge(quest, seen)) == "Pine Tree"
    later = rbc.park(quest, "Sunflower")  # the panel can't be read at all: still not there all round
    assert rbc.pick_field(later) == "Pine Tree"
    assert rbc.pick_field(rbc.park(later, "Pine Tree")) in ("Sunflower", "Pine Tree")
    assert rbc.park(quest, "Sunflower")[2] == quest[2]


# ------------------------------------------------------------------ which field
def quest(*goals):
    return [dict(kind="pollen", colour=c if c in ("Red", "Blue", "White") else None, field=None if c in ("Red", "Blue", "White", "any") else c,
                 amount=75_000, text=f"Collect 75,000 {c} Pollen", done=d) for c, d in goals]


CTL = types.SimpleNamespace(cfg=lambda k, d=None: {"settings.beeCount": 45}.get(k, d))


def route(*goals, frm=fields.ROBO, hive="White", ctl=CTL):
    return [f for _, f in fields.plan(quest(*goals), frm, ctl, hive)]


def test_white_and_blue_stays_in_the_15_bee_zone():
    for hive in ("White", "Blue", "Red"):
        assert set(route(("White", 0), ("Blue", 0), hive=hive)) == {"Pumpkin", "Pine Tree"}
    assert route(("White", 1), ("Blue", 0.73), frm="Coconut")[0] != "Coconut"  # the player's picture
    assert route(("White", 1), ("Blue", 0), frm="Coconut") == ["Pine Tree"]


@pytest.mark.parametrize("colour", ["Red", "Blue", "White"])
@pytest.mark.parametrize("frm", [fields.ROBO, fields.HIVE, *fields.FLOWERS])
def test_the_best_field_from_anywhere(colour, frm):
    f = route((colour, 0), frm=frm)[0]
    cost = lambda x: fields.trip(frm, x, CTL) + fields.WORK / max(0.05, fields.worth(x, colour))
    assert f not in fields.DEADLY and cost(f) <= min(cost(x) for x in fields.FLOWERS if x not in fields.DEADLY) + 0.01


def test_named_fields_bees_and_crab():
    assert set(route(("Rose", 0), ("Blue", 0))) == {"Rose", "Pine Tree"}
    few = types.SimpleNamespace(cfg=lambda k, d=None: {"settings.beeCount": 12}.get(k, d))
    for c in ("Red", "Blue", "White"):
        assert all(fields.FLOWERS[f][0] <= 12 for f in route((c, 0), ctl=few))
    assert "Coconut" not in [f for _, f in fields.plan(quest(("White", 0)), "Coconut", CTL, "White", avoid=("Coconut",))]


def test_it_keeps_to_its_goal_and_then_goes_on(monkeypatch):
    monkeypatch.setattr(rbc, "crab_there", lambda: False)
    state, q = {"hive": "White"}, quest(("White", 0), ("Blue", 0))
    first = rbc.next_step(q, state, CTL)
    i = state["aim"][0]
    q[i]["done"] = 0.99
    assert rbc.next_step(q, state, CTL, first) == first
    q[i]["done"] = 1
    second = rbc.next_step(q, state, CTL, first)
    assert {first, second} == {"Pumpkin", "Pine Tree"}


def test_a_colour_the_menu_missed_comes_from_the_panel():
    q = quest(("White", 0), ("any", 0))
    seen = quest(("White", 1), ("Blue", 0.5))
    assert [o["colour"] for o in rbc.merge(q, seen)] == ["White", "Blue"]


# ------------------------------------------------------------------ shift-lock
class Corner:
    """Just enough of the game for Game.shift_lock: the icon in the corner, and how red the screen is."""
    h = 1009
    shift_locked, shift_lock = Game.shift_locked, Game.shift_lock

    def __init__(self, on, red=0.0, back=(150, 60, 50), misses=0):
        self.on, self.red, self.back, self.misses, self.taps = on, red, back, misses, 0
        self.ctl = types.SimpleNamespace(sleep=lambda s: None)

    def shot(self, x, y, w, h):
        a = np.full((h, w, 3), self.back, float)
        if self.on:
            for yy, xx, c in vision.template("shiftlock").points:
                a[yy + 12, xx + 12] = c
        return (a * (1 - self.red) + np.array((215, 0, 35)) * self.red).round().astype(np.int16)

    def tap(self, key):
        self.taps += 1
        if self.misses:
            self.misses -= 1
        else:
            self.on = not self.on


@pytest.mark.parametrize("red", [0, 0.07, 0.1, 0.2, 0.33, 0.4])
@pytest.mark.parametrize("back", [(150, 60, 50), (60, 140, 50), (20, 120, 240), (30, 150, 235)])
def test_shift_lock_goes_off_also_while_hurt(red, back):
    g = Corner(True, red, back)
    g.shift_lock(False)
    assert not g.on and g.taps == 1
    g.shift_lock(False)
    assert not g.on and g.taps == 1  # never on by mistake


def test_a_missed_shift_press_is_pressed_again():
    g = Corner(True, misses=1)
    g.shift_lock(False)
    assert not g.on


def test_pepper_is_gathered_without_shift_lock():
    assert "Pepper" in rbc.FREE_LOOK and "Pine Tree" not in rbc.FREE_LOOK
