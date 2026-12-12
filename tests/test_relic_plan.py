from copy import deepcopy

import pytest

from clicker_heroes_tracker.relic_plan import plan_relics
from clicker_heroes_tracker.decisions import next_action, recommendation_checks
from .scenarios import run_history


def piece(slot, bonuses, *, name=None, rarity=2, known=True, protected=False):
    return {"slot": slot, "name": name or f"Предмет {slot}", "rarity": rarity, "level": 12,
            "known": known, "protected": protected, "bonuses": {str(k): str(v) for k, v in bonuses.items()}}


def inventory(*pieces):
    return {"capacity": 4, "complete": True, "pieces": list(pieces)}


def test_swap_stays_in_checklist_while_boss_timer_runs():
    bag = inventory(*(piece(i, {2: 3}) for i in range(1, 5)), piece(5, {22: 1}))
    bag.update(equipped=4, bag=1)
    saves = run_history(zones=[504] * 6, relic_inventory=bag)
    state = saves[-1][1]
    action = next_action(state, [], saves)
    assert action.kind == "consider_ascension" and "505" in action.reason
    checks = recommendation_checks(state, [], saves, action)
    assert next(c for c in checks if c.kind == "relics").status == "recommended"


def test_idle_swap_names_the_tradeoff_and_keeps_the_displaced_relic():
    bag = inventory(piece(1, {17: 12}), piece(2, {21: 6, 3: "4.625"}, name="Учебный щит"),
                    piece(3, {1: 9}), piece(4, {27: 11}),
                    piece(8, {16: 4, 24: 3, 3: "4.25"}, name="Учебный кулон"))
    original = deepcopy(bag)
    levels = {"4": {"level": "900"}, "9": {"level": "1200"}}
    plan = plan_relics(bag, levels)
    assert plan.status == "recommended" and [(m.bag_slot, m.equip_slot) for m in plan.moves] == [(8, 2)]
    assert "Учебный кулон" in plan.title and "Учебный щит" in plan.title
    for term in ("золото в простое", "Либертас +3", "Мимзи −6", "Хронос −0,375", "Даша +4"):
        assert term in plan.detail
    assert not plan.can_salvage and "Пока не распыляйте" in plan.salvage_note and "Учебный щит" in plan.salvage_note
    assert bag == original
    bag["pieces"][1]["slot"], bag["pieces"][4]["slot"] = 8, 2
    after = plan_relics(bag, levels)
    assert not after.moves and not after.can_salvage and after.rows[-1].action == "Сохраните в сумке"
    assert "Учебный щит" in after.detail and "Мимзи +6" in after.detail


def test_distinct_final_items_and_destinations_with_multiple_equal_candidates():
    bag = inventory(piece(2, {1: 1}), piece(4, {15: 10}), piece(5, {1: 8}), piece(6, {1: 8}),
                    piece(7, {24: 6}), piece(8, {24: 8}), piece(9, {15: 11}))
    result = plan_relics(bag)
    assert {m.bag_slot for m in result.moves} == {5, 6, 7, 8}
    assert {m.equip_slot for m in result.moves} == {1, 2, 3, 4}
    assert plan_relics(dict(bag, pieces=list(reversed(bag["pieces"])))) == result


@pytest.mark.parametrize("losing,alternative", [({1: 3}, {24: 30}), ({17: 1}, {1: 100}), ({27: 1}, {24: 90})])
def test_keeps_damage_gold_primal_and_monster_count_when_they_would_be_lost(losing, alternative):
    bag = inventory(*(piece(i, losing) for i in range(1, 5)), piece(5, alternative))
    plan = plan_relics(bag)
    assert not plan.moves and not plan.can_salvage


def test_four_copies_protect_stacking_and_salvage_only_the_whole_actual_pile():
    bag = inventory(piece(1, {1: 10}), piece(2, {24: 100}), piece(3, {17: 1}),
                    piece(4, {27: 1}), piece(5, {1: 5}))
    assert not plan_relics(bag).can_salvage
    bag = inventory(*(piece(i, {1: 5, 24: 2}) for i in range(1, 5)), piece(5, {1: 5}))
    assert plan_relics(bag).can_salvage
    bag["pieces"].append(piece(6, {15: 4}))
    mixed = plan_relics(bag)
    assert mixed.rows[-2].action == "Кандидат на распыление" and not mixed.can_salvage
    assert "Массовое распыление" in mixed.salvage_note


@pytest.mark.parametrize("extra", [{"rarity": 7}, {"known": False}, {"protected": True}])
def test_unconfirmed_or_higher_rarity_spares_block_mass_salvage(extra):
    bag = inventory(*(piece(i, {1: 5}) for i in range(1, 5)), piece(5, {1: 1}, **extra))
    assert not plan_relics(bag).can_salvage


def test_empty_slots_are_filled_before_salvage_and_old_snapshots_are_unknown():
    bag = inventory(piece(2, {24: 4}), piece(6, {24: 2}))
    result = plan_relics(bag)
    assert len(result.moves) == 1 and result.moves[0].equip_slot == 1
    assert not result.can_salvage and "сумка опустеет" in result.salvage_note
    for raw in (None, {"bag": 1, "equipped": 4, "capacity": 4}, dict(bag, complete=False)):
        plan = plan_relics(raw)
        assert plan.status == "unknown" and not plan.moves and not plan.can_salvage


def test_pending_equipment_changes_preclude_salvage_even_for_a_fully_redundant_remainder():
    bag = inventory(piece(1, {1: 1}), *(piece(i, {1: 5}) for i in range(2, 5)), piece(5, {1: 4}))
    result = plan_relics(bag)
    assert result.moves and not result.can_salvage and "нового сохранения" in result.salvage_note


@pytest.mark.parametrize("lost", [22, 21, 7, 14])
def test_one_level_of_libertas_cannot_displace_a_substantial_gold_or_gild_bonus(lost):
    bag = inventory(piece(1, {lost: 100000}), piece(2, {17: 2}), piece(3, {1: 8}),
                    piece(4, {27: 2}), piece(5, {24: 1}))
    plan = plan_relics(bag, {"4": {"level": "5000"}})
    assert not plan.moves and not plan.can_salvage


def test_first_chest_chance_bonus_can_cover_lost_levels_of_a_developed_mimzee():
    bag = inventory(piece(1, {27: 3}), piece(2, {21: 8}), piece(3, {1: 9}),
                    piece(4, {17: 4}), piece(9, {24: 2, 16: 5}))
    levels = {"4": {"level": "1600"}, "9": {"level": "1600"}}
    plan = plan_relics(bag, levels)
    assert [(m.bag_slot, m.equip_slot) for m in plan.moves] == [(9, 2)]
    assert "Даша +5 (0 → 5)" in plan.detail and "Мимзи −8 (1608 → 1600)" in plan.detail
    # With only the small Libertas increment, even this loss is proportionally larger.
    bag["pieces"][-1]["bonuses"].pop("16")
    assert not plan_relics(bag, levels).moves
