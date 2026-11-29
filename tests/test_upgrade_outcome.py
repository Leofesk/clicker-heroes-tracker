from decimal import Decimal

import pytest

from clicker_heroes_tracker.decisions import last_upgrade_outcome
from .scenarios import upgraded_run


def progressing_saves():
    saves = upgraded_run()
    for i, (_, state) in enumerate(saves):
        # Progress in the interval of the purchase itself is deliberately substantial.
        zone = 500 if i < 6 else 510 + i - 6
        pending = 100 if i < 6 else 150 + (i - 6) * 3
        state.update(run_zone=zone, pending=str(pending))
    return saves


def test_only_progress_observed_after_first_upgraded_save_is_reported():
    saves = progressing_saves()
    result = last_upgrade_outcome(saves)
    assert (result.hero, result.before_level, result.after_level) == ("Самурай в маске", 2000, 2100)
    assert result.first.stamp == saves[6][0] and result.last.stamp == saves[-1][0]
    assert (result.elapsed, result.gained_zones, result.gained_souls) == (300, 5, Decimal(15))
    assert result.stop_reason == ""


def test_single_post_purchase_save_gives_a_baseline_without_inventing_a_gain():
    saves = progressing_saves()
    assert last_upgrade_outcome([]) is None
    assert last_upgrade_outcome(saves[:6]) is None
    assert last_upgrade_outcome(saves[6:]) is None
    result = last_upgrade_outcome(saves[:7])
    assert result.first == result.last
    assert result.elapsed == result.gained_zones == result.gained_souls == 0
    assert result.stop_reason == ""


@pytest.mark.parametrize("change", ["gap", "pause", "minor_hero", "gild", "ancient", "outsider"])
def test_observation_ends_before_first_interruption(change):
    saves = progressing_saves()
    for i, (stamp, state) in enumerate(saves[9:], start=9):
        if change == "gap":
            saves[i] = (stamp + 180, state)
            state["play_seconds"] += 180
        elif change == "pause":
            state["play_seconds"] -= 50
        elif change == "minor_hero":
            state["heroes"]["20"]["level"] = "151"
        elif change == "gild":
            state["heroes"]["7"]["epicLevel"] = "5"
        elif change == "ancient":
            state["ancients"] = {"5": {"level": "33"}, "16": {"level": "1024"}}
        else:
            state["outsiders"] = {"2": {"level": "1"}}
    result = last_upgrade_outcome(saves)
    assert result.last.stamp == saves[8][0]
    assert (result.elapsed, result.gained_zones, result.gained_souls) == (120, 2, Decimal(6))
    assert {"gap": "перерывом", "pause": "перерывом", "minor_hero": "150 → 151",
            "gild": "позолоты", "ancient": "патриархов", "outsider": "чужаков"}[change] in result.stop_reason


@pytest.mark.parametrize("boundary", ["new_run", "zone_rollback", "payout_rollback", "missing_clock"])
def test_an_old_purchase_is_not_assigned_to_a_restarted_or_unverifiable_run(boundary):
    saves = progressing_saves()
    if boundary == "new_run":
        for _, state in saves[8:]:
            state["ascensions"] += 1
            state["run_started_ms"] = saves[8][0] * 1000
    elif boundary == "zone_rollback":
        saves[8][1]["run_zone"] = 510
    elif boundary == "payout_rollback":
        saves[8][1]["pending"] = "90"
    else:
        saves[8][1].pop("play_seconds")
    assert last_upgrade_outcome(saves) is None


def test_further_carry_milestone_replaces_previous_measurement():
    saves = progressing_saves()
    for _, state in saves[9:]:
        state["heroes"]["7"]["level"] = "2125"
    result = last_upgrade_outcome(saves)
    assert (result.before_level, result.after_level) == (2100, 2125)
    assert result.first.stamp == saves[9][0]
    assert result.gained_souls == Decimal(6)
