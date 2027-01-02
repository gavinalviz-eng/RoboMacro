"""Your choices for the Robo Bear Challenge: which upgrades, materials and drives, and when. Only decisions, nothing
here touches the game, so all of it is tested (tests/)."""
import re
from difflib import SequenceMatcher
from pathlib import Path
from hivemind import HOME

COLOURS = ("White", "Red", "Blue", "Glitched")
DRIVE_COST = {"White": 50, "Red": 50, "Blue": 50, "Glitched": 100}  # cogs; Glitched also takes 5 of each other drive
OWN_PATHS = HOME / "settings" / "paths"

# The upgrades in the challenge, from github.com/Edgar-GIT/ROBO_GUIDE
UPGRADES = {
    "Common": ("Botnet", "Credit", "Defragment", "Homepage", "Iterate", "Overfit: Blue", "Overfit: Red",
               "Overfit: White", "Sharpen"),
    "Rare": ("APM", "Blue Screen", "Commit", "Crypto", "Dynamo", "Equalize", "Expansion", "GPU", "Multithread",
             "Nullify", "Outsource", "RAM", "Router", "Saturate", "SSD: Blue", "SSD: Red", "SSD: White", "Subscribe",
             "Virus", "VPN"),
    "Epic": ("Bandwidth", "Base-15", "beeBay", "Client-Side", "Demarcate", "F5", "Fission", "FOV", "Furnace", "HDD",
             "Inject", "Invert", "Malware", "NFT", "Normalize", "Pop-Up", "Proxy", "Refractor", "Respec: Blue",
             "Respec: Red", "Respec: White", "RGB", "Synchronize", "Torrent", "Trojan", "Virtual Pet", "White Noise"),
    "Legendary": ("Bluetooth", "Bruteforce", "Codec", "Corrupt", "Fluid Simulation", "Optimize", "Overclock",
                  "Pseudo-RNG", "Reboot", "Stack Overflow", "The Cloud", "Wifi"),
}
ALL_UPGRADES = [u for group in UPGRADES.values() for u in group]

DRIVE_ITEMS = tuple(f"{c} Drive" for c in COLOURS)
# Suggestions for the materials box; any other item's name can be typed in.
MATERIALS = DRIVE_ITEMS + (
    "Ant Pass", "Atomic Treat", "Bitterberry", "Black Balloon", "Blue Balloon", "Blue Extract", "Blueberry", "Box-O-Frogs",
    "Cloud Vial", "Coconut", "Comforting Vial", "Enzymes", "Festive Bean", "Field Dice", "Gingerbread Bear", "Glitter",
    "Glue", "Gumdrops", "Honeysuckle", "Invigorating Vial", "Jelly Beans", "Loaded Dice", "Magic Bean",
    "Marshmallow Bee", "Micro-Converter", "Moon Charm", "Motivating Vial", "Neonberry", "Night Bell", "Oil",
    "Pineapple", "Pink Balloon", "Purple Potion", "Red Balloon", "Red Extract", "Refreshing Vial", "Satisfying Vial",
    "Smooth Dice", "Snowflake", "Spirit Petal", "Star Treat", "Stinger", "Strawberry", "Sunflower Seed",
    "Super Smoothie", "Treat", "Tropical Drink", "Whirligig", "White Balloon")
_ENDS_RUN = re.compile(r"\b(egg|jelly|transmuter)\b", re.I)


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def same(a, b, least=0.86):
    """The same name, give or take a misread letter. "Star Treat" isn't "Treat", "SSD: Red" isn't "SSD: Blue"."""
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return False
    if a == b:
        return True
    # short names have to be exact: one letter off can be another item ("Oil", "RAM", "GPU")
    return min(len(a), len(b)) >= 5 and abs(len(a) - len(b)) <= 1 and SequenceMatcher(None, a, b).ratio() >= least


def upgrade_same(seen, want):
    if _norm(seen) == _norm(want):
        return True
    hits = [u for u in ALL_UPGRADES if same(seen, u)]
    return max(hits, key=lambda u: SequenceMatcher(None, _norm(seen), _norm(u)).ratio()) == want if hits else same(seen, want)


def pick_upgrade(offered, cogs, wanted, keep=0):
    """The first upgrade of your list that is offered and affordable, or None."""
    for want in wanted or ():
        for u in offered:
            if u.get("cost") is not None and (cogs or 0) - u["cost"] >= keep and upgrade_same(u["name"], want):
                return u
    return None


# ------------------------------------------------------------------ materials
def parse_rounds(text):
    """"all", "5", "1-4, 7, 9+" -> a test for a round number. ValueError when it can't be understood."""
    text = str(text or "all").strip().lower()
    if text in ("all", "every", "*", ""):
        return lambda r: True
    spans = []
    for part in re.split(r"[,;]\s*|\s+(?=\d)", text):
        part = part.replace(" ", "")
        if not part:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+)|(\+))?", part)
        if not m:
            raise ValueError(f"I can't read the rounds {text!r}. Use for example: all, 5, 1-4, 7, 9+")
        a = int(m[1])
        b = 10 ** 6 if m[3] else int(m[2] or a)
        if b < a or a < 1:
            raise ValueError(f"{part!r} isn't a range of rounds")
        spans.append((a, b))
    return lambda r: any(a <= r <= b for a, b in spans)


def drive_colour(item):
    return next((c for c in COLOURS if _norm(item) == _norm(f"{c} Drive")), None)


def check_material(row):
    """What's wrong with a material row, or None."""
    item = str(row.get("item", "")).strip()
    if not item:
        return "Pick or type an item first."
    if _ENDS_RUN.search(item) and "bean" not in item.lower():
        return f"{item} changes your hive, and that ends the challenge, so the macro won't use it."
    try:
        parse_rounds(row.get("rounds"))
        if int(row.get("amount", 1)) < 1 or int(row.get("every") or 0) < 0:
            raise ValueError("Amount must be 1 or more, and seconds 0 or more.")
    except ValueError as e:
        return str(e) if "invalid literal" not in str(e) else "Amount and seconds must be whole numbers."
    return None


def _rows(materials, rnd):
    return [m for m in materials or () if m.get("on", True) and not check_material(m) and parse_rounds(m.get("rounds"))(rnd)]


def materials_due(materials, state, now):
    """Names of the items (not drives) to use at the time `now`. Once per round, or again every "every" seconds."""
    out = []
    for m in _rows(materials, state["round"]):
        name, every = m["item"].strip(), int(m.get("every") or 0)
        if drive_colour(name) or name in out or name in state["missing"]:
            continue
        if not state["used_round"].get(name) or every and now - state["used_at"].get(name, 0) >= every:
            out.append(name)
    return out


def amount(materials, name, rnd):
    return next((int(m.get("amount") or 1) for m in _rows(materials, rnd) if m["item"].strip() == name), 0)


def drives_due(materials, state):
    """Colours of the drives this round should still use on the Digital Bee."""
    want = {}
    for m in _rows(materials, max(1, state["round"])):
        c = drive_colour(m["item"])
        if c:
            want[c] = max(want.get(c, 0), int(m.get("amount") or 1))
    return {c for c, n in want.items() if state["drives_used"].get(c, 0) < n}


def slot_wrong(cfg):
    """What's wrong with the Gumdrops' hotbar slot, or ""."""
    slot = cfg["rbc"].get("gumdropSlot", 0)
    if not slot:
        return "Pick the hotbar slot your Gumdrops are in first, or turn off goo quests. Both are in the Challenge tab." \
            if cfg["rbc"].get("gooQuests", True) else ""
    if cfg["settings"].get("sprinkler") != "None" and str(slot) == str(cfg["settings"].get("sprinklerKey")):
        return f"Your Gumdrops and your sprinkler are both set to hotbar slot {slot}. Change one of them."
    return ""


# ------------------------------------------------------------------ the drive shop
def drives_to_buy(cfg):
    """{"White": {"on": True, "max": 0}, ...} -> {"White": 0, ...} of the ones switched on (0 = no limit)."""
    out = {}
    for c in COLOURS:
        d = (cfg or {}).get(c) or {}
        if d.get("on"):
            out[c] = max(0, int(d.get("max") or 0))
    return out


def next_drive(state, cogs):
    """Which drive to buy now with these cogs, or None. Takes turns: the colour bought least this challenge first."""
    ok = [c for c, most in dict(state["drives"] or {}).items()
          if DRIVE_COST[c] <= cogs and c not in state["sold_out"] and (not most or state["bought"].count(c) < most)]
    return min(ok, key=lambda c: (state["bought"].count(c), COLOURS.index(c))) if ok else None


def own_path(what):
    """Your own way, when settings/paths/Robo Bear.txt or Drive Shop.txt exists and isn't empty."""
    try:
        text = (OWN_PATHS / f"{what}.txt").read_text(encoding="utf-8")
    except OSError:
        return None
    lines = [l.split("#")[0].strip() for l in text.splitlines()]
    return "\n".join(l for l in lines if l) or None
