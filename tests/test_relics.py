from clicker_heroes_tracker.relics import relic_inventory
from clicker_heroes_tracker.decisions import next_action, observe_run
from clicker_heroes_tracker.reports import game_report
from .scenarios import run_history


def relic(uid, *types):
    return {"uid": uid, **{f"bonusType{n}": bonus for n, bonus in enumerate(types, 1)}}


def test_relic_with_empty_slot_and_pre_ascension_bag_are_distinct_actions():
    inventory = {"equipped": 2, "bag": 1, "capacity": 4, "idle_bonuses": []}
    moving = run_history(zones=[500, 503, 507, 509, 511, 512], relic_inventory=inventory)
    assert next_action(moving[-1][1], [], moving).kind == "relics"
    stalled = run_history(offsets=range(0, 901, 60), relic_inventory=inventory)
    action = next_action(stalled[-1][1], [], stalled)
    assert action.kind == "ascend" and "Перед сбросом наденьте реликвии" in action.reason
    inventory["private"] = "secret"
    inventory["idle_bonuses"].append("secret")
    report = game_report(stalled, [], action=action)
    assert "secret" not in str(report)
    assert report["совет_на_момент_сохранения"]["действие"] == action.title


def test_equipping_relic_restarts_pace_but_adding_to_bag_does_not():
    inventory = {"equipped": 2, "bag": 0, "capacity": 4, "idle_bonuses": ["Siyalatas"]}
    saves = run_history(relic_inventory=inventory)
    saves[-1][1]["relic_inventory"] = dict(inventory, bag=1)
    assert observe_run(saves[-1][1], saves).complete
    saves[-1][1]["relic_inventory"] = dict(inventory, equipped=3)
    observation = observe_run(saves[-1][1], saves)
    assert not observation.complete and "реликвий" in observation.reset_reason


def save(slots, items):
    return {"items": {"equipmentSlots": 4, "slots": slots, "items": items}}


def test_equipment_is_resolved_by_slot_and_bonuses_only_come_from_equipment():
    raw = save({"1": 20, "4": "9", "5": 55, "8": 26},
               {"20": relic(20, 1, 0, 24), "9": relic("9", 24), "55": relic(55, 1), "26": relic(26)})
    summary = relic_inventory(raw)
    assert (summary["capacity"], summary["equipped"], summary["bag"]) == (4, 2, 2)
    assert summary["idle_bonuses"] == ["Libertas", "Siyalatas"]
    assert summary["complete"] and [p["slot"] for p in summary["pieces"]] == [1, 4, 5, 8]
    assert all(not p["known"] and p["protected"] for p in summary["pieces"])
    raw["items"]["slots"] = {"1": 26, "5": 20}
    assert relic_inventory(raw)["idle_bonuses"] == []


def test_dangling_or_hidden_items_and_duplicate_references_do_not_fill_slots():
    raw = save({"1": 21, "2": 21, "3": 90, "4": 12, "5": 21, "6": None, "invalid": 15},
               {"21": relic(21, 1), "12": relic(13, 24), "15": relic(15, 24), "7": relic(7)})
    result = relic_inventory(raw)
    assert (result["capacity"], result["equipped"], result["bag"]) == (4, 1, 0)
    assert result["idle_bonuses"] == ["Siyalatas"] and not result["complete"]


def test_absent_unknown_and_empty_data_are_distinguished():
    for raw in ({}, {"items": None}, {"items": {"equipmentSlots": 4}}, save(None, {}),
                {"items": {"equipmentSlots": 0, "slots": {}, "items": {}}}):
        assert relic_inventory(raw) is None
    empty = relic_inventory(save({}, {}))
    assert empty == {"capacity": 4, "equipped": 0, "bag": 0, "idle_bonuses": [],
                     "pieces": [], "complete": True}


def test_fractional_levels_and_canonical_name_match_item_definition():
    item = dict(relic(88, 7, 22), name="Шлем скитальца [Усиление]", type="helm", imageId=38,
                level=17, rarity=4, bonus1Distribution=8, bonus1Level="5.1875",
                bonus2Distribution=9, bonus2Level="9", account="private")
    raw = save({"2": 88}, {"88": item})
    piece, = relic_inventory(raw)["pieces"]
    assert piece == dict(slot=2, name="Шлем скитальца [Усиление]", level=17, rarity=4, salvage_cores=213,
                         bonuses={"7": "5.1875", "22": "9"}, known=True, protected=False)
    item["name"] = "private"
    item["bonusType3"] = 99
    item["bonus3Level"] = "70"
    piece, = relic_inventory(raw)["pieces"]
    assert piece["name"] == "Шлем скитальца [Усиление]" and "private" not in str(piece)
    assert not piece["known"] and piece["protected"] and piece["bonuses"]["99"] == "70"
    item["bonus3Level"] = "NaN"
    assert "99" not in relic_inventory(raw)["pieces"][0]["bonuses"]


def test_unslotted_item_prevents_whole_bag_salvage():
    raw = save({"5": 42}, {"42": relic(42, 1), "58": relic(58, 1)})
    inventory = relic_inventory(raw)
    assert inventory["bag"] == 1 and not inventory["complete"]


def test_salvage_amount_uses_steam_rarity_factor_and_rounding():
    item = relic(42, 1)
    bag = save({"5": 42}, {"42": item})
    for level, rarity, cores in [(1, 2, 8), (8, 2, 60), (1, 8, 26), (524289, 8, 13631513),
                                 (0, 8, None), (None, 2, None), (100, 9, None)]:
        item.update(level=level, rarity=rarity)
        assert relic_inventory(bag)["pieces"][0]["salvage_cores"] == cores
