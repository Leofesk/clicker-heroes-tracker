from decimal import Decimal as D

from clicker_heroes_tracker.decisions import next_action, observe_run
from clicker_heroes_tracker.run_efficiency import compare_rates
from .scenarios import run_history


def scenario(growth=100):
    history, events = [], []
    for run in range(5):
        start = 1000 + run * 1200
        events.append(dict(kind="ascension", cycle=1, run=run, ended=start * 1000, zone=6204, souls="100"))
        for elapsed in range(0, 961, 60):
            level = 6550 if elapsed <= 660 else 6575
            reward = 0 if elapsed < 600 else 100 if elapsed <= 660 else 100 + growth
            state = snapshot(start, elapsed, level, reward)
            history.append((start + elapsed, state))
    for elapsed in range(0, 901, 60):
        history.append((10000 + elapsed, snapshot(10000, elapsed, 6550, 5000)))
    return history, events


def snapshot(start, elapsed, level, reward):
    heroes = {"39": {"level": "200", "upgradeDamageMultiplier": "14", "epicLevel": "0"},
              "40": {"level": str(level), "upgradeDamageMultiplier": "10.5", "epicLevel": "500"}}
    return run_history(offsets=[elapsed], zones=[6204], rewards=[reward], heroes=heroes,
                       run_started_ms=start * 1000, gold="3e429")[0][1]


def test_forecast_includes_ramp_time_and_waiting_for_gold():
    saves, events = scenario()
    state = saves[-1][1]
    obs = observe_run(state, saves)
    forecast = compare_rates(state, events, saves, obs, D(4), wait=300)
    assert forecast.runs == forecast.purchases == 5
    assert forecast.seconds == 600
    assert forecast.restart == forecast.continuation == 30000
    assert compare_rates(state, events[:1], saves, obs, D(4)) is None
    assert compare_rates(state, events, saves, obs, D(1000)) is None
    # A missing minute plus a second missing minute invalidates one purchase.
    incomplete = [row for row in saves if row[0] not in (1720, 1780)]
    assert compare_rates(state, events, incomplete, obs, D(4)) is None


def test_profitable_upgrade_has_one_trial_and_no_second_delay():
    saves, events = scenario()
    action = next_action(saves[-1][1], events, saves)
    assert action.kind == "hero" and "60 000 душ/ч" in action.reason and "30 000 душ/ч" in action.reason
    for elapsed in range(960, 1261, 60):
        state = snapshot(10000, elapsed, 6575, 5000)
        saves.append((10000 + elapsed, state))
        action = next_action(state, events, saves)
        assert action.kind == ("farm" if elapsed < 1260 else "ascend")
    state["pending"] = "6000"
    assert next_action(state, events, saves).kind != "ascend"


def test_reset_wins_when_upgrades_failed_or_margin_is_too_small():
    for growth in (0, 60):
        saves, events = scenario(growth)
        action = next_action(saves[-1][1], events, saves)
        assert action.kind == "ascend" and "30 000 душ/ч" in action.reason


def gild_history():
    saves, events = scenario()
    for stamp, state in saves:
        hero = state["heroes"]["40"]
        if stamp < 10000:
            if hero["level"] == "6575":
                hero["epicLevel"] = "550"
            continue
        state["cycle_zone_record"] = 6204
        state["gold"] = "1e420"
        hero["level"] = str(6555 + (stamp - 10000) // 50)
    return saves, events


def test_gild_retry_is_bounded_even_if_the_milestone_is_bought():
    saves, events = gild_history()
    state = saves[-1][1]
    choice = next_action(state, events, saves)
    assert choice.kind == "farm" and "3:00" in choice.title and "111 шт." in choice.reason
    for elapsed in (960, 1020, 1080):
        state = snapshot(10000, elapsed, 6575, 5000)
        state["cycle_zone_record"] = 6204
        state["heroes"]["40"]["epicLevel"] = "611"
        saves.append((10000 + elapsed, state))
        action = next_action(state, events, saves)
        if elapsed < 1080:
            assert action.kind == "farm" and "Проверьте награды" not in action.reason
        else:
            assert action.kind == "ascend"


def test_gild_retry_requires_evidence_nearby_gold_and_unclaimed_rewards():
    saves, events = gild_history()
    state = saves[-1][1]
    state["unopened_gilds"] = 0
    assert next_action(state, events, saves).kind == "ascend"
    del state["unopened_gilds"]
    assert next_action(state, events, saves[4 * 17:]).kind == "ascend"
    for _, sample in saves[-16:]:
        sample["cycle_zone_record"] = 5090
    assert next_action(state, events, saves).kind == "ascend"
    for _, sample in saves[-16:]:
        sample["cycle_zone_record"] = 6204
        sample["heroes"]["40"]["level"] = "6560"
    assert next_action(state, events, saves).kind == "ascend"
