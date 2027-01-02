"""The real challenge code against a simulated game: menus, panel, inventory, drive shop and the round clock."""
import types

import pytest

from tests import fakes

win = fakes.install()
from hivemind import pace
from hivemind import chain, game, optimize, rbc, reconnect, scan, tasks  # noqa: E402
from hivemind import fields, mowers  # noqa: E402
from robo import passes  # noqa: E402
from robo import control, plan, ways  # noqa: E402


class World:
    """What the game would do, reduced to what the macro can see and press."""

    def __init__(self, items, cogs=0, digital_offered=0, offers=(), goo=False, honey=True, miss=0, slow=False, lose_at=None, quit_misses=0, above=(), stray=0):
        self.items, self.cogs, self.digital_offered, self.offers = dict(items), cogs, digital_offered, offers
        self.goo, self.honey, self.miss, self.slow = goo, honey, miss, slow
        self.lose_at, self.quit_misses, self.above, self.stray = lose_at, quit_misses, above, stray
        self.looks = self.walks = 0
        self.round, self.menu, self.panel, self.where, self.shop_at = 0, None, None, "hive", None
        self.passes, self.upgrades, self.used, self.bought, self.fields, self.digital = 0, [], [], [], [], False
        self.life = set()  # drive colours used since the last reset
        self.reads, self.real_speed = [], 28.0
        self.over = False
        self.mow, self.killed, self.kill_t, self.pollen = None, 0, None, 0.0  # mow: {field: Cogmowers there} in round 10
        self.counted = 0

    def count(self):
        self.counted += 1
        return self.cogs

    def open_menu(self):
        self.round += 1
        self.slow |= self.round == self.lose_at
        self.left = list(self.offers)
        self.menu = "quest"


class FakeGame:
    w, h, tilted, at_home, moved = 1920, 1009, 0, False, True
    at, place, walked, yaw, patience, resets, lives = None, None, 0.0, 0, 0, 0, 0
    _count = lambda self: None
    _where = lambda self, ago=0.0: (0.0, 0.0)
    route_slot = lambda self: 3
    speed = lambda self: 32.0

    def __init__(self, ctl, world, clock):
        self.ctl, self.W, self.clock_ = ctl, world, clock

    def bag_sample(self):
        pass

    def reset(self, convert=True):
        self.at, self.resets, self.lives = None, self.resets + 1, self.lives + 1
        self.W.where, self.W.life = "hive", set()
        self.clock_.sleep(8)

    def run_path(self, text, glide=True):
        if text.startswith("cannon"):
            if self.W.miss:
                self.W.miss -= 1
                self.W.where = "lost"
            else:
                self.W.where = "shop" if "jump 0.1" in text else "robo"
            self.clock_.sleep(12)
        else:
            self.clock_.sleep(0.5)

    def goto_field(self, field):
        self.run_path("w 1 w")
        if self.W.where == "robo":
            self.reset()  # as the real one: no way from there was taught
        frm, self.W.where = self.W.where, field
        self.W.fields.append(field)
        chain.arrive(self, f"field:{field}")
        self.clock_.sleep(15 if self.W.mow is None else fields.trip(frm if frm in fields.FLOWERS else "hive", field, self.ctl))

    def gather(self, slot):
        while True:
            self.clock_.sleep(0.3)
            import time
            time.sleep(0.0005)  # the panel reader's thread gets its turn
            self.bag_sample()

    e_key = lambda self: self.W.where in ("robo", "shop")
    prompt_text = lambda self: {"robo": "Talk to Robo Bear", "shop": "Open Shop"}.get(self.W.where, "")
    backpack = lambda self: 10
    on_pad = died_home = field_model = lambda self: False
    shot = lambda self, *a, **k: self.W
    offset = lambda self: 21
    save_miss = lambda self, what: None
    click_at = lambda self, *a, **k: None
    close_menus = leave_shop = convert = lambda self, *a, **k: None

    def tap(self, key, n=1):
        pass


REAL_CHECK = pace.check


class Plenty:
    """Robo Passes enough (counting them has its own tests)."""
    def __init__(self, ctl):
        pass

    spent = lambda self, n: None
    fill = lambda self, g, ctl, need: True


@pytest.fixture(autouse=True)
def no_menu(monkeypatch):
    monkeypatch.setattr(pace, "check", lambda g, ctl: None)  # (the tests about it put the real one back)


@pytest.fixture
def play(monkeypatch, tmp_path):
    def run(world, **rbc_cfg):
        clock = fakes.Clock()
        cfg = control._fill({"rbc": {"passes": 1, "stopRound": 2, "upgradeMode": "none", "buyDrives": False, **rbc_cfg}},
                            control.json.loads(control.json.dumps(control.DEFAULTS)))
        logs = []
        ctl = control.Control(cfg, lambda t, k="info": logs.append((k, t)), lambda t: None)

        def nap(s):
            clock.sleep(s)
            if ctl.interrupt:  # (as Control.sleep does: this is where the referee breaks in)
                ctl.interrupt()
        ctl.sleep = nap
        g = FakeGame(ctl, world, clock)
        monkeypatch.setattr(control, "SETTINGS", tmp_path)
        monkeypatch.setattr(tasks, "TIMERS", tmp_path / "timers.json")
        monkeypatch.setattr(plan, "OWN_PATHS", tmp_path)
        monkeypatch.setattr(pace, "check", REAL_CHECK)
        monkeypatch.setattr(scan, "account_file", lambda: tmp_path / "none.json")
        monkeypatch.setattr(chain, "_file", lambda: tmp_path / "chain.json")
        monkeypatch.setattr(ways, "FILE", tmp_path / "ways.json")
        monkeypatch.setattr(ways, "DEFAULTS", tmp_path / "none.json")

        def read_speed(g, ctl, gear=None):
            assert world.panel is None, "opened the Settings menu while a round's clock was running"
            world.reads.append(world.where)
            return world.real_speed, None
        monkeypatch.setattr(scan, "read_movespeed", read_speed)
        looks = iter(world.above)  # what the look from above says, one after the other; then always yes

        def look(g, field, reach=12):
            W.looks += 1
            return next(looks, True)

        def to_cannon(g, route):
            assert W.where not in ("robo", "shop", "lost"), "walked to the cannon from a place the map has no way from"
            W.walks += 1
            W.where, g.at = "hive", None
            clock.sleep(20)
            return True
        monkeypatch.setattr(chain, "look", look)
        monkeypatch.setattr(chain, "turn", lambda g, yaw: None)
        monkeypatch.setattr(chain, "to_cannon", to_cannon)
        for m in (rbc, tasks):
            monkeypatch.setattr(m, "time", clock)
        W, lock = world, __import__("threading").Lock()

        def read_menu(_):
            base = {"round": W.round, "cogs": W.cogs, "reroll": None, "start": None, "screen": W.menu}
            if W.menu == "quest":
                if W.mow is not None and W.round == 10:
                    q = [rbc.objective("Defeat 10 Cogmowers."), rbc.objective("Collect 60,000,000 Blue Pollen.")]
                    return base | {"quests": [{"name": "Quest X", "objectives": q, "reward": 30, "at": ("quest", 0)}]}
                q = [rbc.objective("Collect 50,000 Goo.")] if W.goo else [rbc.objective("Collect 60,000 Blue Pollen.")]
                return base | {"quests": [{"name": "Quest A", "objectives": q, "reward": 30, "at": ("quest", 0)}]}
            if W.menu == "bee":
                bees = [{"name": "Basic Bee", "level": 10, "gifted": False, "beequip": "", "at": ("bee", "Basic Bee")}]
                if W.digital_offered and W.round >= W.digital_offered:
                    bees.append(dict(bees[0], name="Digital Bee", at=("bee", "Digital Bee")))
                return base | {"bees": bees}
            return base | {"start": ("start", 0), "upgrades": [
                {"name": n, "level": 0, "max": 1, "cost": c, "effects": "", "at": ("up", n)} for n, c in W.left]}

        def click(_, __, at, wait=0.6):
            kind, arg = at
            clock.sleep(wait)
            if kind == "quest":
                W.menu = "bee"
            elif kind == "bee":
                W.digital |= arg == "Digital Bee"
                W.menu = "upgrade"
            elif kind == "up":
                n, c = next(u for u in W.left if u[0] == arg)
                if c <= W.cogs:
                    W.cogs -= c
                    W.left.remove((n, c))
                    W.upgrades.append((W.round, n))
            elif kind == "start":
                W.menu, W.panel = None, clock.time()

        def panel(img=None):
            with lock:  # (the referee and the panel reader look from threads of their own)
                return _panel()

        def _panel():
            if W.panel is None:
                return False
            gone = clock.time() - W.panel
            if W.mow is not None and W.round == 10:
                dt, W.kill_t = clock.time() - (W.kill_t or clock.time()), clock.time()
                if W.mow.get(W.where, 0) > 0:
                    W.fight = getattr(W, "fight", 0) + dt
                    if W.fight > 8:
                        W.fight, W.killed, W.mow[W.where] = 0, W.killed + 1, W.mow[W.where] - 1
                elif W.killed == 10 and W.where == "Pine Tree":
                    W.pollen += dt / 40
                if W.pollen >= 1:
                    W.panel, W.won10 = None, gone
                    return False
            elif not W.slow and gone > 120:
                W.panel, W.cogs = None, W.cogs + 30
                return False
            if gone > 300:
                W.panel, W.over = None, True
                return False
            return True

        def read_panel(_):
            if not panel():
                return None
            gone = clock.time() - W.panel
            if W.mow is not None and W.round == 10:
                return {"round": 10, "left": int(300 - gone), "cogs": W.cogs, "quit": ("quit", 0), "objectives": [
                    dict(rbc.objective("Defeat 10 Cogmowers."), done=W.killed / 10),
                    dict(rbc.objective("Collect 60,000,000 Blue Pollen."), done=min(0.99, W.pollen))]}
            t = "Collect 50,000 Goo." if W.goo else "Collect 60,000 Blue Pollen."
            return {"round": W.round, "left": int(300 - gone), "cogs": W.cogs, "quit": ("quit", 0),
                    "objectives": [dict(rbc.objective(t), done=0.1 if W.stray else min(0.99, gone / (600 if W.slow else 121)))]}

        def open_round(_, __, may_spend):
            assert W.where == "robo", "talked to Robo Bear without being there"
            spent = W.round == 0
            if spent and not may_spend:
                raise rbc.Over("no pass")
            W.passes += spent
            W.open_menu()
            return read_menu(None), spent

        def drag(_, __, y, *a):
            names = list(W.items)
            n = names[y // 100]
            c = plan.drive_colour(n)
            if c:
                if c in W.life or not W.digital:
                    return
                W.life.add(c)
            W.used.append((W.round, n))
            W.items[n] -= 1
            if not W.items[n]:
                del W.items[n]

        rows = lambda _: [(n, k, i * 100 + 5) for i, (n, k) in enumerate(W.items.items())]
        shop = list(plan.COLOURS)

        class Buy(tuple):
            pass

        def quit_run(*a):
            W.quit_misses -= 1
            return W.quit_misses < 0

        def shop_item(_):
            W.shop_at = W.shop_at or 0
            return f"{shop[W.shop_at % 4]} Drive", "Purchase" if W.honey else "Can't afford", Buy(("buy", 0))

        def click_at(x, y, stay=False):
            if stay:
                W.shop_at = (W.shop_at or 0) + 1
            elif x == "buy":
                assert W.where == "shop", "bought without being at the shop"
                c = shop[W.shop_at % 4]
                assert W.cogs >= plan.DRIVE_COST[c]
                W.cogs -= plan.DRIVE_COST[c]
                W.bought.append(c)
                W.items[f"{c} Drive"] = W.items.get(f"{c} Drive", 0) + 1
        g.click_at = click_at
        monkeypatch.setattr(mowers, "find", lambda img: [(900, 500)] if W.round == 10 and W.mow and W.mow.get(W.where, 0) > 0 else [])
        put = lambda name, fn: monkeypatch.setattr(rbc, name, fn)
        for name, fn in dict(read_menu=read_menu, menu_up=lambda _: W.menu is not None, _click=click, _tap_at=lambda g, c, at: click(g, c, at, 0.2), _frame=lambda _: None,
                             _changed=lambda g, c, *a: clock.sleep(0.3) or True, panel_up=panel,
                             read_panel=read_panel, open_round=open_round, _rows_now=rows, goals=lambda a: [],
                             _open_inventory=lambda *a: (161, 889), digital_active=lambda _: W.digital,
                             cogs_owned=lambda *a: W.count(), _shop_item=shop_item, _keep=lambda *a: None,
                             keep_amulet=lambda *a: False, sprinkler_near=lambda _: not W.stray,
                             claim=lambda *a: {"rounds": W.round - 1} if W.over else False,
                             quit_run=quit_run, see_crab=lambda _: False).items():
            put(name, fn)
        monkeypatch.setattr(scan, "drag_item", drag)
        monkeypatch.setattr(scan, "scroll", lambda *a: None)
        monkeypatch.setattr(scan, "to_top", lambda *a: None)
        monkeypatch.setattr(reconnect, "disconnected", lambda _: False)
        rbc.np.asarray, keep = rbc.np.asarray, rbc.np.asarray
        monkeypatch.setattr(rbc.np, "asarray", lambda a, *x, **k: keep([0]) if isinstance(a, World) else keep(a, *x, **k))
        r = rbc.run(g, ctl, 1)
        r["logs"], r["resets"] = logs, g.resets
        return r
    return run


def text(r):
    return "\n".join(t for _, t in r["logs"])


def test_plays_to_the_stop_round_with_one_pass(play):
    W = World({})
    r = play(W)
    assert r["ok"] and r["round"] == 2 and r["passes"] == 1 and W.passes == 1, text(r)
    assert set(W.fields) == {"Pine Tree"}


@pytest.mark.parametrize("end", [1, 4])
def test_ends_at_the_round_you_set_and_goes_back_between_rounds(play, end):
    W = World({})
    r = play(W, endAtRound=True, stopRound=end)
    assert r["round"] == end and W.round == end + 1 and "quit for the rewards" in r["msg"], text(r)
    assert text(r).count("Going back to Robo Bear for round") == end


def test_without_an_end_round_it_goes_on_until_a_round_is_lost(play):
    W = World({}, cogs=40, offers=(("Credit", 6),), lose_at=12)
    r = play(W, endAtRound=False, stopRound=2, upgradeMode="auto")
    assert r["round"] == 11 and "round 12 couldn't be won any more" in r["msg"], text(r)


def test_quit_is_pressed_again_when_it_missed(play):
    W = World({}, quit_misses=2)
    assert "quit for the rewards" in play(W, stopRound=1)["msg"]


def test_only_your_upgrades_are_bought(play):
    W = World({}, cogs=40, offers=(("Sharpen", 5), ("Credit", 6), ("Botnet", 7)))
    r = play(W, upgradeMode="pick", upgrades=["Botnet", "Credit"])
    assert [n for rnd, n in W.upgrades if rnd == 1] == ["Botnet", "Credit"], text(r)
    assert not any(n == "Sharpen" for _, n in W.upgrades)


def test_upgrades_off(play):
    W = World({}, cogs=40, offers=(("Credit", 6),))
    play(W, upgrades=["Credit"])
    assert W.upgrades == []


def test_materials_in_their_rounds(play):
    W = World({"Oil": 5, "Glue": 9, "Star Treat": 3, "Red Extract": 2})
    r = play(W, materials=[{"item": "Oil", "rounds": "all", "amount": 1, "every": 0},
                           {"item": "Glue", "rounds": "2", "amount": 3, "every": 0},
                           {"item": "Treat", "rounds": "all", "amount": 1, "every": 0}])
    assert W.used.count((1, "Oil")) == 1 and W.used.count((2, "Oil")) == 1, (W.used, text(r))
    assert W.used.count((2, "Glue")) == 3 and (1, "Glue") not in W.used
    assert not any(n == "Star Treat" for _, n in W.used)  # there's no Treat, and that isn't one


def test_the_next_item_isnt_used_when_one_runs_out(play):
    W = World({"Oil": 1, "Glitter": 5})
    play(W, materials=[{"item": "Oil", "rounds": "1", "amount": 4, "every": 0}])
    assert W.used == [(1, "Oil")]


def test_materials_again_after_seconds(play):
    W = World({"Coconut": 50})
    play(W, stopRound=1, materials=[{"item": "Coconut", "rounds": "all", "amount": 1, "every": 30}])
    assert 2 <= len(W.used) <= 5


DRIVES = [{"item": "White Drive", "rounds": "all", "amount": 1, "every": 0}]


def test_no_drive_is_used_without_the_digital_bee(play):
    W = World({"White Drive": 4, "Red Drive": 4})
    play(W, materials=DRIVES)
    assert W.used == [] and W.items["White Drive"] == 4


def test_drives_go_on_the_digital_bee_once_it_is_there(play):
    W = World({"White Drive": 9, "Red Drive": 4}, digital_offered=2)
    r = play(W, stopRound=3, materials=DRIVES)
    assert W.used and all(n == "White Drive" for _, n in W.used), text(r)
    assert min(rnd for rnd, _ in W.used) == 2 and W.items["Red Drive"] == 4
    assert W.used.count((2, "White Drive")) == 1 and W.used.count((3, "White Drive")) == 1


def test_buys_only_ticked_drives_and_saves_cogs_for_upgrades(play):
    W = World({}, cogs=160)
    r = play(W, upgradeMode="pick", upgrades=["Optimize"], cogsForUpgrades=15, buyDrives=True,
             drives={"White": {"on": False}, "Red": {"on": True, "max": 2}, "Blue": {"on": True, "max": 0}})
    assert W.bought[:2] == ["Red", "Blue"] and set(W.bought) <= {"Red", "Blue"}, text(r)


def test_a_drive_you_cant_pay_isnt_tried_forever(play):
    W = World({}, cogs=300, honey=False)
    r = play(W, buyDrives=True)
    assert W.bought == [] and r["ok"], text(r)


def test_goo_quest_uses_gumdrops(play):
    W = World({"Gumdrops": 500}, goo=True)
    win.events.clear()
    r = play(W, stopRound=1, gumdropSlot=4)
    pressed = win.events.count(("down", "4"))
    assert 30 <= pressed <= 75, (pressed, text(r))  # all along the two minutes, never quicker than the game takes them
    assert W.used == [] and "using Gumdrops (hotbar slot 4) for the goo" in text(r)  # the Inventory stays shut


def test_no_gumdrops_without_a_slot_or_a_goo_quest(play):
    win.events.clear()
    play(World({"Gumdrops": 500}, goo=True), stopRound=1)
    play(World({"Gumdrops": 500}), stopRound=1, gumdropSlot=4)
    assert not [e for e in win.events if e[1] in "1234567" and e[1] == "4"]
    assert [rbc.gumdrop_slot(types.SimpleNamespace(cfg=lambda k, d, v=v: v)) for v in (0, "", None, "x", 8, "3", 7)] == [0, 0, 0, 0, 0, 3, 7]


def test_gumdrops_from_your_materials_go_by_the_key_too(play):
    win.events.clear()
    W = World({"Gumdrops": 500})
    r = play(W, stopRound=1, gumdropSlot=4, materials=[dict(item="Gumdrops", rounds="1", amount=5, every=0)])
    assert win.events.count(("down", "4")) == 5 and W.used == [], text(r)


def test_a_wrong_gumdrop_slot_is_told(play):
    r = play(World({"Gumdrops": 500}, goo=True, stray=1, slow=True, lose_at=1), stopRound=1, gumdropSlot=4)
    assert text(r).count("Are your Gumdrops really in hotbar slot 4") == 1, text(r)


def test_it_does_not_start_without_the_gumdrops_slot():
    wrong = lambda goo, slot, spr="Supreme": plan.slot_wrong(
        {"rbc": {"gooQuests": goo, "gumdropSlot": slot}, "settings": {"sprinkler": spr, "sprinklerKey": 1}})
    assert "Pick the hotbar slot" in wrong(True, 0) and not wrong(False, 0) and not wrong(True, 4)
    assert "both set to hotbar slot 1" in wrong(True, 1) and not wrong(True, 1, "None")


def test_missed_ways_are_taken_again(play):
    W = World({}, miss=3)
    r = play(W, stopRound=1)
    assert r["ok"] and "try 3 of 5" in text(r)


def test_a_lost_round_ends_cleanly(play):
    r = play(World({}, slow=True))
    assert not r["ok"] and "ran out of time" in r["msg"]


# ------------------------------------------------------------------ the ways
def test_the_glider_timing_reaches_the_real_path_runner(monkeypatch):
    """The real Game.run_path, with key presses recorded: E, then the glider's two presses after exactly the delay."""
    clock = fakes.Clock()
    log = []
    monkeypatch.setattr(game, "time", clock)
    monkeypatch.setattr(win, "key_down", lambda k: log.append((clock.t, "down", k)))
    monkeypatch.setattr(win, "key_up", lambda k: log.append((clock.t, "up", k)))
    monkeypatch.setattr(win, "tap", lambda k, hold=0.05: log.append((clock.t, "tap", k)))
    ctl = control.Control(control.json.loads(control.json.dumps(control.DEFAULTS)))
    ctl.sleep = clock.sleep
    for route in (rbc.TO_ROBO, rbc.TO_DRIVES):
        for delay in (0.62, 0.66, 0.74):
            log.clear()
            g = game.Game(ctl)
            g.goto_cannon = lambda up=0: None
            g.walk = lambda tiles, keys, **k: log.append((clock.t, "walk", tiles, tuple(keys)))
            g.travel = lambda tiles, **k: 0
            g.run_path(rbc.way(route, delay), glide=False)
            fired = next(e[0] for e in log if e[1:] == ("up", "e"))
            glide = [e[0] for e in log if e[1:] == ("tap", "space")]
            assert len(glide) == 2 and abs(glide[0] - fired - delay) < 0.005
            down = [e[2] for e in log if e[1] == "down"]
            assert sorted(down) == sorted(e[2] for e in log if e[1] == "up")  # no key left held


def test_path_test_needs_ten_in_a_row_and_tunes_the_glider(monkeypatch, tmp_path):
    monkeypatch.setattr(control, "SETTINGS", tmp_path)
    monkeypatch.setattr(control, "FILE", tmp_path / "robo.json")
    ctl = control.Control(control.json.loads(control.json.dumps(control.DEFAULTS)), lambda *a: None, lambda *a: None)
    go = lambda g, c, tries=5, fresh=False: c.cfg("paths.gliderAt") >= 0.72  # a PC where only a later glider works
    monkeypatch.setattr(rbc, "go_robo", go)
    monkeypatch.setattr(rbc, "go_shop", go)
    assert control.test_ways(None, ctl) == {"Robo Bear": True, "Drive Shop": True}
    assert control.load()["paths"]["gliderAt"] >= 0.72
    monkeypatch.setattr(rbc, "go_shop", lambda *a, **k: False)
    assert control.test_ways(None, ctl)["Drive Shop"] is False


# ------------------------------------------------------------------ back to Robo Bear from anywhere
class Map:
    """Somewhere on the map: only a reset brings you home, and only the way from home ends at Robo Bear."""

    def __init__(self, where, hive=True, drops=0):
        self.where, self.hive, self.drops, self.resets = where, hive, drops, 0

    def reset(self):
        self.resets += 1
        if self.drops:
            self.drops -= 1
            raise game.NoRoblox("Disconnected")
        if not self.hive:
            raise game.ResetFailed("Not on the hive pad after 5 resets")
        self.where = "hive"

    def run_path(self, text, glide=True):
        if text.startswith("cannon"):
            assert self.where == "hive", "took the way from the wrong place"
            self.where = "robo"

    e_key = lambda self: self.where in ("robo", "shop", "Polar Bear")
    prompt_text = lambda self: {"robo": "Talk to Robo Bear", "shop": "Open Shop"}.get(self.where, "Talk to Polar Bear")
    at = None
    _count = lambda self: None
    save_miss = lambda self, what: None


@pytest.fixture
def trip(monkeypatch, tmp_path):
    monkeypatch.setattr(control, "SETTINGS", tmp_path)
    monkeypatch.setattr(plan, "OWN_PATHS", tmp_path)
    monkeypatch.setattr(rbc, "menu_up", lambda g: False)
    monkeypatch.setattr(chain, "_file", lambda: tmp_path / "chain.json")
    monkeypatch.setattr(reconnect, "disconnected", lambda g: False)
    monkeypatch.setattr(reconnect, "rejoin", lambda g, ctl: True)

    def claim(g, ctl):
        g.hive = True
        return True
    monkeypatch.setattr(reconnect, "claim_hive", claim)
    return control.Control(control.json.loads(control.json.dumps(control.DEFAULTS)), lambda *a: None, lambda *a: None)


def back(m, ctl):
    m.ctl = ctl
    return control._online(m, ctl, lambda: rbc.go_robo(m, ctl))


@pytest.mark.parametrize("where", ["hive", "shop", "Pine Tree", "Coconut", "Polar Bear", "ocean"])
def test_back_to_robo_bear_from_anywhere(trip, where):
    m = Map(where)
    assert back(m, trip) and m.where == "robo" and m.resets == 1


def test_already_at_robo_bear_stays_but_the_path_test_doesnt(trip):
    m = Map("robo")
    assert back(m, trip) and m.resets == 0
    assert rbc.go_robo(m, trip, tries=1, fresh=True) and m.resets == 1


def test_back_without_a_hive_and_after_disconnects(trip):
    m = Map("ocean", hive=False)
    assert back(m, trip) and m.where == "robo"
    m = Map("ocean", drops=2)
    assert back(m, trip) and m.where == "robo"
    trip.data["settings"]["autoReconnect"] = False
    with pytest.raises(RuntimeError, match="disconnected"):
        back(Map("ocean", drops=1), trip)


def test_a_disconnect_never_spends_more_passes_than_allowed(trip, monkeypatch):
    asked = []

    def run(g, ctl, passes):
        asked.append(passes)
        ctl.spent += passes
        if len(asked) == 1:
            raise game.NoRoblox("Disconnected")  # right after the pass was used
        return {"ok": True, "passes": passes, "msg": ""}
    monkeypatch.setattr(rbc, "run", run)
    monkeypatch.setattr(passes, "Stock", Plenty)
    control.challenge(Map("hive"), trip)
    assert asked == [1, 0]


# ------------------------------------------------------------------ no resets, the position check, the sprinkler
def test_goes_back_to_robo_bear_on_foot_between_rounds(play):
    W = World({})
    r = play(W, stopRound=3)
    assert r["round"] == 3 and W.walks == 3, text(r)
    # one for the first trip to him, and one a round to leave him: no way from there has been taught
    assert r["resets"] == 1 + 3


def test_a_full_bag_is_carried_home_not_reset(play, monkeypatch):
    bag, trips = [80], []

    def walk_home(self, field, may_reset=True):
        trips.append(field)
        self.W.where, self.at_home, self.at = "hive", True, None
        return True
    monkeypatch.setattr(FakeGame, "backpack", lambda self: bag[0])
    monkeypatch.setattr(FakeGame, "walk_home", walk_home, raising=False)
    r = play(World({}), stopRound=2)
    assert r["ok"] and trips == ["Pine Tree"] * 2 and r["resets"] == 1 + 2, text(r)


def test_a_drive_only_needs_a_reset_after_one_was_used():
    ctl = types.SimpleNamespace(log=lambda *a: None, cfg=lambda k, d=None: d)
    g = types.SimpleNamespace(at=(-337, -185), backpack=lambda: 10, ctl=ctl, lives=4)
    assert rbc.straight_on(g, ctl, {}, True) and rbc.straight_on(g, ctl, {"drive_life": 3}, True)
    assert not rbc.straight_on(g, ctl, {"drive_life": 4}, True)


def test_a_taught_way_leaves_robo_bear_without_a_reset(play, monkeypatch):
    g = types.SimpleNamespace(at=(-633, 60), backpack=lambda: 10, ctl=types.SimpleNamespace(log=lambda *a: None, cfg=lambda k, d=None: d))
    assert rbc.straight_on(g, g.ctl, {}, False)
    g.at = None
    assert not rbc.straight_on(g, g.ctl, {}, False)


def test_no_sign_of_the_field_is_looked_into(play, monkeypatch):
    W = World({}, slow=True, stray=1, above=(True, False))  # arrives; later nothing shows it's there, and the look says no
    r = play(W, stopRound=1)
    assert "no sign of Pine Tree" in text(r) and "This isn't Pine Tree: going there again" in text(r), text(r)
    assert len(W.fields) >= 2


def sprinkler_game(kind, says=(), seen=True):
    clock, keys, walked, says = fakes.Clock(), [], [], iter(says)
    ctl = control.Control(control.json.loads(control.json.dumps(control.DEFAULTS)), lambda *a: keys.append(a[0]))
    ctl.data["settings"].update(sprinkler=kind, sprinklerKey=2)
    ctl.sleep = clock.sleep
    g = game.Game(ctl)
    g.tap = lambda k, n=1: keys.append(k)
    g.walk = lambda n, ks, **k: walked.append((n, *ks))
    g._sprinkler_refused = lambda: next(says, None)
    return g, keys, walked


def test_every_sprinkler_is_placed(monkeypatch, tmp_path):
    monkeypatch.setattr(control, "SETTINGS", tmp_path)
    monkeypatch.setattr(rbc, "sprinkler_near", lambda g: True)
    for kind, n in (("Supreme", 1), ("Basic", 1), ("Silver", 2), ("Golden", 3), ("Diamond", 4), ("None", 0)):
        g, keys, walked = sprinkler_game(kind)
        g.place_sprinkler()
        assert keys == ["2"] * n, kind
        where = {k: sum(w[0] for w in walked if w[1] == k) for k in "wasd"}
        assert where["w"] == where["s"] and where["a"] == where["d"], kind  # back where it began


def test_a_sprinkler_that_doesnt_show_is_placed_again_and_a_refusal_means_the_wrong_place(monkeypatch, tmp_path):
    monkeypatch.setattr(control, "SETTINGS", tmp_path)
    monkeypatch.setattr(rbc, "sprinkler_near", lambda g: False)
    g, keys, _ = sprinkler_game("Supreme")
    g.place_sprinkler()
    assert keys[:3] == ["2"] * 3 and "can't see a Supreme sprinkler" in keys[3]
    g, keys, _ = sprinkler_game("Basic", says=["field"])
    with pytest.raises(game.Lost):
        g.place_sprinkler()


def test_a_missed_path_saves_a_picture(monkeypatch, tmp_path):
    import numpy as np
    monkeypatch.setattr(control, "SETTINGS", tmp_path)
    monkeypatch.setattr(game, "APP_FOLDER", tmp_path)
    logs = []
    g = game.Game(control.Control(control.json.loads(control.json.dumps(control.DEFAULTS)), lambda *a: logs.append(a)))
    g.w, g.h, g.shot = 40, 30, lambda *a, **k: np.zeros((30, 40, 3))
    g.save_miss("Robo Bear")
    assert not logs and list(tmp_path.rglob("*_Robo_Bear.jpg"))


# ------------------------------------------------------------------ taught ways
def test_a_recording_becomes_a_path():
    ev = [(0.0, "down", "s", 32), (1.0, "down", "space", 32), (1.1, "up", "space", 32), (2.0, "up", "s", 32),
          (2.5, "down", ".", 32), (2.6, "up", ".", 32), (3.0, "down", "d", 32), (4.0, "up", "d", 32)]
    assert ways.to_path(ev).splitlines() == [
        "down s", "go 8.00", "down space", "go 0.80", "up space", "go 7.20", "up s", "wait 0.500", "rot r 1", "wait 0.100",
        "wait 0.400", "down d", "go 8.00", "up d"]


def test_taught_ways_are_on_the_map_and_reach_other_fields(monkeypatch, tmp_path):
    monkeypatch.setattr(ways, "FILE", tmp_path / "paths" / "ways.json")
    monkeypatch.setattr(ways, "DEFAULTS", tmp_path / "none.json")
    monkeypatch.setattr(chain, "_file", lambda: tmp_path / "chain.json")
    bear = chain.PLACES[ways.BEAR][:2]
    assert ways.install() == [] and chain.way(bear, "field:Rose", 32, ways.BEAR) is None
    ways.save({"Rose": {"path": "down s\ngo 70\nup s", "secs": 9, "down": [-320, 119]}})
    ways.install()
    secs, links = chain.way(bear, "field:Rose", 32, ways.BEAR)
    assert secs == 9 and len(links) == 1
    assert chain.way(bear, "field:Sunflower", 32, ways.BEAR)[0] < 20  # by way of Rose
    ways.forget("Rose")
    assert chain.way(bear, "field:Rose", 32, ways.BEAR) is None


@pytest.mark.parametrize("right", [True, False])
def test_teaching_keeps_only_a_way_that_works(monkeypatch, tmp_path, right):
    monkeypatch.setattr(ways, "FILE", tmp_path / "paths" / "ways.json")
    monkeypatch.setattr(ways, "DEFAULTS", tmp_path / "none.json")
    monkeypatch.setattr(chain, "_file", lambda: tmp_path / "chain.json")
    monkeypatch.setattr(control, "SETTINGS", tmp_path)
    clock = fakes.Clock()
    monkeypatch.setattr(ways, "time", clock)
    ctl = control.Control(control.json.loads(control.json.dumps(control.DEFAULTS)), lambda *a: None, lambda *a: None)
    ctl.sleep = clock.sleep
    g = types.SimpleNamespace(yaw=2, speed=lambda: 32.0, at=None, _count=None, ctl=ctl, tap=lambda *a: None)
    monkeypatch.setattr(rbc, "go_robo", lambda *a, **k: True)
    monkeypatch.setattr(chain, "look", lambda g, field, reach=12: True)
    monkeypatch.setattr(chain, "go", lambda g, place: right)
    t0 = clock.t
    ok, said = ways.teach(g, ctl, "Rose", lambda k: k == "s" and 2 < (clock.t - t0) % 60 < 8, lambda: False)
    assert ok is right and ("is learned" if right else "simpler way") in said
    assert list(ways.load()) == (["Rose"] if right else [])
    if right:
        assert ways.load()["Rose"]["path"].startswith("down s\ngo 4")
    ways.forget("Rose")


# ------------------------------------------------------------------ the real map and walking code, with keys recorded
@pytest.fixture
def walker(monkeypatch, tmp_path):
    clock = fakes.Clock()
    monkeypatch.setattr(game, "time", clock)
    monkeypatch.setattr(chain, "time", clock)
    monkeypatch.setattr(control, "SETTINGS", tmp_path)
    monkeypatch.setattr(chain, "_file", lambda: tmp_path / "chain.json")
    monkeypatch.setattr(ways, "FILE", tmp_path / "paths" / "ways.json")
    monkeypatch.setattr(ways, "DEFAULTS", tmp_path / "none.json")
    monkeypatch.setattr(chain, "look", lambda g, field, reach=12: setattr(g, "walked", 0.0) or True)
    from hivemind import quests
    monkeypatch.setattr(quests, "talk", lambda *a, **k: False)
    ways.install()  # (nothing left over from another test)
    ctl = control.Control(control.json.loads(control.json.dumps(control.DEFAULTS)), lambda *a: None, lambda *a: None)
    ctl.sleep = clock.sleep
    ctl.data["settings"]["beeCount"] = 35
    g = game.Game(ctl)
    ctl.game = g
    g.clock = clock.time
    for name, v in dict(speed=32.0, _v=32.0, on_pad=False, backpack=10, leave_shop=False, close_menus=False, close_chat=None, focus=None,
                        shift_lock=None, bag_sample=None, skip=None, find_prompt=True, haste=0, glides=False, keydelay=0.02,
                        _ground=None).items():
        setattr(g, name, v if name == "_v" else (lambda *a, _v=v, **k: _v))
    g.reset = lambda *a, **k: pytest.fail("it reset")
    yield g, ctl, clock
    win.moving = None


@pytest.mark.parametrize("field", [f for f in chain.FIELDS if f not in ("Coconut", "Pepper")])
def test_the_real_walk_from_every_field_to_the_cannon(walker, field):
    g, ctl, clock = walker
    chain.arrive(g, f"field:{field}")
    g.yaw, t0 = 0, clock.t
    assert rbc.back_to_cannon(g, ctl, rbc.TO_ROBO), field
    at, want = g.at, chain.PLACES[chain.CANNON]
    assert max(abs(at[0] - want[0]), abs(at[1] - want[1])) < 8 and g.yaw == 0 and g.by_cannon
    assert clock.t - t0 < 60 and not win.held & set("wasd")


def test_the_real_walk_from_robo_bear_by_a_taught_way(walker):
    g, ctl, _ = walker
    chain.arrive(g, ways.BEAR)
    g.yaw = 2
    assert not chain.go(g, "field:Rose", game.TO_FIELD["Rose"])  # nothing taught: the usual way, with a reset
    ways.save({"Rose": {"path": "down s\ngo 70\nup s", "secs": 9, "down": [-320, 119]}})
    ways.install()
    try:
        chain.arrive(g, ways.BEAR)
        g.yaw, g.patience = 2, 8
        assert chain.go(g, "field:Rose", game.TO_FIELD["Rose"]) and chain.in_field(g.at) == "Rose"
        assert g.yaw == chain.path_turns(game.TO_FIELD["Rose"]) % 8
    finally:
        ways.forget("Rose")


def test_the_real_walk_down_from_the_drive_shop(walker, monkeypatch):
    g, ctl, _ = walker
    chain.arrive(g, rbc.SPOTS["Drive Shop"])
    g.yaw = 2
    bear = chain.PLACES[ways.BEAR]
    near = lambda g: abs(g.at[0] - bear[0]) < 8 and abs(g.at[1] - bear[1]) < 14
    monkeypatch.setattr(rbc, "_at_robo", near)
    assert rbc.go_robo(g, ctl) and g.place == ways.BEAR


# ------------------------------------------------------------------ hive combos
def bee(name, gifted=False):
    return {"name": name + " Bee", "level": 5, "gifted": gifted, "at": (0, 0)}


def test_combo_bees_go_first_and_it_can_be_switched_off():
    have = ["Puppy Bee", "Tadpole Bee"]
    menu = [bee("Precise"), bee("Baby"), bee("Bear")]  # Puppy + Tadpole + Baby = The Infants, all of them gifted
    assert rbc.combo_bonus(bee("Baby", True), have)[1:] != ("The Infants", 3, 3)  # the first two weren't gifted: it isn't complete
    menu[1] = bee("Baby", True)
    assert rbc.pick_bee(menu, have, combos=True, gifted=have)["name"] == "Baby Bee"
    assert rbc.pick_bee(menu, have)["name"] == "Precise Bee"
    assert rbc.combo_bonus(menu[1], have, have)[1:] == ("The Infants", 3, 3)
    plain = [bee("Precise"), bee("Bumble"), bee("Bear")]  # Bumble + Frosty + Ninja = Snowball Fighters, any of them
    assert rbc.pick_bee(plain, ["Frosty Bee", "Ninja Bee"], combos=True)["name"] == "Bumble Bee"
    assert rbc.pick_bee(menu + [bee("Digital")], have, combos=True)["name"] == "Digital Bee"  # the drives go onto it


def test_combos_that_halve_a_boost_are_left_out():
    have = ["Rad Bee", "Hasty Bee"]
    assert rbc.combo_bonus(bee("Cool", True), have, have)[1] != "The Accelerators"


def test_combos_that_cant_be_finished_or_need_a_gifted_bee():
    assert rbc.combo_bonus(bee("Rad"), [], left=0) == (0, "", 0, 0)  # no combo is one bee
    c = next(c for c in rbc_combos() if not c["mutation"] and sum(b[1] for b in c["bees"]) and len({b[0] for b in c["bees"]}) == len(c["bees"]))
    last = next(b for b in c["bees"] if b[1])
    have = [b[0] + " Bee" for b in c["bees"] if b is not last]
    assert rbc.combo_bonus(bee(last[0], True), have, have, left=0)[2] >= 3
    assert rbc.combo_bonus(bee(last[0], False), have, have, left=0)[1] != c["name"]


def rbc_combos():
    from hivemind import combos
    return combos.combos()


@pytest.mark.parametrize("on", [True, False])
def test_the_combo_switch_reaches_the_challenge(play, on):
    r = play(World({}), stopRound=3, hiveCombos=on)
    assert ("hive combo" in text(r)) is on, text(r)


# ------------------------------------------------------------------ finding the quickest ways by itself
@pytest.fixture
def learner(walker, monkeypatch, tmp_path):
    """The real walking code; `works(field, path, nth time)` says whether that path ends in the field."""
    g, ctl, clock = walker
    monkeypatch.setattr(ways, "TRIED", tmp_path / "paths" / "tried.json")
    monkeypatch.setattr(ways, "time", clock)
    g.glides, L = lambda: True, types.SimpleNamespace(runs=[], works=lambda field, path, n: True, g=g, ctl=ctl, logs=[])
    ctl.log = lambda t, kind="": L.logs.append(t)

    def go_robo(g, ctl, tries=5, fresh=False):
        chain.arrive(g, ways.BEAR)
        g.yaw, L.last = 2, None
        return True
    real = game.Game.run_path

    def run_path(path, glide=True):
        L.last = path
        L.runs.append(path)
        real(g, path, glide)

    def look(g, field, reach=12):
        ok = L.last is None or L.works(field, L.last, L.runs.count(L.last))
        g.walked, g.at = 0.0, g.at if ok else None
        return ok
    monkeypatch.setattr(rbc, "go_robo", go_robo)
    monkeypatch.setattr(chain, "look", look)
    g.run_path = run_path
    yield L
    ways.save({})
    ways.install()


@pytest.mark.parametrize("field", list(chain.COLOURS))
def test_every_option_ends_in_the_field(field):
    (x, z, yaw), goal = chain.PLACES[ways.BEAR], chain.PLACES[f"field:{field}"][:2]
    opts = ways.options(field, 32)
    assert len(opts) >= 9 and len({n for _, n, _ in opts}) == len(opts)
    unit = {}
    for dx, dz in ((4, 0), (-4, 0), (0, 4), (0, -4)):  # which key goes which way with this camera
        r, d = chain.seen_at((x + dx, z + dz), (x, z), yaw)
        unit["d" if r > 0.5 else "a" if r < -0.5 else "s" if d > 0.5 else "w"] = (dx, dz)
    for _, name, path in opts:
        at, held = [x, z], []
        for line in path.splitlines():
            op, *a = line.split()
            keys, n = (a[1:], float(a[0])) if op == "w" else (held, 0)
            if op == "down":
                held += a
            elif op == "up":
                held = [k for k in held if k not in a]
            elif op == "go":
                n = float(a[0]) * ways.FLIGHT / (1.28 if "far" in name else 1)
            for k in keys if n else ():
                at = [p + q * n / (1.414 if len(keys) == 2 else 1) for p, q in zip(at, unit[k])]
        assert not held and max(abs(p - q) for p, q in zip(at, goal)) < 8, (field, name, at, goal)


def test_it_keeps_the_quickest_way_that_works(learner):
    L = learner
    opts = ways.options("Rose", 32)
    L.works = lambda f, path, n: path != opts[0][2]
    assert ways.learn(L.g, L.ctl, ["Rose"])
    assert ways.load()["Rose"]["path"] == opts[1][2]  # the first doesn't get there, the next one does: nothing quicker left
    assert L.runs.count(opts[1][2]) == 2  # once to find out, once more to be sure


def test_a_way_that_works_only_once_is_not_kept(learner):
    L = learner
    opts = ways.options("Rose", 32)
    L.works = lambda f, path, n: path == opts[2][2] or n < 2
    assert ways.learn(L.g, L.ctl, ["Rose"]) and ways.load()["Rose"]["path"] == opts[2][2], L.logs


def test_far_fields_are_reached_through_near_ones(learner):
    L = learner
    near = {p for _, _, p in ways.options("Rose", 32)}
    L.works = lambda f, path, n: path in near
    ways.learn(L.g, L.ctl, ["Pumpkin", "Rose"])
    assert "Rose" in ways.load() and ways.quickest(L.g, "Pumpkin"), L.logs  # Rose first, being nearer


def test_learning_goes_on_where_it_was_stopped_and_says_what_is_left(learner, monkeypatch):
    L = learner

    class Stop(Exception):
        pass

    def works(f, path, n):
        if len(L.runs) == 3:
            raise Stop
        return False
    L.works = works
    with pytest.raises(Stop):
        ways.learn(L.g, L.ctl, ["Rose"])
    done = set(L.runs[:2])
    L.runs.clear()
    L.works = lambda *a: False
    assert not ways.learn(L.g, L.ctl, ["Rose"]) and not done & set(L.runs)
    assert "Still a reset for Rose" in L.logs[-1] and not ways.load()


def recorder(monkeypatch, pressed, camera=lambda t: False):
    clock, notes = fakes.Clock(), []
    monkeypatch.setattr(ways, "time", clock)
    ctl = types.SimpleNamespace(sleep=clock.sleep, big=notes.append, log=lambda *a: None, status=lambda *a: None)
    t0 = clock.t
    g = types.SimpleNamespace(speed=lambda: 32.0)
    return (lambda: ways.record(g, ctl, lambda k: pressed(k, clock.t - t0), lambda: camera(clock.t - t0))), notes


def test_recording_waits_for_your_first_key_and_shows_whose_turn_it_is(monkeypatch):
    rec, notes = recorder(monkeypatch, lambda k, t: k == "w" and 120 < t < 128)  # two minutes to find the window
    ev = rec()
    assert [e[1:3] for e in ev] == [("down", "w"), ("up", "w")] and "YOUR TURN" in notes[0] and "done in" in notes[-1]


def test_a_right_click_is_fine_but_turning_with_the_mouse_isnt(monkeypatch):
    walk = lambda k, t: k == "w" and 5 < t < 12
    assert recorder(monkeypatch, walk, lambda t: 1 < t < 4 or 6 < t < 6.1)[0]()  # before the first step, and a click
    with pytest.raises(ways.Again, match="camera"):
        recorder(monkeypatch, walk, lambda t: 6 < t < 7)[0]()


def test_a_failed_teaching_says_why_at_the_end(monkeypatch, tmp_path):
    monkeypatch.setattr(control, "SETTINGS", tmp_path)
    said = []
    monkeypatch.setattr(rbc, "go_robo", lambda *a, **k: False)
    ctl = control.Control(control.json.loads(control.json.dumps(control.DEFAULTS)), lambda *a: None, said.append)
    g = types.SimpleNamespace(focus=lambda: None, check_layout=lambda: None)
    monkeypatch.setattr(game, "Game", lambda c: g)
    monkeypatch.setattr(ctl, "sleep", lambda s: None)
    ctl._run(control.teach("Rose"), "Teaching a way")
    assert "Run the path test" in said[-1] and "Rose wasn't learned" in said[-1]


# ------------------------------------------------------------------ which bee first
@pytest.mark.parametrize("hive", ["Blue", "Red", "White"])
def test_every_colour_has_a_whole_order(hive):
    from hivemind import beerules
    from robo import bees
    assert sorted(bees.ORDER[hive]) == sorted(b.removesuffix(" Bee") for b in beerules.BEES)
    assert bees.ORDER[hive][:2] == ("Digital", "Vicious")


def test_the_recommended_orders_differ_by_colour():
    from robo import bees
    menu = [bee("Tadpole"), bee("Precise"), bee("Buoyant")]
    first = lambda hive: rbc.pick_bee(menu, hive=hive, order=bees.order({}, hive))["name"]
    assert (first("Blue"), first("Red"), first("White")) == ("Tadpole Bee", "Precise Bee", "Precise Bee")


def test_your_own_order_wins_and_is_completed():
    from robo import bees
    mine = bees.order({"Red": ["Buoyant", "Basic", "Nonsense", "Basic"]}, "Red")
    assert mine[:3] == ["Buoyant", "Basic", "Digital"] and len(mine) == 46
    weak, strong = bee("Buoyant"), dict(bee("Basic", True), level=25)
    assert rbc.pick_bee([strong, weak], order=mine)["name"] == "Buoyant Bee"  # stars and levels don't beat the order
    two = [bee("Basic"), bee("Basic", True)]
    assert rbc.pick_bee(two, order=mine)["gifted"]  # but decide between two of the same
    assert bees.order({"Red": ["Buoyant"]}, "Blue")[0] == "Digital"  # each colour has its own


def test_a_finished_combo_beats_the_order_but_not_its_top():
    from robo import bees
    have, order = ["Frosty Bee", "Ninja Bee"], bees.order({}, "Blue")
    menu = [bee("Vicious"), bee("Bumble")]
    assert rbc.pick_bee(menu, have, combos=True, order=order)["name"] == "Bumble Bee"
    assert rbc.pick_bee(menu, have, combos=False, order=order)["name"] == "Vicious Bee"
    assert rbc.pick_bee(menu + [bee("Digital")], have, combos=True, order=order)["name"] == "Digital Bee"


@pytest.mark.parametrize("own", [False, True])
def test_the_order_reaches_the_challenge(play, own):
    W = World({}, digital_offered=1)
    play(W, stopRound=1, hiveCombos=False, beeOrder={"Blue": ["Basic"]} if own else {})
    assert W.digital is not own


# ------------------------------------------------------------------ the referee
class Ref:
    def __init__(self, monkeypatch):
        self.clock, self.panel, self.menu, self.words = fakes.Clock(), True, False, []
        monkeypatch.setattr(rbc, "time", self.clock)
        monkeypatch.setattr(rbc, "panel_up", lambda img: self.panel)
        monkeypatch.setattr(rbc, "menu_up", lambda g: self.menu)
        monkeypatch.setattr(rbc, "_panel_box", lambda g: (0, 0, 1, 1))
        monkeypatch.setattr(rbc, "_menu_box", lambda g: (0, 0, 1, 1))
        monkeypatch.setattr(rbc, "_lines", lambda img: self.words)
        monkeypatch.setattr(rbc, "parse_end", lambda lines: lines or None)
        self.g = types.SimpleNamespace(shot=lambda *a: None, resetting=False)
        self.ctl = types.SimpleNamespace(interrupt=None)
        self.r = rbc.Referee(self.g, self.ctl, {"round": 1})
        monkeypatch.setattr(self.r, "_watch", lambda: None)

    def look(self, n=1):
        for _ in range(n):
            self.r.poll()
            self.clock.sleep(0.1)


def test_the_referee_sees_a_beaten_round_within_half_a_second(monkeypatch):
    R = Ref(monkeypatch)
    R.look(5)
    R.panel, t0 = False, R.clock.t
    while not R.r.verdict:
        R.look()
    assert R.r.verdict == "beaten" and R.clock.t - t0 < 0.6
    with pytest.raises(rbc.RoundOver):
        R.r.check()


def test_the_referee_ignores_a_flash_and_a_panel_not_shown_yet(monkeypatch):
    R = Ref(monkeypatch)
    R.panel = False
    R.look(30)  # the round's panel isn't there yet
    assert R.r.verdict is None
    R.panel = True
    R.look()
    R.panel = False
    R.look(2)
    R.panel = True
    R.look(5)
    assert R.r.verdict is None
    R.panel = False
    R.look(6)
    R.panel = True  # back at the last look before it breaks off
    R.r.check()
    assert R.r.verdict is None


def test_the_referee_sees_the_end_screen_and_waits_for_a_respawn(monkeypatch):
    R = Ref(monkeypatch)
    R.look()
    R.menu, R.words = True, ["Time's up!"]
    R.look()
    assert R.r.verdict == "failed"
    R.g.resetting = True
    R.r.check()  # (nothing: you'd be left in the middle of a respawn)
    R.g.resetting = False
    with pytest.raises(rbc.RoundOver):
        R.r.check()
    R.r.check()  # (once a second only, so that letting go of keys isn't broken off too)


# ------------------------------------------------------------------ quick menus
class Menus:
    def __init__(self, monkeypatch, takes, after=0.1):
        """takes = which click works; after = seconds until the next menu shows."""
        self.clock, self.clicks, self.at = fakes.Clock(), [], None
        monkeypatch.setattr(rbc, "time", self.clock)

        def click(slow):
            self.clicks.append(slow)
            if len(self.clicks) == takes:
                self.at = self.clock.t + after
        menu = lambda n: {"screen": "bee", "round": 1, "cogs": 5, "bees": [{"name": f"B{n}{i}", "level": 1, "gifted": False, "at": (i, i)} for i in range(3)]}
        self.old, self.new = menu(1), menu(2)
        put = lambda k, f: monkeypatch.setattr(rbc, k, f)
        put("_tap_at", lambda g, c, at: click(False))
        put("_click", lambda g, c, at, wait=0.6: (click(True), self.clock.sleep(wait)))
        put("_frame", lambda g: None)
        put("_changed", lambda g, c, *a: self.clock.sleep(0.1) or True)
        put("menu_up", lambda g: True)
        put("read_menu", lambda g: self.new if self.at and self.clock.t >= self.at else self.old)
        self.ctl = types.SimpleNamespace(sleep=self.clock.sleep, log=lambda *a: None)
        self.t0 = self.clock.t

    def choose(self):
        return rbc._choose(None, self.ctl, (1, 1), self.old)


def test_a_choice_goes_on_as_soon_as_the_next_menu_is_there(monkeypatch):
    M = Menus(monkeypatch, 1)
    assert M.choose() is M.new and M.clicks == [False] and M.clock.t - M.t0 < 0.5


def test_a_missed_click_is_made_again(monkeypatch):
    M = Menus(monkeypatch, 2)
    assert M.choose() is M.new and M.clicks == [False, True]


def test_a_slow_menu_gets_no_second_click(monkeypatch):
    M = Menus(monkeypatch, 1, after=1.5)
    assert M.choose() is M.new and M.clicks == [False]


# ------------------------------------------------------------------ the ways that come with it
def test_the_six_ways_that_come_with_it_start_at_robo_bear_and_end_in_their_field(walker, monkeypatch):
    g, ctl, _ = walker
    monkeypatch.setattr(ways, "DEFAULTS", __import__("pathlib").Path(ways.__file__).with_name("default_ways.json"))
    try:
        assert set(ways.install()) == {"Rose", "Pine Tree", "Cactus", "Pumpkin", "Strawberry", "Spider"}
        for f, w in ways.known().items():
            assert chain.in_field(tuple(w["down"])) == f
            chain.arrive(g, ways.BEAR)
            g.yaw, g.patience = 2, 999
            assert chain.go(g, f"field:{f}", game.TO_FIELD[f]), f
        ways.save({"Rose": {"path": "down s\ngo 9\nup s", "secs": 9, "down": [-320, 119]}})
        assert ways.known()["Rose"]["secs"] == 9 and len(ways.known()) == 6  # yours goes before the one that came with it
        ways.forget("Rose")
        ways.forget("Cactus")
        assert set(ways.known()) == {"Pine Tree", "Pumpkin", "Strawberry", "Spider"}
    finally:
        monkeypatch.setattr(ways, "DEFAULTS", ways.FILE.with_name("none"))
        ways.save({})
        ways.install()


@pytest.mark.parametrize("path, known", [("down s\ngo 40\nup s", True), ("down s\njump 0.1\ngo 40\nup s", False)])
def test_a_round_that_ends_on_the_way_keeps_the_place_only_on_foot(walker, path, known):
    g, ctl, clock = walker
    chain.arrive(g, ways.BEAR)
    g.yaw, t0 = 2, clock.t

    def nap(s):
        clock.sleep(s)
        if clock.t - t0 > 1:
            raise rbc.RoundOver("beaten")
    ctl.sleep = nap
    with pytest.raises(rbc.RoundOver):
        g.run_path(path)
    assert bool(g.at) is known and not win.held


# ------------------------------------------------------------------ Mechsquitos, tokens and the other ways
from hivemind import lookout, mechs, seek  # noqa: E402
from robo import routes  # noqa: E402


def picture(spots, extra=()):
    """A field with Mechsquitos drawn as the game shows them: dark body, red eyes, lime-green gear."""
    import numpy as np
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1920, 1009), (45, 130, 60))
    d = ImageDraw.Draw(im)
    for x in range(20, 1920, 60):
        d.ellipse((x, 500, x + 12, 512), fill=(235, 30, 30))  # red flowers
    d.rectangle((900, 100, 1100, 112), fill=(31, 231, 68))  # a health bar
    for x, y in spots:
        d.ellipse((x + 10, y - 10, x + 50, y + 40), fill=(115, 250, 35))
        d.ellipse((x - 8, y - 14, x + 26, y + 18), fill=(52, 46, 48))
        d.ellipse((x - 8, y - 6, x + 4, y + 8), fill=(250, 2, 1))
    for shape, box, colour in extra:
        getattr(d, shape)(box, fill=colour)
    return np.asarray(im)


def test_mechsquitos_are_found_and_nothing_else():
    at = [(500, 300), (1300, 640)]
    found = sorted(mechs.find(picture(at)))
    assert len(found) == 2 and all(abs(f[0] - a[0]) < 15 and abs(f[1] - a[1]) < 15 for f, a in zip(found, at)), found
    assert mechs.find(picture([])) == []
    cogmower = [("ellipse", (600, 300, 700, 400), (215, 215, 220)), ("rectangle", (590, 330, 612, 352), (250, 5, 5))]
    assert mechs.find(picture([], cogmower)) == []


def test_the_reset_camera_puts_the_middle_under_you():
    x, y = mechs.flat(960, 504, 1920, 1009, 0)
    assert abs(y) < 0.01 and 0 < x < 0.6
    assert mechs.flat(1500, 504, 1920, 1009)[0] > 3 and mechs.flat(960, 800, 1920, 1009)[1] > 2 > -2 > mechs.flat(960, 250, 1920, 1009)[1]
    assert mechs.flat(960, 0, 1920, 1009) is None or mechs.flat(960, 0, 1920, 1009)[1] < -20


def dodger(at, still=True, room=(8, 8)):
    d = mechs.Dodger(room)
    for i in range(8):
        d.seen.append((100 + i * 0.12, [(at[0] + (0 if still else i * 0.8), at[1])]))
    return d


def test_it_steps_aside_only_from_one_that_aims_along_your_way():
    now = 100.9
    assert dodger((0, -10)).step(["w"], (0, 0), (0, 0), now) in "ad"  # walking at it
    assert dodger((0, -10)).step([], (0, 0), (0, 0), now) in "ad"  # standing
    assert dodger((0, -10)).step(["a"], (0, 0), (0, 0), now) is None  # across its line already
    assert dodger((0, -10), still=False).step(["w"], (0, 0), (0, 0), now) is None  # it's still flying about
    assert dodger((0, -10)).step(["w"], (7, 0), (0, 0), now) == "a"  # not out of the field
    d = dodger((0, -10))
    first = d.step(["w"], (0, 0), (0, 0), now)
    d.did(first, 3.5, now)
    assert d.step(["w"], (0, 0), (0, 0), now) is None  # one step at a time
    assert d.step(["w"], (0, 0), (0, 0), now + 0.3 - 0.3 + mechs.REST + 0.01) is None  # (nothing seen since)


@pytest.fixture
def arena(walker, monkeypatch):
    """The real walking code against a Mechsquito that hangs still, aims and shoots at where you are at that moment."""
    g, ctl, clock = walker
    for m in (mechs, lookout, seek):
        monkeypatch.setattr(m, "time", clock)
    g._bag_full, g.tilted, g.w, g.h = None, 0, 1920, 1009
    A = types.SimpleNamespace(g=g, clock=clock, mech=(0.0, -12.0), shots=[], hits=0, fired=0, next=clock.t + 2.0, looked=0.0, L=None)
    A.world = lambda: g._where()
    nap = ctl.sleep

    def sleep(s):
        for _ in range(max(1, round(s / 0.02))):
            nap(min(s, 0.02))
            now, me = clock.t, g._where()
            if now >= A.next:
                A.next, A.fired = now + 2.0, A.fired + 1
                A.shots.append((now + math.dist(me, A.mech) / 15, me))
            for s_ in [x for x in A.shots if x[0] <= now]:
                A.hits += math.dist(me, s_[1]) < 1.2  # its blast
                A.shots.remove(s_)
            if A.L and now - A.looked >= 0.12:
                A.looked = now
                p = (A.mech[0] - me[0], A.mech[1] - me[1])
                A.L.dodger.look(types.SimpleNamespace(shape=(1009, 1920)), me, now, lambda x, y, *_: p)
    ctl.sleep = sleep
    monkeypatch.setattr(mechs, "find", lambda img: [(0, 0)])
    return A


import math  # noqa: E402


def run_legs(A, secs):
    """Short legs toward the Mechsquito and back, as a narrow field has them, with a stop to place something now and then."""
    g, end = A.g, A.clock.t + secs
    while A.clock.t < end:
        for keys, n in ((["w"], 5), (["s"], 5)):
            left = n
            while left >= 0.3:
                g._leg_stop = (lambda: A.L.wants(keys)) if A.L else None
                left -= g.walk(left, keys, interruptible=True) or 0
                if A.L and left >= 0.3:
                    A.L.act(keys)
            g._leg_stop = None
        if A.L:
            A.L.back()
            A.L.begin()


def test_dodging_makes_shots_miss(arena):
    A = arena
    A.mech = (0.0, -9.0)
    A.g.walk(0.5, ["s"])
    run_legs(A, 60)
    without, fired = A.hits, A.fired
    A.hits = A.fired = 0
    A.L = lookout.Lookout(A.g, A.g.ctl, "Blue", (8, 8), True)
    run_legs(A, 60)
    print("hit without:", without, "of", fired, "with:", A.hits, "of", A.fired)
    assert without >= 5 and A.hits <= without / 2 and A.L.dodger.count > 5
    assert max(map(abs, A.L._pos(A.g._where()))) < 8 and not win.held


def test_tokens_are_fetched_in_order_and_it_goes_back(arena):
    A = arena
    A.mech = (50.0, 50.0)
    g = A.g
    L = lookout.Lookout(g, g.ctl, "Blue", (8, 8), False, model=lambda img: [])
    me = g._where()
    tokens = {"Haste": [me[0] + 2, me[1]], "Smile": [me[0] - 4, me[1] - 3], "Rage": [me[0], me[1] + 2], "Token Link": [me[0] + 20, me[1]]}
    order, nap = [], g.ctl.sleep

    def sleep(s):
        nap(s)
        at, now = g._where(), A.clock.t
        for n in [n for n, p in tokens.items() if n != "Rage" and math.dist(p, at) < 1]:
            order.append(n)
            del tokens[n]
        L.seeker.look([(n, *p) for n, p in tokens.items()], (0, 0), 1, 1, now, lambda x, y, w, h: (x, y))
    g.ctl.sleep = sleep
    for _ in range(4):
        sleep(0.1)
    assert L.wants(["w"])
    L.act(["w"])
    assert order == ["Smile", "Haste"], order  # Rage isn't on the blue list, and the Token Link is outside the field
    assert math.dist(g._where(), me) < 0.6 and L.seeker.got == 2


def test_token_names_and_boxes():
    import numpy as np
    assert seek.key("token_link") == seek.key("Token Link") == seek.key("TokenLink") == "tokenlink"
    assert seek.key("Duped Focus") == seek.key("duped token") == "duped" and seek.key("Smiley") == "smile"
    a = np.zeros((1, 6, 50), np.float32)  # v8 / v11: one column a box
    a[0, :4, 3], a[0, 5, 3] = (100, 80, 20, 20), 0.9
    a[0, :4, 4], a[0, 5, 4] = (102, 81, 20, 20), 0.8
    assert [(b[0], b[5]) for b in seek.decode(a, 2)] == [(100.0, 1)]
    b = np.array([[[90, 70, 110, 90, 0.9, 1], [0, 0, 5, 5, 0.1, 0]]], np.float32)  # v10: finished boxes
    assert [(x[0], x[1], x[5]) for x in seek.decode(b, 2)] == [(100.0, 80.0, 1)]


def test_without_a_model_no_token_is_chased(monkeypatch, tmp_path):
    monkeypatch.setattr(seek, "FOLDER", tmp_path / "models")
    monkeypatch.setattr(seek, "_model", [])
    assert seek.load(lambda *a: pytest.fail("it said something")) is None


def test_every_added_path_can_be_walked(walker):
    g, ctl, _ = walker
    known = {"w", "go", "wait", "down", "up", "tap", "rot", "jump", "ramp", "cannon"}
    assert len(routes.book()) == 150
    for name in routes.book():
        for slot, bees in ((1, 10), (3, 35), (6, 50)):
            t = routes.text(name, slot, bees)
            assert t and {x.split()[0] for x in t.splitlines()} <= known, name


@pytest.mark.parametrize("field", list(game.TO_FIELD))
def test_the_other_way_ends_with_the_same_view(field):
    for route in (game.TO_FIELD[field], game.TO_FIELD_CANNON.get(field)):
        other = route and routes.other_way(field, route)
        if other:
            assert chain.path_turns(other) % 8 == chain.path_turns(route) % 8
            assert field not in game.TO_FIELD_CANNON or other.startswith("cannon") != route.startswith("cannon")


def test_a_missed_way_is_changed_and_changed_back(walker):
    g, ctl, _ = walker
    rbc.take_other_way(g, ctl, "Rose")
    assert g.other_ways["Rose"] != game.TO_FIELD_CANNON["Rose"]
    rbc.take_other_way(g, ctl, "Rose")
    assert "Rose" not in g.other_ways


# ------------------------------------------------------------------ walking speed
from hivemind import vision as V  # noqa: E402


@pytest.fixture
def runner(walker, monkeypatch):
    """The real walking code; the character goes exactly as fast as the game says, whatever the macro thinks."""
    g, ctl, clock = walker
    for name in ("speed", "haste", "glides"):
        g.__dict__.pop(name, None)
    S = types.SimpleNamespace(g=g, ctl=ctl, haste=0, bear=None, others=set(), toxin=1, base=28.0, times=1.0, gone=0.0)
    monkeypatch.setattr(V, "haste_stacks", lambda row, seen=None, now=None: S.haste)
    monkeypatch.setattr(V, "bear_morph", lambda row: S.bear)
    monkeypatch.setattr(V, "speed_buffs", lambda row: set(S.others))
    monkeypatch.setattr(V, "toxin_stacks", lambda row: S.toxin)
    g.shot, g.offset, g._reading, g.w, g.h, g.hwnd = (lambda *a, **k: None), (lambda: 21), None, 1920, 1009, None

    def real():
        v = (S.base + (24 if S.bear == "Gummy" else 4 if S.bear else 0)) * (1 + 0.1 * S.haste) * S.times
        return v * (pace.steps(S.toxin, *pace.TOXIN) if "mechsquito_toxin" in S.others else 1) * (2 if "haste_plus" in S.others else 1)
    nap = ctl.sleep

    def sleep(s):
        nap(s)
        if win.held:
            S.gone += real() * s / 4
        if S.change:
            S.change()
    S.change = None
    ctl.sleep = sleep
    g._buff_t = 0

    def go(tiles):
        S.gone = 0.0
        g._buff_t = 0
        g.walk(tiles, ["w"])
        return S.gone
    S.go = go
    return S


@pytest.mark.parametrize("haste,bear,others,toxin", [
    (0, None, (), 1), (1, None, (), 1), (10, None, (), 1), (0, "Brown", (), 1), (4, "Polar", (), 1), (0, "Gummy", (), 1),
    (3, None, ("haste_plus",), 1), (0, None, ("mechsquito_toxin",), 1), (2, "Black", ("mechsquito_toxin",), 10)])
def test_every_buff_walks_the_same_distance(runner, haste, bear, others, toxin):
    S = runner
    S.haste, S.bear, S.others, S.toxin = haste, bear, set(others), toxin
    for tiles in (3, 20, 60):
        assert abs(S.go(tiles) - tiles) < 0.4, (tiles, S.gone)


def test_buffs_that_come_and_go_in_the_middle_of_a_walk(runner):
    S, clock = runner, runner.g.clock
    t0 = clock()

    def change():
        t = clock() - t0
        S.haste = 0 if t < 1 else min(10, int(t * 4))
        S.bear = "Brown" if t > 2 else None
    S.change = change
    assert abs(S.go(80) - 80) < 1.5, S.gone


@pytest.mark.parametrize("at", [0.07, 0.3, 0.55, 0.81, 1.2, 1.93])
@pytest.mark.parametrize("first,then", [(0, 10), (10, 0), (3, 4), (4, 3), (5, 0), (0, 5)])
def test_one_change_in_a_walk_costs_next_to_nothing(runner, at, first, then):
    """Steps taken before a change was seen are counted again with the speed it really was."""
    S, clock = runner, runner.g.clock
    S.haste, t0 = first, clock()

    def change():
        S.haste = first if clock() - t0 < at else then
    S.change = change
    assert abs(S.go(60) - 60) < 0.45, S.gone


def test_the_buffs_are_read_ten_times_a_second(runner, monkeypatch):
    S, looks = runner, []
    monkeypatch.setattr(V, "bear_morph", lambda row: looks.append(S.g.clock()) or None)
    t0 = S.g.clock()
    S.go(60)
    assert len(looks) >= 6.5 * (S.g.clock() - t0), len(looks) / (S.g.clock() - t0)


def test_the_helper_reads_beside_a_walk(monkeypatch):
    """With real threads and time: readings that take 60 ms don't hold up the walk, and there are many a second."""
    import threading
    import time
    from hivemind import game as G
    monkeypatch.setattr(G, "time", time)
    g, by = G.Game.__new__(G.Game), []
    g.hwnd, g.ctl, g._buff_t = 1, types.SimpleNamespace(), 0

    def shot(*a):
        by.append(threading.current_thread())
        time.sleep(0.06)
    g.shot, g.offset, g.w = shot, lambda: 21, 1920
    for name, v in dict(haste_stacks=3, bear_morph=None, speed_buffs=set(), toxin_stacks=None).items():
        monkeypatch.setattr(V, name, lambda *a, _v=v: _v)
    assert g.haste() == 3 and by == [threading.main_thread()]
    t0, slowest = time.time(), 0
    while time.time() - t0 < 1.5:
        t = time.time()
        g._watch_speed()
        assert g.haste() == 3
        slowest = max(slowest, time.time() - t)
        time.sleep(0.01)
    assert by.count(threading.main_thread()) == 1 and len(by) >= 8 and slowest < 0.05, (len(by), slowest)
    g._walk_until = 0


def test_a_morph_missed_for_one_look_still_counts(runner):
    S, looks = runner, iter(range(10 ** 6))
    monkey = V.bear_morph
    V.bear_morph = lambda row: None if next(looks) % 3 == 1 else "Brown"
    try:
        S.bear = "Brown"
        assert S.g.bear() == "Brown"
        S.g._buff_t = 0
        assert S.g.bear() == "Brown"
    finally:
        V.bear_morph = monkey


def test_speed_upgrades_and_the_games_own_number(runner, monkeypatch):
    monkeypatch.setattr(pace, "check", REAL_CHECK)
    S, g = runner, runner.g
    assert not pace.bought(g, "Multithread") and g.speed() == 28
    S.times = 1.25
    wrong = S.go(40)
    assert wrong > 49  # (what happened before: a quarter too far)
    assert pace.bought(g, "Client-Side") and abs(S.go(40) - 40) < 0.4
    pace.bought(g, "Overfit: Blue")
    pace.bought(g, "Overfit: Blue")
    assert abs(g.speed() - 28 * 1.25 * pace.steps(2, 10, 0.95, 0.75)) < 0.01
    # the game's number wins over the typed one, and upgrades already in it aren't counted twice
    monkeypatch.setattr(scan, "read_movespeed", lambda g, ctl, gear=None: (40.0, None))
    pace.check(g, S.ctl)
    assert abs(g.speed() - 40) < 0.01
    pace.new_challenge(g)
    assert abs(g.speed() - 40 / (1.25 * pace.steps(2, 10, 0.95, 0.75))) < 0.01
    for bad in ((None, "no menu"), (99.0, None)):
        monkeypatch.setattr(scan, "read_movespeed", lambda g, ctl, gear=None: bad)
        before = g.speed()
        assert pace.check(g, S.ctl) is None and g.speed() == before
    S.ctl.data["settings"]["readSpeed"] = False
    monkeypatch.setattr(scan, "read_movespeed", lambda *a: pytest.fail("it was turned off"))
    pace.check(g, S.ctl)


def test_steps_between_the_first_and_the_last_level():
    assert [round(pace.steps(n, 10, 0.95, 0.75), 3) for n in (0, 1, 10, 12)] == [1, 0.95, 0.75, 0.75]
    assert pace.factor({"Client-Side": 1, "Stack Overflow": 1}) == 1.25 * 0.75


def test_the_challenge_reads_the_speed_again_after_a_speed_upgrade(play):
    W = World({}, cogs=40, offers=(("Client-Side", 5), ("Credit", 6)))
    play(W, stopRound=3, upgradeMode="pick", upgrades=["Client-Side"])
    first = len(W.reads)
    V2 = World({}, cogs=40, offers=(("Credit", 6),))
    play(V2, stopRound=3, upgradeMode="pick", upgrades=["Credit"])
    assert first == 3 and len(V2.reads) == 3 and V2.reads[0] == "hive"  # before each of the three rounds


def test_haste_while_teaching_a_way():
    ev = [(0.0, "down", "w", 28.0), (1.0, "speed", "", 28.0), (2.0, "up", "w", 56.0)]
    assert ways.to_path(ev).splitlines() == ["down w", "go 7.00", "go 14.00", "up w"]


# ------------------------------------------------------------------ going fast
from hivemind import ledger  # noqa: E402


def test_the_ledger_counts_each_second_once(monkeypatch):
    clock = fakes.Clock()
    monkeypatch.setattr(ledger, "time", clock)
    L = ledger.Ledger()
    clock.sleep(5)
    with L("going to fields"):
        clock.sleep(10)
        with L("resets"):
            clock.sleep(60)
        clock.sleep(2)
    assert L.text() == "1:17 = resets 1:00, going to fields 0:12, other 0:05"


@pytest.mark.parametrize("setup,start,secs,left", [((0, 0, 300), 80, 82, 0), ((50, 15, 60), 60, 47, 15), ((50, 15, 60), 99, 62, 39)])
def test_a_round_converts_only_part_of_the_bag(walker, monkeypatch, setup, start, secs, left):
    g, ctl, clock = walker
    t0 = clock.t
    g.convert_from, g.convert_to, g.convert_most = setup
    monkeypatch.setattr(g, "backpack", lambda: max(0, round(start - (clock.t - t0))))  # 1% a second
    for name, v in dict(prompt="blue", at_hive=True).items():
        monkeypatch.setattr(g, name, lambda _v=v: _v, raising=False)
    assert g.convert() and clock.t - t0 <= secs + 1 and abs(g.backpack() - left) <= 1


def test_a_bag_that_doesnt_empty_isnt_waited_for(walker, monkeypatch):
    g, ctl, clock = walker
    t0 = clock.t
    g.convert_from, g.convert_to, g.convert_most = 50, 15, 60
    monkeypatch.setattr(g, "backpack", lambda: 70)
    for name, v in dict(prompt="blue", at_hive=True).items():
        monkeypatch.setattr(g, name, lambda _v=v: _v, raising=False)
    g.convert()
    assert clock.t - t0 < 23


@pytest.mark.parametrize("start,reward", [(0, 30), (40, 30)])
def test_cogs_are_only_counted_when_there_can_be_a_drive(play, monkeypatch, start, reward):
    drives = {"White": {"on": True, "max": 0}, "Red": {"on": False}}
    slow, quick = World({}, cogs=start), World({}, cogs=start)
    with monkeypatch.context() as m:
        m.setattr(rbc, "BONUS", 10 ** 6)  # (always enough for a drive, as far as it knows: counts every time)
        play(slow, stopRound=6, buyDrives=True, drives=drives)
    play(quick, stopRound=6, buyDrives=True, drives=drives)
    assert quick.bought == slow.bought and quick.bought, (quick.bought, slow.bought)  # not one drive fewer
    assert quick.counted <= slow.counted
    print(slow.counted, quick.counted)


def test_a_round_is_only_given_up_when_nothing_is_in_the_bag_for_it():
    goal = lambda kind, done: {"kind": kind, "done": done}
    assert rbc.as_good_as_lost([goal("pollen", .3)], .5, 100)
    assert not rbc.as_good_as_lost([goal("pollen", .3)], .5, 180) and not rbc.as_good_as_lost([goal("pollen", .4)], .7, 100)
    assert not rbc.as_good_as_lost([goal("convert", 0)], 0, 100)
    assert rbc.as_good_as_lost([goal("convert", 1), goal("pollen", 0)], .5, 100)


def test_a_reset_is_taken_when_it_is_quicker(play, monkeypatch):
    waits = []
    monkeypatch.setattr(chain, "way", lambda at, goal, v, place=None, fly=0: (30.0, ()))

    for quick, patience in ((True, 0), (False, 40)):
        ctl = types.SimpleNamespace(cfg=lambda k, d=None, q=quick: q if k == "rbc.resetIfFaster" else True if k == "paths.noReset" else d,
                                    where=lambda t: None)
        g = types.SimpleNamespace(ctl=ctl, at=(0, 0), place="field:Rose", at_home=False, on_pad=lambda: False, backpack=lambda: 0,
                                  speed=lambda: 30, patience=0)
        monkeypatch.setattr(chain, "flies", lambda g: 0)
        monkeypatch.setattr(chain, "to_cannon", lambda g, route: waits.append(g.patience) or True)
        assert rbc.back_to_cannon(g, ctl, rbc.TO_ROBO)
        assert waits[-1] == patience
        g.backpack = lambda: 20  # between rounds: emptied by a reset now, or it fills up at the round's start
        assert rbc.back_to_cannon(g, ctl, rbc.TO_ROBO) is (not quick)


def test_one_hiccup_doesnt_end_the_night(monkeypatch):
    ctl = control.Control(control.json.loads(control.json.dumps(control.DEFAULTS)), lambda *a: None, lambda *a: None)
    ctl.data["rbc"].update(passes=3)
    monkeypatch.setattr(ways, "install", lambda: None)
    monkeypatch.setattr(control, "_online", lambda g, c, job: job())
    script = iter([(True, 1), (False, 0), (True, 1), (False, 0), (False, 0)])
    n = []

    def run(g, c, passes):
        ok, used = next(script)
        n.append(ok)
        c.spent += used
        return {"ok": ok}
    monkeypatch.setattr(rbc, "run", run)
    monkeypatch.setattr(passes, "Stock", Plenty)
    assert control.challenge(None, ctl) == {"ok": False} and len(n) == 5
    ctl.data["rbc"].update(allPasses=True, passes=0)
    script = iter([(True, 1)] * 60 + [(False, 1)])
    n.clear()
    control.challenge(None, ctl)
    assert len(n) == 61  # a pass spent on a challenge that went wrong: stop there


class Legs:
    """The game's side: how fast you really walk, by what's picked."""
    hive_gifted, picked_gifted, whole_between, ups = True, False, False, {}
    reads = 0

    def __init__(self, g, ctl, monkeypatch):
        self.g, self.ctl = g, ctl
        g.__dict__.pop("measured", None)
        monkeypatch.setattr(pace, "check", REAL_CHECK)
        monkeypatch.setattr(scan, "read_movespeed", self.read)
        pace.new_challenge(g)

    def real(self, place):
        whole = place == "out" or place == "between" and self.whole_between
        return 28 / 1.15 ** (not self.hive_gifted) * (1 if (self.hive_gifted if whole else self.picked_gifted) else 1 / 1.15 if self.hive_gifted else 1) \
            * (1 if whole else pace.factor(self.ups))

    def read(self, g, ctl, gear=None):
        self.reads += 1
        v = round(self.real(self.place), 1)
        self.quick = any(abs(v - x) <= 0.3 for x in gear)
        return v, None

    def round(self, bee=None, star=True):
        g = self.g
        if bee:
            b = {"name": bee, "gifted": star}
            pace.offered(g, [b])
            pace.picked(g, b)
        pace.in_round(g, True)
        self.place = "in"
        if pace.news(g):
            pace.check(g, self.ctl)
        assert abs(pace.base(g) / self.real("in") - 1) < 0.01, (pace.base(g), self.real("in"))
        pace.in_round(g, False)
        self.place = "between"
        if pace.news(g):
            pace.check(g, self.ctl)
        assert abs(pace.base(g) / self.real("between") - 1) < 0.01, (pace.base(g), self.real("between"))

    def start(self):
        self.place, self.picked_gifted, self.ups = "out", False, {}
        pace.new_challenge(self.g)
        if not self.g.__dict__.get("measured"):
            pace.check(self.g, self.ctl, learn=False)
        assert abs(pace.base(self.g) / self.real("out") - 1) < 0.01, (pace.base(self.g), self.real("out"))


@pytest.mark.parametrize("whole_between", [False, True])
@pytest.mark.parametrize("hive,star_read", [(True, True), (True, False), (False, True)])
def test_hasty_bee_counts_only_while_it_is_picked(runner, monkeypatch, hive, star_read, whole_between):
    L = Legs(runner.g, runner.ctl, monkeypatch)
    L.hive_gifted, L.whole_between = hive, whole_between
    for n in range(3):
        L.start()
        L.round("Basic Bee")  # no Hasty Bee yet: slower when your hive has a gifted one
        L.picked_gifted = hive
        L.round("Hasty Bee", star=hive and star_read)
        L.round("Basic Bee")
        L.ups = {"Client-Side": 1}
        pace.bought(L.g, "Client-Side")
        L.round()
        if n == 0:
            first = L.reads
    L.start()
    assert first <= 6 and L.reads == first  # each thing is looked at once, then it's known
    L.round("Hasty Bee", star=hive) if not hive else None


def test_hasty_bee_without_reading_goes_by_the_star(runner, monkeypatch):
    g = runner.g
    pace.new_challenge(g)
    pace.offered(g, [{"name": "Hasty Bee", "gifted": True}])
    pace.in_round(g, True)
    assert abs(pace.base(g) - 28 / 1.15) < 0.01 and abs(g.speed() - 28 / 1.15) < 0.01
    pace.picked(g, {"name": "Hasty Bee", "gifted": True})
    assert abs(g.speed() - 28) < 0.01
    pace.new_challenge(g)
    assert abs(g.speed() - 28) < 0.01


def test_a_speed_upgrade_is_only_checked_once_a_session(runner, monkeypatch):
    monkeypatch.setattr(pace, "check", REAL_CHECK)
    g, ctl = runner.g, runner.ctl
    monkeypatch.setattr(scan, "read_movespeed", lambda g, ctl, gear=None: (28.0, None))
    pace.check(g, ctl)
    pace.in_round(g, True)
    pace.check(g, ctl)
    assert pace.bought(g, "Stack Overflow") and abs(pace.base(g) - 21) < 0.01 and pace.news(g) == {"Stack Overflow"}
    pace.check(g, ctl)  # the game still says 28: it doesn't slow you down
    assert abs(pace.base(g) - 28) < 0.01
    pace.new_challenge(g)
    assert pace.bought(g, "Stack Overflow") and not pace.news(g) and abs(pace.base(g) - 28) < 0.01
