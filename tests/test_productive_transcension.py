import pytest

from clicker_heroes_tracker.decisions import next_action, recommendation_checks
from .scenarios import run_history


def action(saves):
    return next_action(saves[-1][1], [], saves)


def test_direct_option_survives_the_intermediate_ascension_with_the_same_reward():
    # December 1, zone 4184: a recent upgrade interrupted the short pace
    # observation while the completed 15-minute window still supported a reset.
    before = run_history(offsets=range(0, 901, 60), zones=[4184] * 16,
                         as_now=18, as_gain_runs=2, as_at_run_start=13, as_banked=13)
    for _, state in before[-5:]:
        state["heroes"] = {**state["heroes"], "7": {"level": "1500"}}
    after = run_history(offsets=[0], zones=[0], as_now=18, as_gain_runs=3,
                        as_at_run_start=18, as_banked=18, can_ascend=False, rewards=[0])
    direct, fresh = action(before), action(after)
    assert direct.kind == fresh.kind == "consider_transcension"
    assert direct.title == fresh.title == "Можно сделать Преодоление за 18 древних душ"
    assert "Текущий забег тоже принёс прирост" in direct.reason and "можно вознестись" in direct.reason
    assert "продолжить начавшийся забег" in fresh.reason and "тоже принёс" not in fresh.reason
    checks = {c.kind: c for c in recommendation_checks(before[-1][1], [], before, direct)}
    assert checks["transcend"].status == "recommended" and "можно" in checks["transcend"].label
    assert checks["ascend"].status == "ok" and "отложите" not in checks["ascend"].label


@pytest.mark.parametrize(("completed", "start", "banked", "expected"), [
    (2, 18, 13, "ascend"), (2, None, 18, "ascend"), (2, None, None, "ascend"),
    (2, None, 13, "consider_transcension"), (1, 13, 13, "ascend"),
    (3, 13, 18, "transcend"), (3, 18, 13, "consider_transcension"), (4, 18, 18, "transcend"),
])
def test_only_genuine_as_growth_adds_one_current_run(completed, start, banked, expected):
    saves = run_history(offsets=range(0, 901, 60), as_now=18, as_gain_runs=completed,
                        as_at_run_start=start, as_banked=banked)
    assert action(saves).kind == expected


@pytest.mark.parametrize("completed", [2, 3])
def test_early_economic_reset_remains_optional_even_on_fourth_productive_run(completed):
    saves = run_history(offsets=range(0, 361, 60), zones=[4174] * 5 + [4177, 4182],
                        gold="1e290", as_now=18, as_at_run_start=13, as_gain_runs=completed,
                        relic_inventory={"bag": 0, "equipped": 1, "capacity": 4})
    choice = action(saves)
    assert choice.kind == "consider_transcension"
    for text in ("душ/ч", "18 древних душ", "исчезнут все реликвии"):
        assert text in choice.reason


@pytest.mark.parametrize("changes", [{"can_transcend": False}, {"as_now": 0}, {"power": "24"}])
def test_unavailable_zero_payout_or_late_cycle_preserves_ascension(changes):
    saves = run_history(offsets=range(0, 901, 60), **({"as_now": 18, "as_banked": 13, "as_gain_runs": 3} | changes))
    assert action(saves).kind == "ascend"
