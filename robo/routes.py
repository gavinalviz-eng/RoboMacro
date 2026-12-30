"""The paths of Diamond Bee Macro 1.1 (routes.json; there from Natro Macro 1.1.2, GPL-3.0), played by this engine.

The engine has its own way to each field and home. When one of those missed, the next try takes the other way from here:
on foot instead of by cannon, and the other way round."""
import functools
import json
from pathlib import Path

LONG = {"Mountain Top": "Mountain Top", "Pepper": "Pepper Patch", "Pineapple": "Pineapple Patch"}


@functools.lru_cache(maxsize=1)
def book():
    return json.loads(Path(__file__).with_name("routes.json").read_text(encoding="utf-8"))


def text(name, slot=3, bees=35, v=28.0):
    """A path in the engine's own words (Game.run_path)."""
    out = []

    def add(steps):
        for i, (op, *a) in enumerate(steps):
            if op == "walk":
                out.append(f"w {a[0]:g} {' '.join(a[1])}")
            elif op == "dist":
                out.append(f"go {a[0]:g}")
            elif op == "sleep":
                out.append(f"wait {a[0]:g}")
            elif op in ("down", "up"):
                out.append(f"{op} {a[0]}")
            elif op == "tap":
                if a[0] in ",.":
                    out.append(f"rot {'l' if a[0] == ',' else 'r'} {a[1]}")
                else:
                    out.extend([f"tap {a[0]}"] * a[1])
            elif op == "jump":  # (it lands 1.3 s after the jump)
                out.append("jump 0.1")
                out.extend(f"w {n:g} {' '.join(k)}" for n, k in a[0])
                out.append(f"wait {max(0.0, 1.3 - sum(n for n, _ in a[0]) * 4 / max(1.0, v)):.2f}")
            elif op == "ramp":
                if i + 1 == len(steps) or steps[i + 1][0] != "cannon":  # ("cannon" begins with the ramp here)
                    out.append("ramp")
            elif op == "cannon":
                out.append("cannon")
            elif op == "slotwalk":
                out.append(f"w {a[0] * slot + a[1]:g} {' '.join(a[2])}")
            elif op == "slot":
                add(a[0].get(str(slot), a[0]["else"]))
            elif op == "bees":
                add(a[1] if bees >= a[0] else a[2])
            elif op == "slower":
                add(a[1] if v < a[0] else a[2])
            elif op != "check":
                raise ValueError(f"unknown step {op} in {name}")
    add(book()[name]["steps"])
    return "\n".join(out)


def other_way(field, route, slot=3, bees=35, v=28.0, glider=True):
    """Another way to `field` than `route`, or None: by the other means if there is one."""
    name = LONG.get(field, field)
    first = [name, f"{name} (Cannon)"] if route.startswith("cannon") else [f"{name} (Cannon)", name]
    for n in first:
        if n in book() and (glider or not n.endswith("(Cannon)")):
            t = text(n, slot, bees, v)
            if t.split() != route.split():
                return t
    return None


def other_home(field, route, slot=3, bees=35, v=28.0):
    name = f"{LONG.get(field, field)} > Hive"
    t = text(name, slot, bees, v) if name in book() else None
    return t if t and t.split() != route.split() else None
