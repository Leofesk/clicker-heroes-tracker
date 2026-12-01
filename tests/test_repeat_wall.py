import pytest

from clicker_heroes_tracker.decisions import (GAME_DATA, assess_ascension, gild_review, hero_review, next_action,
                       number, observe_run, recommendation_checks)
from clicker_heroes_tracker.math_game import ANCIENTS

from .scenarios import run_history, upgraded_run


def action(saves):
    return next_action(saves[-1][1], [], saves)


@pytest.mark.parametrize(("balance", "morgulis", "kind", "status"), [
    ("162583470643", "9753745673", "ancients", "recommended"),
    ("7120628", "189893745673", "farm", "ok"),
])
def test_morgulis_advice_stops_after_the_main_post_ascension_purchase(balance, morgulis, kind, status):
    saves = run_history(offsets=[0], heroSouls=balance, ancients={
        "5": {"level": "448838"}, "16": {"level": morgulis},
    }, outsiders={"2": {"level": "2"}})
    state = saves[-1][1]
    advice = action(saves)
    assert advice.kind == kind
    if kind == "ancients":
        assert "введите 180147848056" in advice.reason
    check = next(c for c in recommendation_checks(state, [], saves, advice) if c.kind == "ancients")
    assert check.status == status


def test_income_decision_crosses_purchases_and_zone_progress_before_another_hero_upgrade():
    saves = upgraded_run(offsets=range(0, 901, 60), reward=1800000)
    for index, (_, state) in enumerate(saves):
        state.update(run_zone=500 + index, currentZoneHeight=str(500 + index),
                     pending="1782000" if index < 15 else "1800000")
        if index >= 12:
            state["heroes"]["7"].update(level="2125", epicLevel="5")
            state["gold"] = "5e71"
            state["ancients"] = {**state["ancients"], "5": {"level": "33"}}
        state["relic_inventory"] = {"capacity": 4, "equipped": 1 if index < 12 else 2,
                                    "bag": 0, "idle_bonuses": []}
    state = saves[-1][1]
    farm = observe_run(state, saves)
    assessment = assess_ascension(state, saves)
    assert farm.elapsed == 180 and not farm.complete
    assert assessment.observation.complete and assessment.observation.elapsed == 900
    assert assessment.observation.gained_zones == 15
    assert assessment.observation.gained_souls == 18000
    assert assessment.observation.reward_percent == 1 and assessment.slow_income
    assert assessment.strong_gain and assessment.ready
    assert action(saves[:-1]).kind == "hero"
    advice = next_action(state, [], saves, ascension=assessment, observation=farm)
    assert advice == action(saves) and (advice.kind, advice.title) == ("ascend", "Сделайте Вознесение")
    for value in ("15", "1 %", ANCIENTS[5], number(1782000), number(1800000), number(18000),
                  number(assessment.current_level), number(assessment.after_level)):
        assert value.replace(" ", "") in "".join(advice.reason.split())
    checks = recommendation_checks(state, [], saves, advice, ascension=assessment, observation=farm)
    assert next(c.status for c in checks if c.kind == "ascend") == "recommended"
    assert hero_review(state, advice).status == "ok"
    assert gild_review(state, GAME_DATA, advice, observation=farm).status == "ok"


def test_strong_post_reset_plan_can_override_an_affordable_gild_transfer():
    saves = upgraded_run(offsets=range(0, 901, 60), gold="1e50", heroSouls="800", reward=100_000_000,
                         ancients={"5": {"level": "2000"}, "16": {"level": "4000000"}})
    for _, state in saves:
        state["heroes"]["20"]["epicLevel"] = "2"
    assert action(saves[:6]).kind == "gilds"
    assert action(saves).kind == "ascend"


def test_an_income_jump_keeps_the_run_going_until_it_leaves_the_rolling_window():
    saves = upgraded_run(offsets=range(0, 961, 60))
    saves[0][1]["pending"] = "1000000"
    assert action(saves[:-1]).kind == "hero"
    assessment = assess_ascension(saves[-1][1], saves)
    assert assessment.observation.samples[0].stamp == saves[1][0]
    assert assessment.ready and action(saves).kind == "ascend"


@pytest.mark.parametrize(("before", "gain", "percent", "kind"), [
    (5880, 120, "2 %", "farm"), (5940, 60, "1 %", "ascend"),
])
def test_recent_hero_progress_cannot_replace_the_income_reason(before, gain, percent, kind):
    offsets = [*range(0, 781, 60), 810, 840, 870, 900]
    saves = run_history(offsets=offsets)
    for elapsed, (_, state) in zip(offsets, saves):
        level = "1000" if elapsed >= 810 else "900"
        zone = 500 + max(0, (elapsed - 810) // 30)
        state["heroes"]["7"] = {"level": level, "epicLevel": "1"}
        state.update(run_zone=zone, currentZoneHeight=str(zone), pending=str(before if elapsed < 480 else 6000))
    state = saves[-1][1]
    farm = observe_run(state, saves)
    assert (farm.elapsed, farm.gained_zones, farm.gained_souls) == (90, 3, 0)
    assessment = assess_ascension(state, saves)
    assert assessment.observation.complete and assessment.strong_gain
    advice = next_action(state, [], saves, observation=farm, ascension=assessment)
    assert advice.kind == kind
    assert "15 мин" in advice.reason and f"{gain} душ" in advice.reason
    assert percent in advice.reason and "1 %" in advice.reason
    check = next(c for c in recommendation_checks(state, [], saves, advice) if c.kind == "ascend")
    assert check.status == ("recommended" if kind == "ascend" else "ok")


def test_nine_hundred_seconds_are_required_for_a_flat_reward():
    saves = run_history(offsets=[*range(0, 900, 60), 899, 900])
    partial = assess_ascension(saves[-2][1], saves[:-1])
    assert partial.observation.elapsed == 899 and not partial.ready
    assert action(saves[:-1]).kind == "farm"
    assert action(saves).kind == "ascend"


def test_hero_purchase_is_optional_and_an_earlier_selected_zone_can_still_measure_income():
    saves = run_history(offsets=range(0, 901, 60), currentZoneHeight="480")
    state = saves[-1][1]
    assert not observe_run(state, saves).samples
    assert assess_ascension(state, saves).observation.complete
    assert action(saves).kind == "ascend"


@pytest.mark.parametrize(("bank", "reward", "kind"), [(0, 454, "hero"), (0, 455, "ascend"), (455, 455, "hero")])
def test_permanent_gain_compares_both_affordable_plans(bank, reward, kind):
    # From Siyalatas 10 / Morgulis 100, the target 20 / 400 costs exactly 455 HS.
    saves = upgraded_run(offsets=range(0, 901, 60), heroSouls=str(bank), reward=reward,
                         ancients={"5": {"level": "10"}, "16": {"level": "100"}})
    assert action(saves).kind == kind


@pytest.mark.parametrize(("start", "end", "slow", "display"), [
    ("9899", "10000", False, "1,01 %"), ("9900", "10000", True, "1 %"), ("9901", "10000", True, "0,99 %"),
    ("9.9e998", "1e999", True, "1 %"), ("9.89999999e998", "1e999", False, "> 1 %"),
    (str(99 * 10**38 - 1), "1e40", False, "> 1 %"), (str(99 * 10**38 + 1), "1e40", True, "< 1 %"),
])
def test_slow_income_boundary_compares_with_the_final_payout(start, end, slow, display):
    saves = run_history(offsets=range(0, 901, 60), rewards=[start] * 15 + [end])
    assessment = assess_ascension(saves[-1][1], saves)
    assert assessment.slow_income == slow and assessment.ready == slow
    assert assessment.growth_text == display
    assert (action(saves).kind == "ascend") == slow


@pytest.mark.parametrize("boundary", ["ascension", "cycle", "start", "gap", "inactive", "reward_rollback",
                                      "frontier_rollback", "missing_clock", "missing_pending"])
def test_income_never_spans_a_broken_or_different_run(boundary):
    saves = run_history(offsets=range(0, 901, 60))
    for index in range(8, len(saves)):
        stamp, state = saves[index]
        if boundary == "ascension":
            state["ascensions"] += 1
        elif boundary == "cycle":
            state["transcensions"] += 1
        elif boundary == "start":
            state["run_started_ms"] = saves[8][0] * 1000
        elif boundary == "gap":
            saves[index] = (stamp + 121, state)
            state["play_seconds"] += 121
        elif boundary == "inactive":
            state["play_seconds"] -= 50
        elif boundary == "reward_rollback":
            state["pending"] = "4900"
        elif boundary == "frontier_rollback":
            state["run_zone"] = 480
    if boundary == "missing_clock":
        saves[7][1].pop("play_seconds")
    if boundary == "missing_pending":
        saves[7][1].pop("pending")
    assessment = assess_ascension(saves[-1][1], saves)
    assert not assessment.observation.complete and not assessment.ready
    assert assessment.observation.reset_reason
    assert action(saves).kind != "ascend"


@pytest.mark.parametrize("setup", [
    {"can_ascend": False}, {"can_ascend": None}, {"pending": "0"},
    {"ancients": {"16": {"level": "1024"}}},
])
def test_ascension_needs_a_positive_collectible_reward_and_an_applicable_idle_plan(setup):
    saves = run_history(offsets=range(0, 901, 60), **setup)
    assert not assess_ascension(saves[-1][1], saves).ready
    assert action(saves).kind != "ascend"


def test_precedence_of_an_eligible_transcension():
    saves = upgraded_run(offsets=range(0, 901, 60), as_now=3, as_gain_runs=3)
    assert assess_ascension(saves[-1][1], saves).ready
    assert action(saves).kind == "consider_transcension"
