from decimal import Decimal

import pytest

from clicker_heroes_tracker.decisions import next_action, recommendation_checks
from clicker_heroes_tracker.math_game import ANCIENTS

from .scenarios import run_history


def decision(snapshots):
    return next_action(snapshots[-1][1], [], snapshots)


def test_five_minutes_of_stalled_farming_does_not_trigger_ascension():
    assert decision(run_history()).kind == "farm"
    assert decision(run_history(offsets=range(0, 901, 60))).kind == "ascend"


def test_three_zones_without_income_in_ninety_seconds_do_not_decide_ascension():
    saves = run_history(offsets=[0, 30, 60, 90], zones=[240, 241, 242, 243])
    action = decision(saves)
    assert action.kind == "farm"
    assert "1:30 из 15:00" in action.reason
    assert "отложите вознесение" not in action.reason.lower()
    states = checklist_statuses(saves)
    assert states["farm"] == "ok" and states["ascend"] == "unknown"


@pytest.mark.parametrize("changes", [
    {"offsets": [0]},
    {"zones": [500, 504, 509, 515, 522, 530]},
    {"rewards": [100, 200, 400, 800, 1600, 3200]},
    {"can_ascend": False},
    {"pending": "0", "primalSouls": "0"},
    {"offsets": [0, 3600, 3660]},
])
def test_farm_without_evidence_for_a_profitable_reset(changes):
    assert decision(run_history(**changes)).kind == "farm"


def test_measure_stall_within_one_run():
    snapshots = run_history()
    for _, state in snapshots[-2:]:
        state["ascensions"] += 1
        state["run_started_ms"] = snapshots[-2][0] * 1000
    assert decision(snapshots).kind == "farm"


def test_spend_available_souls_on_idle_ancients():
    snapshots = run_history(offsets=[0], heroSouls="24", pending="0", primalSouls="0")
    action = decision(snapshots)
    assert action.kind == "ancients"
    assert dict(action.upgrades) == {ANCIENTS[5]: Decimal(4), ANCIENTS[16]: Decimal(16)}


def test_first_transcension_is_ready_after_unlock():
    snapshots = run_history(offsets=[0], transcensions=0, power="0", ancientSoulsTotal="0",
                            as_now=12, can_transcend=True)
    assert decision(snapshots).kind == "transcend"


def test_entering_zone_300_before_beating_boss_keeps_farming():
    snapshots = run_history(offsets=[0], currentZoneHeight="300", run_zone=299,
                            zone_record=299, transcensions=0, ancientSoulsTotal="0",
                            power="0", as_now=12, can_transcend=False)
    assert decision(snapshots).kind == "farm"


@pytest.mark.parametrize(("qualifying_runs", "tp", "action"), [
    (3, "2.4373", "consider_transcension"),
    (0, "2.4373", "ascend"),
    (3, "24.01", "ascend"),
])
def test_repeat_transcension_depends_on_reward_history_and_stage(qualifying_runs, tp, action):
    snapshots = run_history(offsets=range(0, 901, 60), as_now=8, as_gain_runs=qualifying_runs, power=tp)
    assert decision(snapshots).kind == action


def test_reward_building_runs_with_fast_progress_continue_pushing():
    snapshots = run_history(as_now=8, as_gain_runs=3, zones=[500, 503, 505, 510, 514, 520])
    assert decision(snapshots).kind == "farm"


def test_late_game_stall_checks_previous_runs_from_same_cycle():
    snapshots = run_history(offsets=range(0, 901, 60), as_now=8, as_gain_runs=7, power="24.5")
    events = [{"kind": "ascension", "zone": 500, "cycle": 0},
              {"kind": "ascension", "zone": 502, "cycle": 1}]
    state = snapshots[-1][1]
    assert next_action(state, events, snapshots).kind == "ascend"
    events.append({"kind": "ascension", "zone": 501, "cycle": 1})
    assert next_action(state, events, snapshots).kind == "transcend"


def checklist_statuses(snapshots):
    state = snapshots[-1][1]
    checks = recommendation_checks(state, [], snapshots, decision(snapshots))
    statuses = {check.kind: check.status for check in checks}
    assert len(statuses) == len(checks)
    assert statuses.keys() == {"farm", "ancients", "ascend", "transcend", "outsiders", "relics"}
    assert set(statuses.values()) <= {"ok", "recommended", "critical", "unknown"}
    return statuses


def test_ancient_check_turns_green_after_buying_recommended_levels():
    snapshots = run_history(offsets=[0], heroSouls="24", pending="0", primalSouls="0")
    assert checklist_statuses(snapshots)["ancients"] == "recommended"
    stamp, before = snapshots[-1]
    after = {**before, "heroSouls": "0",
             "ancients": {"5": {"level": "4"}, "16": {"level": "16"}}}
    snapshots.append((stamp + 30, after))
    assert checklist_statuses(snapshots)["ancients"] == "ok"


def test_unavailable_ancient_plan_has_unknown_status():
    snapshots = run_history(offsets=[0], heroSouls="24", ancients={"16": {"level": "1"}})
    assert checklist_statuses(snapshots)["ancients"] == "unknown"


def test_critical_stall_requires_a_ready_ascension():
    snapshots = run_history(offsets=range(0, 901, 60))
    assert decision(snapshots[:11]).kind == "farm"
    assert checklist_statuses(snapshots[:11])["ascend"] not in {"recommended", "critical"}
    assert decision(snapshots).kind == "ascend"
    assert checklist_statuses(snapshots)["ascend"] == "critical"


def test_break_in_progress_window_restarts_critical_clock():
    snapshots = run_history(offsets=[0, 60, 1200, 1260, 1320, 1380, 1440, 1500])
    assert decision(snapshots).kind != "ascend"
    assert checklist_statuses(snapshots)["ascend"] not in {"recommended", "critical"}


def test_legacy_save_without_transcension_inputs_has_unknown_status():
    snapshots = run_history(offsets=[0])
    state = snapshots[-1][1]
    del state["can_transcend"], state["as_now"]
    assert checklist_statuses(snapshots)["transcend"] == "unknown"
