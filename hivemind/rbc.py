"""Robo Bear Challenge (RBC): short runs for drives (owner, 2026-12-14). Natro has nothing for this.

One round: walk to Robo Bear, start the round in the dialogue, pick a quest, the bees and upgrades, START ROUND, then
gather in the field the quest needs until the green panel on the right says it's done (5 minutes at most).

The menus are read with Paddle (every word right on the owner's recording of 2026-12-13; our own reader mixed up
digits) and found by their words, so they can sit anywhere. Every menu picture is kept in settings/captures/<date>/rbc.

A Robo Pass is only ever spent when the caller allows it (run(..., passes=N)); hatching and Royal Jelly end a
challenge, so nothing here touches bees.

CHANGED for Robo Macro (2026-12-30, GPL-3.0, from Hive Mind 944bfec): your own upgrade list, your own materials per
round, a choice and limit per drive, Glitched Drives, drives kept back without a Digital Bee, checked and retried ways
to Robo Bear and the drive shop. Those choices live in robo/plan.py."""
import re
import threading
import time
from collections import Counter
from pathlib import Path
from hivemind import HOME

import numpy as np

from robo import plan
from robo import bees as bee_order

from . import fields, mechs, mowers, pace, reconnect, seek, tasks, win
from .ledger import spent
from .lookout import Lookout

# The owner's route (shown live, 4 of 4 on 2026-12-14): glide past Rose, hug the yellow badge building's left side
# until the back wall, back 6.5, then left onto Robo Bear's pad. Glider at 0.66 s: the cannon carries you to the right
# until it opens (0.58 s fell into the gap beside the ledge, 0.9 s hit the front of the building).
TO_ROBO = ("cannon\nrot r 2\ndown e w\nwait 0.1\nup e\nwait 0.66\ntap space\ntap space\nwait 4.2\ndown d\nwait 1.6\n"
           "up d\nwait 2.6\nup w\nwait 0.2\nw 6.5 s")
ROUND_SECS = 300
_STOPS = ("Stop", "NoRoblox", "Abort", "RoundOver")  # errors that always go on up: the stop button, Roblox gone


# ------------------------------------------------------------------ reading the screen
def _lines(img, scale=1):
    from . import paddle
    if not paddle.load():
        raise RuntimeError("The Robo Bear Challenge needs the AI reader (onnxruntime). Run Python_Fix.bat.")
    return sorted(paddle.read(np.clip(np.asarray(img)[..., :3], 0, 255).astype(np.uint8), scale),
                  key=lambda l: (l[1][1], l[1][0]))


def _num(text):
    return int(re.sub(r"\D", "", text.translate(str.maketrans("OolI|", "00111"))) or 0)


def _mid(b):
    return b[0] + b[2] // 2, b[1] + b[3] // 2


_OBJ = re.compile(r"^(collect|convert|defeat|use|make|earn|pop|get|gather|kill)\b", re.I)
_COLOURS = ("red", "blue", "white")


def objective(text):
    """One quest line -> {text, kind, amount, colour, field}. kind: pollen, goo, honey, convert, kill or other."""
    from .game import TO_FIELD
    t = re.sub(r"\s+", " ", text).strip(" .•·*")
    low = t.lower()
    m = re.search(r"\d[\d,. ]*\s*([kmbt])?(?![a-z])", low)
    amount = _num(m.group(0)) * {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}.get(m.group(1), 1) if m else 0
    field = next((f for f in sorted(TO_FIELD, key=len, reverse=True) if f.lower() in low), None)
    rest = low.replace(field.lower(), "") if field else low
    colour = next((c.title() for c in _COLOURS if re.search(rf"\b{c}\b", rest)), None)
    kind = ("convert" if "convert" in low or "at hive" in low or "at your hive" in low
            else "kill" if low.startswith(("defeat", "kill")) or re.search(r"mechsquito|cogmower|cogturret", low)
            else "goo" if re.search(r"\bgoo\b", low) else "honey" if "honey" in low
            else "pollen" if "pollen" in low else "other")
    return {"text": t, "kind": kind, "amount": int(amount), "colour": colour, "field": field}


def parse_menu(lines):
    """The challenge's menu from its text lines [(text, (x, y, w, h))], or None when it isn't open:
    {screen: quest | bee | upgrade, round, cogs, reroll: {at, cost, left}, start: (x, y), and
     quests: [{name, objectives, reward, at}] | bees: [{name, level, gifted, beequip, at}] |
     upgrades: [{name, level, max, cost, effects, at}]}. at = where to click, same coordinates as the lines."""
    text = " ".join(t for t, _ in lines).lower()
    if "choose a quest" in text:
        out = {"screen": "quest", "quests": []}
    elif "choose a bee" in text:
        out = {"screen": "bee", "bees": []}
    elif re.search(r"purchase up\w* with|start\s*round\b(?!\s*\d)", text):
        out = {"screen": "upgrade", "upgrades": []}
    else:
        return None
    m = re.search(r"challenge:?\s*round\s*(\d+)", text)
    out["round"] = int(m.group(1)) if m else None
    out.update(cogs=None, reroll=None, start=None)
    for t, b in lines:
        if re.match(r"cogs\s*:", t, re.I):
            out["cogs"] = _num(t.split(":", 1)[1])
        elif re.match(r"reroll", t, re.I):
            left = re.search(r"\((\d+)\s*rem", t, re.I)
            cost = re.search(r"cost:?\s*(\d+)", t, re.I)
            out["reroll"] = {"at": _mid(b), "left": int(left.group(1)) if left else None,
                             "cost": int(cost.group(1)) if cost else 0}
        elif re.match(r"start\s*round", t, re.I):
            out["start"] = _mid(b)

    if out["screen"] == "quest":
        heads = [(t, b) for t, b in lines if re.match(r"quest\s*[a-d]$", t.strip(), re.I)]
        heads.sort(key=lambda h: h[1][0])
        for i, (t, b) in enumerate(heads):
            cx = _mid(b)[0]
            edge = [(cx + _mid(heads[j][1])[0]) / 2 for j in (i - 1, i + 1) if 0 <= j < len(heads)]
            half = min([abs(cx - e) for e in edge] or [125])
            parts, reward = [], 0
            for t2, b2 in lines:
                if b2[1] <= b[1] + 5 or abs(_mid(b2)[0] - cx) > half:
                    continue
                r = re.match(r"reward:?\s*(\S+)\s*cog", t2, re.I)
                if r:
                    reward = _num(r.group(1))
                    break  # the column ends at its reward (below it: Cogs and Reroll)
                s = t2.strip(" .•·*")
                bare = re.sub(r"^[^A-Za-z]+", "", s)  # a bullet read as "," glued two goals into one
                if _OBJ.match(bare):
                    s = bare
                if _OBJ.match(s) or not parts:
                    parts.append(s)
                else:  # a long objective wraps onto the next line
                    parts[-1] += " " + s
            out["quests"].append({"name": t, "objectives": [objective(p) for p in parts], "reward": reward,
                                  "at": (cx, b[1] + int(half))})
    elif out["screen"] == "bee":
        from .scan import bee_name
        for i, (t, b) in enumerate(lines):
            m = re.search(r"([A-Z][A-Za-z]+)\s*Bee\s*\(\s*L\w*\.?\s*(\d+)", t)
            if not m:
                continue
            eq = next((t2 for t2, b2 in lines[i + 1:] if t2.lower().startswith("beequip") and b2[1] - b[1] < b[3] * 3), "")
            out["bees"].append({"name": bee_name(m.group(1) + " Bee") or m.group(1) + " Bee", "level": int(m.group(2)),
                                "gifted": bool(re.match(r"\s*[*★]", t)), "beequip": eq, "at": _mid(b)})
    else:
        costs = [(_num(re.search(r"cost:?\s*(-?\d+)", t, re.I).group(1)), b) for t, b in lines
                 if re.match(r"cost:?\s*-?\d+", t, re.I)]
        heads = [(m, b) for t, b in lines if (m := re.match(
            r"[\[(|]?\s*([A-Za-z0-9][\w :.-]*?)\s*[\])|]\s*L\w*\.?\s*(\d+)\s*(?:\(\s*Max\s*(\d+))?", t))]
        for i, (m, b) in enumerate(heads):
            end = heads[i + 1][1][1] if i + 1 < len(heads) else b[1] + b[3] * 4
            cost = next((c for c, cb in costs if abs(_mid(cb)[1] - _mid(b)[1]) < b[3]), None)
            joined = re.search(r"cost:?\s*(-?\d+)", m.string, re.I)  # name and cost read as one line
            cost = int(joined.group(1)) if joined else cost
            effects = ", ".join(t for t, b2 in lines if b[1] + b[3] * 0.8 < b2[1] < end - 4
                                and abs(b2[0] - b[0]) < 320 and not re.match(r"cogs|reroll|start|cost", t, re.I))
            out["upgrades"].append({"name": m.group(1).strip(), "level": int(m.group(2)), "max": int(m.group(3) or 0),
                                    "cost": cost, "effects": effects, "at": (b[0] + 220, _mid(b)[1])})
    return out


def menu_up(g):
    """The challenge's menu is open? Its bright green title bar, by colour (the text reader takes a second)."""
    a = np.asarray(g.shot(*_menu_box(g))).astype(int)[: int(g.h * 0.2)]
    return bool(((np.abs(a[..., :3] - (77, 214, 80)).max(-1) < 18).mean(1) > 0.2).sum() >= 8)


def digital_active(g):
    """The Digital Bee is in the open menu's Active Bees list (its face there is a pure dark blue smiley; nothing else
    in the list has that blue). Also right for a challenge that was started by hand."""
    k = g.h / 1009
    a = np.asarray(g.shot(g.w // 2 - int(464 * k), int(331 * k), int(188 * k), int(369 * k))).astype(int)
    r, gr, b = a[..., 0], a[..., 1], a[..., 2]
    return int(((r < 60) & (gr < 60) & (b > 150)).sum()) > 250 * k * k


def _menu_box(g):
    """Where the menu is (client x, y, w, h): only its middle part and the Cogs count left of it. With the lists beside
    it and the chat in the picture, the line finder missed the menu's title and an upgrade (2026-12-15)."""
    k = g.h / 1009
    return g.w // 2 - int(405 * k), int(g.h * 0.235), int(690 * k), int(g.h * 0.525)


def read_menu(g):
    x0, y0, w, h = _menu_box(g)
    m = parse_menu(_lines(g.shot(x0, y0, w, h)))
    if m:
        move = lambda p: (p[0] + x0, p[1] + y0)
        for e in m.get("quests", []) + m.get("bees", []) + m.get("upgrades", []):
            e["at"] = move(e["at"])
        if m["reroll"]:
            m["reroll"]["at"] = move(m["reroll"]["at"])
        m["start"] = m["start"] and move(m["start"])
    return m


PANEL_TOP, TITLE = 375, 18  # where the panel's picture usually starts, and how far below that its title bar does (at 1009 px)


def _title_at(img, k):
    """The top of the panel's title bar in a picture of the screen's right side, or None."""
    a = np.asarray(img)
    if a.ndim != 3 or a.shape[0] < 100 or a.shape[1] < 100:
        return None
    wide = (np.abs(a[..., :3].astype(int) - (77, 214, 80)).max(-1) < 18).mean(1) > 0.35
    y = 0
    while y < len(wide):
        if not wide[y]:
            y += 1
            continue
        y2 = y
        while y2 < len(wide) and wide[y2:y2 + max(5, int(16 * k))].any():  # (rows full of letters)
            y2 += 1
        if 20 * k <= y2 - y <= 60 * k and wide[y:y2].sum() >= 8:  # (not a whole meadow in that green)
            return y
        y = y2
    return None


def _panel_box(g):
    """Where the round's panel is (client x, y, w, h). Things above it push it down (the Beesmas countdown: a player's last
    goals were cut off, and it stayed in a finished field all round, 2027-01-01), so its title bar is looked for."""
    k, d = g.h / 1009, g.__dict__
    x, w, h = g.w - int(285 * k), int(285 * k), int(275 * k)
    if time.time() - d.get("panel_looked", 0) > 0.5:
        d["panel_looked"] = time.time()
        top = int(150 * k)
        try:
            y = _title_at(g.shot(x, top, w, g.h - top - int(60 * k)), k)
        except (TypeError, ValueError, AttributeError):
            y = None
        if y is not None:  # not there, or red from a hit: where it was the last time
            d["panel_y"] = max(0, top + y - int(TITLE * k))
    y = d.get("panel_y", int(PANEL_TOP * k))
    return x, min(y, g.h - h), w, h


def panel_up(img):
    """The round's panel on the right (its bright green title bar) is showing? Colours only, so it's quick. The screen
    turns red when you're hurt or die, the panel with it (it read as "round over" at a death and lost half a minute,
    2026-12-15): then the same green mixed with red counts too, but only as a bar exactly in the title's place, in one
    even colour that stops at its edges, since grass and sand come close to those mixes."""
    a = np.asarray(img).astype(int)[..., :3]
    if (np.abs(a - (77, 214, 80)).max(-1) < 18).mean(1).__gt__(0.35).sum() >= 8:
        return True
    k = a.shape[0] / 275
    if k < 0.3:
        return False
    cut = lambda x0, x1, y0, y1: a[int(y0 * k):max(int(y0 * k) + 1, int(y1 * k)), int(x0 * k):int(x1 * k)]
    edge = np.concatenate([cut(72, 280, 19, 24).reshape(-1, 3), cut(72, 280, 51, 56).reshape(-1, 3)])  # above and below the words
    mid = np.median(edge, axis=0)
    if not any(np.abs(mid - (np.array((77, 214, 80)) * (1 - red) + np.array((215, 0, 35)) * red)).max() < 24 for red in (0.1, 0.2, 0.3, 0.4)):
        return False
    if (np.abs(edge - mid).max(-1) < 22).mean() < 0.85:
        return False
    beside, under = cut(46, 58, 22, 54).reshape(-1, 3), cut(72, 280, 63, 67).reshape(-1, 3)
    return bool((np.abs(beside - mid).max(-1) < 22).mean() < 0.5 and (np.abs(under - mid).max(-1) < 22).mean() < 0.5)


def _bars(a):
    """The quest bars in the panel's picture: [(top, bottom, share done)]. A bar is most of the panel's width in the
    bars' own bright red or green; done = its green part. Measured in the bar itself: a row just above the text was
    outside it for two-line goals, and the green field behind counted as done (2026-12-15)."""
    a = a[:, int(a.shape[1] * 0.29):int(a.shape[1] * 0.956)]  # only where the bars are: the field shows beside them
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    red = (r > 215) & (g > 80) & (g < 135) & (b > 55) & (b < 115)
    green = (g > 215) & (r > 60) & (r < 150) & (b > 50) & (b < 140)
    share = (red | green).mean(1)
    out, y = [], 0
    while y < len(share):
        y2 = y
        while y2 < len(share) and share[y2] > 0.25:  # (a row full of letters still has a third of its bar showing)
            y2 += 1
        rows = slice(y, y2)
        if y2 - y >= 8 and (share[rows] > 0.6).mean() > 0.4:
            best = rows.start + int(share[rows].argmax())  # the row with the least text on it
            out.append((y, y2, float(green[best].sum() / max(1, (red | green)[best].sum()))))
        y = y2 + 1
    return out


def goals(a):
    """The panel's goals from top to bottom: [(top, bottom, share done)]. Each is one solid block about 26 px high, only 3-4 px
    below the one before (players' pictures, 2027-01-01). Blocks up to 6 px apart used to be taken for two lines of the same
    goal: two goals became one, as far as the worse of them, so a finished one never counted while another was open."""
    k, out = a.shape[0] / 275, []
    for y0, y1, done in _bars(a):
        if out and y0 - out[-1][1] <= max(1, 2 * k) and y1 - out[-1][0] <= 30 * k:  # (a line of letters cut it in two)
            out[-1] = (out[-1][0], y1, min(out[-1][2], done))
        else:
            out.append((y0, y1, done))
    return out


def parse_panel(img):
    """{round, left (seconds), cogs, objectives: [objective + done 0..1], quit: (x, y)} from the panel's picture, or
    None. How far an objective is comes from its bar: green grows over red from the left."""
    if not panel_up(img):
        return None
    a = np.asarray(img).astype(int)
    out = {"round": None, "left": None, "cogs": None, "objectives": [], "quit": None}
    bars = goals(a)
    words = [[] for _ in bars]
    for t, (x, y, w, h) in _lines(img, 1.5):
        inside = next((i for i, (y0, y1, _) in enumerate(bars) if y0 - 3 <= y + h / 2 <= y1 + 3), None)
        if inside is not None:
            words[inside].append(t)
            continue
        low = t.lower().replace(" ", "")
        m = re.search(r"time:?(\d+)[:.](\d\d)", low)
        if m:
            out["left"] = int(m.group(1)) * 60 + int(m.group(2))
        if re.match(r"round:?\d", low):
            out["round"] = _num(low[5:8])
        elif re.match(r"cogs:?\d", low):
            out["cogs"] = _num(low[4:])
        elif low in ("quit", "finish"):
            out["quit"] = (x + w // 2, y + h // 2)
    for (y0, y1, done), w in zip(bars, words):
        # also without readable words: its place in the list says which goal it is (merge)
        text = " ".join(w)
        full = done > 0.995 or done > 0.9 and re.search(r"comp[l1i]et", text, re.I)  # the game's own word for it
        out["objectives"].append(dict(objective(text), done=1.0 if full else round(done, 3)))
    return out


def read_panel(g):
    x0, y0, w, h = _panel_box(g)
    p = parse_panel(g.shot(x0, y0, w, h))
    if p and p["quit"]:
        p["quit"] = (p["quit"][0] + x0, p["quit"][1] + y0)
    return p


# ------------------------------------------------------------------ choosing (research/notes: RBC guides)
# Fields to gather each colour in: the ones Hive Mind has a tested route for. Two colours: a field with both.
# Not Rose or Spider: with only the round's few bees their Scorpions and Spider kill you (Rose, 2026-12-15).
# Red in Pepper, white in Coconut (owner, 2026-12-15); with under 35 bees (their zone) Strawberry and Dandelion.
# Several colours: each in its own field, the hive's own colour first (blue in Pine Tree, then red in Pepper). A mixed
# field (Cactus: red and blue) only for small amounts, where one trip beats two (owner, 2026-12-15).
HOME_FIELD = {"Blue": "Pine Tree", "Red": "Pepper", "White": "Coconut"}
NEAR_FIELD = {"Pepper": "Strawberry", "Coconut": "Dandelion"}


def reachable(field, ctl):
    return field if int(ctl.cfg("settings.beeCount", 50) or 50) >= 35 else NEAR_FIELD.get(field, field)


def merge(todo, seen):
    """The quest's objectives with how far the panel says they are now. The panel's small text is misread now and then
    (2026-12-15: an unread red line looked finished and it left for Pine Tree), so the list itself comes from the
    quest menu: a line that isn't seen keeps its last value, and progress never goes back. With all goals on the panel
    they go by their order, whatever the words look like: a finished goal's read as "Plln ro the ue Floer Fied", so it
    never counted and the rest of round 7 was spent in a finished field (2026-12-16)."""
    from difflib import SequenceMatcher
    out = []
    what = lambda o: (o["kind"], o["colour"], o["field"])
    if len(seen) == len(todo) and not any(what(s) != what(o) and any(what(s) == what(t) for t in todo)
                                          for o, s in zip(todo, seen)):  # (and no words that say it's another goal)
        # (a colour the quest menu's reading missed comes from the panel: without one it went to the hive's own field)
        fill = lambda o, s: {"colour": s["colour"], "field": s["field"]} if o["kind"] == s["kind"] and not (o["colour"] or o["field"]) else {}
        return [dict(o, done=max(o.get("done", 0), s["done"]), **fill(o, s)) for o, s in zip(todo, seen)]
    for o in todo:
        like = lambda s: SequenceMatcher(None, o["text"].lower(), s["text"].lower()).ratio()
        best = max((s for s in seen if (s["kind"], s["colour"], s["field"]) == (o["kind"], o["colour"], o["field"])),
                   key=like, default=None)
        new = best["done"] if best and like(best) > 0.6 else 0
        out.append(dict(o, done=max(o.get("done", 0), new)))
    return out


def park(todo, field):
    """Nothing has counted in this field for a while: its goals come after the others now. Either they're done and the panel
    was misread, or it doesn't work here; another goal is the better use of the time. Returns the new list."""
    here = lambda o: o.get("done", 0) < 1 and o["kind"] != "kill" and (o["field"] == field or not o["field"])
    return [dict(o, parked=o.get("parked", 0) + 1) if here(o) else o for o in todo]


def pick_field(objectives, hive="Blue", now=None):
    """The field for what's left to do: a field a quest names first, then one with the colours still needed. Only
    mobs left: they come to you, so stay where you are (now)."""
    left = [o for o in objectives if o.get("done", 0) < 1]
    least = min((o.get("parked", 0) for o in left), default=0)  # what got nowhere comes after the rest (park)
    left = [o for o in left if o.get("parked", 0) == least]
    for o in left:
        if o["field"]:
            return o["field"]
    if now and left and all(o["kind"] == "kill" for o in left):
        return now
    need = {o["colour"] for o in left if o["kind"] == "pollen" and o["colour"]}
    if need == {"Red", "Blue"} and all(0 < o["amount"] <= 300_000 for o in left if o["colour"]):
        return "Cactus"
    colour = next((c for c in (hive, "White", "Red", "Blue") if c in need), hive)
    return HOME_FIELD.get(colour, "Pine Tree")


def _worth(o, hive, goo, rnd):
    """One goal's place in the owner's order (2026-12-15): your own colour, any pollen, honey, goo (Pine Tree and
    Gumdrops), white, convert (early rounds), other colours last. The blue hive guide agrees except that it puts
    convert first early on; it also says to avoid convert late."""
    from .optimize import FIELD_COLOUR
    if o["kind"] == "pollen":
        colour = (o["colour"] or FIELD_COLOUR.get(o["field"] or "", "any")).lower()
        if colour in ("any", "mixed"):
            return 11
        return 12 if colour == hive.lower() else 7.5 if colour == "white" else 4
    if o["kind"] == "convert":
        return 0.5 if rnd > 4 else 6 if hive == "Blue" else 2.5  # never past round 4 (owner, 2026-12-16)
    return {"honey": 10, "goo": 9 if goo else 1.5, "kill": 8}.get(o["kind"], 1)


def quest_score(q, hive="Blue", goo=True, rnd=1):
    """How good a quest is for the macro: its worst goal decides, then the others (round 5: the same mobs with red or
    with blue pollen), every extra goal costs a little (more walking), and the cogs only break near ties."""
    if not q["objectives"]:
        return 0.0
    s = [_worth(o, hive, goo, rnd) for o in q["objectives"]]
    return min(s) + 0.4 * sum(s) / len(s) - 0.7 * (len(s) - 1) + min(q["reward"], 40) * 0.03


def poor(q, hive, rnd, goo=True):
    """Worth the one free reroll: nothing better than another colour's pollen from round 5 (millions), or something the
    macro can't do. Goo, white and early convert are fine: a reroll on those was wasted (owner, 2026-12-15)."""
    worst = min([_worth(o, hive, goo, rnd) for o in q["objectives"]] or [0])
    return worst < (5 if rnd >= 5 else 3)


# Bees: higher = picked first. Drive runs (guides 6.8): Digital, Hasty, Precise, Spicy, Vicious, Tabby, Bear, Basic.
# A blue hive needs one Buoyant early (gifted Buoyant's capacity) and its own pollen bees.
BEES = {"Digital Bee": 100, "Hasty Bee": 88, "Precise Bee": 86, "Vicious Bee": 80, "Bear Bee": 78, "Tabby Bee": 76,
        "Music Bee": 74, "Basic Bee": 70, "Spicy Bee": 68, "Windy Bee": 66, "Commander Bee": 64, "Vector Bee": 60,
        "Tadpole Bee": 60, "Ninja Bee": 56, "Photon Bee": 56, "Cobalt Bee": 55, "Crimson Bee": 55, "Lion Bee": 54,
        "Buoyant Bee": 52, "Puppy Bee": 50, "Bucko Bee": 48, "Riley Bee": 48, "Festive Bee": 46, "Gummy Bee": 30}


def combo_bonus(b, have=(), gifted=(), hive="Blue", left=99):
    """How much this bee helps a hive combo along: (points, the combo's name, how many of its bees that makes, its size).
    have = the bees picked so far, gifted = the gifted ones of them, left = bees still to pick after this one. Combos that
    need a mutation are left out: the bee menu doesn't show those."""
    from .combos import combos, untested
    col = {"Blue": 0, "Red": 1, "White": 2}.get(hive, 3)
    best = (0, "", 0, 0)
    for c in combos():
        if c["mutation"] or c["id"] in untested():
            continue
        pool, star = Counter(have), Counter(gifted)
        plain, missing = pool - star, []
        for kind, need, *_ in sorted(c["bees"], key=lambda x: not x[1]):  # gifted places first
            n = f"{kind} Bee"
            if not need and plain[n]:
                plain[n] -= 1
            elif star[n]:
                star[n] -= 1
            else:
                missing.append((n, need))
        size, got = len(c["bees"]), len(c["bees"]) - len(missing) + 1
        if len(missing) - 1 <= left and any(n == b["name"] and (b["gifted"] or not need) for n, need in missing):
            points = (120 if got == size else 90 * (got / size) ** 2) + min(max(c["worth"][col], 0), 10)
            best = max(best, (points, c["name"], got, size))
    return best


def pick_bee(bees, have=(), hive="Blue", rnd=1, combos=False, gifted=(), left=99, order=None):
    """The best of the offered bees. order: the Bee priority tab's list; without one, the engine's own points."""
    def by_order(b):
        v = bee_order.rank(b["name"], order) + (0.9 if b["gifted"] else 0) + min(b["level"], 30) * 0.03
        if combos and b["name"] == order[0] + " Bee" and b["name"] not in have:
            return v + 200  # the top of the list isn't given up for a combo
        return v + (combo_bonus(b, have, gifted, hive, left)[0] if combos else 0)

    def score(b):
        v = BEES.get(b["name"], 40) + b["level"] * 0.5 + (4 if b["gifted"] else 0)
        if combos:
            v += combo_bonus(b, have, gifted, hive, left)[0]
            if b["name"] == "Digital Bee" and "Digital Bee" not in have:
                v += 200  # still first: the drives go onto it
        if b["name"] == "Buoyant Bee" and hive == "Blue" and "Buoyant Bee" not in have:
            v += 45
        if b["name"] == "Vicious Bee":  # kills what chases you, which a blue hive can't well; not needed at first (owner)
            v += 19 if rnd >= 3 else -25
        if b["name"] == "Spicy Bee" and rnd >= 8:
            v += 12
        if b["name"] in have and b["name"] not in ("Precise Bee", "Buoyant Bee", "Tadpole Bee", "Vector Bee", "Spicy Bee"):
            v -= 25  # one is enough of the support bees
        return v
    return max(bees, key=by_order if order else score) if bees else None


# Upgrades (RBC guide tier list + blessing guide), 3 = always, 2 = good, 1 = fine; not listed = never bought.
UPGRADES = {"botnet": 3, "credit": 3, "homepage": 2, "multithread": 2, "nullify": 2, "outsource": 2, "router": 2,
            "bandwidth": 2, "demarcate": 2, "virtualpet": 2, "pseudorng": 2, "thecloud": 3, "optimize": 3, "reboot": 3,
            "f5": 1, "subscribe": 2, "fov": 2, "network": 2, "torrent": 2, "refactor": 2, "bluetooth": 2, "codec": 2,
            "fluidsimulation": 2, "overclock": 2, "expansion": 2, "ram": 2, "defragment": 1, "iterate": 1,
            "bluescreen": 2, "bruteforce": 2, "beebay": 1, "equalize": 1}
COG_UPGRADES = {"botnet": 6, "credit": 9, "ram": 4, "subscribe": 8, "stackoverflow": 8, "crypto": 1, "nft": 8}  # last round
COLOUR_UPGRADES = {"ssd", "overfit"}
# Homepage / Router / Base-15 / Wifi only help in their own fields: worth it when the macro gathers there
UPGRADE_FIELDS = {"homepage": ("Sunflower", "Dandelion", "Mushroom", "Blue Flower"),
                  "router": ("Strawberry", "Spider", "Bamboo", "Pineapple"),
                  "base15": ("Cactus", "Pumpkin", "Pine Tree", "Rose"),
                  "wifi": ("Stump", "Mountain Top", "Coconut", "Pepper")}


def upgrade_score(u, hive="Blue", rnd=1, field="Pine Tree", last_round=9):
    """0 = don't buy. Anything that lowers pollen or convert is skipped unless it pays cogs back."""
    n = re.sub(r"[^a-z0-9]", "", u["name"].lower())
    if n in COG_UPGRADES:
        return 3.5 if rnd <= min(COG_UPGRADES[n], last_round - 2) else 0
    for c in COLOUR_UPGRADES:
        if n.startswith(c):
            return 3 if hive.lower() in n else 0
    if n in UPGRADE_FIELDS:
        return 2.5 if field in UPGRADE_FIELDS[n] else 0
    if n == "sharpen":
        return 0
    return UPGRADES.get(n, 0)


MUST_HAVE = {"multithread"}  # bought whenever it can be paid, else locked and saved for (owner, 2026-12-15)
COG_GAIN = {"credit": 2, "botnet": 1, "ram": 1, "crypto": 3, "nft": 4, "subscribe": 1, "stackoverflow": 10}  # a round


def worth_it(u, rnd, last_round, hive="Blue"):
    """Saving cogs for drives (owner, 2026-12-15): "cogs" = it earns more cogs than it costs before the last round,
    "power" = one of the few that really help winning (your colour's pollen, all-round pollen or capacity), or None."""
    n = re.sub(r"[^a-z0-9]", "", u["name"].lower())
    if n in COG_GAIN and n not in ("crypto", "nft") and COG_GAIN[n] * (last_round - rnd + 1) > (u["cost"] or 0) - (4 if n == "botnet" else 0):
        return "cogs"  # (Botnet: +25% bee gather too; Crypto and NFT cut pollen or attack)
    if any(n.startswith(c) and hive.lower() in n for c in COLOUR_UPGRADES) or n in ("thecloud", "optimize", "reboot"):
        return "power"
    return None


def helps(u, hive="Blue"):
    """"attack" or "pollen" when an upgrade's text says it raises your bees' attack or pollen your hive makes, without
    costing pollen, convert or cogs; else None."""
    t = " " + u.get("effects", "").lower()
    if re.search(r"x0\.\d+ [a-z ]*(pollen|convert)|-\d+ cogs", t):
        return None
    other = "|".join({"red", "blue", "white", "colorless"} - {hive.lower()})
    for m in re.finditer(r"(?:x[1-9][\d.]*|\+\d+%?) ([a-z ]+)", t):
        what = m.group(1)
        if re.search(rf"ungifted|field pollen|patch pollen|flame|\b({other})\b", what):
            continue
        if "attack" in what:
            return "attack"
        if "pollen" in what and "mark" not in what:
            return "pollen"
    return None


def cheap_and_useful(m, rnd, owned, spent, hive="Blue"):
    """Saving for drives, one more kind of upgrade is fine: cheap ones for attack or your colour's pollen (owner,
    2026-12-15). owned = levels bought so far per kind, so it stops when there's enough for this round; spending stays
    small and never takes away a drive that could already be paid."""
    need = {"attack": min(4, rnd // 2), "pollen": min(7, rnd)}
    cogs = m["cogs"] or 0
    ok = []
    for u in m["upgrades"]:
        kind, cost = helps(u, hive), u["cost"] or 999
        if not kind or owned.get(kind, 0) >= need[kind] or cost > 8 + rnd // 2 or cost > cogs:
            continue
        if spent + cost > max(9, 0.35 * (cogs + spent)) or cogs // DRIVE_COGS > (cogs - cost) // DRIVE_COGS:
            continue
        ok.append((need[kind] - owned.get(kind, 0), -cost, len(ok), u, kind))
    return (max(ok)[3], max(ok)[4]) if ok else (None, None)


def pick_upgrade(upgrades, cogs, keep=0, **kw):
    """The best upgrade you can pay for (best tier, then cheapest), or None."""
    ok = [(upgrade_score(u, **kw), -(u["cost"] or 0), i) for i, u in enumerate(upgrades)
          if u["cost"] is not None and (cogs or 0) - u["cost"] >= keep]
    ok = [o for o in ok if o[0] > 0]
    return upgrades[max(ok)[2]] if ok else None


# ------------------------------------------------------------------ buffs to wait for, items to use
def boosts(row):
    """{"bloat": 1.19, "blessing": 46} from the buff row: Bubble Bloat (teal bubbles, up to x6) and Balloon Blessing
    (a blue balloon with a plus on DARK yellow; the bright yellow one is Balloon Aura). Missing = not active."""
    from . import vision as V
    out = {}
    a = np.asarray(row).astype(int)[..., :3]
    for i in range(a.shape[1] // V.ICON):
        c = a[:, i * V.ICON:(i + 1) * V.ICON]
        r, g, b = c[..., 0], c[..., 1], c[..., 2]
        top = c[:24]
        teal = (g > 120) & (b > 110) & (g - r > 35) & (abs(g - b) < 50)
        # its three bubbles, where they sit on the icon (other teal icons matched by colour alone)
        yy, xx = np.mgrid[:c.shape[0], :c.shape[1]]
        discs = [((yy - y) ** 2 + (xx - x) ** 2 <= rad ** 2) for x, y, rad in ((18.3, 7, 2.5), (27.7, 14.3, 4), (14, 23, 5))]
        around = ~np.any([((yy - y) ** 2 + (xx - x) ** 2 <= (rad + 4.5) ** 2) for x, y, rad in ((18.3, 7, 2.5), (27.7, 14.3, 4), (14, 25, 6))], axis=0)
        bubbles = all(teal[m].mean() > 0.7 for m in discs) and teal[:24][around[:24]].mean() < 0.3
        blue = ((b > 180) & (r < 110) & (g < 130))[:24].mean()
        edge = np.median(np.vstack([top[3:20, 1:6].reshape(-1, 3), top[3:20, -6:-1].reshape(-1, 3)]), axis=0)
        dark_yellow = 140 < edge[0] < 236 and abs(edge[0] - edge[1]) < 30 and edge[2] < 130
        kind = "blessing" if blue > 0.12 and dark_yellow else "bloat" if bubbles else None
        if not kind or kind in out:
            continue
        from PIL import Image
        num = np.clip(c[18:], 0, 255).astype(np.uint8)
        big = np.asarray(Image.fromarray(num).resize((num.shape[1] * 5, num.shape[0] * 5), Image.LANCZOS))
        big = np.pad(big, ((20, 20), (20, 20), (0, 0)), mode="edge")
        for t, _ in _lines(big):
            m = re.search(r"[xX×]\s*(\d{1,3}(?:[.,]\d{1,2})?)", t.replace(" ", ""))
            if m:
                out[kind] = float(m.group(1).replace(",", "."))
                break
    return out


def ready(g, ctl):
    """Before an automatic run: (True, "") or (False, what's missing). Waits for Bubble Bloat and the balloon blessing
    (owner, 2026-12-15); the macro keeps gathering meanwhile, which builds both. Bubble Bloat only for a blue hive."""
    from . import optimize, vision as V
    now = {}
    for _ in range(2):  # two looks: one can miss an icon
        for k, v in boosts(g.shot(0, g.offset() + V.ICON_ROW, g.w // 2, V.ICON)).items():
            now[k] = max(v, now.get(k, 0))
        ctl.sleep(0.4)
    missing = []
    if ctl.cfg("rbc.waitBloat", True) and optimize.hive_type(ctl).get("type") in ("Blue", None):
        want = float(ctl.cfg("rbc.minBloat", 6) or 6)
        if now.get("bloat", 1) < want - 0.3:  # at "x6" it wavers between 5.6 and 6
            missing.append(f"Bubble Bloat x{now.get('bloat', 1):g} of x{want:g}")
    if ctl.cfg("rbc.waitBlessing", True):
        want = int(ctl.cfg("rbc.minBlessing", 40) or 40)
        if now.get("blessing", 0) < want:
            missing.append(f"balloon blessing x{now.get('blessing', 0):g} of x{want}")
    return not missing, ", ".join(missing)


# name: (settings key, seconds before it's used again, how many per visit to the Inventory)
ITEMS = {"Blue Extract": ("blueExtract", 600, 1), "Red Extract": ("redExtract", 600, 1), "Oil": ("oil", 600, 1),
         "Glue": ("glue", 600, 1), "Enzymes": ("enzymes", 600, 1), "Tropical Drink": ("tropicalDrink", 600, 1),
         "Stinger": ("stinger", 60, 2), "Gumdrops": ("gumdrops", 25, 10), "Coconut": ("coconut", 60, 2),
         "Jelly Beans": ("jellyBeans", 60, 1), "Micro-Converter": ("microConverter", 60, 1),
         "Purple Potion": ("purplePotion", 900, 1), "Super Smoothie": ("superSmoothie", 1200, 1)}


GUMDROP_EVERY = 2.2  # seconds: the game takes one every 2


def gumdrop_slot(ctl):
    """The hotbar slot you said your Gumdrops are in, or 0."""
    try:
        n = int(ctl.cfg("rbc.gumdropSlot", 0) or 0)
    except (TypeError, ValueError):
        return 0
    return n if 1 <= n <= 7 else 0


def items_for(todo, left, rnd, last_round, field=None, hive="Blue", bag=0):
    """Which items would help this round now. None in a round that's being won anyway, and none in one that's lost:
    "behind" = at the pace so far it would take more than ~85% of the time but still at least half gets done."""
    gone = ROUND_SECS - left
    open_ = [o for o in todo if o.get("done", 0) < 1]
    out = ["Gumdrops"] if any(o["kind"] == "goo" for o in open_) else []  # from the start: no Gumdrops, no goo
    if gone > 25 and any(o["kind"] == "kill" for o in open_):
        out.append("Stinger")
    work = [o for o in open_ if o["kind"] in ("pollen", "honey", "convert", "goo")]
    if not work or gone < 45 or left < 20:
        return out
    # How much would be done at this pace: the average, finished goals too. They're done one after another, so the next
    # one always looks lost on its own.
    every = [o.get("done", 0) for o in todo if o["kind"] in ("pollen", "honey", "convert", "goo")]
    reach = sum(every) / len(every) / gone * ROUND_SECS
    if not 0.5 <= reach < 1.18:
        return out
    from .optimize import FIELD_COLOUR
    colours = {(o["colour"] or FIELD_COLOUR.get(o["field"] or field, "") or hive).lower() for o in work if o["kind"] == "pollen"}
    if "blue" in colours:
        out.append("Blue Extract")
    if "red" in colours:
        out.append("Red Extract")
    if any(o["kind"] in ("honey", "convert") for o in work):
        out.append("Enzymes")
        if bag >= 40 and any(o["kind"] == "honey" for o in work):
            out.append("Micro-Converter")
    if colours:
        out += ["Oil", "Glue", "Coconut", "Jelly Beans"]
        if reach < 1.05:
            out.append("Tropical Drink")
    if rnd >= max(6, last_round - 2) and reach < 1.0:  # the rare ones: only a close, late round
        out += ["Super Smoothie", "Purple Potion"]
    return out


def wanted(ctl, names, state):
    """The ones of these items that are switched on (Robo Bear > Items) and not used too recently. Gumdrops for a goo
    quest go by their own switch (Goo quests)."""
    if "Gumdrops" in names and state.get("goo") and time.time() - state["used_at"].get("Gumdrops", 0) >= ITEMS["Gumdrops"][1]:
        return ["Gumdrops"]
    if not ctl.cfg("rbc.items.enabled", False):
        return []
    return [n for n in names if n != "Gumdrops" and ctl.cfg(f"rbc.items.{ITEMS[n][0]}", False)
            and time.time() - state["used_at"].get(n, 0) >= ITEMS[n][1]]


def _to_item(g, ctl, box, name, order):
    """The row (its middle's y) of an item in the open Inventory, or None. Jumps to where it is in the last Player
    Snapshot's list, and looks a few pages around there."""
    from . import ocr, scan
    scan.to_top(g, ctl, *box)
    seen_at = int(tasks.last("item_at_" + name))  # where it was the last time, in scroll steps
    skip = max(0, seen_at - 4) or (int(order.index(name) * 0.9) - 5 if name in order else 0)
    moved = max(0, skip)
    if skip > 0:
        scan.scroll(g, -skip, *box)
        ctl.sleep(0.45)
    for _ in range(40):
        page = _rows_now(g)
        for t, _, y in page:
            if plan.same(t, name):  # (Hive Mind's looser match took "Star Treat" for "Treat")
                tasks.mark("item_at_" + name, moved)
                return y
        scan.scroll(g, -3, *box)
        moved += 3
        ctl.sleep(0.4)
        if [t for t, _, _ in _rows_now(g)] == [t for t, _, _ in page]:
            return None  # the end of the list
    return None


def use_items(g, ctl, names, state):
    """One visit to the Inventory for all of them (owner, 2026-12-15: from the Inventory, not everyone has them on the
    hotbar). The mouse does that while the keys keep stepping left and right: harder to hit, and Gumdrops spread."""
    import json
    from . import scan
    try:
        order = list(json.loads(scan.account_file().read_text(encoding="utf-8"))["items"])
    except (OSError, ValueError, KeyError):
        order = []
    ctl.status("Using items: " + ", ".join(names))
    used, errors = [], []
    amount = lambda n: plan.amount(ctl.cfg("rbc.materials", []), n, state["round"]) or (ITEMS[n][2] if n in ITEMS else 1)

    def work():
        try:
            box = _open_inventory(g, ctl)
            for n in sorted(names, key=lambda n: order.index(n) if n in order else 999) if box else []:
                state["used_at"][n] = time.time()  # also when it isn't there: don't look again right away
                y = _to_item(g, ctl, box, n, order)
                if y is None and tasks.last("item_at_" + n):  # it moved in the list: once more from the top
                    tasks.mark("item_at_" + n, 0)
                    y = _to_item(g, ctl, box, n, order)
                if y is None:
                    ctl.log(f"No {n} in your Inventory: not looking for it again this round", "warn")
                    state["missing"].add(n)
                    continue
                for _ in range(amount(n)):
                    if not any(plan.same(t, n) and abs(ry - y) < 40 for t, _, ry in _rows_now(g)):
                        break  # used up: the row below moved into its place and would be used instead
                    scan.drag_item(g, ctl, y, g.w // 2, g.h // 2)
                    ctl.sleep(0.4)
                used.append(n)
                state["used_at"][n] = time.time()
                state["used_round"][n] = state["used_round"].get(n, 0) + 1
        except Exception as e:  # (a stop also stops the walk)
            errors.append(e)
    helper = threading.Thread(target=work, daemon=True)
    helper.start()
    try:
        while helper.is_alive():
            for key in ("a", "d"):
                g.run_path(f"w 3 {key}", glide=False)
    finally:
        helper.join(5)
        g.close_menus()
        if g.tilted:  # Zephyr's look-down: the gather that goes on from here tilts again itself
            g.tap("pgdn", g.tilted)
            g.tilted = 0
    if used:
        _keep(g, "items")
        ctl.log("Used " + ", ".join(f"{amount(n)} {n}" for n in used), "ok")
    return used


# ------------------------------------------------------------------ running it
class Over(Exception):
    """The challenge ended (time ran out, or it can't go on)."""


class _Enough(Exception):
    """Stop gathering now: the round is over, or you died."""


def _keep(g, what):
    """Save the screen: the menus and end screens nobody has recorded yet (also training material)."""
    try:
        img, name = g.shot(0, 0, g.w, g.h), f"{time.strftime('%H%M%S')}_{what}.jpg"
        d = HOME / "settings" / "captures" / time.strftime("%Y-%m-%d") / "rbc"
    except Exception:
        return

    def work():  # (beside the clicking: writing it took longer than a click)
        try:
            from PIL import Image
            d.mkdir(parents=True, exist_ok=True)
            Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(d / name, quality=92)
        except Exception:
            pass
    threading.Thread(target=work, daemon=True).start()


def _click(g, ctl, at, wait=0.6):
    g.click_at(int(at[0]), int(at[1]))
    ctl.sleep(wait)


def _tap_at(g, ctl, at):
    """A quick click on one of the challenge's menus (0.2 s instead of 1.4), the mouse off the buttons again right after."""
    if g.shift_locked():
        g.shift_lock(False)
    g.quick_click(int(at[0]), int(at[1]))
    win.mouse_move(g.x + 350, g.y + g.offset() + 100)


def _frame(g):
    """The menu's place in small, for telling whether it changed."""
    return np.asarray(g.shot(*_menu_box(g)))[::4, ::4, :3].astype(np.int16)


def _differ(a, b):
    return a.shape != b.shape or float((np.abs(a - b).max(-1) > 25).mean()) > 0.004


def _changed(g, ctl, before, secs):
    """Wait until the menu's picture isn't `before` any more and stands still again. False: it never changed."""
    t0, old = time.time(), before
    while time.time() - t0 < secs:
        ctl.sleep(0.04)
        now = _frame(g)
        if _differ(now, before) and not _differ(now, old):
            return True
        old = now
    return _differ(old, before)


def _same(a, b):
    """Two readings of the same menu, with nothing chosen in between?"""
    key = lambda m: m and (m["screen"], m["cogs"], [(x["name"], x.get("level"), x.get("cost")) for x in
                                                    m.get("quests", []) + m.get("bees", []) + m.get("upgrades", [])])
    return key(a) == key(b)


def _choose(g, ctl, at, old, secs=6):
    """Click a choice of the menu `old` and return the menu that comes next, as soon as it's there. Nothing happened: once
    more with a slow, sure click, but only after a new look says that the same menu is still open."""
    t0, before, again = time.time(), _frame(g), False
    _tap_at(g, ctl, at)
    while time.time() - t0 < secs:
        _changed(g, ctl, before, 0.5)
        m = read_menu(g) if menu_up(g) else None
        if m is None:
            if panel_up(g.shot(*_panel_box(g))):
                return None
            ctl.sleep(0.05)
            continue
        whole = len(m.get("quests", (0, 0))) >= 2 and len(m.get("bees", (0, 0, 0))) >= 3
        if not _same(m, old) and (whole or time.time() - t0 > 1.2):  # (fewer than usual: maybe still being drawn)
            return m
        if _same(m, old) and time.time() - t0 > 1.8:
            if again:
                return m
            again, before = True, _frame(g)
            _click(g, ctl, at, 0.8)
            t0 = max(t0, time.time() - 1.0)
    return read_menu(g) if menu_up(g) else None


def _wait_menu(g, ctl, secs=8, screens=None):
    t = time.time()
    while time.time() - t < secs:
        m = read_menu(g) if menu_up(g) else None
        if m and (screens is None or m["screen"] in screens):
            return m
        ctl.sleep(0.05)
    return None


def _dialogue(g, ctl):
    """The dialogue box's lines [(text, (x, y))] in the lower half, client coordinates."""
    x0, y0 = g.w // 2 - 400, int(g.h * 0.5)
    return [(t, (x0 + _mid(b)[0], y0 + _mid(b)[1])) for t, b in _lines(g.shot(x0, y0, 800, int(g.h * 0.42)))]


def start_choice(lines):
    """What Robo Bear's options offer: ("continue", round, at), ("new", None, at) or None. "Start Round 2 of Robo
    Bear's Challenge." carries on; any other start would spend a Robo Pass."""
    for t, at in lines:
        low = t.lower()
        if not re.search(r"\bstart\b|robo pass|begin|\benter\b", low) or "cancel" in low:
            continue
        m = re.search(r"start\s*round\s*(\d+)", low)
        if m and int(m.group(1)) > 1:
            return "continue", int(m.group(1)), at
        return "new", None, at
    return None


_CHOICE = re.compile(r"\b(start|begin|enter|cancel|yes|no|robo pass|confirm|ok|spend|quit|shop)\b", re.I)


def open_round(g, ctl, may_spend):
    """At Robo Bear's pad: talk, and start the next round. Returns (menu, spent a pass). Raises Over when the only
    choice is a new challenge and no pass may be spent."""
    if g.shift_locked():
        g.shift_lock(False)
    g.tap("e")
    ctl.sleep(0.15)
    spent, chose, t0, seen, next_at = False, False, time.time(), [], None
    while time.time() - t0 < 45:
        m = read_menu(g) if menu_up(g) else None
        if m:
            return m, spent
        if chose and not spent and next_at:  # carrying on: only talk left, so click through it without reading
            g.quick_click(*next_at)  # (the box is below the menu, so a click too many hits nothing)
            ctl.sleep(0.05)
            continue
        lines = _dialogue(g, ctl)
        seen = [t for t, _ in lines] or seen
        pick = None if chose else start_choice(lines)
        if pick:
            kind, rnd, at = pick
            _keep(g, "start_" + kind)
            if kind == "new" and not may_spend:
                cancel = next((p for t, p in lines if "cancel" in t.lower()), None)
                if cancel:
                    _click(g, ctl, cancel)
                raise Over("no challenge is running and no Robo Pass may be used")
            ctl.log(f"Robo Bear: starting round {rnd}" if rnd else "Robo Bear: starting a new challenge (1 Robo Pass)", "ok")
            chose, spent = True, kind == "new"
            _tap_at(g, ctl, at)
            ctl.sleep(0.1)
            continue
        if chose and spent:  # "spend a Robo Pass?": yes, it was allowed
            yes = next((p for t, p in lines if t.strip(" .!•·").lower() in ("yes", "confirm", "ok")), None)
            if yes:
                _keep(g, "confirm")
                _tap_at(g, ctl, yes)
                ctl.sleep(0.1)
                continue
        cont = next((p for t, p in lines if "click to" in t.lower()), None)
        if cont:
            next_at = int(cont[0]), int(cont[1])
            g.quick_click(*next_at)
        elif next_at and lines and not any(_CHOICE.search(t) for t, _ in lines):
            g.quick_click(*next_at)  # still typing its text out: a click shows all of it (never while there's a choice)
        else:
            ctl.sleep(0.05)
    _keep(g, "dialogue_stuck")
    raise Over("Robo Bear's menu didn't open; the dialogue said: " + " / ".join(seen)[:200])


def _locked(g, at):
    """An upgrade's lock is on: the padlock is bright white (dim and see-through when off)."""
    r = max(4, int(13 * g.h / 1009))
    return bool((np.asarray(g.shot(at[0] - r, at[1] - r, 2 * r, 2 * r)).astype(int).min(-1) > 190).mean() > 0.3)


def prepare(g, ctl, m, state):
    """The three menus before a round: quest, bees, upgrades, then START ROUND. Returns the quest's objectives."""
    hive, quest, stuck = state["hive"], [], 0
    rnd = m["round"] or state["round"] + 1
    last = state["stop_round"] if state["stop_round"] < NO_END else rnd + 5  # how far ahead a cog upgrade has to pay off
    power = 0  # cogs spent on attack and pollen upgrades this round
    picked, starts = None, 0
    rerolled, bought = False, 0 if rnd <= state["stop_round"] else 99  # past the last round: just start, then quit
    for _ in range(60):
        ctl.sleep(0.05)
        if m is None:
            if panel_up(g.shot(*_panel_box(g))):
                state["round"] = rnd
                return quest
            stuck += 1
            if stuck > 4:
                _keep(g, "menu_lost")
                raise Over("the challenge's menu closed before the round started")
            m = _wait_menu(g, ctl, 3)
            continue
        rnd = m["round"] or rnd
        ctl.status(f"Robo Bear Challenge · round {rnd} · choosing {m['screen']}")
        _keep(g, f"r{rnd:02d}_{m['screen']}")
        if rnd > 1 and m["screen"] in ("quest", "upgrade"):
            tasks.mark("rbc_digital", int(digital_active(g)))
        if m["screen"] == "quest":
            if not m["quests"]:
                m = _wait_menu(g, ctl, 2)
                stuck += 1
                if stuck > 6:
                    raise Over("couldn't read the quests")
                continue
            best = max(m["quests"], key=lambda q: quest_score(q, hive, state["goo"], rnd))
            say = lambda q: f"{q['name']}: {' + '.join(o['text'] for o in q['objectives'])} ({q['reward']} cogs)"
            if poor(best, hive, rnd, state["goo"]) and not rerolled and m["reroll"] and m["reroll"]["left"]:
                ctl.log("Rerolling the quests: " + "; ".join(map(say, m["quests"])), "info")
                rerolled = True
                m = _choose(g, ctl, m["reroll"]["at"], m)
                continue
            ctl.log(f"Round {rnd} quest · {say(best)}", "info")
            quest = best["objectives"]
            state["quest"] = best
            tell_alt(ctl, next_step(quest, {**state, "aim": None}, ctl))  # it's there before the menus are done
            m = _choose(g, ctl, best["at"], m)
        elif m["screen"] == "bee":
            combos, stars = bool(ctl.cfg("rbc.hiveCombos", True)), state.setdefault("gifted", [])
            left = 2 * max(0, last - rnd)  # (two more every round)
            b = pick_bee(m["bees"], state["bees"], hive, rnd, combos, stars, left,
                         bee_order.order(ctl.cfg("rbc.beeOrder", {}), hive))
            if b is None:
                stuck += 1
                if stuck > 6:
                    raise Over("couldn't read the bees")
                m = _wait_menu(g, ctl, 2)
                continue
            _, combo, got, size = combo_bonus(b, state["bees"], stars, hive, left) if combos else (0, "", 0, 0)
            pace.offered(g, m["bees"])
            if not picked or not _same(picked, m):  # (the click missed twice: it's the same choice again)
                pace.picked(g, b)
                state["bees"].append(b["name"])
                if b["gifted"]:
                    stars.append(b["name"])
            picked = m
            if b["name"] == "Digital Bee":
                tasks.mark("rbc_digital", 1)  # kept, for a challenge that's carried on later
            ctl.log(f"Round {rnd} bee · {b['name']} (from {', '.join(x['name'] for x in m['bees'])})"
                    + (f" · hive combo {combo}: {got} of {size}" if combo else ""), "info")
            m = _choose(g, ctl, b["at"], m)
        else:
            u = pick_upgrade(m["upgrades"], m["cogs"], keep=state["keep_cogs"], hive=hive, rnd=rnd,
                             field=pick_field(quest, hive), last_round=last) if bought < 8 else None
            if state["save"] and bought < 8:  # cog earners, and one that really helps a round; the rest goes to drives
                ok = [(x, worth_it(x, rnd, last, hive)) for x in m["upgrades"] if (x["cost"] or 999) <= (m["cogs"] or 0)]
                u, kind = next((x for x, w in ok if w == "cogs"), None), None
                if not u:
                    u, kind = cheap_and_useful(m, rnd, state["owned"], power, hive)
            mode = ctl.cfg("rbc.upgradeMode", "pick")
            if mode != "auto":  # your own list, in your order; or none at all
                u = plan.pick_upgrade(m["upgrades"], m["cogs"], ctl.cfg("rbc.upgrades", []), state["keep_cogs"]) \
                    if mode == "pick" and bought < 8 else None
            must = next((x for x in m["upgrades"] if re.sub(r"\W", "", x["name"].lower()) in MUST_HAVE), None) if mode == "auto" else None
            if must and rnd <= state["stop_round"] and bought < 99:  # (owner, 2026-12-15)
                if (must["cost"] or 999) <= (m["cogs"] or 0):
                    u = must
                    state.update(reserve=0, locked="")
                else:
                    u = None  # keep every cog for it
                    state["reserve"] = must["cost"] or 0
                    k = g.h / 1009
                    lock = g.w // 2 + int(230 * k), must["at"][1] + int(22 * k)
                    if not _locked(g, lock):  # (a click on a closed lock would open it)
                        _click(g, ctl, lock, 0.6)
                        _keep(g, f"r{rnd:02d}_locked")
                        state["locked"] = must["name"]
                        ctl.log(f"{must['name']} costs {must['cost']} cogs, you have {m['cogs']}: locked it for later", "info")
            state["cogs"] = m["cogs"] if m["cogs"] is not None else state["cogs"]
            if u:
                bought += 1
                cogs = m["cogs"]
                m = _choose(g, ctl, u["at"], m)
                if m and m.get("cogs") is not None and cogs is not None and m["cogs"] < cogs:
                    ctl.log(f"Round {rnd} upgrade · {u['name']} for {cogs - m['cogs']} cogs", "info")
                    pace.bought(g, u["name"])
                    kind = helps(u, hive)
                    if kind:
                        state["owned"][kind] = state["owned"].get(kind, 0) + 1
                        power += cogs - m["cogs"]
                else:
                    bought = 99  # the click bought nothing: don't keep clicking, just start
                continue
            if not m["start"]:
                stuck += 1
                if stuck > 6:
                    raise Over("couldn't find START ROUND")
                m = _wait_menu(g, ctl, 2)
                continue
            starts += 1
            if starts == 1:
                _tap_at(g, ctl, m["start"])
                t = time.time()
                while time.time() - t < 1.5 and not panel_up(g.shot(*_panel_box(g))):
                    ctl.sleep(0.05)
            else:  # it missed: slow and sure
                _click(g, ctl, m["start"], 1)
            m = None
    raise Over("the menus took too many steps")


class _Ctl:
    """The macro's controls for one gather trip with a gather "slot" of its own (g.gather(name)): a round, or the
    macro's trip to a boosted or quest field. Everything else (sleep, stop, log...) is the real one's, so F5 works the
    same."""

    def __init__(self, ctl, slot, interrupt, name="rbc"):
        self._ctl, self._slot, self.gather_interrupt, self._name = ctl, slot, interrupt, name

    def cfg(self, key, default=None):
        if key.startswith(f"gather.slot{self._name}."):
            v = self._slot.get(key.rsplit(".", 1)[1])
            return default if v is None else v  # (an emptied box in the GUI is stored as None)
        if key == "settings.lostCheckSecs" and self._name == "rbc":
            return 30  # a round only lasts 5 minutes
        return self._ctl.cfg(key, default)

    def hotbar(self, where, field=None):
        if self._name == "field":  # not in a Robo Bear round, Bloom training, or for the alt (that has its own slot)
            self._ctl.hotbar(where, field)

    def __getattr__(self, k):
        return getattr(self._ctl, k)


def sprinkler_near(g):
    """Your Supreme Saturator is on screen: a block of its bright cyan with its yellow top. Looser than the drift
    correction's search (which needs its exact place): only used to notice that you're no longer in the field (see
    fell_out; in a field it shows in 40-70% of the looks, after falling off Cactus in 6%, 2026-12-15)."""
    k = g.h / 1009
    a = np.asarray(g.shot(int(300 * k), int(95 * k), g.w - int(580 * k), g.h - int(225 * k)))[::3, ::3, :3].astype(int)
    r, gr, b = a[..., 0], a[..., 1], a[..., 2]
    cyan = (r < 95) & (gr > 150) & (b > 195) & (b - r > 130) & (abs(gr - b) < 70)
    n = max(4, int(9 * k))
    if cyan.sum() < n * n // 2 or min(cyan.shape) <= n:
        return False
    yellow = (r > 140) & (gr > 110) & (b < 110) & (r - b > 70)
    t = np.pad(cyan.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    block = t[n:, n:] - t[:-n, n:] - t[n:, :-n] + t[:-n, :-n]
    ys, xs = np.nonzero(block >= 0.62 * n * n)
    for i in np.argsort(-block[ys, xs])[:12]:
        y, x = ys[i], xs[i]
        if yellow[max(0, y - 2 * n):y + n + 4, max(0, x - 8):x + n + 8].sum() >= 14 * k * k:
            return True
    return False


def fell_out(looks):
    """From looks at the sprinkler once a second ([True, False, ...]): it showed often before, and in the last 15 s
    hardly at all. (Single sights prove nothing: a helmet or a bee's cyan passes for it now and then.)"""
    before, now = looks[:-15], looks[-15:]
    return len(before) >= 10 and sum(before) / len(before) >= 0.35 and sum(now) <= 2


# Routes that land close to a field's far edge: this many tenths of the way back before starting. Half the zigzag was
# right at Cactus' front edge, and it went over the fence there (owner, 2026-12-15)
START_BACK = {"Cactus": 4, "Pepper": 4}
FREE_LOOK = ("Pepper",)  # gathered in without shift-lock: a player got stuck there with it on (2027-01-01)


def zigzag(field):
    """Walk legs back and forth over the middle 60% of a field, starting and ending in its centre (where routes land).
    Long legs, so the Mechsquitos' lasers (aimed at where you are) and rolling Cogmowers mostly miss; Natro's Snake
    only goes left of the landing spot and left a narrow field like Rose for half the time (2026-12-15)."""
    from .game import field_data
    size = field_data()["sizes"].get(field) or {"len_ms": 1500, "wid_ms": 1500}
    deep, wide = (18 * size[k] / 4000 * 0.6 for k in ("len_ms", "wid_ms"))  # centre to edge, tiles
    (far, go, back), (side, left, right) = ((deep, "w", "s"), (wide, "a", "d"))
    if wide > deep:
        (far, go, back), (side, left, right) = ((wide, "d", "a"), (deep, "s", "w"))
    passes = max(2, round(2 * side / 3.5) + 1)  # short loops: after each one it walks back to its sprinkler
    ops = [("walk", side, [left]), ("walk", far, [back])]
    for i in range(passes):
        ops.append(("walk", 2 * far, [go if i % 2 == 0 else back]))
        if i < passes - 1:
            ops.append(("walk", 2 * side / (passes - 1), [right]))
    ops += [("walk", side, [left]), ("walk", far, [back if passes % 2 else go])]
    return ops


def field_room(field):
    """Tiles from a field's middle that are surely still in it: (left and right, up and down)."""
    from .game import field_data
    size = field_data()["sizes"].get(field) or {"len_ms": 1500, "wid_ms": 1500}
    return tuple(max(3.0, 18 * size[k] / 4000 * 0.8) for k in ("wid_ms", "len_ms"))


def pollen_now(g):
    """The pollen in your bag, from the top bar ("819,719/534,840,529 (+272,128/sec)"), or None when it isn't readable."""
    k0 = g.offset()
    for t, _ in _lines(g.shot(g.w // 2 + 62, k0 + 1, 228, 38), 2):
        m = re.match(r"\s*([\d,.]+)\s*[/|]", t)
        if m:
            return _num(m.group(1))
    return None


def convert_need(todo):
    """Pollen to carry home for the open convert goals: what's still missing plus 20% (owner, 2026-12-15: instant
    conversion eats some before it's unloaded)."""
    return int(1.2 * sum(o["amount"] * (1 - o.get("done", 0)) for o in todo if o["kind"] == "convert" and o.get("done", 0) < 1))


def convert_at_hive(g, ctl, secs, over):
    """A Convert at Hive quest: stay on the hive making honey, the balloon too, until over() or nothing is left."""
    ctl.status("Converting for the Robo Bear quest")
    t, quiet = time.time(), 0
    while time.time() - t < secs and not over():
        p = g.prompt()
        if p == "blue" and g.make_honey():
            g.tap("e")
            quiet = 0
        else:
            quiet = 0 if p == "red" else quiet + 1
        if quiet >= 4:
            return
        ctl.sleep(0.8)


def next_step(todo, state, ctl, field=None):
    """What the quest needs now: "convert" when everything but converting is done, "hive" when only Mechsquitos are left
    (they come to you, and no Cogmowers do there; owner, 2026-12-16), else the field to gather in."""
    left = [o for o in todo if o.get("done", 0) < 1]
    if left and all(o["kind"] == "convert" for o in left):
        return "convert"
    if left and all(o["kind"] == "kill" and "mechsq" in o["text"].lower() for o in left) and not state.get("not_at_hive"):
        return "hive"
    mow = mowers.goal(todo, state.get("round", 0))
    if mow is not None:
        f = hunt_field(todo, mow, state, ctl, field)
        if f:
            return f
    aim = state.get("aim")  # (the goal being worked on, and where: not another plan at every look)
    if aim and aim[0] < len(todo) and todo[aim[0]].get("done", 0) < 1 and todo[aim[0]].get("parked", 0) <= aim[2]:
        return aim[1]
    here = field if field in fields.FLOWERS or field == "hive" else fields.ROBO
    way = fields.plan(todo, here, ctl, state["hive"], state.get("speed") or 28, True, ("Coconut",) if crab_there() else ())
    if way:
        i, f = way[0]
        f = reachable(f, ctl)
        state["aim"] = i, f, todo[i].get("parked", 0)
        return f
    f = pick_field(todo, state["hive"], None if field == "hive" else field)
    if f == "Coconut" and crab_there() and not any(o["field"] == "Coconut" for o in left):
        f = "Spider"  # white pollen without the Coconut Crab (owner, 2026-12-16: it killed you 3 times in 90 s)
    return reachable(f, ctl)


def hunt_field(todo, place, state, ctl, field):
    """Rounds 10 and 20: the field to look for Cogmowers in, before any pollen. None: looked everywhere twice."""
    h = state.get("hunt")
    if not h:
        bees = int(ctl.cfg("settings.beeCount", 50) or 50)
        h = state["hunt"] = mowers.Hunt(state["round"], lambda f: fields.FLOWERS[f][0] <= bees)
    here = field if field in fields.FLOWERS or field == "hive" else fields.ROBO
    last = None
    if not h.at:  # where the pollen will be: the tour ends near there
        way = fields.plan([o for i, o in enumerate(todo) if i != place], here, ctl, state["hive"], state.get("speed") or 28)
        last = way[0][1] if way else None
    return h.field(todo, place, lambda a, b: fields.trip(a or here, b, ctl, state.get("speed") or 28), last)


def scout(g, ctl, hunt):
    """Just arrived in a field of the hunt: look ahead, then behind (the camera only shows a few tiles of that). True: a Cogmower
    is in sight. Takes 2 seconds where there's none; a second time round it stays and looks while it collects instead."""
    def seen():
        for _ in range(3):
            if mowers.find(g.shot(0, 0, g.w, g.h)):
                hunt.saw()
                return True
            ctl.sleep(0.15)
        return False
    if seen():
        return True
    g.tap(".", 4)
    try:
        ctl.sleep(0.2)
        return seen()
    finally:
        g.tap(",", 4)


LEAD_AT = 0.5  # how far this field's goals are done when the linked alt is sent ahead to the next one


def lead(todo, state, ctl, field):
    """The field a linked alt should be in (owner, 2026-12-24: "boost the field before it gets there"): the one after
    this one, once this one's goals are half done; else this one."""
    state = {**state, "aim": None}  # (only thinking ahead)
    alone = lambda o: next_step([o], {**state, "aim": None}, ctl, field)
    left = [o for o in todo if o.get("done", 0) < 1 and (o["field"] or o["colour"])]
    here = [o for o in left if alone(o) == field]
    rest = [o for o in left if o not in here and alone(o) not in ("convert", "hive")]
    if rest and here and min(o.get("done", 0) for o in here) >= LEAD_AT:
        return next_step(rest, state, ctl, field)
    return field


def tell_alt(ctl, field):
    """Main & alt link: the field we'll be in next, said once."""
    lk = getattr(getattr(ctl, "app", None), "link", None)
    if lk and field not in ("convert", "hive") and lk.mine["field"] != field:
        lk.say("going", field, {})


def crab_there():
    """The Coconut Crab was seen in the last hour."""
    return not tasks.due("crab_seen", 3600)


def see_crab(g):
    """The Coconut Crab's name is on screen, over the Coconut Field ("Coconut Crab (Lvl 12)")."""
    lines = _lines(g.shot(int(g.w * 0.2), int(g.h * 0.06), int(g.w * 0.6), int(g.h * 0.39)))
    return any(re.search(r"crab\s*\(?\s*l", t, re.I) for t, _ in lines)


def patrol(g):
    """Keep walking in small squares on the lawn in front of the hive while the bees fight what comes: standing still,
    the Mechsquitos hit you. Goes on until bag_sample (watch) ends it."""
    g.walk(3, ["s"])
    while True:
        for k in ("a", "s", "d", "w", "d", "s", "a", "w"):
            g.walk(4, [k])


PARK = 45  # seconds without any goal going up before another one is tried
SURE = 14  # seconds without any sign of being in the field before it's looked at from above


def as_good_as_lost(todo, pace, left):
    """It would need almost three times the pace: not another two minutes for it. Not said with something to convert: that
    bar only moves at the hive, while the pollen for it is already in the bag."""
    return pace < 0.6 and 20 < left < 120 and not any(o["kind"] == "convert" and o.get("done", 0) < 1 for o in todo)


def quick_reset(ctl, clock=False):
    """Reset wherever that beats the walk? While a round's clock runs yes (players' wish, 2027-01-01). Between rounds it's your
    choice; off = reset only when it has to."""
    return clock or bool(ctl.cfg("rbc.resetIfFaster", False))


def in_place(g, ctl, field):
    """Look at the ground from above and match it with the field's outline on the map. True: you're in `field`, and the map
    knows exactly where. False: that isn't it. None: can't tell (switched off, or a field the map has no colours of)."""
    from . import chain
    if not ctl.cfg("paths.check", True) or field not in chain.COLOURS:
        return None
    if g.at is None:
        chain.arrive(g, f"field:{field}")
    ctl.where(f"Checking that this is {field}")
    yaw = g.yaw
    ok = chain.look(g, field)
    chain.turn(g, yaw)
    ctl.where(f"In {field} (seen from above)" if ok else f"Not sure this is {field}")
    return ok


def take_other_way(g, ctl, field, home=False):
    """The way to `field` (or home from it) missed: next time the other one (robo/routes.py), and after another miss the
    engine's own again."""
    from .game import TO_FIELD, TO_FIELD_CANNON, TO_HIVE
    from robo import routes
    ways = g.__dict__.setdefault("other_homes" if home else "other_ways", {})
    if ways.pop(field, None):
        return
    try:
        slot, bees, v, glider = g.route_slot(), int(ctl.cfg("settings.beeCount", 35)), g.speed(), ctl.cfg("settings.glider", "Glider") != "None"
        if home:
            t = routes.other_home(field, TO_HIVE[field], slot, bees, v)
        else:
            cannon = glider and ctl.cfg("settings.moveMethod", "Cannon") == "Cannon" and field in TO_FIELD_CANNON
            t = routes.other_way(field, TO_FIELD_CANNON[field] if cannon else TO_FIELD[field], slot, bees, v, glider)
    except (KeyError, ValueError):
        return
    if t:
        ways[field] = t
        ctl.log(f"Taking another way {'home from' if home else 'to'} {field} next time", "info")


def straight_on(g, ctl, state, drives, left=ROUND_SECS):
    """Begin the next trip where you stand instead of with a reset. A reset is only for when it has to be: nobody knows where
    you are, or a drive is waiting that only works again after one. A full bag is carried home on foot while there's time."""
    from . import chain
    if not chain.on(g):
        return False
    why = "not sure where I am" if not getattr(g, "at", None) else \
        "a drive needs it" if drives and state.get("drive_life") == g.lives else ""
    if why:
        ctl.log(f"Resetting first: {why}", "info")
        return False
    if (g.backpack() or 0) < chain.FULL or getattr(g, "carry", False):
        return True
    if quick_reset(ctl, True):
        ctl.log("Resetting first: the backpack is filling up, and that empties it", "info")
    return not quick_reset(ctl, True) and left > 150 and empty_on_foot(g, ctl)


KEEP_ON = 4  # seconds longer than a reset that a straight way to the next field may take while a round's clock runs


def gathered_here(grown, looks):
    """The quest went up in this field and the sprinkler showed: no doubt that it was the right one."""
    return len(grown) > 1 and grown[-1][1] - grown[0][1] >= 0.02 and sum(looks[-20:]) >= 2


def empty_on_foot(g, ctl):
    """Walk home from the field you're in and make honey there. False: not from here, or the hive wasn't found."""
    from . import chain
    from .game import TO_HIVE
    field = chain.in_field(g.at, g.place)
    if field not in TO_HIVE:
        return False
    ctl.where("Walking home with a full backpack")
    if not g.walk_home(field, may_reset=False):
        g.at = None
        return False
    g.convert()
    return True


class RoundOver(Exception):
    """The referee saw the round end: whatever is going on (walking, flying, using items) stops here."""


class Referee:
    """Watches the round's panel and the end screen ten times a second, all through a round and beside everything else.
    Its verdict ("beaten" or "failed") breaks into the next pause of whatever is running (Control.sleep calls check())."""
    SURE = 0.35  # seconds the panel has to be gone: a flash can hide it for a frame or two

    def __init__(self, g, ctl, state):
        self.g, self.ctl, self.state = g, ctl, state
        self.verdict, self.seen, self.gone, self.looks, self.ended = None, False, None, 0, 0.0
        self.quiet, self.on = {}, True

    def start(self):
        self.ctl.interrupt = self.check
        threading.Thread(target=self._watch, daemon=True).start()
        return self

    def stop(self):
        self.on, self.ctl.interrupt = False, None

    def _watch(self):
        while self.on and not self.verdict:
            try:
                self.poll()
            except Exception:  # (Roblox minimized or gone for a moment: look again)
                pass
            time.sleep(0.1)

    def poll(self):
        g, now = self.g, time.time()
        up = panel_up(g.shot(*_panel_box(g)))
        if menu_up(g):  # the end screen has the menu's green title; its words say for sure
            x0, y0, w, h = _menu_box(g)
            if parse_end(_lines(g.shot(x0, y0, w, h))):
                self.ended, self.verdict = now, "failed"
                return
        if up:
            self.seen, self.gone, self.looks = True, None, 0
        elif self.seen:
            self.gone, self.looks = self.gone or now, self.looks + 1
            if self.looks >= 3 and now - self.gone >= self.SURE:
                self.ended, self.verdict = self.gone, "beaten"

    def check(self):
        """Called in every pause: raises RoundOver once there's a verdict. Not in the middle of a respawn (that would leave
        you nowhere), and only once a second, so that what was going on can tidy up."""
        me = threading.get_ident()
        if not self.verdict or getattr(self.g, "resetting", False) or time.time() < self.quiet.get(me, 0):
            return
        self.quiet[me] = time.time() + 1
        if self.verdict == "beaten" and panel_up(self.g.shot(*_panel_box(self.g))):  # there it is again: go on watching
            self.verdict, self.gone, self.looks = None, None, 0
            if self.on:
                threading.Thread(target=self._watch, daemon=True).start()
            return
        raise RoundOver(self.verdict)


def play(g, ctl, quest, state):
    """One round after START ROUND, with the referee watching. True = round won."""
    pack(g, ctl, True)
    ref = Referee(g, ctl, state).start()
    ctl.where(f"Watching round {state['round']}")
    try:
        won = _play(g, ctl, quest, state)
    except RoundOver:
        ref.stop()  # first: from here on nothing may be broken off
        win.release_all()
        won = round_won(g, ctl, state, ref.verdict == "failed")
    finally:
        ref.stop()
        pack(g, ctl, False)
    late = f" (noticed {max(0.0, time.time() - ref.ended):.1f} s after it ended)" if ref.ended else ""
    ctl.log(f"Round {state['round']} {'beaten' if won else 'failed'}{late}", "ok" if won else "warn")
    ctl.where(f"Round {state['round']} {'beaten' if won else 'failed'}")
    return won


def round_won(g, ctl, state, failed=False):
    """The panel went away: the quest was done (with time left), or the end screen is coming up."""
    from . import reconnect
    last = state["clock"]
    if failed or menu_up(g) or last["left"] - (time.time() - last["t"]) <= 3:
        state["end"] = claim(g, ctl)
        if state["end"] or failed:
            return False
    if reconnect.disconnected(g):  # its dialog takes the panel away too, and that counted as a round done
        raise Over("Roblox disconnected")
    return True


def _play(g, ctl, quest, state):
    """Gather for the quest until the panel goes away. True = round won."""
    from .game import Lost
    t_end = time.time() + ROUND_SECS
    last = state["clock"] = {"left": ROUND_SECS, "t": time.time()}
    fresh = True  # the round's first trip
    todo, field, at, loaded = list(quest), None, None, False  # at: the field the last trip gathered in
    died = False  # the last trip ended with dying: you're on the hive pad already
    unsure = {}  # field: how often the look from above didn't find it this round
    state["not_at_hive"] = False  # (no Mechsquitos came to the hive this round)
    state["aim"] = state["hunt"] = None
    state["hopeless"] = state["give_up"] = False  # (a new round: the last one's says nothing about it)
    state["used_round"], state["missing"], state["drives_used"] = {}, set(), {}  # what this round has used so far

    def look():
        """The round's panel right now; None when it's gone twice in a row (a menu or flash can hide it once)."""
        for _ in range(3):
            if panel_up(g.shot(*_panel_box(g))):
                p = read_panel(g)
                if p and p["left"] is not None:
                    last.update(left=p["left"], t=time.time())
                if p and p["cogs"] is not None:
                    state["cogs"] = p["cogs"]
                return p
            ctl.sleep(0.3)
        return None

    won = lambda: round_won(g, ctl, state)
    while time.time() < t_end + 15:
        p = look()
        if p is None:
            return won()
        todo = merge(todo, p["objectives"]) if todo else [o for o in p["objectives"] if o["text"]]  # no list: joined in
        state["speed"] = g.speed()
        step = next_step(todo, state, ctl, field)
        convert, loaded = step == "convert" and loaded, False  # only with enough pollen in the bag (see check)
        if step != "convert":
            field = step
        elif field in (None, "hive"):  # (no pollen to be had at the hive)
            field = reachable(HOME_FIELD[state["hive"]], ctl)
        if field not in ("hive", at):
            ctl.log(f"Round {state['round']}: {field} next" + (f" (about {fields.trip(at if at in fields.FLOWERS else fields.ROBO, field, ctl, g.speed()):.0f} s away)"
                    if field in fields.FLOWERS else ""), "info")
        tell_alt(ctl, lead(todo, state, ctl, field))
        doing = "converting" if convert else "fighting at the hive" if field == "hive" else field
        ctl.status(f"Robo Bear Challenge · round {state['round']} · {doing}")
        # So many seconds longer than a reset may a straight way take: fewer when the round is nearly over
        # (a few in any case: walking on keeps your buffs, and a reset's time is only a guess)
        g.patience = KEEP_ON if quick_reset(ctl, True) else 40 if last["left"] - (time.time() - last["t"]) > 150 else 5
        # Fighting Cogmowers needs no room in the backpack: no reset between their fields just to empty it
        g.carry = bool(state.get("hunt")) and state["hunt"].at == field
        stay = state.pop("want", None) and at == field and not convert  # items used mid-field: go on right here
        try:
            if convert and at:  # on foot: a reset loses the pollen (owner; 1,141,152 carried, 34,000 counted, 2026-12-16)
                home, step_from = g.walk_home(at, may_reset=False), at
                at = None
                if not home:
                    ctl.log(f"Round {state['round']}: didn't find the hive with the pollen; starting over", "warn")
                    if step_from:
                        take_other_way(g, ctl, step_from, home=True)
                    continue
            elif not stay and not getattr(g, "at_home", False) and not (died and g.died_home()):
                if field == "hive" or not straight_on(g, ctl, state, (fresh or state["try_drives"]) and can_enhance(ctl, state),
                                                           last["left"] - (time.time() - last["t"])):
                    g.reset()
            died = False
            if not stay:
                at = None
            if convert:
                convert_at_hive(g, ctl, min(150, last["left"]), lambda: not panel_up(g.shot(*_panel_box(g))))
                continue  # the panel says what's still missing: back for that and 20% more
            if (g.backpack() or 0) >= 60 and not (g.carry and getattr(g, "at", None)):  # converting costs round time: only when it helps
                g.convert()
            if look() is None:
                return won()
            if not stay:
                # A reset clears the drives' buffs, and then one of each colour can be used again (owner, 2026-12-15): so on
                # every trip that began with one while there are some left, not only on the round's first
                if field == "hive":
                    pass  # already there
                elif (fresh or state["try_drives"]) and can_enhance(ctl, state):
                    life = g.lives
                    drives_on_the_way(g, ctl, state, field)
                    if life == g.lives and state.get("drive_life") != life:
                        use_drives(g, ctl, state, 15)  # walked straight there, so there was no flight to use them on
                else:
                    with spent(g, "going to fields"):
                        g.goto_field(field)
                fresh = False
                if field != "hive" and getattr(g, "walked", 0) == 0 and in_place(g, ctl, field) is False:
                    # (after a straight way chain.go has looked already.) Not a reason to go back yet: the sprinkler tells next
                    unsure[field] = unsure.get(field, 0) + 1
            at = field
            hunt = state.get("hunt")
            if hunt and hunt.at == field and mowers.goal(todo, state["round"]) is not None and not stay:
                hunt.arrived()
                if not scout(g, ctl, hunt) and not hunt.again:
                    ctl.log(f"Round {state['round']}: no Cogmowers in {field}", "info")
                    hunt.empty()
                    continue
        except Exception as e:
            if type(e).__name__ in _STOPS:
                raise
            ctl.log(f"Round {state['round']}: couldn't get to {field} ({e}); trying again", "warn")
            continue
        news, reading = [], threading.Event()  # the panel's latest reading, for watch()
        reading.set()

        def reader():
            """Reads the quest panel all through the trip, beside the walking (reading takes half a second, and
            waiting for the end of a pattern loop kept it gathering long after the pollen was done; owner,
            2026-12-15)."""
            while reading.is_set():
                try:
                    p = read_panel(g) if panel_up(g.shot(*_panel_box(g))) else None
                    if p:
                        if any(o["kind"] == "convert" for o in todo):
                            p["pollen"] = pollen_now(g)
                        news.append((time.time(), p))
                    if field == "Coconut" and not crab_there() and see_crab(g):
                        tasks.mark("crab_seen")
                        ctl.log("The Coconut Crab is in the Coconut Field", "info")
                except Exception:
                    pass
                time.sleep(1)

        def check(t, p):
            """A new reading: raises _Enough when the quest now needs something else."""
            nonlocal todo, loaded
            if p["left"] is not None:
                last.update(left=p["left"], t=t)
            if p["cogs"] is not None:
                state["cogs"] = p["cogs"]
            todo = merge(todo, p["objectives"])
            if getattr(getattr(ctl, "app", None), "link", None):
                tell_alt(ctl, lead(todo, state, ctl, field))
            if hunting:
                i = mowers.goal(todo, state["round"])
                if i is not None:
                    mown.append((t, todo[i]))
            grown.append((t, sum(o.get("done", 0) for o in todo)))
            # The average pace of all goals: they're done one after another, and the last one alone always looked too slow
            pace = sum(o["done"] for o in todo) / max(1, len(todo)) / max(1, ROUND_SECS - last["left"]) * ROUND_SECS
            state["give_up"] = state["round"] > 1 and state["round"] not in mowers.ROUNDS and as_good_as_lost(todo, pace, last["left"])
            state["hopeless"] = pace < 0.95 and last["left"] < 150 and any(o["done"] < 1 for o in todo)
            want = plan.materials_due(ctl.cfg("rbc.materials", []), state, time.time())
            if slot_key and "Gumdrops" in want:  # (from your materials: by their key as well, without the Inventory)
                want.remove("Gumdrops")
                state["used_at"]["Gumdrops"] = time.time()
                state["used_round"]["Gumdrops"] = state["used_round"].get("Gumdrops", 0) + 1
                drops["left"] += plan.amount(ctl.cfg("rbc.materials", []), "Gumdrops", state["round"]) or 1
            if want:
                state["want"] = want
                raise _Enough("using " + ", ".join(want))
            step = next_step(todo, state, ctl, field)
            if step == "convert":
                have, need = p.get("pollen") or 0, convert_need(todo)
                seen["enough"] = seen["enough"] + 1 if have >= need else 0  # twice in a row: instant conversion can
                last_go = last["left"] < 60 and have > 0                    # empty it the next moment
                if seen["enough"] >= 2 or last_go or (g.backpack() or 0) >= 90:
                    loaded = True
                    raise _Enough(f"{have:,} pollen for the {need:,} to convert: going home")
            elif step != field:
                raise _Enough(f"next: {step}")

        def glance(img):
            """The goals' bars by their colours alone, 10 times a second (reading the words takes a second or two): off
            to the next part the moment one is full. Two looks have to agree."""
            nonlocal todo
            now = [d for _, _, d in goals(np.asarray(img).astype(int))]
            before, seen["bars"] = seen["bars"], now
            if not todo or len(now) != len(todo) or len(before) != len(now):
                return
            todo = [dict(o, done=max(o.get("done", 0), 1.0 if min(a, b) > 0.995 else round(min(a, b), 3)))
                    for o, a, b in zip(todo, before, now)]
            step = next_step(todo, state, ctl, field)
            if step not in (field, "convert"):  # (converting also needs to know how much is in the bag: check)
                raise _Enough(f"next: {step}")
        sample, seen = g.bag_sample, {"t": time.time(), "gone": 0, "swing": time.time(), "look": 0.0, "enough": 0,
                                      "bars": [], "died": False, "start": time.time(), "sure": time.time()}
        doubt = []  # the reason to look from above
        slot_key = gumdrop_slot(ctl) if field != "hive" else 0
        drops = state.get("drops") or {}
        if drops.get("round") != state["round"]:  # (kept for the whole round, over all its trips to a field)
            drops = state["drops"] = {"round": state["round"], "t": 0.0, "left": 0, "n": 0, "goo": None, "vain": 0}

        def gumdrops():
            """One more Gumdrop where you walk, by its hotbar key, while the quest wants goo (no Gumdrops, no goo)."""
            goo = [o.get("done", 0) for o in todo if o["kind"] == "goo" and o.get("done", 0) < 1] if state["goo"] else []
            if not slot_key or not (goo or drops["left"]) or time.time() - drops["t"] < GUMDROP_EVERY:
                return
            if not drops["n"]:
                ctl.log(f"Round {state['round']}: using Gumdrops (hotbar slot {slot_key})" + (" for the goo" if goo else ""), "info")
            drops["t"], drops["left"], drops["n"] = time.time(), max(0, drops["left"] - 1), drops["n"] + 1
            win.tap(str(slot_key))
            if goo:
                drops["vain"] = drops["vain"] + 1 if drops["goo"] == goo[0] else 0
                drops["goo"] = goo[0]
                if drops["vain"] >= 25 and not state.get("drops_told"):
                    state["drops_told"] = True
                    ctl.log(f"The goo isn't going up. Are your Gumdrops really in hotbar slot {slot_key}, and do you have any left?", "warn")
        hunt, mown = state.get("hunt"), []  # mown: (time, the Cogmower goal as it was)
        hunting = bool(hunt) and hunt.at == field and mowers.goal(todo, state["round"]) is not None
        looks, grown = [], []  # sprinkler sights, and (time, how much of the quest is done)

        def watch():
            """Called all the time while walking: the round's panel gone (three looks in a row) or back on the hive
            pad = stop right away. The pad needs only one look: after dying the pattern walks off it within a second,
            and it once took 30 s to notice (2026-12-15)."""
            nonlocal todo
            sample()
            if time.time() - seen["t"] < 0.1:  # (two looks have to agree: off to the next field 0.2 s after a goal is done)
                return
            seen["t"] = time.time()
            for _ in range(len(news)):  # (what came in while checking waits for the next look)
                check(*news.pop(0))
            img = g.shot(*_panel_box(g))
            seen["gone"] = 0 if panel_up(img) else seen["gone"] + 1
            if seen["gone"] >= 5:
                raise _Enough("round over")
            if not seen["gone"]:
                glance(img)
                gumdrops()
            left = last["left"] - (time.time() - last["t"])
            if state["give_up"]:
                raise _Enough("this round can't be won any more: ending the challenge for its rewards now")
            if state["hopeless"] and left < 80 and (state["try_drives"] and can_enhance(ctl, state) or plan.next_drive(state, state["cogs"])):
                raise _Enough("can't finish this round: cogs and drives while the challenge is still on")
            if field == "hive":
                old = [d for t, d in grown if t <= time.time() - 45]
                if old and time.time() - seen["start"] > 45 and grown[-1][1] - old[-1] < 0.01:
                    state["not_at_hive"] = True
                    raise _Enough("no Mechsquitos came to the hive in 45 s: back to a field")
                return  # no sprinkler, no tool, and being on the pad is fine here
            if time.time() - seen["look"] > 1:  # its sprinkler gone for long = out of the field (fell off an edge)
                seen["look"] = time.time()
                looks.append(sprinkler_near(g))
                if hunting and hunt.at == field:
                    kills = [(t, o["done"]) for t, o in mown]
                    grew = max((b[0] for a, b in zip(kills, kills[1:]) if b[1] > a[1]), default=0)
                    hunt.slow = bool(hunt.came) and time.time() - max(hunt.came, grew) > mowers.SLOW
                    if hunt.nobody(grew):
                        hunt.empty()
                        raise _Enough(f"no Cogmowers (left) in {field}")
                    return  # (chasing them it's away from the sprinkler)
                still = [d for t, d in grown if t <= time.time() - PARK]
                if still and time.time() - seen["start"] > PARK and left > 30 and grown[-1][1] - still[-1] < 0.004:
                    later = park(todo, field)
                    step = next_step(later, state, ctl, field)
                    if step not in (field, "convert", "hive"):
                        todo = later
                        raise _Enough(f"nothing counted in {field} for {PARK} s: {step} first")
                # Any sign will do: the sprinkler in sight, or the quest going up (things in front hid the sprinkler in
                # Spider and Strawberry while it grew). None for SURE seconds: stop and look from above
                old = [d for t, d in grown if t <= time.time() - SURE]
                if sum(looks[-12:]) >= 2:
                    seen["sure"] = time.time()
                    ctl.where(f"In {field} (your sprinkler is in sight)")
                elif old and grown[-1][1] - old[-1] >= 0.004:
                    seen["sure"] = time.time()
                    ctl.where(f"In {field} (the quest is going up)")
                elif time.time() - seen["sure"] > SURE and next_step(todo, state, ctl, field) != "convert":
                    # (not while collecting to convert: those bars only move at the hive, and going back loses the pollen)
                    doubt.append(field)
                    raise _Enough(f"no sign of {field} for {SURE} s: looking where I am")
            if "mouse" in win.held and time.time() - seen["swing"] > 4:  # the tool keeps swinging even if a hold got lost
                seen["swing"] = time.time()
                win.mouse_button(False)
                win.mouse_button(True)
            if g.on_pad():
                seen["died"] = True
                raise _Enough("back at the hive: going again")
        slot = {} if field == "hive" else dict(field=field, pattern="Zigzag", ops=zigzag(field), size="M", width=1, untilBag=90, maxMinutes=5,
                    cameraTurns=0, sprinkler="Lower" if field in START_BACK else "Center",
                    sprinklerDist=START_BACK.get(field, 0), drift=True,
                    shiftLock=field not in FREE_LOOK)  # (owner, 2026-12-15) it also keeps the mouse off the buff icons, which took the clicks
        if field == "Pine Tree" and g.field_model() and not hunting:
            # Its own edges keep it in there, and leaving is noticed and walked back (the field model only knows Pine
            # Tree). The zigzag crept out to Pumpkin: trees stop its steps to the left, nothing those to the right
            # (owner, 2026-12-15).
            slot = {k: v for k, v in slot.items() if k != "ops"} | {"pattern": "Zephyr"}
        mechs.SIDE = mechs.LOCK_SIDE if slot.get("shiftLock", True) else 0.0  # (the camera stands beside you only with it on)
        real = g.ctl
        g.ctl = _Ctl(ctl, slot, None)
        g.bag_sample = watch
        threading.Thread(target=reader, daemon=True).start()
        if field != "hive":
            size = field_room(field)
            if hunting:
                hunt.farm = any(o.get("done", 0) < 1 and o["kind"] in ("pollen", "goo", "honey") and
                                (o["field"] == field if o["field"] else fields.worth(field, o["colour"], state["hive"]) > 0.15) for o in todo)
                ctl.log(f"Round {state['round']}: Cogmowers in {field}" + (", and pollen for the quest: farming round them" if hunt.farm else ""), "info")
            g.lookout = Lookout(g, ctl, state["hive"], size, ctl.cfg("rbc.dodge", True), seek.load(ctl.log), hunt if hunting else None).start()
        try:
            with spent(g, "collecting"):
                why = patrol(g) if field == "hive" else g.gather("rbc")
            ctl.log(f"Round {state['round']}: {why}", "info")
            loaded = next_step(todo, state, ctl, field) == "convert"  # bag full before the target: on foot, not by reset
        except (_Enough, Lost) as e:
            ctl.log(f"Round {state['round']}: {e}", "info")
            if isinstance(e, Lost):  # certainly the wrong place: from the hive again
                g.at, at = None, None
        finally:
            reading.clear()
            if g.__dict__.get("lookout"):
                g.lookout.stop()
                if g.lookout.said():
                    ctl.log(f"Round {state['round']}: {g.lookout.said()}", "info")
                g.lookout = None
            g.ctl = real
            del g.bag_sample  # back to the Game's own
            died = seen["died"]
            if died:
                g.at = None  # the map still has you in the field
        if doubt and not died:
            here = in_place(g, ctl, field)
            if here is False:
                unsure[field] = unsure.get(field, 0) + 1
            if here is False and unsure[field] < 2:
                ctl.log(f"This isn't {field}: going there again", "warn")
                take_other_way(g, ctl, field)
                g.at, at = None, None
            else:  # right here after all (or the look can't tell): a new sprinkler, which the game refuses outside a field
                state["want"] = state.get("want") or ["nothing"]
        elif not died and at == field and field in fields.FLOWERS and not getattr(g, "at", None) and gathered_here(grown, looks):
            # The look from above couldn't tell, but the quest went up and the sprinkler stood there: this is the field
            g.at, g.place, g.walked, g.known = tuple(chain.PLACES[f"field:{field}"][:2]), f"field:{field}", 99.0, chain.paused(g)
        if [n for n in state.get("want") or () if n != "nothing"]:
            use_items(g, ctl, state["want"], state)
        left = last["left"] - (time.time() - last["t"])
        if state["hopeless"] and (left < 81 or state["give_up"]):
            if state["try_drives"] and can_enhance(ctl, state):  # still in the field, where the game takes them
                use_drives(g, ctl, state, 15)
            if plan.next_drive(state, state["cogs"]):
                buy_drives(g, ctl, state)  # the cogs are gone when the time is up
            if state["give_up"]:
                state["give_up"] = False
                if quit_run(g, ctl):
                    state["quit"] = True
                    return False
    # The time ran out during a reset or a trip: its end screen hides the hive prompt, so no reset works until it's gone
    state["end"] = claim(g, ctl)
    return False


def parse_end(lines):
    """The end screen ("Time's up! Game Over"): {rounds, cogs, score, claim: (x, y)} or None when it isn't one."""
    text = " ".join(t for t, _ in lines)
    claim = next((_mid(b) for t, b in lines if re.search(r"claim", t, re.I)), None)
    if not claim:
        return None
    n = lambda what: next((_num(t.split(":", 1)[1]) for t, _ in lines if re.match(what + r"\w*\s*\w*\s*:", t, re.I)), None)
    return {"rounds": n("rounds"), "cogs": n("total"), "score": n("final"), "claim": claim, "text": text}


def claim(g, ctl, secs=6):
    """The end screen is up: keep a picture of the rewards, claim them. False when there's no end screen."""
    t = time.time()
    while time.time() - t < secs:
        if menu_up(g):
            x0, y0, w, h = _menu_box(g)
            e = parse_end(_lines(g.shot(x0, y0, w, h)))
            if e:
                _keep(g, "rewards")
                ctl.log(f"Robo Bear Challenge over: {e['rounds']} rounds, {e['cogs']} cogs, score {e['score']:,}. "
                        "Claiming the rewards" if e["score"] else "Claiming the challenge's rewards", "ok")
                _click(g, ctl, (x0 + e["claim"][0], y0 + e["claim"][1]), 1)
                return e
        ctl.sleep(0.4)
    return False


NO_END = 10 ** 6  # the stop round when the challenge isn't ended early


def quit_run(g, ctl):
    """End the challenge for its rewards: the panel's QUIT (it only shows during a round), then Yes."""
    p = read_panel(g)
    if not p or not p["quit"]:
        return False
    _click(g, ctl, p["quit"], 1)
    _keep(g, "quit")
    for _ in range(6):
        x0, y0, w, h = _menu_box(g)
        if claim(g, ctl, 1):
            return True
        yes = next((b for t, b in _lines(g.shot(x0, y0, w, h)) if t.strip(" .!").lower() in ("yes", "quit", "confirm")), None)
        if yes:
            _click(g, ctl, (x0 + _mid(yes)[0], y0 + _mid(yes)[1]), 1)
        ctl.sleep(0.5)
    return False


def _rows_now(g):
    """[(title, count, middle y on screen)] of the rows on the open Inventory's current page."""
    from . import ocr, scan
    top = g.offset() + 140
    img = g.shot(0, top, scan.PANEL_W, g.h - 120 - top)
    out = []
    for y0, y1 in scan._rows(img):
        if y1 - y0 < 60 or y0 < 2 or y1 > img.shape[0] - 2:
            continue  # cut off at an edge
        lines = ocr.read(img[y0:y1, 96:scan.PANEL_W], scale=1.5)
        if lines:
            out.append((min(lines, key=lambda l: l[1][1])[0].strip(), scan._count(img[max(y0, y1 - 45):y1, 0:96]),
                        top + (y0 + y1) // 2))
    return out


def _open_inventory(g, ctl):
    from . import scan, vision as V
    g.focus()
    g.open_menu("Inventory")
    if g.open_tab() != V.MENU_TABS.index("Inventory"):
        return None  # never scroll with no menu open: the wheel zooms the camera
    top, bottom = g.offset() + 140, g.h - 120
    scan.to_top(g, ctl, top, bottom)
    scan.list_view(g, ctl)
    return top, bottom


def cogs_owned(g, ctl):
    """Your Cogs, right before talking to Robo Bear (owner, 2026-12-15). They're the Inventory's first row, so only
    the top of the list is looked at: no Cog there = none."""
    ctl.status("Checking your Cogs")
    n = 0
    try:
        if _open_inventory(g, ctl):
            n = next((c or 0 for t, c, _ in _rows_now(g) if re.fullmatch(r"cogs?", t.strip(" .").lower())), 0)
    finally:
        g.close_menus()
    ctl.log(f"You have {n} Cogs" + (f": enough for {n // DRIVE_COGS} drive{'s' * (n >= 2 * DRIVE_COGS)}" if n >= DRIVE_COGS else ""), "info")
    return n


_AFTER_DRIVES = re.compile(r"\b(vial|balloon|wax|turpentine|planter|egg|jelly)\b", re.I)  # what comes below them


def _to_drives(g, ctl, box):
    """With the Inventory open at its top: jump to where the drives are and return the rows of them on screen
    ([] = you have none: the list went on to the vials below them)."""
    from . import scan
    moved = max(0, (int(tasks.last("rbc_drives_at")) or _drives_guess()) - 6)
    if moved:
        scan.scroll(g, -moved, *box)
        ctl.sleep(0.45)
    prev = None
    for _ in range(45):
        page = _rows_now(g)
        rows = _drive_rows(page)
        if rows:
            if rows[-1][2] > box[1] - 130:  # the group may go on below the edge: show the rest too
                scan.scroll(g, -3, *box)
                moved += 3
                ctl.sleep(0.4)
                rows = _drive_rows(_rows_now(g)) or rows
            tasks.mark("rbc_drives_at", moved)
            return rows
        titles = [t for t, _, _ in page]
        if titles == prev or any(_AFTER_DRIVES.search(t) for t in titles) and not any("bear" in t.lower() for t in titles[-1:]):
            return []
        prev = titles
        scan.scroll(g, -3, *box)
        moved += 3
        ctl.sleep(0.4)
    return []


def _drives_guess():
    """Where the drives should be, in scroll notches: right after the Gingerbread Bears (owner's Inventory), counted
    in the last Player Snapshot's item list (90 px a row, 100 px a notch). 0 = no idea, start at the top."""
    import json
    from . import scan
    try:
        items = list(json.loads(scan.account_file().read_text(encoding="utf-8"))["items"])
    except (OSError, ValueError, KeyError):
        return 0
    at = max((i for i, n in enumerate(items) if n in ("Moon Charm", "Gingerbread Bear", "Aged Gingerbread Bear")), default=0)
    return max(0, int(at * 0.9) - 5)


def _drive_rows(rows):
    """[(colour, how many, y)] of the drives among Inventory rows."""
    out = []
    for t, n, y in rows:
        m = re.match(r"(red|white|blue|glitched)\s*drive$", t.strip(" ."), re.I)
        if m:
            out.append((m.group(1).title(), n or 1, y))
    return out



def _drag_drives(g, ctl, rows, secs, used):
    """Drag the drives among these open Inventory rows onto the game, one colour after the other; counts what was taken
    into used. Returns the rows of these colours still there."""
    t0, stuck, mine = time.time(), set(), {r[0] for r in rows}
    while time.time() - t0 < secs:
        todo = [r for r in rows if r[0] not in stuck]
        if not todo:
            break
        from . import scan
        colour, n, y = todo[0]
        scan.drag_item(g, ctl, y, g.w // 2, g.h // 2)
        ctl.sleep(0.6)
        rows = [r for r in _drive_rows(_rows_now(g)) if r[0] in mine]  # never a drive that wasn't asked for
        left = next((k for c, k, _ in rows if c == colour), 0)
        if left < n:
            used[colour] = used.get(colour, 0) + n - left
        stuck.add(colour)  # one of a colour at a time: the next one needs a reset first (owner)
    return rows


def _wanted_drives(ctl, state, rows):
    """Only the drives your materials ask for in this round."""
    due = plan.drives_due(ctl.cfg("rbc.materials", []), state)
    return [r for r in rows if r[0] in due]


def _drives_done(ctl, state, rows, used):
    for c, n in used.items():
        state["drives_used"][c] = state["drives_used"].get(c, 0) + n
    state["try_drives"] = bool(_wanted_drives(ctl, state, rows))  # some left: after the next reset again
    if used:
        state["drive_misses"] = 0
        ctl.log("Drives used: " + ", ".join(f"{n} {c} Drive{'s' * (n != 1)}" for c, n in used.items()), "ok")
    elif rows:
        state["drive_misses"] += 1
        ctl.log("The game didn't take the drives this time", "info")


def use_drives(g, ctl, state, secs=60):
    """Enhance the Digital Bee with the drives you own ("The Drive upgraded Digital Bee's Attack", seen 2026-12-15).
    The game only does that while the Digital Bee is active in a challenge, and it was only seen to work standing in a
    field. Used at the end of a challenge; at a round's start see drives_on_the_way."""
    ctl.status("Using your drives on the Digital Bee")
    used, rows = {}, []
    try:
        box = _open_inventory(g, ctl)
        rows = _drag_drives(g, ctl, _wanted_drives(ctl, state, _to_drives(g, ctl, box)), secs, used) if box else []
        if used:
            state["drive_life"] = g.lives
        if rows and not used:
            _keep(g, "drive_no")
    finally:
        g.close_menus()
    _drives_done(ctl, state, rows, used)


def drives_on_the_way(g, ctl, state, field):
    """Go to the field and, at the same time, look through the Inventory for drives (owner, 2026-12-15): the route only
    needs the keys, the Inventory only the mouse. Drives are tried on the way, and once more right after landing for
    the ones the game doesn't take in the air. The Inventory opens when the route starts, not before: goto_field
    closes menus first."""
    used, found, errors = {}, {"rows": []}, []

    def look():
        try:
            box = _open_inventory(g, ctl)
            if box:
                found["rows"] = _wanted_drives(ctl, state, _to_drives(g, ctl, box))
                if found["rows"]:
                    ctl.log("Drives in your Inventory: " + ", ".join(f"{n} {c}" for c, n, _ in found["rows"]), "info")
                    found["rows"] = _drag_drives(g, ctl, found["rows"], 6, used)
        except Exception as e:  # (a stop also stops the walk)
            errors.append(e)
    helper = threading.Thread(target=look, daemon=True)
    walk = g.run_path

    def run_path(*a, **k):
        if not helper.is_alive() and helper.ident is None:
            helper.start()
        return walk(*a, **k)
    g.run_path = run_path
    try:
        g.goto_field(field)
    finally:
        del g.run_path
        if helper.ident is not None:
            helper.join(12)
            again = [r for r in found["rows"] if r[0] not in used]  # one of a colour per reset
            if again and not errors:
                _drag_drives(g, ctl, again, 6, used)
                if found["rows"] and not used:
                    _keep(g, "drive_no")
            g.close_menus()
    if used:
        state["drive_life"] = g.lives
    _drives_done(ctl, state, found["rows"], used)


def can_enhance(ctl, state):
    """Your materials say to use a drive now, the Digital Bee is active (or you switched that check off), and the game
    didn't refuse them three rounds in a row."""
    return bool(plan.drives_due(ctl.cfg("rbc.materials", []), state) and state["drive_misses"] < 3
                and (tasks.last("rbc_digital") or not ctl.cfg("rbc.drivesOnlyDigital", True)))


def finish_round(g, ctl, quest, state):
    """play() plus its bookkeeping. True = won; else state["why"] says what happened."""
    pace.in_round(g, True)
    won = play(g, ctl, quest, state)
    pace.in_round(g, False)
    if not won:
        _keep(g, "lost")
        state["why"] = f"round {state['round']} " + ("couldn't be won any more" if state.get("quit") else "ran out of time")
        state["best"] = max(state["best"], (state.get("end") or {}).get("rounds") or 0)  # also what was done before
        return False
    state["best"] = max(state["best"], state["round"])
    state["hopeless"] = False  # won after all: drives bought before the next round leave the reserved cogs alone
    state["cogs"] += (state.get("quest") or {}).get("reward", 0)
    _keep(g, f"r{state['round']:02d}_won")
    ctl.log(f"Robo Bear Challenge: round {state['round']} done", "ok")
    return True


BONUS = 30  # cogs a round may bring on top of its quest's reward: for being quick, and from upgrades


def _reserve(ctl, state, stop_round):
    if ctl.cfg("rbc.upgradeMode", "pick") != "pick":
        return state["reserve"]
    return 0 if state["round"] >= stop_round else int(ctl.cfg("rbc.cogsForUpgrades", 15) or 0)


def pack(g, ctl, clock):
    """How much of the bag gets converted at the hive. While a round's clock runs: only a good half, and not to the end."""
    g.convert_from, g.convert_to, g.convert_most = (50, 15, 60) if clock else (2, 1, 90)


def run(g, ctl, passes=0):
    """See _run. Counts where the time goes."""
    from .ledger import Ledger
    g.ledger = Ledger()
    pack(g, ctl, False)
    try:
        return _run(g, ctl, passes)
    finally:
        ctl.log("Where the time went: " + g.ledger.text(), "info")
        g.ledger, g.convert_from, g.convert_to, g.convert_most = None, 0, 0, 300


def _run(g, ctl, passes=0):
    """Play the Robo Bear Challenge up to the stop round (rbc.stopRound, when rbc.endAtRound is on), then quit for the rewards. passes: how many
    Robo Passes it may spend; a challenge that's already open is carried on without one. Returns {ok, msg}."""
    ends = bool(ctl.cfg("rbc.endAtRound", True))  # off: on and on, until a round is lost
    stop_round = max(1, int(ctl.cfg("rbc.stopRound", 9) or 9)) if ends else NO_END
    from . import optimize
    hive = optimize.hive_type(ctl).get("type")  # your Settings choice, or what your snapshot's bees say
    hive = hive if hive in HOME_FIELD else "Blue"
    used, best, why = 0, 0, ""
    drives = plan.drives_to_buy(ctl.cfg("rbc.drives", {})) if ctl.cfg("rbc.buyDrives", False) else ()
    state = {"hive": hive, "round": 0, "bees": [], "stop_round": stop_round, "keep_cogs": 0, "used_round": {}, "missing": set(), "drives_used": {}, "sold_out": set(), "cogs": 0, "bought": [], "best": 0, "why": "", "reserve": 0, "locked": "", "used_at": {}, "owned": {}, "drive_misses": 0, "goo": bool(ctl.cfg("rbc.gooQuests", True)) and gumdrop_slot(ctl) > 0,
             "give_up": False, "joined": False,  # joined: a challenge from before, upgrades unknown
             "try_drives": False,  # drives are known to be left
             "hopeless": False, "drives": drives, "save": bool(drives)}
    first = True
    while True:
        try:
            if (first or menu_up(g)) and claim(g, ctl, 0.5):  # an old challenge's end screen still waiting
                ctl.sleep(1)
            keep_amulet(g, ctl)
            running = read_panel(g) if first and not menu_up(g) else None  # a round is on right now: straight into it
            if not running and not menu_up(g):  # between rounds: no clock running
                # Before every round, and never in one: its clock doesn't wait for a menu (owner, 2027-01-01)
                if state["round"] < stop_round and g.__dict__.get("speed_fails", 0) < 2:
                    pace.check(g, ctl, learn=bool(state["round"]) and not state["joined"])
                if state["drives"]:  # (only the drive shop needs to know: the menu shows them anyway)
                    # Looking takes some seconds: only when there can be enough for a drive (the bonus for a quick round
                    # isn't in what's known). None right after a challenge: its cogs are gone with it
                    known = state["cogs"] if state["round"] else 0 if g.__dict__.pop("no_cogs", False) else None
                    if known is None or state["round"] >= stop_round or plan.next_drive(state, known + BONUS - _reserve(ctl, state, stop_round)):
                        state["cogs"] = cogs_owned(g, ctl)
                if state["drives"] and ctl.cfg("rbc.upgradeMode", "pick") == "pick":  # cogs for your upgrades stay, until the last round
                    state["reserve"] = _reserve(ctl, state, stop_round)
                if plan.next_drive(state, state["cogs"] - state["reserve"]):
                    with spent(g, "drive shop"):
                        buy_drives(g, ctl, state)
            first = False
            if running:
                state["round"], state["cogs"] = running["round"] or 0, running["cogs"] or 0
                ctl.log(f"Round {state['round']} is already running: joining in", "info")
                state["joined"] = True
                if not finish_round(g, ctl, [], state):
                    why, best = state["why"], max(best, state["best"])
                    break
                best = max(best, state["best"])
                continue
            opened = read_menu(g) if menu_up(g) else None  # a round's menu is already open: carry on from it
            if not opened and state["round"]:
                ctl.log(f"Going back to Robo Bear for round {state['round'] + 1}", "info")
            if not opened:
                with spent(g, "going to Robo Bear"):
                    there = go_robo(g, ctl)
                if not there:
                    raise Over("couldn't get to Robo Bear")
            with spent(g, "menus"):
                m, paid = (opened, False) if opened else open_round(g, ctl, used < passes)
            if paid:
                used += 1
                ctl.spent = getattr(ctl, "spent", 0) + 1  # still known when a disconnect cuts this run short
                state.update(round=0, bees=[], reserve=0, locked="", owned={}, sold_out=set())
                tasks.mark("rbc_digital", 0)
                pace.new_challenge(g, state["joined"])
                state["joined"] = False
            elif not state["round"]:
                state["joined"] = True
            with spent(g, "menus"):
                quest = prepare(g, ctl, m, state)
            pace.in_round(g, True)
            if state["round"] > stop_round:
                ctl.log(f"Round {stop_round} is done: quitting the challenge for its rewards", "info")
                for _ in range(8):  # the last chance this challenge: all that are left, one of each colour per reset
                    left = read_panel(g) if state["try_drives"] and can_enhance(ctl, state) else None
                    if not left or (left["left"] or 0) < 60:
                        break
                    try:
                        g.reset()
                        drives_on_the_way(g, ctl, state, reachable(HOME_FIELD[hive], ctl))
                    except Exception as e:
                        if type(e).__name__ in _STOPS:
                            raise
                        ctl.log(f"Couldn't use the last drives: {e}", "warn")
                        break  # still quit for the rewards
                for n in range(4):  # a missed click mustn't leave the challenge running
                    if quit_run(g, ctl):
                        why = "quit for the rewards"
                        break
                    ctl.sleep(1.5)
                else:
                    why = "couldn't press Quit: finish it by hand"
                break
            ok = finish_round(g, ctl, quest, state)
            best = max(best, state["best"])
            if not ok:
                why = state["why"]
                break
        except Over as e:
            why = str(e)
            break
    pace.new_challenge(g, state["joined"])
    g.no_cogs = why.startswith(("quit", "round"))
    claim(g, ctl, 1)  # an end screen left open hides the hive prompt from everything that comes next
    ctl.sleep(1)
    keep_amulet(g, ctl)  # a new Cog Amulet can be waiting after the rewards
    if state["bought"]:
        why += "; bought " + ", ".join(f"{state['bought'].count(d)} {d}" for d in dict.fromkeys(state["bought"])) + " Drives"
    msg = f"Robo Bear Challenge: {f'finished round {best}' if best else 'no round finished'} ({why}); {used} Robo Pass{'es' * (used != 1)} used"
    ctl.log(msg, "ok" if best else "warn")
    return {"ok": best > 0, "msg": msg, "round": best, "passes": used}


def keep_amulet(g, ctl):
    """The keep or replace question for a new Cog Amulet: always the old one here (owner, 2026-12-15)."""
    from . import misc
    c = misc._find_choice(g)
    if c:
        _keep(g, "amulet")
        g.click_at(*c["keep"])
        ctl.log(f"Amulet question ({c['name']}): kept the old one", "info")
        ctl.sleep(0.8)
    return bool(c)


# The drive shop on top of the block behind Robo Bear: the flight to him lands level with it, one hop to the left.
TO_DRIVES = TO_ROBO.rsplit("\n", 1)[0] + "\ndown a\njump 0.1\ngo 6\nup a\nwait 0.6"
DRIVE_COGS = 50  # each, plus honey (Red 72.25M, White 42.25M, Blue 81M for the owner, 2026-12-13)
DRIVES_ALL = ("Red", "White", "Blue", "Glitched")


def _shop_item(g, half=110):
    """(the item's name, the button's text, the button's middle) in the open shop. half: how far left and right of the
    middle the button is read (a long price needs more)."""
    from .shop import spots
    x, y, top = spots(g)
    name = " ".join(t for t, _ in _lines(g.shot(g.w - 222, top + 6, 208, 44)))  # the title only: the chat can overlap
    button = " ".join(t for t, _ in _lines(g.shot(x + 30 - half, y - 31, 2 * half, 60)))
    return name, button, (x, y - 2)


def _until(ctl, ok, most):
    """Wait until ok(), at most so many seconds."""
    t0 = time.time()
    while time.time() - t0 < most and not ok():
        ctl.sleep(0.1)


def buy_drives(g, ctl, state):
    """Spend the cogs on drives, taking turns between the chosen colours, until they can't be afforded."""
    k = g.h / 1009
    ctl.status("Robo Bear Challenge · going to the drive shop")
    if not go_shop(g, ctl):
        ctl.log("Couldn't get to the drive shop", "warn")
        state["cogs"] = 0  # not again this round
        return
    g.tap("e")
    _until(ctl, lambda: re.search(r"drive|bee|egg", _shop_item(g)[0], re.I), 1.5)
    try:
        cogs = state["cogs"] - (0 if state["hopeless"] else state["reserve"])
        for _ in range(60):
            colour = plan.next_drive(state, cogs)
            if not colour:
                break
            blank, name = 0, ""
            for _ in range(12):
                name, button, at = _shop_item(g)
                if colour.lower() in name.lower():
                    break
                if not re.search(r"drive|bee|egg", name, re.I) and blank < 3:
                    blank += 1  # not readable right now (a bubble or bee in front): look again, don't skip it
                    ctl.sleep(0.6)
                    continue
                blank = 0
                g.click_at(g.w // 2 + int(112 * k), int(824 * k), stay=True)  # next item
                old = name
                _until(ctl, lambda: not plan.same(_shop_item(g)[0], old), 0.8)
            _keep(g, f"shop_{colour}")
            if colour.lower() not in name.lower() or "drive" not in name.lower():
                ctl.log(f"Couldn't find the {colour} Drive in the shop (saw {name!r})", "warn")
                state["sold_out"].add(colour)
                continue
            if "afford" in button.lower() or not button.strip():  # red button; else it sells it
                ctl.log(f"{colour} Drive: the button says {button!r}: not trying it again this challenge", "info")
                state["sold_out"].add(colour)  # (honey, or a missing amulet: more cogs won't change that)
                continue
            g.click_at(*at)
            ctl.sleep(1)
            _keep(g, f"bought_{colour}")
            cogs -= plan.DRIVE_COST[colour]
            state["bought"].append(colour)
            state["try_drives"] = True
            ctl.log(f"Bought a {colour} Drive for {plan.DRIVE_COST[colour]} cogs", "ok")
    finally:
        g.leave_shop()
        state["cogs"] = 0  # read again in the next menu


def run_all(g, ctl):
    """The Play button and the automatic runs: challenge after challenge until the allowed passes (rbc.passes) are
    used, stopping at the first one that went wrong."""
    left, done = max(0, int(ctl.cfg("rbc.passes", 1) or 0)), []
    lk = getattr(getattr(ctl, "app", None), "link", None)
    if lk:  # for an alt that follows: from now on our field is the one the challenge needs next
        lk.mine["field"], lk.robo = None, True
    try:
        while True:
            r = run(g, ctl, min(1, left))
            done.append(r)
            left -= r["passes"]
            if left <= 0 or not r["ok"] or not r["passes"] and len(done) > 1:
                return {"ok": any(d["ok"] for d in done), "msg": done[-1]["msg"] if len(done) == 1 else
                        f"{len(done)} challenges; the last: {done[-1]['msg']}"}
    finally:
        if lk:
            lk.robo, lk.mine["field"] = False, None  # (an alt that follows went to the challenge's last field)
            lk.say("home")


# The glider opens this long after the cannon fires. Hive Mind measured 0.58 s (falls into the gap beside the ledge) and
# 0.9 s (hits the building's front) as wrong, so every try stays well between them. A miss is retried with another one.
GLIDER_AT = 0.66
RETRY_STEP = (0, 0.04, -0.03, 0.08, 0.02)
last_way = {}  # how the last trip went, for the path test


def way(text, delay):
    """A route with its glider opened after `delay` seconds."""
    assert "\nwait 0.66\n" in text
    return text.replace("\nwait 0.66\n", f"\nwait {min(0.82, max(0.62, delay)):.3f}\n", 1)


def _at_shop(g):
    return g.e_key() and "shop" in g.prompt_text().lower()


def _find_shop(g, ctl):
    """The small search around the landing spot for the shop's prompt."""
    for key, n in (("a", 3), ("w", 3), ("a", 3), ("s", 3), ("d", 4)):
        for _ in range(n):
            if _at_shop(g):
                return True
            g.run_path(f"w 1 {key}", glide=False)
    return _at_shop(g)


SPOTS = {"Robo Bear": "giver:roboBear", "Drive Shop": "shop:Robo Bear's Shop"}  # their names on the map


def arrive(g, place):
    from . import chain
    chain.arrive(g, place)


# % of the backpack. In a round it only holds a tenth to half of what it does between rounds (the challenge's debuff, wiki): what
# looks like little then fills it at the start of the next round.
BETWEEN = 8


def back_to_cannon(g, ctl, route):
    """On foot from the field you're in to the red cannon, which every way to Robo Bear starts with. False: reset."""
    from . import chain
    from .game import TO_HIVE

    def at_hive():
        g.at_home, g.yaw = False, 0
        if g.tilted:
            g.tap("pgdn", g.tilted)
            g.tilted = 0
        return True
    if route.startswith("cannon") and chain.on(g) and getattr(g, "at_home", False):
        return at_hive()  # already by the hives (converted there, or died)
    if not (route.startswith("cannon") and chain.on(g)):
        return False
    if g.on_pad() and g.died_home():
        return at_hive()  # on your hive pad already
    if not getattr(g, "at", None):
        return False
    if quick_reset(ctl) and (g.backpack() or 0) >= BETWEEN:
        return False  # a reset empties it, off the clock
    if (g.backpack() or 0) >= chain.FULL:
        return empty_on_foot(g, ctl) and at_hive()
    ctl.where("Walking back to the red cannon")
    field = chain.in_field(g.at, g.place)
    g.patience = 0 if quick_reset(ctl) else 40  # no clock runs between rounds
    try:
        if chain.way(g.at, chain.CANNON, g.speed(), g.place, chain.flies(g)):
            return chain.to_cannon(g, route)
        if field in TO_HIVE and g.walk_home(field, may_reset=False):  # Coconut and Pepper: home by their own way
            return at_hive()
        return False
    finally:
        g.patience = 0


def _go(g, ctl, what, route, arrived, tries, fresh=False):
    """From anywhere on the map: walk to the cannon, or reset (that puts you on your hive pad), take the way, and only
    call it done once the game's own prompt says you're there. A miss (other players, lag, a bee in the way) is reset and
    taken again. True when there."""
    base = float(ctl.cfg("paths.gliderAt", GLIDER_AT) or GLIDER_AT)
    own = plan.own_path(what)  # settings/paths/<what>.txt replaces the built-in way
    looked = False
    for n in range(tries):
        delay = base + RETRY_STEP[n % len(RETRY_STEP)]
        ctl.status(f"Going to {what} (try {n + 1})")
        t0 = time.time()
        try:
            if n or fresh or not back_to_cannon(g, ctl, own or route):
                g.reset()
            g.run_path(own or way(route, delay), glide=False)  # only the cannon flight glides
            if arrived(g, ctl):
                last_way.update(tries=n + 1, delay=delay, secs=time.time() - t0)
                arrive(g, SPOTS[what])
                ctl.where(f"At {what} (its prompt is showing)")
                return True
            ctl.log(f"{what}: its prompt didn't show (try {n + 1} of {tries})", "warn")
            g.save_miss(what)
        except Exception as e:  # no clock runs between rounds: one bad walk mustn't end a paid challenge
            if type(e).__name__ in _STOPS:
                raise
            ctl.log(f"Couldn't get to {what}: {e} (try {n + 1} of {tries})", "warn")
            if type(e).__name__ == "ResetFailed" and not looked:  # no hive prompt after 5 respawns: no hive claimed?
                looked = True
                from . import reconnect
                try:
                    reconnect.claim_hive(g, ctl)
                except Exception as e2:
                    if type(e2).__name__ in _STOPS:
                        raise
                    ctl.log(f"Couldn't look for your hive: {e2}", "warn")
    last_way.update(tries=tries, delay=None, secs=0)
    return False


def _at_robo(g):
    return g.e_key() and "robo" in g.prompt_text().lower()


def go_robo(g, ctl, tries=5, fresh=False):
    """To Robo Bear from anywhere. Already beside him: stay, unless fresh (the path test wants the whole way)."""
    if not fresh and (_at_robo(g) or _down_from_shop(g)):
        arrive(g, SPOTS["Robo Bear"])
        ctl.where("At Robo Bear (his prompt is showing)")
        return True
    return _go(g, ctl, "Robo Bear", TO_ROBO, _find_pad, tries, fresh)


def _down_from_shop(g):
    """The drive shop is on the block right behind Robo Bear: step off it towards him, looking for his prompt."""
    from . import chain
    if not (chain.on(g) and getattr(g, "at", None) and g.place == SPOTS["Drive Shop"]):
        return False
    for key, n in (("s", 7), ("d", 4), ("a", 9), ("w", 3)):
        for _ in range(n):
            if _at_robo(g):
                return True
            g.run_path(f"w 1 {key}", glide=False)
    return _at_robo(g)


def go_shop(g, ctl, tries=5, fresh=False):
    return _go(g, ctl, "Drive Shop", TO_DRIVES, _find_shop, tries, fresh)


def _find_pad(g, ctl):
    """From the ledge left onto the pad, looking for Robo Bear's prompt at every step; then around it. Walking only
    (owner, 2026-12-15: no glider here): jumping at every step opened the glider and flew over the pad. One single
    jump if the walk missed: landing a little short leaves you against the platform's edge."""
    for key, n in (("a", 13), ("jump", 1), ("a", 8), ("w", 2), ("d", 10), ("s", 3), ("a", 8)):
        for _ in range(n):
            if _at_robo(g):
                return True
            if key == "jump":
                g.run_path("down a\njump 0.1\ngo 2\nup a\nwait 0.8")  # lands again before anything else
            else:
                g.run_path(f"w 1 {key}", glide=False)
    return _at_robo(g)


if __name__ == "__main__":  # choices, without the game
    o = objective("Collect 60,000 Red Pollen.")
    assert (o["kind"], o["amount"], o["colour"]) == ("pollen", 60000, "Red"), o
    assert start_choice([("Start Round 2 of Robo Bear's Challenge.", (1, 2)), ("Cancel", (1, 3))])[0] == "continue"
    print("ok")
