from decimal import Decimal

import pytest

from clicker_heroes_tracker.decisions import assess_ascension, next_action, observe_run, recent_progress
from .scenarios import run_history


def observe(saves):
    return observe_run(saves[-1][1], saves)


def test_equipped_bonus_change_restarts_hero_window_only():
    piece = {"slot": 1, "bonuses": {"3": "2.375"}}
    counts = {"equipped": 1, "capacity": 4, "bag": 0, "idle_bonuses": []}
    snapshots = run_history(offsets=range(0, 901, 60), relic_inventory={**counts, "pieces": [piece]})
    after = snapshots[-1][1]
    after["relic_inventory"] = {**counts, "bag": 1, "pieces": [piece, {"slot": 5, "bonuses": {"5": "2"}}]}
    assert observe(snapshots).complete
    after["relic_inventory"]["pieces"][0] = dict(piece, bonuses={"3": "2.5"})
    assert observe(snapshots).elapsed == 0
    assert assess_ascension(after, snapshots).observation.complete


def test_partial_window_counts_only_recorded_time():
    saves = run_history(offsets=[0, 58, 118, 118, 170], zones=[500, 500, 501, 501, 503])
    obs = observe(saves)
    assert not obs.stalled and not obs.complete and obs.progress is None
    assert obs.elapsed == 170
    assert obs.gained_zones == 3
    assert [p.stamp for p in obs.samples] == [s for s, _ in saves]
    assert observe(saves) == obs


def test_irregular_saves_roll_to_actual_sample_at_or_before_five_minutes():
    saves = run_history(offsets=[0, 53, 110, 167, 224, 281, 338, 395])
    obs = observe(saves)
    assert obs.samples[0].stamp == saves[1][0]
    assert obs.samples[-1].stamp == saves[-1][0]
    assert obs.elapsed == 342 and obs.complete
    assert recent_progress(saves[-1][1], saves) == obs.progress


@pytest.mark.parametrize(("first", "zones", "stalled"), [
    (9900, [500, 500, 500, 501, 501, 501], True),
    (9899, [500] * 6, False),
    (9900, [500, 500, 500, 500, 501, 502], False),
])
def test_five_minute_farm_thresholds_do_not_trigger_early_ascension(first, zones, stalled):
    saves = run_history(zones=zones, rewards=[first, first, 9950, 9950, 9950, 10000])
    obs = observe(saves)
    assert obs.reward_percent == Decimal(10000 - first) / 100
    assert obs.percent_at(obs.samples[0]) == 0
    assert obs.percent_at(obs.samples[2]) == Decimal(9950 - first) / 100
    assert obs.stalled == stalled
    assert next_action(saves[-1][1], [], saves).kind == "farm"


@pytest.mark.parametrize(("rewards", "pct"), [
    (["0"] * 6, 0),
    (["0"] * 3 + ["1e999"] * 3, 100),
    (["9.95e999"] * 5 + ["1e1000"], Decimal(".5")),
])
def test_zero_and_scientific_notation_rewards(rewards, pct):
    obs = observe(run_history(rewards=rewards))
    assert obs.reward_percent == pct


@pytest.mark.parametrize("what", ["hero", "gild", "ancient", "inactive", "new_run", "behind", "rollback"])
def test_break_resets_to_last_contiguous_samples(what):
    saves = run_history()
    for _, state in saves[-2:]:
        if what == "hero":
            state["heroes"]["7"] = {"level": "200", "epicLevel": "0"}
        elif what == "gild":
            state["heroes"]["7"] = {"level": "0", "epicLevel": "1"}
        elif what == "ancient":
            state["ancients"]["5"]["level"] = "3"
        elif what == "inactive":
            state["play_seconds"] -= 50
        elif what == "new_run":
            state["ascensions"] += 1
        elif what == "rollback":
            state["pending"] = "4900"
    if what == "behind":
        saves[-3][1]["currentZoneHeight"] = "450"
    obs = observe(saves)
    assert [p.stamp for p in obs.samples] == [stamp for stamp, _ in saves[-2:]]
    assert obs.elapsed == 60 and obs.reset_reason and not obs.complete


def test_gap_and_legacy_frontier():
    saves = run_history(offsets=[0, 300, 360, 420, 480])
    del saves[1][1]["run_zone"]
    obs = observe(saves)
    assert obs.elapsed == 120 and obs.reset_reason
    assert obs.samples[0].stamp == saves[2][0]
    state = saves[-1][1]
    del state["run_zone"]
    assert not observe(saves).samples
    assert not observe_run(state, []).samples


@pytest.mark.parametrize("missing_field", ["run_zone", "play_seconds"])
def test_legacy_save_cannot_turn_missing_play_into_confirmed_stall(missing_field):
    saves = run_history()
    del saves[1][1][missing_field]
    obs = observe(saves)
    assert obs.elapsed == 180 and not obs.complete
    assert next_action(saves[-1][1], [], saves).kind == "farm"


def test_legacy_copy_at_same_timestamp_does_not_interrupt_verified_window():
    saves = run_history(offsets=range(0, 601, 60))
    mixed = []
    for stamp, state in saves:
        legacy = {k: v for k, v in state.items() if k not in ("run_zone", "play_seconds")}
        mixed.extend([(stamp, legacy), (stamp, state), (stamp, legacy)])
    assert observe_run(saves[-1][1], mixed, window=600) == observe_run(saves[-1][1], saves, window=600)


def test_buying_outsider_or_pre_atlas_damage_hero_restarts_window():
    for key, num in (("outsiders", "3"), ("heroes", "2")):
        saves = run_history()
        for _, state in saves[-2:]:
            state[key] = {**state[key], num: {"level": "200", "epicLevel": "0"}}
        assert observe(saves).elapsed == 60


@pytest.mark.parametrize(("gilded", "elapsed"), [("5", 300), ("32", 60)])
def test_boss_stall_survives_gild_on_other_hero(gilded, elapsed):
    heroes = {"5": {"level": "200", "epicLevel": "1"}, "32": {"level": "1400", "epicLevel": "2"}}
    saves = run_history(gold="3e157", heroes=heroes, zones=[2104] * 6)
    for _, state in saves[-2:]:
        state["heroes"] = {**heroes, gilded: {**heroes[gilded], "epicLevel": "3"}}
    observation = observe(saves)
    assert observation.elapsed == elapsed
    assert observation.stalled == (gilded != "32")
