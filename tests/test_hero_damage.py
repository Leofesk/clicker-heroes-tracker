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


@pytest.mark.parametrize(("gold", "heroes", "winner", "other", "price"), [
    # Dec 1, 19:43:15, 19:54:15 and 20:06:46. Keep the route hero and
    # the top two purchases from each save. The previous hire is not required.
    ("1.77354989413835e41", {"7": (950, 0, 20), "11": (200, 3, 20), "27": (0, 0, 1)},
     ("Рыцарь ужаса", 12), "Наталья", "1.7016e41"),
    ("2.31867188977988e55", {"7": (950, 0, 20), "9": (200, 3, 20), "28": (0, 2, 1)},
     ("Атлас", 2), "Леший", "1.9690e55"),
    ("1.6078331190651e71", {"7": (950, 0, 20), "2": (2300, 5, 20), "29": (0, 0, 1)},
     ("Терра", 11), "Лесной кот", "1.5014e71"),
])
def test_hires_compete_before_reaching_their_gild_chart_stage(gold, heroes, winner, other, price):
    entries = {key: {"level": str(level), "epicLevel": str(gilds), "upgradeDamageMultiplier": str(personal)}
               for key, (level, gilds, personal) in heroes.items()}
    state = run_history(gold=gold, heroes=entries, ancients={"11": {"level": "5"}, "28": {"level": "72"}})[0][1]
    choice = hero_upgrade(state)
    name, level = winner
    assert choice.upgrades == (winner,)
    assert choice.title == f"Наймите героя «{name}» и поднимите его до уровня {level}"
    assert f"Уровень 0 → {level} за {price}" in choice.reason and other in choice.reason


def test_unhired_hero_needs_the_actual_first_level_price_and_a_save_entry():
    heroes = {"7": {"level": "200", "upgradeDamageMultiplier": "20"},
              "28": {"level": "0", "upgradeDamageMultiplier": "1"}, "41": {"level": "0"}}
    state = run_history(gold=str(10**55 - 1), heroes=heroes)[0][1]
    before = hero_upgrade(state)
    assert "Самурай" in before.title and "Атлас" not in before.reason
    state["gold"] = "1e55"
    choice = hero_upgrade(state)
    assert choice.title == "Наймите героя «Атлас»" and choice.upgrades == (("Атлас", 1),)
    assert "Уровень 0 → 1 за 1.0000e55" in choice.reason
    del heroes["28"]
    assert "Самурай" in hero_upgrade(state).title
    heroes["41"]["level"] = "1"
    assert hero_upgrade(state) is None


def test_low_level_owned_hero_does_not_get_credit_for_unpurchased_skills():
    heroes = {"7": {"level": "950", "upgradeDamageMultiplier": "20"},
              "29": {"level": "9", "upgradeDamageMultiplier": "1"}}
    state = run_history(gold="1e72", heroes=heroes)[0][1]
    choice = hero_upgrade(state)
    assert choice.title == "Поднимите уровень героя «Терра» до 32" and choice.upgrades == (("Терра", 32),)
    assert "9 → 32 за 9.8240e71" in choice.reason
    assert "общего автоурона — ×3.56." in choice.reason  # 32/9, without buying the level 10 and 25 skills


def test_discounted_hire_with_no_existing_auto_damage():
    heroes = {"1": {"level": "150"}, "28": {"level": "0", "upgradeDamageMultiplier": "1"}}
    state = run_history(gold="9.51e54", heroes=heroes, ancients={"11": {"level": "5"}})[0][1]
    assert hero_upgrade(state) is None
    state["gold"] = "9.52e54"
    choice = hero_upgrade(state)
    assert choice.upgrades == (("Атлас", 1),) and "9.5123e54" in choice.reason
    assert "начнёт наносить урон" in choice.reason and "×" not in choice.reason


def test_wepwawet_can_buy_the_level_that_unlocks_his_separate_betty_skill():
    heroes = {"39": {"level": "200", "epicLevel": "0"}, "40": {"level": "1499", "epicLevel": "0"}}
    saves = run_history(zones=[3504] * 6, gold="9e279", heroes=heroes)
    state = saves[-1][1]
    choice = next_action(state, [], saves)
    assert choice.upgrades == (("Упуаут", 1500),)
    assert "×4" in choice.reason and "Гог" in choice.reason
    heroes["40"]["level"] = "1500"
    assert hero_upgrade(state) is None
