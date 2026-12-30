"""Ways you taught the macro from Robo Bear to a field: recorded once from your own keys, walked again without a reset.
They become links of the engine's map (hivemind/chain.py), which checks from above that you really are in that field, and
leaves out a way that missed twice in a row for three days."""
import json
import time

from hivemind import HOME

FILE = HOME / "settings" / "paths" / "from robo bear.json"
BEAR = "giver:roboBear"
KEYS = {"w": 0x57, "a": 0x41, "s": 0x53, "d": 0x44, "space": 0x20, ",": 0xBC, ".": 0xBE}
STILL = 4.0  # standing still this long ends a recording


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(ways):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(ways, indent=1), encoding="utf-8")


def install():
    """Put the taught ways into the map. Returns the fields they go to."""
    from hivemind import chain
    ways = load()
    chain.LINKS[:] = [x for x in chain.LINKS if x["a"] != BEAR] + [
        {"a": BEAR, "b": f"field:{f}", "path": w["path"], "yaw": chain.PLACES[BEAR][2], "glide": False, "secs": w["secs"],
         "down": w["down"]} for f, w in ways.items() if f in chain.COLOURS]
    chain._graph.cache_clear()
    return list(ways)


def forget(field):
    ways = load()
    ways.pop(field, None)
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
        if key in ",.":
            if kind == "down":
                out.append(f"rot {'l' if key == ',' else 'r'} 1")
            continue
        if (key in held) == (kind == "down"):
            continue
        (held.add if kind == "down" else held.discard)(key)
        out.append(f"{kind} {key}")
    return "\n".join(out)


def record(g, ctl, pressed, camera, most=90):
    """Watch the keys until you stand still for STILL seconds. pressed(key), camera() = the mouse turns the view.
    Returns the events, or None when nothing usable came."""
    events, held, v, read = [], set(), g.speed(), time.time()
    t0 = last = time.time()
    while time.time() - t0 < most:
        now = time.time()
        if camera():
            ctl.log("The camera was turned with the mouse, and I can't repeat that. Try again and turn it with the , and . "
                    "keys only", "err")
            return None
        for k in KEYS:
            if pressed(k) != (k in held):
                kind = "up" if k in held else "down"
                (held.discard if k in held else held.add)(k)
                events.append((now, kind, k, v))
                last = now
        if held:
            last = now
        elif events and now - last > STILL:
            return events
        if not held and now - read > 1:  # (reading the speed takes a moment: never while a key is down)
            v, read = g.speed(), time.time()
        ctl.sleep(0.005)
    ctl.log("That took longer than a minute and a half, so I stopped recording", "err")
    return None


def teach(g, ctl, field, pressed=None, camera=None):
    """Go to Robo Bear, record your way to `field`, check it from above, then walk it once by itself. Kept only if that
    worked. True when it's kept."""
    from hivemind import chain, rbc, win
    if pressed is None:
        pressed = lambda k: bool(win.user32.GetAsyncKeyState(KEYS[k]) & 0x8000)
        camera = lambda: bool(win.user32.GetAsyncKeyState(0x02) & 0x8000)
    if not rbc.go_robo(g, ctl, fresh=True):
        ctl.log("Couldn't get to Robo Bear, so there's nothing to record from", "err")
        return False
    chain.turn(g, chain.PLACES[BEAR][2])
    start = g.yaw
    ctl.status(f"YOUR TURN: go to {field}, then stand still in the middle of it")
    ctl.log(f"Your turn. Go to {field} with W A S D, Space, and , . for the camera (not the mouse). Stand still in the "
            f"middle for {STILL:g} seconds when you're there", "ok")
    events = record(g, ctl, pressed, camera)
    if not events:
        return False
    path = to_path(events)
    g.yaw = (start + sum({"l": -1, "r": 1}[x.split()[1]] for x in path.splitlines() if x.startswith("rot"))) % 8
    chain.arrive(g, f"field:{field}")
    ctl.status(f"Checking that this is {field}")
    if not chain.look(g, field, reach=20):
        ctl.log(f"I can't recognise {field} here, so I didn't save that. Stand nearer to its middle", "err")
        return False
    ways = load()
    old = ways.get(field)
    ways[field] = {"path": path, "secs": round(events[-1][0] - events[0][0], 1), "down": [round(x, 1) for x in g.at]}
    save(ways)
    install()
    chain.forgive(f"{BEAR}>field:{field}")
    ctl.log(f"Recorded. Now I'll walk it once myself", "info")
    if rbc.go_robo(g, ctl, fresh=True):
        g.patience = 999
        try:
            if chain.go(g, f"field:{field}"):
                ctl.log(f"It works: from now on I go from Robo Bear to {field} without a reset", "ok")
                return True
        finally:
            g.patience = 0
    if old:
        ways[field] = old
        save(ways)
        install()
    else:
        forget(field)
    ctl.log(f"I didn't end up in {field} when I walked it myself, so I didn't keep it. Try a simpler way", "err")
    return False
