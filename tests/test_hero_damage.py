from decimal import Decimal as D

import pytest

from clicker_heroes_tracker.decisions import hero_upgrade, next_action
from clicker_heroes_tracker.hero_damage import normalized_hero_damage
from .scenarios import run_history


@pytest.mark.parametrize(("gold", "levels", "gilds", "dogcog", "argaiv", "winner", "other"), [
    ("3.8353416693388e234", (1900, 1875, 1725, 1900, 3150, 200, 200, 200, 1975, 200),
     (8, 8, 7, 7, 4, 7, 3, 5, 2, 0), 26, 98832, ("Астрея", 2502), "Алебастр"),
    ("1.53787855824154e159", (1125, 1825, 2500, 200, 200), (8, 10, 10, 9, 5),
     31, 448832, ("Банана Оранж", 1979), "Терра"),
    ("1.99065862751179e161", (1125, 1825, 2500, 200, 1525, 200), (8, 10, 10, 9, 5, 7),
     31, 448832, ("Кадмия", 1030), "Банана Оранж"),
])
def test_comparison_replays_december_stage_transitions(gold, levels, gilds, dogcog, argaiv, winner, other):
    heroes = {str(i): {"level": str(level), "epicLevel": str(gild)}
              for i, (level, gild) in enumerate(zip(levels, gilds), 28)}
    saves = run_history(zones=[2104] * 6, gold=gold, heroes=heroes,
                        ancients={"11": {"level": str(dogcog)}, "28": {"level": str(argaiv)}})
    state = saves[-1][1]
    choice = hero_upgrade(state)
    assert choice.upgrades == (winner,)
    assert other in choice.reason and "общего автоурона" in choice.reason and "оценены" in choice.reason
    boss = next_action(state, [], saves)
    assert boss.upgrades == choice.upgrades and "босса зоны 2105" in boss.reason
    for hero in heroes.values():
        hero["upgradeDamageMultiplier"] = "20"
    assert hero_upgrade(state).upgrades == choice.upgrades
    assert "уже купленные" in hero_upgrade(state).reason


def test_personal_upgrades_gilds_and_level_milestones_match_game():
    state = {"heroes": {"28": {"level": "1125", "epicLevel": "0", "upgradeDamageMultiplier": "20"}}}
    base = normalized_hero_damage(state, "28", 1) / 20
    assert abs(base / D("9.655e44") - 1) < D(".0001")
    # damageMultiplier taken from Steam's save at level 1125, excluding base DPS, level and gilds.
    assert normalized_hero_damage(state, "28") / base / 1125 == D("2.81474976710656e25")
    assert normalized_hero_damage(state, "28", gilds=1) == normalized_hero_damage(state, "28") * D("1.5")
    state["ancients"] = {"28": {"level": "100"}}
    assert normalized_hero_damage(state, "28", gilds=1) == normalized_hero_damage(state, "28") * D("3.5")
    state["heroes"]["28"]["upgradeDamageMultiplier"] = "2"
    assert normalized_hero_damage(state, "28", 1) == 2 * base


def test_samurai_stage_compares_developed_early_heroes_outside_the_gild_chart():
    heroes = {"7": {"level": "200", "epicLevel": "2"}, "26": {"level": "725", "epicLevel": "20"}}
    state = run_history(heroes=heroes, gold="3e50", ancients={"28": {"level": "50"}})[-1][1]
    choice = hero_upgrade(state)
    assert choice.upgrades[0][1] == 751 and "Самурай в маске" in choice.reason
