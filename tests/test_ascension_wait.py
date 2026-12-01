from dataclasses import replace
from decimal import Decimal as D

from clicker_heroes_tracker.decisions import AscensionAssessment, ObservationPoint, RunObservation, assess_ascension
from .scenarios import run_history


def test_countdown_uses_the_first_reward_within_one_percent_even_after_smaller_payouts():
    saves = run_history(offsets=range(0, 1501, 60), rewards=[9800] * 10 + [9900] * 5 + [10000] * 11)
    for count, expected in ((16, 600), (25, 60), (26, 0)):
        assessment = assess_ascension(saves[count - 1][1], saves[:count])
        assert assessment.decision_wait_seconds == expected
        assert assessment.ready == (expected == 0)
    assert "10 мин" in assess_ascension(saves[15][1], saves[:16]).wait_detail()


def test_partial_window_after_gap_uses_only_active_contiguous_history():
    saves = run_history(offsets=[0, 60, 120, 1000, 1060])
    assessment = assess_ascension(saves[-1][1], saves)
    assert assessment.decision_wait_seconds == 840
    assert "14 мин" in assessment.wait_detail()
    for changed in (replace(assessment, current_level=None), replace(assessment, can_ascend=False),
                    replace(assessment, after_level=assessment.current_level),
                    replace(assessment, first_run=True, first_boss_reward=False)):
        assert changed.decision_wait_seconds is None
        assert changed.wait_detail() == ""


def test_first_run_countdown_accounts_for_progress_and_ignores_gild_changes():
    saves = run_history(offsets=range(0, 901, 60), zones=[157] * 7 + [158] * 5 + [159] * 4,
                        run_number=0, ancients={})
    for _, state in saves[-2:]:
        state["heroes"]["20"]["epicLevel"] = "1"
    assessment = assess_ascension(saves[-1][1], saves)
    assert assessment.decision_wait_seconds == 420


def test_countdown_uses_exact_one_percent_boundary_for_large_payouts():
    points = tuple(ObservationPoint(t, 200, D(reward)) for t, reward in (
        (0, "98999999999999999999999999999999"), (47, "99000000000000000000000000000000"),
        (90, "100000000000000000000000000000000")))
    assessment = AscensionAssessment(RunObservation(points, 900, ""), D(1), D(3), True)
    assert assessment.decision_wait_seconds == 857


def test_reset_advice_reports_recent_movement_after_a_confirmed_wall():
    saves = run_history(offsets=range(0, 1081, 60), zones=[3574] * 15 + [3578, 3584, 3584, 3584])
    def assessment(count):
        return assess_ascension(saves[count - 1][1], saves[:count])

    assert assessment(16).ready
    assert "3574 до 3578 (+4)" in assessment(16).reason()
    assert "3574 до 3584 (+10)" in assessment(17).resumed_progress_note()
    assert not assessment(15).resumed_progress_note()
    assert not assessment(19).resumed_progress_note()
    moving = run_history(offsets=range(0, 901, 60), zones=range(500, 516))
    steady = assess_ascension(moving[-1][1], moving)
    assert steady.ready and not steady.resumed_progress_note()
