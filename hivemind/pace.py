"""How fast you walk without the buffs that show an icon: the Movespeed the game itself shows in its Settings menu, and the
Robo Bear upgrades and the gifted Hasty Bee that change it (they show no icon). Game.speed() puts Haste, Bear Morph and the others on top."""
from itertools import combinations

# upgrade: (levels, times at the first level, times at the last one), bee-swarm-simulator.fandom.com/wiki/Robo_Bear_Challenge (2026-12-30)
UPGRADES = {"Client-Side": (1, 1.25, 1.25), "Overfit: Blue": (10, 0.95, 0.75), "Stack Overflow": (1, 0.75, 0.75)}
HASTY = 1.15  # a gifted Hasty Bee's hive bonus (wiki: Hasty Bee). In a challenge only while that bee is picked
TOXIN = (10, 0.9, 0.75)  # Mechsquito Toxin by stacks: x0.9 with one, x0.75 at most


def steps(n, most, first, last):
    """What n levels or stacks do: `first` with one, `last` with all, evenly in between."""
    n = max(0, min(most, n))
    return 1.0 if not n else first if most == 1 else first + (last - first) * (n - 1) / (most - 1)


def factor(levels, without=()):
    out = 1.0
    for name, n in levels.items():
        if name not in without:
            out *= steps(n, *UPGRADES[name])
    return out


def _now(d):
    """What counts at this moment: (upgrades, is the Hasty Bee's bonus on; None = the whole hive works, as outside a challenge)."""
    if d.get("between") and d.get("plain_between"):  # (turned out: between rounds the whole hive is back, without upgrades)
        return {}, None
    return d.get("speed_ups", {}), d.get("hasty_now")


def _times(d, ups, hasty):
    on = d.get("hive_hasty") if hasty is None else hasty
    return factor(ups, d.get("no_effect", ())) * (HASTY if on else 1)


def base(g, d=None):
    """Studs a second without buffs. d: other facts than the game's own (see _if)."""
    d = g.__dict__ if d is None else d
    typed = max(1.0, float(g.ctl.cfg("settings.moveSpeed", 28)))
    v, had = d.get("measured") or (typed, ({}, None))
    return v * _times(d, *_now(d)) / _times(d, *had)


def bought(g, name):
    """An upgrade was bought. True when it changes how fast you walk."""
    from robo import plan
    hit = next((u for u in UPGRADES if plan.upgrade_same(name, u)), None)
    if hit:
        g.speed_ups = ups = dict(g.__dict__.get("speed_ups", {}))  # (a new one: what was measured keeps the old one)
        ups[hit] = ups.get(hit, 0) + 1
        g.ctl.log(f"{hit} changes how fast you walk: now {base(g):.1f} without buffs", "info")
    return bool(hit)


def offered(g, bees):
    """The bees in the menu: a gifted Hasty Bee there says that your hive has one."""
    if any(b["name"] == "Hasty Bee" and b["gifted"] for b in bees):
        g.hive_hasty = True


def picked(g, bee):
    """A bee was picked for the challenge."""
    d = g.__dict__
    if bee["name"] != "Hasty Bee":
        return
    d["hasty_picked"] = True
    d["hasty_now"] = bool(d.get("hasty_now") or d.get("hasty_star", bee["gifted"]))
    if d["hasty_now"]:
        d["hive_hasty"] = True
        g.ctl.log(f"Hasty Bee picked: its +15% counts from now on, {base(g):.1f} without buffs", "info")
    else:
        g.ctl.log("Hasty Bee picked. This one isn't gifted: only its Haste tokens make you faster, and those are counted", "info")


def in_round(g, on):
    """A round begins (only the picked bees work) or is over."""
    d = g.__dict__
    d["between"] = not on
    if on and d.get("hasty_now") is None:
        d["hasty_now"] = False
        if d.get("hive_hasty"):
            g.ctl.log(f"No Hasty Bee in this challenge: without its +15% you walk {base(g):.1f}", "info")


def new_challenge(g, joined=False):
    """The challenge is over, its upgrades and picks are gone. joined: it was one from before, whose upgrades aren't known, so
    what was measured in it counts no more."""
    d = g.__dict__
    d.update(speed_ups={}, hasty_now=None, hasty_picked=False, between=False)
    if joined or d.get("measured") and d["measured"][1][1] is not None and d.get("hive_hasty") is None:
        d["measured"] = None


def news(g):
    """What the game's number hasn't been looked at with yet, this session: the first round, Hasty Bee, an upgrade. Between
    rounds: whether the picks still count there, when that makes a difference."""
    d = g.__dict__
    if d.get("speed_fails", 0) >= 2:
        return set()
    if d.get("between"):
        picks = _times(d, d.get("speed_ups", {}), d.get("hasty_now"))
        out = {"between"} if d.get("measured") and abs(picks / _times(d, {}, None) - 1) > 0.02 else set()
    else:
        out = {"round"} | ({"hasty"} if d.get("hasty_picked") else set()) | set(d.get("speed_ups", {}))
    return out - d.get("speed_known", set())


def _doubts(g):
    """Ways it could be otherwise than counted: [(what to say, {attribute: value})], the likeliest first."""
    d, out = g.__dict__, []
    if not d.get("measured"):
        return out
    new = news(g)
    if d.get("between"):
        if "between" in new:
            out.append(("between rounds your whole hive works, without the upgrades", {"plain_between": True}))
        return out
    now, had = d.get("hasty_now"), d["measured"][1][1]
    if now is None:
        return out
    if "hasty" in new:
        out.append(("this Hasty Bee isn't gifted", {"hasty_now": False, "hasty_star": False}) if now else
                   ("this Hasty Bee is gifted: +15%", {"hasty_now": True, "hasty_star": True, "hive_hasty": True}))
    if "round" in new and had is None and not now:
        on = not d.get("hive_hasty")
        out.append(("without your Hasty Bee you walk slower" if on else "you walk as fast without your Hasty Bee", {"hive_hasty": on}))
    for u in d.get("speed_ups", {}):
        if u in new:
            out.append((f"{u} doesn't change how fast you walk after all", {"no_effect": {*d.get("no_effect", ()), u}}))
    return out


def _if(g, doubts):
    """(the speed if these were true, what to change for that)"""
    new = {}
    for _, change in doubts:
        new.update(change if "no_effect" not in change else {"no_effect": {*new.get("no_effect", ()), *change["no_effect"]}})
    return base(g, {**g.__dict__, **new}), new


def check(g, ctl, learn=True):
    """Read your Movespeed from the game's Settings menu. Without a clear reading the old one stays. learn: find out from it
    what Hasty Bee and the upgrades do (not in a challenge from before, whose bees aren't known)."""
    if not ctl.cfg("settings.readSpeed", True):
        return None
    from . import scan
    from .game import Lost, NoRoblox, Stop
    was, d, new = base(g), g.__dict__, news(g)
    doubts = _doubts(g) if learn else []
    maybe = [(c, *_if(g, c)) for n in range(1, min(3, len(doubts)) + 1) for c in combinations(doubts, n)]
    try:
        ctl.where("Reading how fast you walk")
        v, why = scan.read_movespeed(g, ctl, (round(was, 1), *(round(x, 1) for _, x, _ in maybe)))
    except (Stop, NoRoblox, Lost):
        raise
    except Exception as e:
        v, why = None, str(e) or type(e).__name__
    if v and not 0.45 * was <= v <= 2.2 * was:
        v, why = None, f"{v} can't be right"
    if not v:
        d["speed_fails"] = d.get("speed_fails", 0) + 1
        ctl.log(f"Couldn't read your movespeed from the game ({why}): counting with {was:.1f}", "warn")
        return None
    off = lambda x: abs(v / x - 1)
    if off(was) > 0.015:
        hit = next((m for n in (1, 2, 3) for m in sorted((m for m in maybe if len(m[0]) == n), key=lambda m: off(m[1]))
                    if off(m[1]) <= 0.015), None)
        if hit:
            d.update(hit[2])
            for text, _ in hit[0]:
                ctl.log(f"The game's own number says: {text}", "info")
    if learn and "round" in new and d.get("hive_hasty") is None and d.get("measured"):
        d["hive_hasty"] = bool(d.get("hasty_now"))
    ups, hasty = _now(d)
    d["measured"] = v, (dict(ups), hasty)
    d["speed_fails"] = 0
    if learn:
        d["speed_known"] = d.get("speed_known", set()) | new
    ctl.log(f"You walk {v:.1f} without buffs" + (f" (I would have counted with {was:.1f})" if abs(v - was) > 0.3 else ""), "ok")
    return v
