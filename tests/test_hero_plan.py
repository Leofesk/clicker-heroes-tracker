import pytest

from clicker_heroes_tracker.decisions import (GAME_DATA, gild_review, gild_target, hero_review, hero_upgrade,
                       last_upgrade_outcome, next_action, observe_run, recommendation_checks)
from clicker_heroes_tracker.reports import game_report
from .scenarios import run_history


def samurai_run(**kwargs):
    heroes = {"7": {"level": "200", "epicLevel": "2"}, "20": {"level": "200", "epicLevel": "5"}}
    return run_history(heroes=heroes, gold="3e50", **kwargs)


def test_late_boss_uses_actual_levels_and_keeps_reset_priority():
    heroes = {"39": {"level": "200", "upgradeDamageMultiplier": "14", "epicLevel": "0"},
              "40": {"level": "6550", "upgradeDamageMultiplier": "10.5", "epicLevel": "500"}}
    saves = run_history(zones=[6204] * 16, offsets=range(0, 901, 60), heroes=heroes, gold="1e428")
    state = saves[-1][1]
    early = [(stamp, dict(snapshot, can_ascend=False)) for stamp, snapshot in saves[:6]]
    wait = next_action(early[-1][1], [], early)
    assert wait.kind == "farm" and wait.upgrades == (("Упуаут", 6575),)
    assert "Осталось накопить" in wait.reason
    assert gild_target(state, GAME_DATA)[0] == "Упуаут"
    for _, snapshot in saves:
        snapshot["gold"] = "3e429"
    buy = next_action(saves[5][1], [], saves[:6])
    assert buy.kind == "hero" and buy.upgrades == wait.upgrades
    upgraded = {**state, "gold": "0", "heroes": {**heroes, "40": {**heroes["40"], "level": "6575"}}}
    outcome = last_upgrade_outcome([saves[-2], (saves[-1][0], upgraded)])
    assert outcome and outcome.after_level == 6575
    assert gild_target(upgraded, GAME_DATA)[0] == "Упуаут"
    assert next_action(state, [], saves).kind == "ascend"
    heroes["39"]["level"] = "7200"
    assert gild_target(state, GAME_DATA)[0] == "Гог"
    heroes["41"] = {"level": "1", "epicLevel": "0"}
    assert not next_action(saves[5][1], [], saves[:6]).upgrades


def test_affordable_hero_milestone_precedes_ordinary_ascension():
    snapshots = samurai_run()
    state = snapshots[-1][1]
    action = next_action(state, [], snapshots)
    assert action.kind == "hero" and action.upgrades == (("Самурай в маске", 1508),)
    assert "200" in action.reason and "2.9217e50" in action.reason and "Аменхотеп" in action.reason
    assert hero_review(state, action).status == "recommended"
    statuses = {c.kind: c for c in recommendation_checks(state, [], snapshots, action)}
    assert statuses["ascend"].status not in {"recommended", "critical"}
    assert "босса" in statuses["farm"].detail


def test_hero_uses_gold_even_with_no_timing_samples():
    snapshots = samurai_run(offsets=[0])
    assert next_action(snapshots[-1][1], [], snapshots).kind == "hero"


@pytest.mark.parametrize(("gold", "expected"), [("49", "farm"), ("50", "hero")])
def test_first_idle_hero_hire_requires_the_available_gold(gold, expected):
    heroes = {str(i): {"level": "0", "epicLevel": "0"} for i in range(1, 5)}
    snapshots = run_history(run_number=0, gold=gold, heroes=heroes, can_ascend=False,
                            zones=[0] * 6, rewards=[0] * 6)
    state = snapshots[-1][1]
    action = next_action(state, [], snapshots)
    assert action.kind == expected
    assert "Лесной кот" in action.title and "Лесной кот" in hero_review(state, action).detail


def test_early_hero_plan_uses_available_levels_and_is_specific_to_first_run():
    # The run's 11:23:10 snapshot had 2,339 gold and levels 1 on heroes 2–4.
    heroes = {str(i): {"level": "1", "epicLevel": "0"} for i in range(1, 5)}
    state = run_history(run_number=0, gold="2339", heroes=heroes)[0][1]
    action = hero_upgrade(state)
    assert action.upgrades == (("Иван, дебошир", 8),)
    assert "2 314" in action.reason and hero_review(state, action).status == "recommended"
    for changes in ({"run_number": 1}, {"run_number": None}, {"transcensions": 0}):
        assert hero_upgrade({**state, **changes}) is None


def test_first_run_uses_milestones_and_existing_gilds_to_compare_hero_damage():
    state = run_history(run_number=0, gold="2.5e32", heroes={
        "2": {"level": "200", "epicLevel": "0"}, "26": {"level": "158", "epicLevel": "0"},
    })[0][1]
    assert hero_upgrade(state).upgrades == (("Лесной кот", 1000),)
    state["gold"] = "2339"
    state["heroes"] = {"2": {"level": "1", "epicLevel": "5"}, "3": {"level": "1", "epicLevel": "0"}}
    assert hero_upgrade(state).upgrades[0][0] == "Лесной кот"


def test_first_run_saves_for_a_nearby_hire_and_restarts_pace_after_hiring():
    heroes = {"2": {"level": "14"}, "3": {"level": "0"}}
    state = run_history(run_number=0, gold="240", heroes=heroes)[-1][1]
    action = hero_upgrade(state)
    assert action.kind == "farm" and "Иван" in action.title and "собрать 10" in action.reason
    snapshots = run_history(run_number=0, gold="0", heroes=heroes)
    stamp, state = snapshots[-1]
    after = {**state, "heroes": {**heroes, "3": {"level": "1"}}, "play_seconds": state["play_seconds"] + 30}
    snapshots.append((stamp + 30, after))
    assert observe_run(after, snapshots).elapsed == 0
    assert observe_run(after, snapshots, income_only=True).elapsed >= 300


def test_hero_purchase_restarts_the_stall_window():
    snapshots = samurai_run()
    stamp, before = snapshots[-1]
    for elapsed in range(60, 601, 60):
        after = {**before, "gold": "1.29e50", "heroes": {
            **before["heroes"], "7": {"level": "1500", "epicLevel": "2"}},
            "play_seconds": before["play_seconds"] + elapsed}
        snapshots.append((stamp + elapsed, after))
        action = next_action(after, [], snapshots)
        assert action.kind == ("farm" if elapsed < 600 else "ascend")
        if elapsed == 60:
            assert observe_run(after, snapshots).elapsed == 0


def test_gilding_carry_restarts_the_stall_window():
    snapshots = samurai_run()
    for _, state in snapshots:
        state["heroes"] = {**state["heroes"], "7": {"level": "1500", "epicLevel": "2"}}
    stamp, previous = snapshots[-1]
    after = {**previous, "heroes": {**previous["heroes"], "7": {"level": "1500", "epicLevel": "9"}},
             "play_seconds": previous["play_seconds"] + 60}
    snapshots.append((stamp + 60, after))
    assert next_action(after, [], snapshots).kind == "farm"


def test_hero_price_and_route_limits():
    state = samurai_run()[-1][1]
    state["gold"] = "1e34"
    assert hero_upgrade(state) is None
    state["gold"] = "3e50"
    state["heroes"]["7"]["level"] = "1499"
    assert hero_upgrade(state) is None
    state["heroes"]["7"]["level"] = "999"
    state["gold"] = "1e35"
    assert hero_upgrade(state).upgrades == (("Самурай в маске", 1002),)
    state["gold"] = "1e78"
    state["heroes"]["28"] = {"level": "200", "epicLevel": "0"}
    purchase = hero_upgrade(state)
    assert "Самурай в маске" in purchase.title and "Атлас" in purchase.reason
    state["gold"] = "1e280"
    assert hero_upgrade(state) is None


def test_first_transcension_takes_priority_over_hero_buy():
    snapshots = samurai_run(transcensions=0, can_transcend=True, as_now=14)
    assert next_action(snapshots[-1][1], [], snapshots).kind == "transcend"


def test_one_more_damage_milestone_is_worth_buying_at_a_wall():
    snapshots = samurai_run()
    for _, state in snapshots:
        state["heroes"]["7"]["level"] = "1500"
        state["gold"] = "8e50"
    assert hero_upgrade(snapshots[-1][1]) is None
    action = next_action(snapshots[-1][1], [], snapshots)
    assert action.kind == "hero" and "1525" in action.title


@pytest.mark.parametrize("carry_level", ["2400", "2425"])
def test_hire_can_beat_saving_for_the_carry_even_at_the_route_cap(carry_level):
    heroes = {"7": {"level": carry_level, "epicLevel": "0", "upgradeDamageMultiplier": "20"},
              "29": {"level": "0", "epicLevel": "3", "upgradeDamageMultiplier": "1"}}
    saves = run_history(zones=[5004] * 6, gold="1e72", heroes=heroes, ancients={"28": {"level": "72"}})
    state = saves[-1][1]
    choice = hero_upgrade(state)
    assert choice.upgrades == (("Терра", 30),)
    assert "Следующий по урону" not in choice.reason  # The carry's next level is unaffordable.
    boss = next_action(state, [], saves)
    assert boss.title == choice.title and boss.upgrades == choice.upgrades
    assert "повторите босса зоны 5005" in boss.reason


def test_a_hire_weaker_than_one_level_of_the_carry_preserves_the_pause():
    heroes = {"7": {"level": "2424", "epicLevel": "0", "upgradeDamageMultiplier": "20"},
              "28": {"level": "0", "epicLevel": "0", "upgradeDamageMultiplier": "1"}}
    saves = run_history(zones=[5004] * 6, gold="1e55", heroes=heroes, ancients={})
    state = saves[-1][1]
    assert hero_upgrade(state) is None
    boss = next_action(state, [], saves)
    assert boss.kind == "farm" and boss.upgrades == (("Самурай в маске", 2425),)
    stamp, _ = saves[-1]
    after = {**state, "heroes": {**heroes, "28": {**heroes["28"], "level": "1"}},
             "play_seconds": state["play_seconds"] + 30}
    saves.append((stamp + 30, after))
    assert observe_run(after, saves).elapsed == 0
    assert observe_run(after, saves, income_only=True).elapsed >= 300


def test_atlas_competes_with_the_developed_samurai_when_his_725th_level_is_affordable():
    state = samurai_run()[-1][1]
    state["heroes"]["7"]["level"] = "2350"
    state["heroes"]["28"] = {"level": "0", "epicLevel": "1"}
    state["gold"] = "1e77"  # Enough to hire Atlas, below his level 725 price.
    purchase = hero_upgrade(state, stalled=True)
    assert purchase.upgrades == (("Самурай в маске", 2411),)
    state["gold"] = "3e77"
    purchase = hero_upgrade(state)
    assert purchase.upgrades == (("Самурай в маске", 2427),)
    assert "«Аменхотеп», уровень 2039" in purchase.reason
    assert "личному урону" not in purchase.reason


def test_dogcog_makes_lilin_switch_affordable_before_the_boss():
    # Zone 1813. The next hero can reach 1000 only with Dogcog's discount.
    state = run_history(offsets=[0], gold="2.7112955905662e145",
                        heroes={"31": {"level": "1500"}, "32": {"level": "200"}},
                        ancients={"11": {"level": "26"}})[0][1]
    choice = hero_upgrade(state)
    assert choice.upgrades == (("Лилин", 1000),) and "2.6654e145" in choice.reason
    state["ancients"]["11"]["level"] = "20"
    piece = {"bonuses": {"19": "6"}, "slot": 5}
    state["relic_inventory"] = {"capacity": 4, "pieces": [piece]}
    assert hero_upgrade(state) is None
    piece["slot"] = 4
    assert hero_upgrade(state) == choice


def test_samurai_thousandth_level_has_a_special_damage_multiplier():
    state = samurai_run()[-1][1]
    state["heroes"]["7"]["level"] = "999"
    state["gold"] = "1e35"
    assert "×10" in hero_upgrade(state).reason


def test_gilds_only_when_stalled_and_affordable_and_before_reset():
    heroes = {"7": {"level": "2000", "epicLevel": "0"}, "20": {"level": "150", "epicLevel": "2"}}
    setup = dict(heroes=heroes, heroSouls="160", gold="1e50",
                 ancients={"5": {"level": "2000"}, "16": {"level": "4000000"}})
    for changes, action_kind, gild_status in (({}, "gilds", "recommended"),
            ({"zones": [500, 502, 504, 506, 508, 510]}, "farm", "ok"),
            ({"offsets": [0,60]}, "farm", "unknown"), ({"heroSouls": "159"}, "farm", "ok")):
        snaps = run_history(**{**setup, **changes})
        state = snaps[-1][1]
        obs = observe_run(state, snaps)
        action = next_action(state, [], snaps, observation=obs)
        assert action.kind == action_kind
        assert gild_review(state, GAME_DATA, action, observation=obs).status == gild_status


def test_spent_gold_preserves_developed_atlas_as_gild_target():
    state = samurai_run()[-1][1]
    state["heroes"]["28"] = {"level": "725", "epicLevel": "10"}
    assert gild_target(state, GAME_DATA)[0] == "Атлас"
    assert hero_upgrade(state, stalled=True) is None


def test_unlocking_tsuchi_prevents_early_hero_switch_after_spending_gold():
    state = samurai_run()[-1][1]
    state["heroes"]["41"] = {"level": "1", "epicLevel": "10"}
    assert gild_target(state, GAME_DATA)[0] == "Цути"
    assert hero_upgrade(state, stalled=True) is None


def test_phthalo_has_his_russian_game_name_in_advice_and_recorded_upgrade():
    saves = run_history(offsets=[0, 60], heroes={"30": {"level": "975", "epicLevel": "1"}}, gold="1e123")
    initial = saves[0][1]
    action = next_action(initial, [], saves[:1])
    assert action.kind == "hero" and "Хлорофил" in action.title
    assert action.upgrades == (("Хлорофил", 1250),)
    assert "Хлорофил" in hero_review(initial, action).detail
    assert "Хлорофил" in gild_review(initial, GAME_DATA, action).detail

    saves[1][1]["heroes"] = {"30": {"level": "1250", "epicLevel": "1"}}
    outcome = last_upgrade_outcome(saves)
    assert (outcome.hero, outcome.before_level, outcome.after_level) == ("Хлорофил", 975, 1250)
    report = game_report(saves, [], upgrade=outcome)
    assert report["после_усиления_героя"]["герой"] == "Хлорофил"
    assert report["состояние"]["heroes"]["30"]["название"] == "Хлорофил"


@pytest.mark.parametrize(("hero_id", "level", "name"), [
    ("47", 116000, "Каду, страж могил"),
    ("51", 602000, "Ас-разведчик Роза"),
])
def test_late_gild_rotation_recognizes_owned_level_after_spending_gold(hero_id, level, name):
    heroes = {"20": {"level": "150", "epicLevel": "3"},
              hero_id: {"level": str(level), "epicLevel": "7"}}
    state = run_history(offsets=[0], heroes=heroes, gold="0")[-1][1]
    assert gild_target(state, GAME_DATA) == (name, level, level, 3)
