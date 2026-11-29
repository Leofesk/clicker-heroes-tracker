from decimal import Decimal

import pytest

from clicker_heroes_tracker.decisions import next_action
from clicker_heroes_tracker.math_game import ANCIENTS
from clicker_heroes_tracker.reports import compare_current_run, event_rows, game_report, soul_scale, timeline_points
from .scenarios import run_history


def event(run, earned, cycle=0):
    return dict(kind="ascension", cycle=cycle, run=run, started=0, ended=7200000, zone=130, souls=str(earned))


def test_event_rate_and_delta_only_compare_adjacent_runs_in_same_cycle():
    rows = event_rows([event(12, 100), event(13, 150), event(15, 500), event(0, 1200, cycle=1)])
    assert [r["К прошлому забегу"] for r in rows] == ["—", "50", "—", "—"]
    assert rows[1]["Душ героев в час"] == "75" and rows[1]["Забег"] == "14"


def test_charts_break_at_offline_gaps_and_resets():
    saves = run_history(offsets=[0, 60, 600, 650, 685])
    saves[-1][1]["ascensions"] += 1
    points = timeline_points(saves)
    assert [p["segment"] for p in points] == ["1", "1", "2", "2", "3"]
    assert len(timeline_points(saves, 42)) == 0
    assert soul_scale(Decimal("1e10000")) == 10000


@pytest.mark.parametrize(("key", "restored"), [("run_zone", 2), ("play_seconds", 5), ("pending", "3")])
def test_timeline_breaks_at_restores_but_keeps_a_farming_detour(key, restored):
    saves = run_history(offsets=[0, 30, 60])
    saves[1][1]["currentZoneHeight"] = "10"
    saves[2][1][key] = restored
    assert [p["segment"] for p in timeline_points(saves)] == ["1", "1", "2"]


def test_compact_export_includes_history_and_only_gameplay_fields():
    saves = run_history(offsets=[0, 60], rewards=[125, 145])
    state = saves[-1][1]
    state["account"] = "secret"
    state["heroes"]["20"]["uid"] = "secret"
    report = game_report(saves, [dict(event(0, 100), auth="secret")])
    assert "secret" not in str(report)
    history = report["история"]
    points = [dict(zip(history["поля"], point)) for point in history["снимки"]]
    assert [(p["unix_s"], p["pending"]) for p in points] == [(s[0], s[1]["pending"]) for s in saves]
    assert report["состояние"]["heroes"]["20"] == {"level": "150", "epicLevel": "0", "название": "Аменхотеп"}


def test_exported_ascension_reason_uses_game_names_and_preserves_legacy_bonus_keys():
    inventory = {"capacity": 4, "equipped": 3, "bag": 0, "idle_bonuses": ["Libertas", "Siyalatas"]}
    saves = run_history(offsets=range(0, 901, 60), relic_inventory=inventory)
    action = next_action(saves[-1][1], [], saves)
    report = game_report(saves, [], action=action)
    reason = report["совет_на_момент_сохранения"]["почему"]
    assert action.kind == "ascend" and reason == action.reason
    assert ANCIENTS[5] in reason and "Siyalatas" not in reason
    assert set(report["состояние"]["relic_inventory"]["idle_bonuses"]) == {"Libertas", "Siyalatas"}


def test_report_identifies_relic_to_rescue_from_bag_without_exporting_item_identifiers():
    inventory = {"capacity": 4, "equipped": 0, "bag": 1, "complete": True, "idle_bonuses": [],
                 "pieces": [{"slot": 5, "name": "Тестовый амулет", "known": True,
                             "protected": False, "bonuses": {"24": "4"}, "uid": "private-id"}]}
    saves = run_history(offsets=range(0, 901, 60), relic_inventory=inventory)
    action = next_action(saves[-1][1], [], saves)
    assert action.kind == "ascend" and "Тестовый амулет" in action.reason
    report = game_report(saves, [], action=action)
    assert report["реликвии_для_idle"]["замены"][0]["из_ячейки"] == 5
    assert "private-id" not in str(report)


def comparison_saves(stamps, zones, **fields):
    return [(t, dict({"transcensions": 1, "ascensions": 6, "run_number": 1, "run_started_ms": 1_000_250,
                      "run_zone": z, "pending": "1e900"}, **fields)) for t, z in zip(stamps, zones)]


def previous_run(**fields):
    return dict({"kind": "ascension", "cycle": 1, "run": 0, "ended": 1_000_250, "started": 800_000,
                 "zone": 140, "souls": "123"}, **fields)


def test_previous_record_crossing_is_bounded_by_real_saves():
    saves = comparison_saves([1005, 1065, 1125], [120, 140, 154])
    comparison = compare_current_run(saves, [previous_run()])
    assert (comparison.previous_number, comparison.run_number) == (1, 2)
    assert comparison.previous_souls == 123
    assert (comparison.previous_zone, comparison.current_zone, comparison.zones_left) == (140, 154, 0)
    assert (comparison.return_state, comparison.earliest_s, comparison.latest_s) == ("bounded", 4, 66)


def test_early_unobserved_return_and_gap_are_labelled():
    late = compare_current_run(comparison_saves([1400], [154]), [previous_run()])
    assert (late.return_state, late.earliest_s, late.latest_s) == ("upper_only", None, 401)
    gap = compare_current_run(comparison_saves([1005, 1400], [100, 154]), [previous_run()])
    assert (gap.return_state, gap.earliest_s, gap.latest_s) == ("gap", 4, 401)
    pending = compare_current_run(comparison_saves([1065], [139]), [previous_run()])
    assert pending.zones_left == 1 and pending.return_state == "pending" and pending.latest_s is None


def test_legacy_selected_zone_can_prove_the_goal_was_passed_only():
    saves = comparison_saves([1050, 1100, 1180], [None, None, 156])
    saves[0][1]["currentZoneHeight"] = "100"  # The player could have revisited an old zone.
    saves[1][1]["currentZoneHeight"] = "141"
    observed = compare_current_run(saves, [previous_run()])
    assert (observed.return_state, observed.earliest_s, observed.latest_s) == ("upper_only", None, 101)
    saves[1][1]["currentZoneHeight"] = "140"  # Selecting the boss does not prove it was defeated.
    assert compare_current_run(saves, [previous_run()]).latest_s == 181


def test_comparison_must_identify_a_direct_same_cycle_predecessor():
    saves = comparison_saves([1005, 1065], [120, 140])
    assert compare_current_run(saves, [previous_run()], cycle=0) is None
    assert compare_current_run(saves, [previous_run(cycle=0)]) is None
    assert compare_current_run(saves, [previous_run(run=4)]) is None
    assert compare_current_run(saves, [previous_run(ended=1_001_000)]) is None
    earlier = previous_run(ended=990_000, started=700_000, souls="11")
    assert compare_current_run(saves, [previous_run(), earlier]).previous_souls == 123
    assert compare_current_run(saves, [earlier, previous_run(ended=995_000)]) is None
    legacy = comparison_saves([1050], [140], run_number=None)
    assert compare_current_run(legacy, [previous_run()]).run_number == 2
    assert compare_current_run(legacy, [earlier]) is None
    assert compare_current_run(comparison_saves([1050], [5], run_number=0), [previous_run()]) is None


def test_missing_frontier_or_start_keeps_reward_comparison_only():
    no_frontier = compare_current_run(comparison_saves([1050], [None]), [previous_run()])
    assert no_frontier.return_state == "unknown" and no_frontier.zones_left is None
    no_start = compare_current_run(comparison_saves([1050], [140], run_started_ms=None), [previous_run()])
    assert no_start.return_state == "unknown" and no_start.latest_s is None
    no_target = compare_current_run(comparison_saves([1050], [140]), [previous_run(zone=0)])
    assert no_target.previous_zone is None and no_target.return_state == "unknown"


def test_rollback_or_conflicting_run_boundary_discards_earlier_crossing():
    saves = comparison_saves([1010, 1020, 1030, 1040], [120, 150, 140, 145])
    restored = compare_current_run(saves, [previous_run()])
    assert (restored.return_state, restored.latest_s) == ("upper_only", 31)
    saves[2][1]["run_started_ms"] -= 1000
    other_run = compare_current_run(saves, [previous_run()])
    assert (other_run.return_state, other_run.latest_s) == ("upper_only", 41)


def zone_samples(run, points, **fields):
    start = (800, 1000)[run]
    return [(start + elapsed, dict({
        "transcensions": 1, "ascensions": 5 + run, "run_number": run,
        "run_started_ms": start * 1000, "run_zone": zone, "pending": str(souls),
    }, **fields)) for elapsed, zone, souls in points]


def test_same_zone_compares_first_saves_at_highest_common_frontier():
    # Farming more souls at the same frontier must not change the arrival comparison.
    old = zone_samples(0, [(10, 12, 8), (60, 33, 40), (70, 33, 50), (110, 45, 72)])
    new = zone_samples(1, [(12, 12, 16), (42, 33, 56), (60, 33, 60), (70, 40, 80)])
    comparison = compare_current_run(old + new, [previous_run(ended=1_000_000)])
    match = comparison.same_zone
    assert match.zone == 33
    assert (match.previous_souls, match.current_souls, match.change_percent) == (40, 56, 40)
    assert (match.previous_elapsed_s, match.current_elapsed_s) == (60, 42)
    assert (comparison.previous_zone, comparison.previous_souls) == (140, 123)
    assert comparison.current_zone == 40


@pytest.mark.parametrize(("before", "after", "expected"), [
    ("8e900", "6e900", Decimal("-25")),
    (32, 32, Decimal("0")),
    (0, 32, None),
    (0, 0, None),
])
def test_same_zone_percentage_uses_previous_reward_as_base(before, after, expected):
    saves = zone_samples(0, [(9, 5, before)]) + zone_samples(1, [(8, 5, after)])
    match = compare_current_run(saves, [previous_run(ended=1_000_000)]).same_zone
    assert (match.previous_souls, match.current_souls) == (Decimal(before), Decimal(after))
    assert match.change_percent == expected


def test_same_zone_requires_an_exact_positive_frontier_in_both_runs():
    new = zone_samples(1, [(1, 0, 0), (24, 38, 24), (39, 44, 33)])
    # The two zones bracketing 38 cannot supply its exact reward. A selected zone
    # from an old snapshot is also insufficient evidence of the frontier.
    old = zone_samples(0, [(1, 0, 0), (14, 36, 8), (30, 40, 25)])
    old += zone_samples(0, [(40, None, 30)], currentZoneHeight="44")
    for history in (old + new, new):
        comparison = compare_current_run(history, [previous_run(ended=1_000_000)])
        assert comparison.same_zone is None
        assert comparison.previous_souls == 123


@pytest.mark.parametrize("identity", [
    {"transcensions": 0}, {"run_number": 2}, {"run_started_ms": 780_000},
])
def test_same_zone_excludes_other_runs_and_restored_copies(identity):
    old = zone_samples(0, [(15, 36, 8), (30, 40, 25)], **identity)
    new = zone_samples(1, [(12, 36, 11), (14, 40, 41)])
    assert compare_current_run(old + new, [previous_run(ended=1_000_000)]).same_zone is None


@pytest.mark.parametrize("restored_run", [0, 1])
def test_same_zone_excludes_points_from_before_a_rollback(restored_run):
    restored = [(12, 24, 3), (39, 42, 40), (47, 18, 1), (63, 48, 60)]
    other_run = [(7, 24, 6), (25, 42, 51)]
    old = zone_samples(0, restored if restored_run == 0 else other_run)
    new = zone_samples(1, restored if restored_run == 1 else other_run)
    assert compare_current_run(old + new, [previous_run(ended=1_000_000)]).same_zone is None


def test_same_zone_restarts_at_restored_play_clock_even_if_frontier_is_equal():
    old = zone_samples(0, [(50, 42, 60), (65, 42, 55), (100, 46, 72)])
    for (_, state), played in zip(old, [180, 120, 155]):
        state["play_seconds"] = played
    new = zone_samples(1, [(40, 42, 66)], run_started_ms=1_000_250)
    match = compare_current_run(old + new, [previous_run()]).same_zone
    assert (match.zone, match.previous_souls, match.current_souls) == (42, 55, 66)
    assert (match.previous_elapsed_s, match.current_elapsed_s, match.change_percent) == (65, 39, 20)


def test_last_old_save_and_first_new_save_can_share_ascension_second():
    old = zone_samples(0, [(200, 140, 123)])
    new = zone_samples(1, [(0, 0, 0), (80, 140, 164)], run_started_ms=1_000_250)
    match = compare_current_run(old + new, [previous_run()]).same_zone
    assert (match.zone, match.previous_souls, match.current_souls) == (140, 123, 164)
