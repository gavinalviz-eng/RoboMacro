"""Which field next: how much of a colour grows there against how long it takes to get there from where you are."""
from functools import lru_cache

# field: (bees you need, share of red, blue, white flowers, share of single, double, triple ones); the fields' own pages on
# bee-swarm-simulator.fandom.com, 2027-01-01
FLOWERS = {
    "Sunflower": (0, 0.15, 0.15, 0.7, 0.9, 0.1, 0),
    "Dandelion": (0, 0.05, 0.1, 0.85, 0.85, 0.15, 0),
    "Mushroom": (0, 0.7, 0, 0.3, 0.9, 0.1, 0),
    "Blue Flower": (0, 0, 0.7, 0.3, 0.9, 0.1, 0),
    "Clover": (0, 0.333, 0.333, 0.333, 0.5, 0.5, 0),
    "Strawberry": (5, 0.75, 0, 0.25, 0.2, 0.75, 0.05),
    "Spider": (5, 0, 0, 1, 0.1, 0.8, 0.1),
    "Bamboo": (5, 0, 0.75, 0.25, 0.2, 0.75, 0.05),
    "Pineapple": (10, 0.05, 0.05, 0.9, 0.2, 0.5, 0.3),
    "Stump": (10, 0.075, 0.85, 0.2, 0, 0, 1),
    "Cactus": (15, 0.333, 0.333, 0.05, 0, 0.5, 0.5),
    "Pumpkin": (15, 0.2, 0.2, 0.6, 0, 0.3, 0.7),
    "Pine Tree": (15, 0, 0.85, 0.15, 0.05, 0.45, 0.5),
    "Rose": (15, 0.85, 0, 0.15, 0.05, 0.45, 0.5),
    "Mountain Top": (25, 0.333, 0.333, 0, 0, 0, 1),
    "Coconut": (35, 0.08, 0.04, 0.85, 0, 0, 1),
    "Pepper": (35, 0.85, 0, 0.15, 0, 0, 1),
}
# Only when a goal names them: with a round's few bees the Scorpions and the Spider kill you (2026-12-15), and in Stump the bees
# go for the Stump Snail instead of pollen while it lives (its wiki page)
DEADLY = ("Rose", "Spider", "Stump")
ROBO, HIVE = "robo", "hive"
WORK = 45  # seconds an average goal takes where every flower is a single one of its colour (an estimate: only its size against
#            the trips matters)
MOST = 4  # goals planned ahead


def worth(field, colour, hive="Blue"):
    """How quickly a colour's pollen comes in there. 1 = only single flowers, all of that colour. No colour: any pollen
    counts, and your own colour's comes a little quicker."""
    _, red, blue, white, one, two, three = FLOWERS[field]
    size = one + 1.5 * two + 2 * three
    share = {"Red": red, "Blue": blue, "White": white}
    return size * (share[colour] if colour in share else 0.7 + 0.3 * share.get(hive, 0))


@lru_cache(maxsize=4000)
def _trip(frm, to, v, slot, bees, glides, resets):
    from . import chain, game
    place = "giver:roboBear" if frm == ROBO else f"field:{frm}"
    path = chain.path_secs(game.TO_FIELD_CANNON.get(to) or game.TO_FIELD[to], v, slot, glides)
    if frm == HIVE:
        return path
    at = chain.PLACES[place][:2] if frm == ROBO else chain.FIELDS[frm][:2]
    foot = chain.way(tuple(at), f"field:{to}", v, place, bees)
    usual = chain.RESET + path
    return min(foot[0] + chain.LOOK, usual + (0 if resets else 40)) if foot else usual


def trip(frm, to, ctl, v=28.0, resets=True):
    """Seconds from a field, Robo Bear or the hive to a field, on foot or with a reset, whichever the macro would take."""
    if frm == to:
        return 0.0
    return _trip(frm, to, round(v), int(ctl.cfg("settings.hiveSlot", 3) or 3), int(ctl.cfg("settings.beeCount", 50) or 50),
                 ctl.cfg("settings.glider", "Glider") != "None", resets)


def _fields(o, bees, avoid):
    if o["field"]:
        return [o["field"]] if o["field"] in FLOWERS else []
    return [f for f, row in FLOWERS.items() if row[0] <= bees and f not in DEADLY and f not in avoid
            and (o["colour"] not in ("Red", "Blue", "White") or worth(f, o["colour"]) > 0.3)]


def plan(todo, frm, ctl, hive="Blue", v=28.0, resets=True, avoid=()):
    """The quickest order for the goals that need a field: [(goal's place in todo, field)], the next one first. While one is
    worked on, others that grow there too go up as well. [] = no goal says where to go."""
    goals = {i: o for i, o in enumerate(todo) if o.get("done", 0) < 1 and (o["field"] or o["kind"] in ("pollen", "goo", "honey"))}
    if not goals:
        return []
    least = min(o.get("parked", 0) for o in goals.values())
    goals = dict([(i, o) for i, o in goals.items() if o.get("parked", 0) == least][:MOST])
    bees = int(ctl.cfg("settings.beeCount", 50) or 50)
    sizes = [o["amount"] for o in goals.values() if o["kind"] == "pollen" and o["amount"] > 0]
    mean = sum(sizes) / len(sizes) if sizes else 1
    size = {i: min(3, max(0.33, o["amount"] / mean)) if o["kind"] == "pollen" and o["amount"] > 0 else 1 for i, o in goals.items()}
    where = {i: _fields(o, bees, avoid) for i, o in goals.items()}
    rate = lambda i, f: 0 if goals[i]["field"] and goals[i]["field"] != f else worth(f, goals[i]["colour"], hive) / size[i]
    best = [float("inf"), []]

    def go(at, left, secs, way):
        if secs >= best[0]:
            return
        if not left:
            best[:] = [secs, way]
            return
        for i in left:
            near = sorted(where[i], key=lambda f: trip(at, f, ctl, v, resets) + WORK * left[i] / max(0.05, rate(i, f)))
            for f in near[:5]:
                need = WORK * left[i] / max(0.05, rate(i, f))
                rest = {j: l - need * rate(j, f) / WORK for j, l in left.items() if j != i}
                go(f, {j: l for j, l in rest.items() if l > 0.001}, secs + trip(at, f, ctl, v, resets) + need, [*way, (i, f)])
    left = {i: 1 - o.get("done", 0) for i, o in goals.items() if where[i]}
    if left:
        go(frm, left, 0.0, [])
    return best[1]
