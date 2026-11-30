import pytest

from clicker_heroes_tracker.decisions import assess_ascension, next_action, observe_run, recommendation_checks
from clicker_heroes_tracker.math_game import ANCIENTS
from clicker_heroes_tracker.pace_panel import ascension_income_html, pace_html
from .scenarios import run_history


@pytest.mark.parametrize(("changes", "age", "expected"), [
    ({"offsets": [0, 60, 120, 180, 240, 299]}, 0, "waiting"),
    ({"zones": [500, 500, 500, 500, 501, 502]}, 0, "moving"),
    ({"rewards": [9800, 9800, 9800, 9800, 9800, 10000]}, 0, "moving"),
    ({}, 120, "slow"),
    ({"offsets": range(0, 601, 60)}, 0, "slow"),
    ({"offsets": range(0, 901, 60)}, 0, "critical"),
    ({"offsets": range(0, 601, 60)}, 121, "stale"),
    ({"offsets": range(0, 601, 60), "can_ascend": False}, 0, "slow"),
    ({"offsets": [0, 60, 120, 180, 240, 300, 600]}, 0, "waiting"),
])
def test_pace_panel_signal_uses_fresh_observations_and_confirmed_reset(changes, age, expected):
    saves = run_history(**changes)
    stamp, state = saves[-1]
    observation = observe_run(state, saves)
    action = next_action(state, [], saves, observation=observation)
    checks = recommendation_checks(state, [], saves, action, observation=observation)
    urgent = any(check.status == "critical" for check in checks)
    panel = pace_html(observation, stamp + age, critical_stall=urgent)
    assert f'data-state="{expected}"' in panel.partition(">")[0]


def test_incomplete_window_cannot_show_critical_signal():
    saves = run_history(offsets=[0, 60])
    stamp, state = saves[-1]
    panel = pace_html(observe_run(state, saves), stamp, critical_stall=True)
    assert 'data-state="waiting"' in panel.partition(">")[0]


def test_income_panel_distinguishes_a_single_save_and_a_measured_zero():
    saves = run_history(offsets=range(0, 901, 60))
    first = ascension_income_html(assess_ascension(saves[0][1], saves[:1]))
    assert "Нужны два сохранения" in first and "+0 душ" not in first
    last = ascension_income_html(assess_ascension(saves[-1][1], saves))
    assert "+0 душ (0 %)" in last and ANCIENTS[5] in last


def test_first_run_income_panel_tracks_boss_reward_and_zone_progress():
    saves = run_history(offsets=range(0, 901, 60), run_number=0, ancients={})
    before_boss = dict(saves[0][1], primalSouls="1", run_zone=100)
    first = ascension_income_html(assess_ascension(before_boss, [(saves[0][0], before_boss)]))
    assert "первобытного босса" in first
    measured = ascension_income_html(assess_ascension(saves[-1][1], saves))
    assert "Новых зон за окно — 0" in measured and ANCIENTS[5] not in measured


def test_return_after_day_off_needs_fifteen_minutes_of_new_saves():
    saves = run_history(offsets=range(0, 901, 60))
    previous = assess_ascension(saves[-1][1], saves)
    assert previous.ready
    assert "ожидаем новое сохранение" in ascension_income_html(previous, stale=True)
    last_stamp, last_state = saves[-1]
    for active in (0, *range(60, 900, 60), 899, 900):
        stamp = last_stamp + 86400 + active
        state = dict(last_state, play_seconds=last_state["play_seconds"] + active)
        saves.append((stamp, state))
        assessment = assess_ascension(state, saves)
        assert assessment.observation.elapsed == active
        assert (next_action(state, [], saves, ascension=assessment).kind == "ascend") == (active == 900)
        if active == 0:
            panel = ascension_income_html(assessment)
            assert "Собрано 0:00 из 15:00" in panel and "+0 душ" not in panel
