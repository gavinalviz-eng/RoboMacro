import pytest

from tests import fakes  # noqa: F401  (puts the project on the path)
from robo import plan


def offer(*pairs):
    return [{"name": n, "cost": c, "at": (0, 0)} for n, c in pairs]


def test_upgrades_follow_your_order_and_your_cogs():
    o = offer(("Credit", 5), ("Botnet", 5), ("GPU", 9))
    assert plan.pick_upgrade(o, 20, ["Botnet", "Credit"])["name"] == "Botnet"
    assert plan.pick_upgrade(o, 4, ["Botnet", "Credit"]) is None
    assert plan.pick_upgrade(o, 20, ["Optimize"]) is None
    assert plan.pick_upgrade(o, 20, []) is None
    assert plan.pick_upgrade(o, 12, ["Credit"], keep=10) is None


@pytest.mark.parametrize("seen,want,ok", [
    ("SSD: Red", "SSD: Red", True), ("SSD: Red", "SSD: Blue", False), ("Overfit: Blue", "Overfit: Red", False),
    ("Multithread", "Multithread", True), ("RAM", "RGB", False), ("VPN", "GPU", False), ("Base-15", "Base-15", True),
    ("Refractor", "Refractor", True), ("Router", "Reboot", False), ("Stack Overflov", "Stack Overflow", True)])
def test_misread_names(seen, want, ok):
    assert plan.upgrade_same(seen, want) is ok


def test_every_upgrade_only_matches_itself():
    for a in plan.ALL_UPGRADES:
        assert [b for b in plan.ALL_UPGRADES if plan.upgrade_same(a, b)] == [a]


def test_every_material_only_matches_itself():
    for a in plan.MATERIALS:
        assert [b for b in plan.MATERIALS if plan.same(a, b)] == [a]


@pytest.mark.parametrize("text,yes,no", [("all", (1, 30), ()), ("", (1,), ()), ("5", (5,), (4, 6)),
                                         ("1-4, 7, 9+", (1, 4, 7, 9, 25), (5, 6, 8)), ("2 4", (2, 4), (3,))])
def test_rounds(text, yes, no):
    f = plan.parse_rounds(text)
    assert all(f(r) for r in yes) and not any(f(r) for r in no)


@pytest.mark.parametrize("row", [{"item": ""}, {"item": "Oil", "rounds": "x"}, {"item": "Oil", "amount": 0},
                                 {"item": "Royal Jelly"}, {"item": "Mythic Egg"}, {"item": "Oil", "rounds": "5-2"},
                                 {"item": "Oil", "amount": "two"}])
def test_bad_materials_are_refused(row):
    assert plan.check_material(row)


def test_good_materials():
    assert not plan.check_material({"item": "Jelly Beans", "rounds": "1-3", "amount": 2, "every": 60})
    assert not plan.check_material({"item": "Something New", "rounds": "all"})


def test_drives_take_turns_and_stop_at_the_limit():
    s = {"drives": plan.drives_to_buy({"White": {"on": True, "max": 1}, "Red": {"on": True}, "Glitched": {"on": True}}),
         "bought": [], "sold_out": set()}
    got, cogs = [], 260
    while c := plan.next_drive(s, cogs):
        got.append(c)
        s["bought"].append(c)
        cogs -= plan.DRIVE_COST[c]
    assert got == ["White", "Red", "Glitched", "Red"] and cogs == 10
    assert plan.next_drive({"drives": (), "bought": [], "sold_out": set()}, 999) is None
