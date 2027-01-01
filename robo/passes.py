"""Robo Passes: the free one (every 22 hours) and the ones for 50 tickets. Both dispensers stand side by side behind the 30 Bee
Gate, the one for tickets to the right of the free one (wiki: Robo Pass Dispenser, 2027-01-01)."""
import re

from hivemind import rbc, shop, tasks
from hivemind.game import NoRoblox, ResetFailed, Stop
from robo import plan

PLACE, NAME, PRICE, MOST = "robopass", "Robo Pass", 50, 10  # (the dispensers refuse from 10 passes on)
WORDS = ("robo", "pass")


def kind(text):
    """"free", "paid", "" (a Robo Pass prompt that doesn't say which), or None for anything else."""
    t = (text or "").lower()
    if not any(w in t for w in WORDS) or "robux" in t or "robo bear" in t:
        return None
    if "free" in t or tasks.time_left(t) is not None:
        return "free"
    return "paid" if any(w in t for w in tasks.PAID_WORDS) or re.search(r"\b50\b", t) else ""


def owned(g, ctl):
    """How many Robo Passes are in the Inventory, None when it can't be opened."""
    ctl.status("Counting your Robo Passes")
    try:
        box = rbc._open_inventory(g, ctl)
        if not box:
            return None
        y = rbc._to_item(g, ctl, box, NAME, [])
        if y is None:  # it moved in the list, or a line was misread: once more, all the way down from the top
            tasks.mark("item_at_" + NAME, 0)
            y = rbc._to_item(g, ctl, box, NAME, [])
        n = 0 if y is None else next((c or 1 for t, c, ry in rbc._rows_now(g) if plan.same(t, NAME) and abs(ry - y) < 40), 1)
        ctl.log(f"You have {n} Robo Pass{'es' * (n != 1)}", "info")
        return n
    finally:
        g.close_menus()


def reach(g, ctl, tries=3):
    """To the free dispenser by the cannon, the last try on foot. The prompt's text there, "" when it wasn't found."""
    from hivemind import chain
    for n in range(tries):
        ctl.status("Going to the Robo Pass dispensers" + (f" (try {n + 1})" if n else ""))
        ctl.where("On the way to the Robo Pass dispensers")
        fly = ctl.cfg("settings.glider", "Glider") != "None" and (n < tries - 1 or tries == 1)
        path = plan.own_path("Robo Pass") or (tasks.COLLECT_CANNON if fly else {}).get(PLACE) or tasks.COLLECT[PLACE][3]
        if n:
            chain.missed(g)
        try:
            g.trip(PLACE, path)
        except (Stop, NoRoblox, ResetFailed):
            raise
        except Exception as e:
            ctl.log(f"Robo Pass dispensers: {e}", "warn")
            continue
        text = tasks._look(g, ctl, WORDS)
        if kind(text) is None:
            g.save_miss("Robo Pass Dispenser")
            text = tasks._search(g, ctl, WORDS)
        if kind(text) is not None:
            ctl.where("At the Robo Pass dispensers")
            return text
        ctl.log("Didn't find the Robo Pass dispensers" + (": going again" if n < tries - 1 else ""), "warn")
    return ""


def to_paid(g, ctl, text):
    """From the free dispenser right to the one for tickets (or back left, when the walk ended beyond it). Its prompt or ""."""
    if kind(text) == "paid":
        return text
    first, gap = text, False
    for key, n in (("d", 11), ("a", 18), ("s", 2), ("d", 14)):
        for _ in range(n):
            g.run_path(f"w 1 {key}\nwait 0.25", glide=False)
            now = tasks._look(g, ctl, WORDS, tries=1)
            k = kind(now)
            # One that doesn't say which: it's the other one when it reads differently or there was nothing in between
            if k == "paid" or k == "" and key == "d" and (gap or now != first):
                return now
            gap |= k is None
    return ""


def take_free(g, ctl, text):
    """Press E at the free dispenser when it's ready. True = got one."""
    left = tasks.time_left(text)
    if left is None and not g.e_key():
        left = tasks.time_left(g.banner_text(second=True)) or 3600
    if left is not None:
        tasks.mark(PLACE, tasks.time.time() - tasks.COLLECT[PLACE][1] + left + 5)
        ctl.log(f"The free Robo Pass is ready in {int(left // 3600)} h {int(left % 3600 // 60)} min", "info")
        return False
    g.tap("e")
    ctl.sleep(0.8)
    tasks.mark(PLACE)
    ctl.log("Took the free Robo Pass", "ok")
    return True


def buy(g, ctl, n):
    """Press E n times at the dispenser for tickets. How many presses it took: the Inventory says how many passes came."""
    done = 0
    for _ in range(n):
        text = tasks._look(g, ctl, WORDS)
        if kind(text) in (None, "free") or g.prompt() == "red":
            break
        g.tap("e")
        ctl.sleep(0.7)
        if shop.asked(g) and shop.answer(g, ctl, WORDS, never=("robux",)) is False:
            break
        done += 1
        ctl.sleep(0.4)
    return done


class Stock:
    """Keeps count of your passes through a run, and gets new ones."""
    def __init__(self, ctl):
        self.have, self.bought, self.off = None, 0, False

    def on(self, ctl):
        return bool(ctl.cfg("rbc.freePass", False) or ctl.cfg("rbc.buyPasses", False))

    def spent(self, n):
        if n and self.have is not None:
            self.have = self.have - n if self.have >= n else None  # (had more than it counted: count again)

    def to_buy(self, ctl, need):
        most = int(ctl.cfg("rbc.buyPassesMost", 10) or 0)  # 0 = no limit
        n = min(need, MOST) - (self.have or 0)
        return max(0, min(n, most - self.bought) if most else n) if ctl.cfg("rbc.buyPasses", False) else 0

    def fill(self, g, ctl, need):
        """Before every challenge: count your passes in the Inventory, get some when there are none left, and the free one
        when it's ready. need: how many more challenges there should be. False = certainly none left."""
        if need <= 0:
            return True
        if rbc.panel_up(g.shot(*rbc._panel_box(g))) or rbc.menu_up(g):
            return True  # a challenge is open: finish that one first
        expected, now = self.have, owned(g, ctl)
        if now is None:
            ctl.log("Couldn't count your Robo Passes: going on without", "warn")
            if expected is None:
                return True
            now = expected
        self.have = now
        if self.off or not self.on(ctl):
            return now > 0 or bool(expected)  # (none, but there should be some: Robo Bear will tell)
        free = bool(ctl.cfg("rbc.freePass", False)) and self.have < MOST and tasks.due(PLACE, tasks.COLLECT[PLACE][1])
        if not free and (self.have or not self.to_buy(ctl, need)):
            return self.have > 0
        before = self.have
        text = reach(g, ctl)
        if not text:
            self.off = True  # not at every challenge again
            ctl.log("Can't get to the Robo Pass dispensers: no more tries this run", "err")
            return self.have > 0
        if free and kind(text) != "paid":
            self.have += take_free(g, ctl, text)
        n = self.to_buy(ctl, need)
        pressed = 0
        if n:
            if to_paid(g, ctl, text):
                pressed = buy(g, ctl, n)
            else:
                g.save_miss("Robo Pass Dispenser for tickets")
                ctl.log("Didn't find the Robo Pass dispenser for tickets", "warn")
        if pressed or free:
            now = owned(g, ctl)
            self.have = self.have if now is None else now
        if n:
            got = max(0, self.have - before)
            self.bought += min(got, pressed)
            if pressed and got:
                ctl.log(f"Bought Robo Passes: you have {self.have} now ({PRICE} tickets each)", "ok")
            elif not self.have:
                self.off = True
                ctl.log(f"Got no Robo Pass. One costs {PRICE} tickets: do you have enough?", "warn")
        return self.have > 0


def test(g, ctl, goal=10, most=20):
    """Walk to the dispensers until it worked `goal` times in a row. Never presses E there."""
    row = best = total = 0
    while row < goal and total < most:
        g.reset()
        text = reach(g, ctl, tries=1)
        ok = bool(text and to_paid(g, ctl, text))
        total, row = total + 1, row + 1 if ok else 0
        best = max(best, row)
        ctl.log(f"Path test · Robo Passes: {'found both dispensers' if ok else 'found only the free one' if text else 'MISSED'} · "
                f"{row} in a row (run {total})", "ok" if ok else "warn")
    said = f"PASSED, {goal} out of {goal} in a row" if row >= goal else f"FAILED, best was {best} in a row in {total} runs"
    ctl.log(f"Path test · Robo Passes: {said}", "ok" if row >= goal else "err")
    return f"Robo Pass path: {said}"
