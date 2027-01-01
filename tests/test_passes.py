"""Getting Robo Passes, with the two dispensers side by side: free at x = 0, for tickets at x = 7."""
import types

import pytest

from hivemind import rbc, shop, tasks
from robo import control, passes, ways


class Place:
    def __init__(self, monkeypatch, tmp_path, have=0, tickets=1000, texts=("Use Free Robo Pass Dispenser", "Buy Robo Pass for 50 Tickets"),
                 ready=True, asks=False, miss=0, land=0, **cfg):
        self.have, self.tickets, self.texts, self.ready, self.asks, self.miss, self.land = have, tickets, texts, ready, asks, miss, land
        self.x, self.trips, self.counts, self.box, self.logs, self.free = None, [], 0, False, [], 0
        self.ctl = ctl = control.Control(control.json.loads(control.json.dumps(control.DEFAULTS)), lambda t, k="": self.logs.append(t), lambda t: None)
        ctl.data["rbc"].update({"buyPasses": True, **cfg})
        ctl.sleep = lambda s: None
        self.g = types.SimpleNamespace(trip=self.trip, run_path=self.walk, tap=self.tap, e_key=lambda: bool(self.text()) and not (self.x < 3 and not self.ready),
                                       prompt=lambda: "blue" if self.text() else None, banner_text=lambda second=False: "", save_miss=lambda n: None,
                                       shot=lambda *a: None, h=1009, w=1920, close_menus=lambda: None, reset=lambda: None)
        for o, n, v in ((tasks, "TIMERS", tmp_path / "timers.json"), (tasks, "_look", lambda g, c, w, tries=3: self.text()),
                        (tasks, "_search", lambda g, c, w: self.text()), (rbc, "panel_up", lambda i: False), (rbc, "menu_up", lambda g: False),
                        (passes, "owned", self.owned), (shop, "asked", lambda g: self.box), (shop, "answer", self.answer),
                        (ways, "install", lambda: None), (control, "_online", lambda g, c, job: job()), (rbc, "run", self.run)):
            monkeypatch.setattr(o, n, v)
        from hivemind import chain
        monkeypatch.setattr(chain, "missed", lambda g: None)

    def text(self):
        if self.x is None:
            return ""
        if abs(self.x) <= 2:
            return self.texts[0] + ("" if self.ready else " (21:29:45)")
        return self.texts[1] if abs(self.x - 7) <= 2 else ""

    def trip(self, place, path):
        self.trips.append(path)
        self.miss, self.x = max(0, self.miss - 1), None if self.miss else self.land

    def walk(self, text, glide=True):
        if self.x is not None:
            self.x += {"a": -1, "d": 1}.get(text.split()[2], 0)

    def tap(self, key, n=1):
        assert key == "e" and self.text()
        if abs(self.x) <= 2:
            assert self.ready
            self.ready, self.free, self.have = False, self.free + 1, self.have + 1
        elif self.asks:
            self.box = True
        else:
            self.sell()

    def sell(self):
        if self.tickets >= 50 and self.have < 10:
            self.tickets, self.have = self.tickets - 50, self.have + 1

    def answer(self, g, ctl, want, never=()):
        assert "ticket" not in never
        self.box = False
        self.sell()
        return True

    def owned(self, g, ctl):
        self.counts += 1
        return self.have

    def run(self, g, ctl, n):
        self.x = None
        if not n or not self.have:
            return {"ok": False, "msg": "no pass"}
        self.have -= 1
        ctl.spent += 1
        return {"ok": True, "msg": "done"}

    def play(self):
        return control.challenge(self.g, self.ctl)


@pytest.fixture
def place(monkeypatch, tmp_path):
    return lambda **k: Place(monkeypatch, tmp_path, **k)


@pytest.mark.parametrize("land", [-2, 0, 2, 7])
@pytest.mark.parametrize("asks", [False, True])
@pytest.mark.parametrize("texts", [("Use Free Robo Pass Dispenser", "Buy Robo Pass for 50 Tickets"), ("Robo Pass Dispenser",) * 2])
def test_it_buys_only_what_it_may_use(place, land, asks, texts):
    if land == 7 and texts[0] == texts[1]:
        pytest.skip("can't be told apart when it lands beyond the free one")
    P = place(passes=3, land=land, asks=asks, texts=texts)
    P.play()
    assert P.ctl.spent == 3 and P.tickets == 850 and P.have == 0 and len(P.trips) == 1 and not P.free, P.logs


def test_passes_you_have_come_first_and_ten_at_a_time(place):
    P = place(have=2, passes=14, buyPassesMost=0)
    P.play()
    assert P.ctl.spent == 14 and P.tickets == 1000 - 12 * 50 and len(P.trips) == 2


def test_the_limit_holds_with_every_pass(place):
    P = place(have=1, allPasses=True, buyPassesMost=12)
    assert P.play()["ok"] and P.ctl.spent == 13 and P.tickets == 400, P.logs


def test_too_few_tickets(place):
    P = place(passes=5, tickets=120)
    P.play()
    assert P.ctl.spent == 2 and P.tickets == 20 and len(P.trips) <= 3, P.logs


def test_the_free_one(place):
    P = place(have=1, passes=3, freePass=True, buyPasses=False)
    P.play()
    assert P.free == 1 and P.ctl.spent == 2 and P.tickets == 1000 and len(P.trips) == 1, P.logs
    Q = place(passes=2, freePass=True, ready=False)
    Q.play()
    assert Q.ctl.spent == 2 and not Q.free and Q.tickets == 900, Q.logs


def test_off_means_nothing_changes(place):
    P = place(have=3, passes=2, buyPasses=False)
    P.play()
    assert P.ctl.spent == 2 and not P.trips and P.tickets == 1000


def test_a_missed_way_is_tried_again_then_left(place):
    P = place(passes=1, miss=2)
    P.play()
    assert P.ctl.spent == 1 and P.trips[0] == tasks.COLLECT_CANNON["robopass"] and P.trips[2] == tasks.COLLECT["robopass"][3]
    Q = place(passes=1, miss=99)
    Q.play()
    assert len(Q.trips) == 3 and Q.tickets == 1000


def test_the_path_test_presses_nothing(place):
    P = place()
    assert "PASSED" in passes.test(P.g, P.ctl) and P.tickets == 1000 and not P.free and len(P.trips) == 10


def test_which_prompt_it_is():
    k = passes.kind
    assert k("Use Free Robo Pass Dispenser") == "free" and k("Robo Pass Dispenser (21:29:45)") == "free"
    assert k("Spend 50 Tickets for a Robo Pass") == "paid" and k("Use Robo Pass Dispenser") == ""
    assert k("Talk to Robo Bear") is None and k("Buy Robo Pass for 99 Robux") is None and k("") is None


def test_it_counts_before_every_challenge(place):
    P = place(have=3, allPasses=True, buyPasses=False)
    P.play()
    assert P.ctl.spent == 3 and P.counts == 4 and not P.trips  # before each of the three, and once more: none left


def test_a_wrong_zero_doesnt_end_the_run(place, monkeypatch):
    P = place(have=3, passes=3, buyPasses=False)
    reads = iter([3, 0, None])
    monkeypatch.setattr(passes, "owned", lambda g, ctl: next(reads))
    P.play()
    assert P.ctl.spent == 3


def test_it_scrolls_down_to_the_passes(monkeypatch):
    """Down the list a page at a time, and again from the top when a line was misread."""
    bag = [("Cog", 12), ("Ticket", 900), ("Gumdrops", 40), ("Coconut", 3), ("Glue", 9), ("Oil", 2), ("Robo Pass", 7), ("Star Jelly", 1)]
    at, bad = [0], [1]
    from hivemind import scan

    def rows(g):
        page = [(t, c, 200 + 90 * i) for i, (t, c) in enumerate(bag[at[0]:at[0] + 3])]
        return [("Rxbq", c, y) if bad[0] and t == "Robo Pass" else (t, c, y) for t, c, y in page]

    def top(*a):
        at[0] = 0

    def scroll(g, n, *box):
        if at[0] == len(bag) - 3:
            bad[0] = 0
        at[0] = max(0, min(len(bag) - 3, at[0] - n))
    for o, n, v in ((rbc, "_rows_now", rows), (rbc, "_open_inventory", lambda g, c: (160, 800)), (scan, "to_top", top), (scan, "scroll", scroll),
                    (tasks, "last", lambda k: 0), (tasks, "mark", lambda *a: None)):
        monkeypatch.setattr(o, n, v)
    ctl = types.SimpleNamespace(status=lambda *a: None, sleep=lambda s: None, log=lambda *a: None)
    assert passes.owned(types.SimpleNamespace(close_menus=lambda: None), ctl) == 7
