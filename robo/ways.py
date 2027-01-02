"""Ways you taught the macro from Robo Bear to a field: recorded once from your own keys, walked again without a reset.
They become links of the engine's map (hivemind/chain.py), which checks from above that you really are in that field, and
leaves out a way that missed twice in a row for three days."""
import json
import threading
import time

from pathlib import Path

from hivemind import HOME

FILE = HOME / "settings" / "paths" / "from robo bear.json"
BEAR = "giver:roboBear"
KEYS = {"w": 0x57, "a": 0x41, "s": 0x53, "d": 0x44, "space": 0x20, ",": 0xBC, ".": 0xBE}
STILL = 4.0  # standing still this long ends a recording


DEFAULTS = Path(__file__).resolve().parent / "default_ways.json"  # the ways that come with the macro, for everyone


def _read(file):
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load():
    """Your own ways. A field that is null: you clicked Forget it for the one that came with the macro."""
    return _read(FILE)


def known():
    """The ways in use: those that came with the macro, and yours in their place where you have one."""
    return {f: w for f, w in {**_read(DEFAULTS), **load()}.items() if w}


def save(ways):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(ways, indent=1), encoding="utf-8")


def install():
    """Put the taught ways into the map. Returns the fields they go to."""
    from hivemind import chain
    ways = known()
    chain.LINKS[:] = [x for x in chain.LINKS if x["a"] != BEAR] + [
        {"a": BEAR, "b": f"field:{f}", "path": w["path"], "yaw": chain.PLACES[BEAR][2], "glide": w.get("hops", False), "secs": w["secs"],
         "down": w["down"]} for f, w in ways.items() if f in chain.COLOURS]
    chain._graph.cache_clear()
    return list(ways)


def forget(field):
    ways = load()
    ways.pop(field, None)
    if field in _read(DEFAULTS):
        ways[field] = None
    save(ways)
    install()


def to_path(events):
    """[(time, "down" or "up", key, studs a second)] -> a path's text. Time with a walking key down becomes a distance, so
    it still fits when you're faster or slower; the rest stays time."""
    out, held, last = [], set(), None
    for t, kind, key, v in events:
        dt = t - last if last is not None else 0
        if dt > 0.005:
            out.append(f"go {dt * v / 4:.2f}" if held & set("wasd") else f"wait {dt:.3f}")
        last = t
        if kind == "speed":
            continue
        if key in ",.":
            if kind == "down":
                out.append(f"rot {'l' if key == ',' else 'r'} 1")
            continue
        if (key in held) == (kind == "down"):
            continue
        (held.add if kind == "down" else held.discard)(key)
        out.append(f"{kind} {key}")
    return "\n".join(out)


TURNS = {"left": 0x25, "right": 0x27}  # the arrow keys turn the camera smoothly: that can't be repeated either


class Again(Exception):
    """This recording can't be used, but another try can."""


def record(g, ctl, pressed, camera, most=120, wait=180):
    """Watch the keys until you stand still for STILL seconds. pressed(key), camera() = the mouse or an arrow key turns the
    view. The clock starts with your first key. Returns the events; raises Again with the reason when they can't be used."""
    events, held, v = [], set(), g.speed()
    speed, done = [v], threading.Event()
    threading.Thread(target=_watch_speed, args=(g, speed, done), daemon=True).start()  # (here it would miss keys)
    try:
        return _record(ctl, pressed, camera, most, wait, events, held, speed)
    finally:
        done.set()


def _watch_speed(g, speed, done):
    while not done.wait(0.1):
        speed[0] = g.speed()


def _record(ctl, pressed, camera, most, wait, events, held, speed):
    v = speed[0]
    begin, first, last, turning, shown = time.time(), None, time.time(), 0, None
    while True:
        now = time.time()
        if speed[0] != v:  # Haste or a morph came or went: up to here it was the old speed
            if held:
                events.append((now, "speed", "", v))
            v = speed[0]
        for k in KEYS:
            if pressed(k) != (k in held):
                kind = "up" if k in held else "down"
                (held.discard if k in held else held.add)(k)
                events.append((now, kind, k, v))
                first, last = first or now, now
        turning = turning + 1 if camera() else 0
        if turning * 0.005 > 0.15 and first:  # (a short click doesn't turn anything)
            raise Again("You turned the camera with the mouse or an arrow key, and I can't copy that. Use only the , and . keys")
        if held:
            last = now
        elif first and now - last > STILL:
            return events
        if first is None and now - begin > wait:
            raise Again("I saw no key for 3 minutes")
        if first and now - first > most:
            raise Again("That took longer than 2 minutes")
        left = STILL - (now - last)
        text = ("YOUR TURN: walk to the field now" if first is None else
                f"Recording {now - first:.0f} s" + (f", done in {left:.0f}" if not held and left < 3 else ""))
        if text != shown:
            shown = text
            ctl.big(text + "\nMove: W A S D and Space.  Turn: only the , and . keys.  At the end stand still in the middle")
        ctl.sleep(0.005)


def teach(g, ctl, field, pressed=None, camera=None):
    """Go to Robo Bear, record your way to `field`, check it from above, then walk it once by itself. Kept only if that
    worked. Returns (kept, what happened)."""
    from hivemind import win
    if pressed is None:
        down = lambda vk: bool(win.user32.GetAsyncKeyState(vk) & 0x8000)
        pressed = lambda k: down(KEYS[k])
        camera = lambda: down(0x02) or any(down(vk) for vk in TURNS.values())
    why = ""
    try:
        for n in range(3):
            try:
                return True, _teach(g, ctl, field, pressed, camera)
            except Again as e:
                why = str(e)
                ctl.log(f"Teaching {field}, try {n + 1} of 3: {why}", "warn")
                if n < 2:
                    ctl.big(f"{why}\nI'm going back to Robo Bear, then you can try again. Hands off for now")
                    ctl.sleep(4)
                    ctl.big("")
    except Failed as e:
        why = str(e)
    finally:
        ctl.big("")
    ctl.log(f"{field} wasn't learned: {why}", "err")
    return False, f"{field} wasn't learned: {why}"


class Failed(Exception):
    """No use in trying again."""


def _teach(g, ctl, field, pressed, camera):
    from hivemind import chain, pace, rbc
    if not g.__dict__.get("measured"):
        pace.check(g, ctl)
    ctl.status("Going to Robo Bear by myself first. Hands off the keyboard and mouse")
    if not rbc.go_robo(g, ctl, fresh=True):
        raise Failed("I couldn't get to Robo Bear. Run the path test in the Setup tab until it says PASSED, then teach again")
    chain.turn(g, chain.PLACES[BEAR][2])
    start = g.yaw
    ctl.status(f"YOUR TURN: go to {field}, then stand still in the middle of it")
    ctl.log(f"Your turn: go to {field}", "ok")
    events = record(g, ctl, pressed, camera)
    ctl.big("")  # (before the look from above: it would be in the picture)
    path = to_path(events)
    ctl.sleep(0.3)
    g.yaw = (start + sum({"l": -1, "r": 1}[x.split()[1]] for x in path.splitlines() if x.startswith("rot"))) % 8
    chain.arrive(g, f"field:{field}")
    ctl.status(f"Got it. Checking that this is {field}. Hands off")
    if not chain.look(g, field, reach=20):
        raise Again(f"From above this didn't look like {field}. Stand nearer to its middle")
    new = {"path": path, "secs": round(events[-1][0] - events[0][0], 1), "down": [round(x, 1) for x in g.at]}
    ctl.status(f"Recorded. Now I walk it once by myself. Hands off")
    if not keep(g, ctl, field, new):
        raise Again(f"When I walked it myself I didn't end up in {field}. Take a simpler way: few turns, and hold the keys longer")
    ctl.log(f"It works: from now on I go from Robo Bear to {field} without a reset", "ok")
    return f"{field} is learned: no reset needed from Robo Bear any more"


# ---------------------------------------------------------------- finding the quickest way by itself
TRIED = FILE.with_name("tried from robo bear 2.json")  # (2: the first tries aimed from a wrong spot on the map)
FLIGHT = 1.28  # a glider covers this many times what walking does (the engine measured it)
WORST = 40  # seconds longer than the usual way with a reset: not worth trying


def options(field, v, hops=True):
    """[(about how many seconds, name, path)] the quickest first: along the slant and then straight or the other way round,
    flown in one go (opened from a jump; two lengths, because how far a glider carries depends on how high you start) or
    walked with glider hops; then the same after a few steps to a side, for something standing in the way."""
    from hivemind import chain
    (x, z, yaw), goal = chain.PLACES[BEAR], chain.PLACES[f"field:{field}"][:2]
    out = []
    for side in ("", "a", "d", "w", "s"):
        step = 8 if side else 0
        r, d = chain.seen_at(goal, (x, z), yaw)
        r += {"a": step, "d": -step}.get(side, 0)
        d += {"w": step, "s": -step}.get(side, 0)
        kr, kd, both = "d" if r > 0 else "a", "s" if d > 0 else "w", min(abs(r), abs(d))
        slant = (both * 1.414, kd + kr)
        straight = (max(abs(r), abs(d)) - both, kr if abs(r) > abs(d) else kd)
        for order, legs in (("slant first", (slant, straight)), ("straight first", (straight, slant))):
            legs = [(n, k) for n, k in legs if n >= 1.5]
            if order == "straight first" and (len(legs) < 2 or side):
                continue
            first = f"w {step} {side}\n" if side else ""
            far = sum(n for n, _ in legs)
            name = f"{order}{', ' + side + ' side' if side else ''}"
            walk = first + "\n".join(f"w {n:.1f} {' '.join(k)}" for n, k in legs)
            out.append((bool(side), chain.path_secs(walk, v, 1, hops), f"on foot, {name}", walk))
            for much in ((1.0,) if side else (1.0, 1.28)) if hops else ():
                fly = [f"down {' '.join(legs[0][1])}", "jump 0.08", "wait 0.42", "jump 0.08"]
                for i, (n, k) in enumerate(legs):
                    if i:
                        old, new = set(legs[i - 1][1]), set(k)
                        fly += [f"down {q}" for q in sorted(new - old)] + [f"up {q}" for q in sorted(old - new)]
                    fly.append(f"go {n * much / FLIGHT:.1f}")
                fly += [f"up {' '.join(legs[-1][1])}", "wait 1.2"]
                secs = step * 4 / v + far * much / FLIGHT * 4 / v + 1.8
                out.append((bool(side), secs, f"flying{' far' if much > 1 else ''}, {name}", first + "\n".join(fly)))
    return [x[1:] for x in sorted(out)]


def quickest(g, field):
    """Seconds of the quickest way known from Robo Bear, straight or by way of other fields. None: no way."""
    from hivemind import chain
    w = chain.way(chain.PLACES[BEAR][:2], f"field:{field}", g.speed(), BEAR, chain.flies(g))
    return w and w[0]


def _tries():
    try:
        return json.loads(TRIED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def attempt(g, ctl, field, path):
    """Take a path from Robo Bear and look where it ended: {"path", "secs", "down", "hops"}, or None when that isn't `field`."""
    from hivemind import chain, rbc
    from hivemind.game import PathFailed
    if not rbc.go_robo(g, ctl):
        raise PathFailed("couldn't get to Robo Bear")
    chain.turn(g, chain.PLACES[BEAR][2])
    ctl.status(f"Trying a way to {field}")
    t0 = time.time()
    try:
        g.run_path(path)
        secs = time.time() - t0
        chain.arrive(g, f"field:{field}")
        if chain.look(g, field, reach=20):
            return {"path": path, "secs": round(secs, 1), "down": [round(x, 1) for x in g.at], "hops": True}
    except PathFailed as e:
        ctl.log(f"{field}: {e}", "info")
    chain.lost(g)
    return None


def keep(g, ctl, field, new):
    """Take the new way once more, as in a challenge. Kept when it works again, else the old one comes back."""
    from hivemind import chain, rbc
    ways = load()
    old, link = ways.get(field), f"{BEAR}>field:{field}"
    save({**ways, field: new})
    install()
    chain.forgive(link)
    ok = False
    try:
        if rbc.go_robo(g, ctl):
            chain.turn(g, chain.PLACES[BEAR][2])
            g.patience = 999
            ok = bool(chain.go(g, f"field:{field}"))
    finally:  # (stopped in the middle: not proven, so not kept)
        g.patience = 0
        if not ok:
            ways = load()
            ways.pop(field, None)
            save({**ways, field: old} if old else ways)
            install()
            chain.forgive(link)
    return ok


def tour(v, bees):
    """The order for testing the ways from field to field: every field once, always on to the nearest that can be walked to."""
    from hivemind import chain, fields
    left = [f for f in chain.COLOURS if fields.FLOWERS.get(f, (99,))[0] <= bees]
    out = ["Sunflower"]
    left.remove("Sunflower")
    while left:
        here = f"field:{out[-1]}"
        secs = {f: w[0] for f in left for w in [chain.way(tuple(chain.PLACES[here][:2]), f"field:{f}", v, here, bees)] if w}
        out.append(min(secs, key=secs.get) if secs else left[0])
        left.remove(out[-1])
    return out


def test_fields(g, ctl):
    """Go from field to field without gathering, and say for each way whether it works on this PC. No Robo Pass."""
    from hivemind import chain, pace
    from hivemind.game import TO_FIELD
    install()
    pace.check(g, ctl)
    order, good, bad = tour(g.speed(), chain.flies(g)), [], []
    here = None
    for n, f in enumerate(order):
        if here:
            way = f"{here} to {f}"
            if not chain.way(tuple(chain.PLACES[f"field:{here}"][:2]), f"field:{f}", g.speed(), f"field:{here}", chain.flies(g)):
                ctl.log(f"{way}: no way on foot, so with a reset", "info")
            else:
                ctl.where(f"Testing {way} ({n} of {len(order) - 1})")
                t0, g.patience = time.time(), 999
                try:
                    ok = bool(g.at) and chain.go(g, f"field:{f}", TO_FIELD[f])
                finally:
                    g.patience = 0
                (good if ok else bad).append(way)
                ctl.log(f"{way}: works ({time.time() - t0:.0f} s)" if ok else f"{way}: MISSED", "ok" if ok else "warn")
                if ok:
                    here = f
                    continue
        g.reset()
        g.goto_field(f)
        here = f if g.at and chain.look(g, f) else None
        if not here:
            ctl.log(f"Couldn't make sure that this is {f}", "warn")
    return f"{len(good)} of {len(good) + len(bad)} ways from field to field work" + (". Missed: " + ", ".join(bad) if bad else "")


def learn(g, ctl, fields):
    """Find the quickest way from Robo Bear to each of these fields: try them, the quickest first, until nothing quicker is
    left. What was tried is remembered, so it can be stopped and goes on there next time."""
    from hivemind import chain, rbc
    from hivemind.game import TO_FIELD
    from hivemind import pace
    install()
    pace.check(g, ctl)
    if not rbc.go_robo(g, ctl, fresh=True):  # (a reset first: with a full backpack no straight way is taken)
        ctl.log("I can't get to Robo Bear, so I can't learn. Run the path test first", "err")
        return None
    v = g.speed()
    bear = chain.PLACES[BEAR]
    fields = sorted((f for f in fields if f in chain.COLOURS),
                    key=lambda f: chain._length(bear[:2], chain.PLACES[f"field:{f}"][:2]))  # near ones help far ones
    tried = _tries()
    if all(tried.get(f, {}).get("done") for f in fields):  # all done before: from the start again
        tried = {k: x for k, x in tried.items() if k not in fields}
    fails = 0
    for i, f in enumerate(fields):
        mine = tried.setdefault(f, {"names": []})
        usual = chain.RESET + chain.path_secs(TO_FIELD[f], v, g.route_slot(), g.glides())
        for secs, name, path in options(f, v, g.glides()):
            best = quickest(g, f)
            if name in mine["names"] or mine.get("done") or secs > usual + WORST:
                continue
            if best is not None and secs > best - 1 or name.endswith("side") and best is not None:
                continue  # nothing to win (steps to a side are only for a field without any way yet)
            ctl.where(f"Learning {f} ({i + 1} of {len(fields)}): {name}, about {secs:.0f} s")
            try:
                new = attempt(g, ctl, f, path)
                fails = 0
            except Exception as e:
                if type(e).__name__ != "PathFailed":
                    raise
                fails += 1
                if fails >= 3:
                    ctl.log("I can't get to Robo Bear, so I stopped learning. Run the path test first", "err")
                    return None
                continue
            if new:
                total = new["secs"] + chain._length(new["down"], chain.PLACES[f"field:{f}"][:2]) * 4 / v
                if best is not None and total > best - 1:
                    ctl.log(f"{f}: {name} works but isn't quicker ({total:.0f} s)", "info")
                elif keep(g, ctl, f, new):
                    ctl.log(f"{f}: {name} works, about {total:.0f} s", "ok")
                else:
                    ctl.log(f"{f}: {name} worked only once, so I didn't keep it", "info")
            else:
                ctl.log(f"{f}: {name} doesn't get there", "info")
            mine["names"].append(name)
            _save_tries(tried)
        mine["done"] = True
        _save_tries(tried)
        best = quickest(g, f)
        ctl.log(f"{f}: quickest way takes about {best:.0f} s" if best is not None else
                f"{f}: none of my ways got there. Show me one with Teach it", "ok" if best is not None else "warn")
    left = [f for f in fields if quickest(g, f) is None]
    ctl.log(f"Learning is done: {len(fields) - len(left)} of {len(fields)} fields have a way from Robo Bear"
            + (f". Still a reset for {', '.join(left)}" if left else ""), "ok")
    return not left


def _save_tries(tried):
    TRIED.parent.mkdir(parents=True, exist_ok=True)
    TRIED.write_text(json.dumps(tried, indent=1), encoding="utf-8")
