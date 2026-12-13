from decimal import Decimal as D

import pytest

from clicker_heroes_tracker.decisions import ObservationPoint, RunObservation, next_action, number
from clicker_heroes_tracker.run_efficiency import run_efficiency
from .scenarios import run_history


END = 1_796_123_603


def observed(*samples):
    points = tuple(ObservationPoint(END + offset, 500, D(pending)) for offset, pending in samples)
    return RunObservation(points, 900, "")


def test_five_minutes_compare_with_whole_run_even_when_fifteen_minutes_are_incomplete():
    state = {"run_started_ms": "1796122958797"}
    obs = observed((-330, 100), (-290, 175), (-200, 190), (-100, 195), (0, 200))
    comparison = run_efficiency(state, obs)
    assert comparison.recent_seconds == 330 and comparison.gained_souls == 100
    assert comparison.recent_rate == D(100) * 3600 / 330
    assert comparison.run_rate == D(200) * 3_600_000 / 644_203
    assert comparison.slower_than_run and "5 мин 30 с" in comparison.detail(number)


def test_same_reward_is_zero_recent_income_and_old_offline_time_counts_in_run_rate():
    state = {"run_started_ms": (END - 7200) * 1000}
    obs = observed((-300, 240), (-180, 240), (-60, 240), (0, 240))
    comparison = run_efficiency(state, obs)
    assert comparison.gained_souls == comparison.recent_rate == 0
    assert comparison.run_rate == 120 and comparison.slower_than_run


def test_exact_cutoff_and_equal_rates_do_not_signal_a_slowdown():
    state = {"run_started_ms": (END - 600) * 1000}
    obs = observed((-330, 80), (-300, 100), (-180, 160), (-60, 190), (0, 200))
    comparison = run_efficiency(state, obs)
    assert comparison.recent_seconds == 300
    assert comparison.recent_rate == comparison.run_rate == 1200
    assert not comparison.slower_than_run


@pytest.mark.parametrize("started", [None, "", 0, -1, "NaN", "Infinity", "1.5", (END - 299) * 1000])
def test_invalid_or_inconsistent_run_start_skips_comparison(started):
    assert run_efficiency({"run_started_ms": started}, observed((-300, 10), (0, 20))) is None


@pytest.mark.parametrize("samples", [
    (), ((-299, 10), (0, 20)), ((-300, -10), (0, 20)), ((-300, 20), (0, 10)),
    ((-300, 0), (0, 0)), ((-300, "NaN"), (0, 100)), ((-300, 10), (0, "Infinity")),
])
def test_incomplete_observation_or_invalid_reward_skips_comparison(samples):
    assert run_efficiency({"run_started_ms": (END - 600) * 1000}, observed(*samples)) is None


def test_slow_income_can_offer_an_early_reset_between_bosses_then_yield_to_fast_income():
    saves = run_history(offsets=range(0, 661, 60), zones=[4174] * 5 + [4177, 4182, 4183, 4186, 4191, 4196, 4197],
                        rewards=[10000] * 7 + [30000] * 5, gold="1e290")
    def advice(count):
        return next_action(saves[count - 1][1], [], saves[:count])
    assert advice(5).kind == "farm"  # Less than a full income sample.
    while_slow = advice(7)
    assert while_slow.kind == "consider_ascension" and "достиг зоны 4182" in while_slow.reason
    assert advice(8).kind == "farm"  # A new payout makes the last minutes more productive.
    assert advice(12).kind == "farm"  # The old boss is outside the comparison window.


def test_slow_damage_on_an_unfinished_regular_zone_can_also_make_farming_unproductive():
    saves = run_history(zones=[4181] * 6, currentZoneHeight="4182", gold="1e290")
    action = next_action(saves[-1][1], [], saves)
    assert action.kind == "consider_ascension" and "0 душ/ч" in action.reason
    assert "босса" not in action.reason


@pytest.mark.parametrize("changes", [
    {"can_ascend": False}, {"run_number": 0}, {"ancients": {}}, {"run_started_ms": None},
    {"currentZoneHeight": "4000"}, {"heroSouls": "1e13"},
])
def test_unavailable_or_low_value_resets_and_detours_do_not_promote_early_ascension(changes):
    saves = run_history(zones=[4174] * 6, gold="1e290", **changes)
    assert next_action(saves[-1][1], [], saves).kind != "consider_ascension"


def test_long_boss_stall_offers_smaller_reset_only_after_continuous_flat_play():
    saves = run_history(offsets=range(0, 1801, 60), zones=[4174] * 31, gold="1e290",
                        ancients={"5": {"level": "40"}, "16": {"level": "1600"}})
    state = saves[-1][1]
    action = next_action(state, [], saves)
    assert action.kind == "consider_ascension" and "30 минут" in action.reason
    assert next_action(state, [], saves[1:]).kind == "farm"
    assert next_action(state, [], saves[:5] + saves[8:]).kind == "farm"
    saves[0][1]["pending"] = "4999"
    assert next_action(state, [], saves).kind == "farm"
    saves[0][1]["pending"] = "5000"
    state["ancients"]["5"]["level"] = "100"
    assert next_action(state, [], saves).kind == "farm"
