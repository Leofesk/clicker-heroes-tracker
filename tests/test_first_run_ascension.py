import pytest

from clicker_heroes_tracker.decisions import assess_ascension, next_action, recommendation_checks
from .scenarios import run_history


def first_run(**changes):
    return run_history(**{"offsets": range(0, 901, 60), "run_number": 0, "ancients": {},
                          "zones": [159] * 16, "rewards": [23656] * 16, "primalSouls": "23654", **changes})


def advice(saves):
    return next_action(saves[-1][1], [], saves)


def test_first_run_can_ascend_without_summoned_ancients_after_a_measured_wall():
    saves = first_run(zones=[158] + [159] * 15)
    assert advice(saves[:-1]).kind != "ascend"
    action = advice(saves)
    assert action.kind == "ascend"
    assert "23 656" in action.reason and "призыв" in action.reason


@pytest.mark.parametrize("change", [
    {"primalSouls": "1"}, {"primalSouls": "0"}, {"zones": [159] * 15 + [161]},
    {"rewards": [23000] * 15 + [23656]}, {"can_ascend": None},
    {"run_number": 1}, {"run_number": None}, {"transcensions": 0}, {"currentZoneHeight": "80"},
])
def test_first_run_requires_a_real_boss_payout_and_continued_stall_at_frontier(change):
    saves = first_run(**change)
    assert advice(saves).kind != "ascend"


def test_first_run_keeps_observations_through_purchases_and_ability_unlock():
    saves = first_run()
    for index, (_, state) in enumerate(saves):
        state["heroes"]["7"] = {"level": str(200 + 25 * index), "epicLevel": "0"}
        state["heroes"]["20"]["level"] = "149"
        state["can_ascend"] = False
    assert "Аменхотепа до уровня 150" in advice(saves).title
    stamp, state = saves[-1]
    unlocked = dict(state, can_ascend=True, play_seconds=state["play_seconds"] + 30)
    unlocked["heroes"] = {**state["heroes"], "20": {"level": "150", "epicLevel": "0"}}
    saves.append((stamp + 30, unlocked))
    assert assess_ascension(unlocked, saves).observation.complete
    assert advice(saves).kind == "ascend"


def test_first_run_rechecks_after_a_history_gap_or_visiting_an_earlier_zone():
    saves = first_run()
    assert advice(saves[:8] + saves[10:]).kind != "ascend"
    saves[8][1]["currentZoneHeight"] = "90"
    assert not assess_ascension(saves[-1][1], saves).observation.complete
    assert advice(saves).kind != "ascend"


def test_first_run_prompts_to_unlock_only_when_payout_is_ready():
    saves = first_run(heroes={"20": {"level": "100", "epicLevel": "0"}}, can_ascend=False)
    assert "Аменхотепа до уровня 150" in advice(saves).title
    saves = first_run(zones=[10] * 16, pending="0", primalSouls="0", can_ascend=False)
    action = advice(saves)
    check = next(c for c in recommendation_checks(saves[-1][1], [], saves, action) if c.kind == "ascend")
    assert "зоны 100" in check.detail and "Аменхотеп" not in check.detail
