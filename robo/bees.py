"""Which bee to take first in the challenge: an order for each hive colour, which the Bee priority tab can change.

Digital, Vicious, then the bees that make Focus, then your colour's main bees, support, and the honey bees last is what the
guides agree on (read 2026-12-30). Blue follows the numbered chart of cixgaming.com's blue hive guide (after PineCheese and
Myshic). Red follows outputlag.com: Precise and Spicy early, Vector only late. No guide gives an order for white: it's the
general order with the bees that the Robo Guide calls the core of its white hive (Precise, Spicy, Vector) moved up."""

_LAST = ("Puppy", "Baby", "Honey", "Diamond", "Festive", "Gummy")
ORDER = {
    "Blue": ("Digital", "Vicious", "Tadpole", "Music", "Commander", "Precise", "Basic", "Bear", "Windy", "Bubble", "Looker",
             "Rage", "Ninja", "Fuzzy", "Tabby", "Shocked", "Cool", "Bucko", "Bumble", "Lion", "Demon", "Shy", "Puppy", "Honey",
             "Hasty", "Photon", "Cobalt", "Spicy", "Vector", "Frosty", "Brave", "Riley", "Crimson", "Rad", "Carpenter", "Demo",
             "Bomber", "Exhausted", "Stubborn", "Rascal", "Fire", "Baby", "Diamond", "Festive", "Gummy", "Buoyant"),
    "Red": ("Digital", "Vicious", "Precise", "Music", "Commander", "Looker", "Spicy", "Windy", "Bear", "Basic", "Tabby", "Rage",
            "Ninja", "Photon", "Crimson", "Riley", "Rad", "Demon", "Fire", "Hasty", "Lion", "Shy", "Shocked", "Brave", "Fuzzy",
            "Tadpole", "Carpenter", "Vector", "Cobalt", "Bucko", "Demo", "Bomber", "Rascal", "Cool", "Frosty", "Bumble", "Bubble",
            "Exhausted", "Stubborn", "Buoyant", *_LAST),
    "White": ("Digital", "Vicious", "Precise", "Music", "Commander", "Looker", "Spicy", "Vector", "Windy", "Bear", "Basic",
              "Tabby", "Photon", "Rage", "Ninja", "Shy", "Tadpole", "Fuzzy", "Lion", "Hasty", "Shocked", "Crimson", "Cobalt",
              "Riley", "Bucko", "Carpenter", "Brave", "Demon", "Rad", "Cool", "Demo", "Bomber", "Rascal", "Frosty", "Bumble",
              "Bubble", "Fire", "Exhausted", "Stubborn", "Buoyant", *_LAST),
}


def order(cfg, hive):
    """The order in use for this hive colour: yours, or the recommended one. Always every bee, each once."""
    best = ORDER.get(hive, ORDER["White"])
    mine = [b for b in dict.fromkeys((cfg or {}).get(hive) or ()) if b in best]
    return mine + [b for b in best if b not in mine]


def rank(name, order):
    """Points for being high up: 2 for every place, so a gifted star or a level only decides between two of the same bee."""
    short = name.removesuffix(" Bee")
    return 2 * (len(order) - order.index(short)) if short in order else 0
