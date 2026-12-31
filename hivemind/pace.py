"""How fast you walk without the buffs that show an icon: the Movespeed the game itself shows in its Settings menu, and the
Robo Bear upgrades that change it (they show no icon). Game.speed() puts Haste, Bear Morph and the others on top."""

# upgrade: (levels, times at the first level, times at the last one), bee-swarm-simulator.fandom.com/wiki/Robo_Bear_Challenge (2026-12-30)
UPGRADES = {"Client-Side": (1, 1.25, 1.25), "Overfit: Blue": (10, 0.95, 0.75), "Stack Overflow": (1, 0.75, 0.75)}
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


def base(g):
    """Studs a second without buffs."""
    typed = max(1.0, float(g.ctl.cfg("settings.moveSpeed", 28)))
    v, had = g.__dict__.get("measured") or (typed, {})
    none = g.__dict__.get("no_effect", ())  # (upgrades that turned out not to change it)
    return v * factor(g.__dict__.get("speed_ups", {}), none) / factor(had, none)


def bought(g, name):
    """An upgrade was bought. True when it changes how fast you walk and the game's number should be looked at once more:
    the first time only, from then on it's known."""
    from robo import plan
    hit = next((u for u in UPGRADES if plan.upgrade_same(name, u)), None)
    if hit:
        ups = g.__dict__.setdefault("speed_ups", {})
        ups[hit] = ups.get(hit, 0) + 1
        g.ctl.log(f"{hit} changes how fast you walk: now {base(g):.1f} without buffs", "info")
    return bool(hit) and hit not in g.__dict__.setdefault("speed_known", set())


def new_challenge(g, joined=False):
    """The challenge is over, its upgrades are gone. joined: it was one from before, whose upgrades aren't known, so what was
    measured in it counts no more."""
    g.speed_ups = {}
    if joined:
        g.measured = None


def check(g, ctl):
    """Read your Movespeed from the game's Settings menu. Without a clear reading the old one stays."""
    if not ctl.cfg("settings.readSpeed", True):
        return None
    from . import scan
    from .game import Lost, NoRoblox, Stop
    was = base(g)
    try:
        ctl.where("Reading how fast you walk")
        v, why = scan.read_movespeed(g, ctl, round(was, 1))
    except (Stop, NoRoblox, Lost):
        raise
    except Exception as e:
        v, why = None, str(e) or type(e).__name__
    if v and not 0.45 * was <= v <= 2.2 * was:
        v, why = None, f"{v} can't be right"
    ups = g.__dict__.get("speed_ups", {})
    if v and g.__dict__.get("measured"):
        new = [u for u in ups if u not in g.__dict__.setdefault("speed_known", set())]
        if len(new) == 1 and abs(v * steps(ups[new[0]], *UPGRADES[new[0]]) - was) < 0.3 < abs(v - was):
            g.__dict__.setdefault("no_effect", set()).add(new[0])
            ctl.log(f"{new[0]} doesn't change how fast you walk after all", "info")
        g.speed_known.update(new)
    if not v:
        ctl.log(f"Couldn't read your movespeed from the game ({why}): counting with {was:.1f}", "warn")
        return None
    g.measured = v, dict(g.__dict__.get("speed_ups", {}))
    ctl.log(f"You walk {v:.1f} without buffs" + (f" (I would have counted with {was:.1f})" if abs(v - was) > 0.3 else ""), "ok")
    return v
