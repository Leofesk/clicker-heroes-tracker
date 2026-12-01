import pytest

from clicker_heroes_tracker.decisions import hero_review, next_action, observe_run, recommendation_checks
from clicker_heroes_tracker.hero_pace import sustained_boss_progress
from clicker_heroes_tracker.reports import game_report
from .scenarios import run_history


def progress(saves):
    observation = observe_run(saves[-1][1], saves, window=900, income_only=True)
    return sustained_boss_progress(observation)


def test_counts_cleared_bosses_in_each_window_and_ignores_duplicate_saves():
    saves = run_history(offsets=[0, 30, 60, 60, 90, 120], zones=[104, 110, 114, 114, 120, 124])
    assert progress(saves) == (120, 20)
    assert progress(saves[1:]) is None


def test_irregular_saves_use_observed_windows_and_their_actual_duration():
    offsets = [0, 30, 61, 93, 120, 150]
    assert progress(run_history(offsets=offsets, zones=[100, 110, 120, 130, 140, 150])) == (150, 50)
    # Two bosses from 0 to 61 seconds fall just below two per minute.
    assert progress(run_history(offsets=offsets, zones=[100, 105, 110, 120, 130, 140])) is None


@pytest.mark.parametrize("zones", [
    [100, 101, 105, 125, 145],  # An earlier slow minute can be masked by a later burst.
    [100, 125, 145, 149, 154],  # Only one boss, at 150, in the latest minute.
    [100, 115, 130, 155, 155],  # A fresh stall after a burst in the same minute.
])
def test_slow_intervals_and_current_plateau_keep_the_hero_choice(zones):
    assert progress(run_history(offsets=[0, 30, 60, 90, 120], zones=zones)) is None


@pytest.mark.parametrize("interruption", ["away", "pause", "new_run", "conflicting_duplicate"])
def test_interrupted_frontier_progress_needs_a_new_window(interruption):
    saves = run_history(offsets=[0, 30, 60, 90, 120], zones=[100, 110, 120, 130, 140])
    if interruption == "away":
        saves[-2][1]["currentZoneHeight"] = "100"
    elif interruption == "pause":
        saves[-1][1]["play_seconds"] -= 25
    elif interruption == "new_run":
        saves[-1][1]["run_number"] = 2
        saves[-2][1]["run_number"] = 1
    else:
        stamp, state = saves[-2]
        saves.insert(-2, (stamp, {**state, "run_zone": 125, "currentZoneHeight": "125"}))
    assert progress(saves) is None


def test_accumulated_plateau_and_missing_autosave():
    assert progress(run_history(offsets=[0, 30, 60, 90, 105, 120], zones=[100, 110, 120, 140, 140, 140])) is None
    assert progress(run_history(offsets=[0, 30, 60, 136], zones=[100, 110, 120, 150])) is None


def test_fast_push_keeps_the_purchase_optional_then_restores_it_at_a_boss():
    heroes = {"7": {"level": "200", "epicLevel": "2"}, "20": {"level": "200", "epicLevel": "5"}}
    saves = run_history(offsets=range(0, 151, 30), zones=[304, 314, 324, 334, 344, 344],
                        gold="3e50", heroes=heroes, run_number=1)
    state = saves[-2][1]
    fast = next_action(state, [], saves[:-1])
    assert fast.kind == "optional_hero" and fast.title == "Продолжайте продвижение"
    assert "40" in fast.reason and fast.upgrades
    check = hero_review(state, fast)
    assert check.status == "ok" and fast.upgrades[0][0] in check.label
    assert "золота" in check.detail
    checks = recommendation_checks(state, [], saves[:-1], fast)
    assert next(c for c in checks if c.kind == "farm").status == "ok"
    assert game_report(saves[:-1], [], action=fast)["совет_на_момент_сохранения"]["покупка_по_желанию"] == check.detail
    stopped = next_action(saves[-1][1], [], saves)
    assert stopped.kind == "hero" and stopped.upgrades == fast.upgrades


def test_fast_push_preserves_actionable_ancient_purchase_priority():
    saves = run_history(offsets=range(0, 121, 30), zones=[304, 314, 324, 334, 344], gold="3e50", heroSouls="5000",
                        heroes={"7": {"level": "200", "epicLevel": "2"}}, run_number=1)
    assert next_action(saves[-1][1], [], saves).kind == "ancients"
