from decimal import Decimal

import pytest

from clicker_heroes_tracker.tracker import read_state


@pytest.fixture
def save():
    return {
        "numWorldResets": 4, "numberOfTranscensions": 1, "numAscensionsThisTranscension": 2,
        "highestFinishedZone": 125, "currentZoneHeight": 104, "highestFinishedZonePersist": 290,
        "pretranscendentHighestFinishedZone": 380, "startTimestamp": 100000, "totalPlayTime": "500.9",
        "heroCollection": {"heroes": {"20": {"level": "2000"}}},
        "ancients": {"ancients": {"5": {"level": 5, "spentHeroSouls": "40"}}},
        "outsiders": {"outsiders": {}}, "gold": "3e19",
        "heroSoulsSacrificed": "100", "ancientSoulsTotal": 10,
        "heroSouls": "20", "primalSouls": "839",
    }


def test_current_run_and_reset_rewards(save):
    state = read_state(save)
    assert state["run_zone"] == 125
    assert state["zone_record"] == 380
    assert (state["run_started_ms"], state["play_seconds"], state["run_number"]) == (100000, 500, 2)
    assert state["sacrificed_hs"] == "100"
    # floor(5 log10(160)) = 11. With 840 pending souls the total reaches 1000.
    assert (state["as_banked"], state["as_now"]) == (1, 5)
    assert state["as_next_hs"] == "585"
    assert state["can_ascend"] and state["can_transcend"]


def test_missing_or_locked_reset_conditions(save):
    save["numberOfTranscensions"] = 0
    save["pretranscendentHighestFinishedZone"] = 0
    save["currentZoneHeight"] = 300
    save["highestFinishedZone"] = 299
    save["heroCollection"]["heroes"]["20"]["level"] = "149"
    del save["heroSoulsSacrificed"]
    del save["startTimestamp"]
    del save["numAscensionsThisTranscension"]
    save["totalPlayTime"] = "NaN"
    state = read_state(save)
    assert not state["can_ascend"] and not state["can_transcend"]
    assert state["as_now"] is None and state["as_banked"] is None
    assert state["as_next_hs"] is None
    assert state["run_started_ms"] is None and state["run_number"] is None
    assert state["play_seconds"] is None
    save["heroCollection"]["heroes"]["20"]["level"] = "150"
    save["gold"] = "1"
    save["highestFinishedZone"] = 300
    state = read_state(save)
    assert not state["can_ascend"] and state["can_transcend"]


def test_productive_completed_runs_of_current_cycle(save):
    def run(start, end, finished=True):
        return {"heroSoulsStart": start, "heroSoulsEnd": end, "startTime": 1,
                "endTime": 2 if finished else 1}

    runs = {"0": run(0, 50), "1": run(50, 100), "2": run(100, 900),
            "3": run(900, 1000), "4": run(1000, 10000, False)}
    cycle = {"id": 1, "ascensions": runs}
    save["stats"] = {"currentTranscension": cycle, "transcensions": {
        "0": {"id": 0, "ascensions": {"0": run(0, 1000000)}}, "1": cycle}}
    assert read_state(save)["as_gain_runs"] == 2


def test_late_game_transcension_souls(save):
    save["heroSouls"] = "1e1500"
    save["primalSouls"] = "1e2000"
    state = read_state(save)
    assert state["as_banked"] == 7490
    assert state["as_now"] == 9990
    assert Decimal("5.84893e1999") < Decimal(state["as_next_hs"]) < Decimal("5.84894e1999")


@pytest.mark.parametrize(("held", "earned", "reward", "gap"), [
    ("0", 0, 0, "2"),
    ("999", 10, 4, "1"),
    ("1000", 10, 5, "585"),
    ("1584", 10, 5, "1"),
    ("1585", 10, 6, "927"),
    ("100", 15, 0, "1485"),  # Previously earned souls may exceed the estimate.
    ("9" * 85, 410, 14, "1"),  # Immediately below an exact giant power of ten.
])
def test_next_soul_counts_from_all_earned_not_from_unspent(save, held, earned, reward, gap):
    save.update(heroSouls=held, heroSoulsSacrificed=0, primalSouls=0,
                ancientSoulsTotal=earned, ancientSouls=0)
    save["ancients"]["ancients"] = {}
    save["heroCollection"]["heroes"] = {}
    state = read_state(save)
    assert (state["as_now"], state["as_next_hs"]) == (reward, gap)


def test_threshold_includes_investments_and_pending_once(save):
    # The fixture totals exactly 10^6 after the pending 440,000 souls and
    # the three souls from hero levels. The all-time counters are distractors.
    save.update(heroSouls="7000", heroSoulsSacrificed="5e5", primalSouls="440000",
                ancientSoulsTotal=27, ancientSouls=0, totalHeroSouls="9e8",
                totalHeroSoulsFromAscensions="8e8")
    save["ancients"]["ancients"]["5"]["spentHeroSouls"] = "52997"
    save["heroCollection"]["heroes"]["20"]["level"] = "6400"
    state = read_state(save)
    assert (state["as_banked"], state["as_now"], state["as_next_hs"]) == (1, 3, "584894")


@pytest.mark.parametrize("missing", ["primalSouls", "spentHeroSouls", "level", "heroSouls", "ancientSoulsTotal"])
def test_next_soul_hides_unknown_inputs(save, missing):
    if missing == "spentHeroSouls":
        del save["ancients"]["ancients"]["5"][missing]
    elif missing == "level":
        del save["heroCollection"]["heroes"]["20"][missing]
    else:
        del save[missing]
    state = read_state(save)
    assert state["as_now"] is None and state["as_next_hs"] is None


@pytest.mark.parametrize("spent", ["-1", "NaN", "Infinity"])
def test_invalid_investment_cannot_make_a_forecast(save, spent):
    save["ancients"]["ancients"]["5"]["spentHeroSouls"] = spent
    assert read_state(save)["as_next_hs"] is None


def test_fractional_lifetime_ancient_souls_cannot_make_a_forecast(save):
    save["ancientSoulsTotal"] = "10.5"
    assert read_state(save)["as_next_hs"] is None


def test_huge_threshold_stays_compact(save):
    save["heroSouls"] = "1e100000"
    state = read_state(save)
    assert state["as_now"] == 499990
    assert Decimal(state["as_next_hs"]).adjusted() == 99999
    assert len(state["as_next_hs"]) < 120


@pytest.mark.parametrize(("purchased", "gold", "expected"), [
    ("83", "1.92e19", True),
    ("83", "1.91e19", False),
    ("82", "2.15e19", False),
    ("82", "2.16e19", True),
    ("76", "2.22e19", True),
])
def test_ascension_only_charges_missing_prerequisites(save, purchased, gold, expected):
    save.update(upgrades={purchased: True}, gold=gold)
    assert read_state(save)["can_ascend"] is expected


@pytest.mark.parametrize(("rerolls", "banked", "reward", "gap"), [
    ("0", 1, 1, "91"),  # 160 banked + 1 pending; next threshold is 252.
    ("839", 4, 5, "585"),  # 999 banked + 1 pending reaches 1000.
    ("840", 5, 5, "584"),
])
def test_transcension_adds_spent_reroll_souls_once(save, rerolls, banked, reward, gap):
    save["ancients"]["rerollSoulsSpent"] = rerolls
    save["primalSouls"] = 0
    state = read_state(save)
    assert (state["as_banked"], state["as_now"], state["as_next_hs"]) == (banked, reward, gap)


@pytest.mark.parametrize("rerolls", [None, "-1", "NaN", "Infinity"])
def test_invalid_reroll_counter_cannot_make_a_transcension_forecast(save, rerolls):
    save["ancients"]["rerollSoulsSpent"] = rerolls
    state = read_state(save)
    assert state["as_banked"] is state["as_now"] is state["as_next_hs"] is None


def test_current_ascension_baseline_belongs_to_the_same_cycle_and_run(save):
    row = {"id": 2, "transcensionId": 1, "heroSoulsStart": "900"}
    save["stats"] = {"currentAscension": row}
    state = read_state(save)
    assert state["as_at_run_start"] == 5 and state["as_total_hs"] == "1000"
    row["id"] = 1
    assert "as_at_run_start" not in read_state(save)
    row.update(id=2, transcensionId=0)
    assert "as_at_run_start" not in read_state(save)
