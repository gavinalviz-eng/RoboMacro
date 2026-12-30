"""The real challenge code against a simulated game: menus, panel, inventory, drive shop and the round clock."""
import pytest

from tests import fakes

win = fakes.install()
from hivemind import game, optimize, rbc, reconnect, scan, tasks  # noqa: E402
from robo import control, plan  # noqa: E402


class World:
    """What the game would do, reduced to what the macro can see and press."""

    def __init__(self, items, cogs=0, digital_offered=0, offers=(), goo=False, honey=True, miss=0, slow=False, lose_at=None, quit_misses=0):
        self.items, self.cogs, self.digital_offered, self.offers = dict(items), cogs, digital_offered, offers
        self.goo, self.honey, self.miss, self.slow = goo, honey, miss, slow
        self.lose_at, self.quit_misses = lose_at, quit_misses
        self.round, self.menu, self.panel, self.where, self.shop_at = 0, None, None, "hive", None
        self.passes, self.upgrades, self.used, self.bought, self.fields, self.digital = 0, [], [], [], [], False
        self.life = set()  # drive colours used since the last reset
        self.over = False

    def open_menu(self):
        self.round += 1
        self.slow |= self.round == self.lose_at
        self.left = list(self.offers)
        self.menu = "quest"


class FakeGame:
    w, h, tilted, at_home, moved = 1920, 1009, 0, False, True

    def __init__(self, ctl, world, clock):
        self.ctl, self.W, self.clock_ = ctl, world, clock

    def bag_sample(self):
        pass

    def reset(self, convert=True):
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
        self.W.fields.append(field)
        self.W.where = field
        self.clock_.sleep(15)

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


@pytest.fixture
def play(monkeypatch, tmp_path):
    def run(world, **rbc_cfg):
        clock = fakes.Clock()
        cfg = control._fill({"rbc": {"passes": 1, "stopRound": 2, "upgradeMode": "none", "buyDrives": False, **rbc_cfg}},
                            control.json.loads(control.json.dumps(control.DEFAULTS)))
        logs = []
        ctl = control.Control(cfg, lambda t, k="info": logs.append((k, t)), lambda t: None)
        ctl.sleep = clock.sleep
        g = FakeGame(ctl, world, clock)
        monkeypatch.setattr(control, "SETTINGS", tmp_path)
        monkeypatch.setattr(tasks, "TIMERS", tmp_path / "timers.json")
        monkeypatch.setattr(plan, "OWN_PATHS", tmp_path)
        monkeypatch.setattr(scan, "account_file", lambda: tmp_path / "none.json")
        for m in (rbc, tasks):
            monkeypatch.setattr(m, "time", clock)
        W = world

        def read_menu(_):
            base = {"round": W.round, "cogs": W.cogs, "reroll": None, "start": None, "screen": W.menu}
            if W.menu == "quest":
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
                W.menu, W.panel, W.where = None, clock.time(), "hive"

        def panel(img=None):
            if W.panel is None:
                return False
            gone = clock.time() - W.panel
            if not W.slow and gone > 120:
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
            t = "Collect 50,000 Goo." if W.goo else "Collect 60,000 Blue Pollen."
            return {"round": W.round, "left": int(300 - gone), "cogs": W.cogs, "quit": ("quit", 0),
                    "objectives": [dict(rbc.objective(t), done=min(0.99, gone / (600 if W.slow else 121)))]}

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
        put = lambda name, fn: monkeypatch.setattr(rbc, name, fn)
        for name, fn in dict(read_menu=read_menu, menu_up=lambda _: W.menu is not None, _click=click, panel_up=panel,
                             read_panel=read_panel, open_round=open_round, _rows_now=rows, goals=lambda a: [],
                             _open_inventory=lambda *a: (161, 889), digital_active=lambda _: W.digital,
                             cogs_owned=lambda *a: W.cogs, _shop_item=shop_item, _keep=lambda *a: None,
                             keep_amulet=lambda *a: False, sprinkler_near=lambda _: True,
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
        r["logs"] = logs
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
    assert r["round"] == 11 and "round 12 ran out of time" in r["msg"], text(r)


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
    play(W, stopRound=1)
    assert len([u for u in W.used if u[1] == "Gumdrops"]) >= 20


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
    save_miss = lambda self, what: None


@pytest.fixture
def trip(monkeypatch, tmp_path):
    monkeypatch.setattr(control, "SETTINGS", tmp_path)
    monkeypatch.setattr(plan, "OWN_PATHS", tmp_path)
    monkeypatch.setattr(rbc, "menu_up", lambda g: False)
    monkeypatch.setattr(reconnect, "disconnected", lambda g: False)
    monkeypatch.setattr(reconnect, "rejoin", lambda g, ctl: True)

    def claim(g, ctl):
        g.hive = True
        return True
    monkeypatch.setattr(reconnect, "claim_hive", claim)
    return control.Control(control.json.loads(control.json.dumps(control.DEFAULTS)), lambda *a: None, lambda *a: None)


def back(m, ctl):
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
    control.challenge(Map("hive"), trip)
    assert asked == [1, 0]
