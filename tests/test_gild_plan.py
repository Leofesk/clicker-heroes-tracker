from decimal import Decimal as D

import pytest

from clicker_heroes_tracker.decisions import GAME_DATA, gild_review, gild_target, next_action, observe_run
from clicker_heroes_tracker.gild_plan import _best_quantity
from .scenarios import run_history


def test_partial_chiron_transfer_fits_the_balance_and_requires_a_boss_wall():
    # 1 Dec: 8,779 souls, 295 gilds outside Chiron, stalled at zone 2934.
    heroes = {
        "7": {"level": "200", "epicLevel": "291"},
        "35": {"level": "1500", "epicLevel": "4"},
        "36": {"level": "1175", "epicLevel": "2"},
    }
    setup = dict(heroSouls="8779", gold="0", heroes=heroes,
                 ancients={"5": {"level": "13338"}, "16": {"level": "174645673"},
                           "28": {"level": "13332"}})
    saves = run_history(**setup, zones=[2934] * 6)
    state = saves[-1][1]
    action = next_action(state, [], saves)
    assert action.kind == "gilds" and "часть позолоты" in action.title and "Хирон" in action.title
    for text in ("109 из 295", "8 720", "остаток на балансе — 59", "автоатаки"):
        assert text in action.reason
    check = gild_review(state, GAME_DATA, action, observation=observe_run(state, saves))
    assert check.status == "recommended" and check.detail == action.reason
    for zone in (2932, 2935):
        elsewhere = run_history(**setup, zones=[zone] * 6)
        assert next_action(elsewhere[-1][1], [], elsewhere).kind != "gilds"


def test_claim_then_recalculate_real_recipients_without_waiting_for_a_wall():
    heroes = {"7": {"level": "2000", "epicLevel": "50", "upgradeDamageMultiplier": "20"},
              "20": {"level": "150", "epicLevel": "0"}}
    saves = run_history(offsets=[0], heroes=heroes, unopened_gilds=3, heroSouls="160", gold="1e50",
                        ancients={"5": {"level": "2000"}, "16": {"level": "4000000"}})
    state = saves[-1][1]
    action = next_action(state, [], saves)
    assert "Откройте позолоту" in action.title and "3 шт." in action.title
    assert "Самурай" in action.reason
    state["unopened_gilds"] = 0
    heroes["7"]["epicLevel"] = "51"
    heroes["20"]["epicLevel"] = "2"
    action = next_action(state, [], saves)
    assert action.kind == "gilds" and "2 из 2" in action.reason and "160 душ" in action.reason
    state["heroSouls"] = "0"
    assert next_action(state, [], saves).kind != "gilds"
    heroes["20"]["epicLevel"] = "0"
    heroes["7"]["epicLevel"] = "53"
    assert gild_review(state, GAME_DATA, None).status == "ok"


@pytest.mark.parametrize(("unopened", "zones", "status"), [
    (3, [500, 501, 502, 503, 504, 505], "ok"),
    (20, [500] * 6, "ok"),
    (21, [500] * 6, "recommended"),
    (21, [500, 501, 502, 503, 504, 505], "ok"),
    (33, [500, 501, 502, 503, 504, 505], "ok"),
    (34, [500, 501, 502, 503, 504, 505], "recommended"),
    (40, [500, 510, 520, 530, 540, 550], "ok"),
    (1, [504] * 6, "ok"),
    (20, [504] * 6, "ok"),
    (21, [504] * 6, "recommended"),
])
def test_batch_gild_thresholds_follow_damage_and_pace(unopened, zones, status):
    saves = run_history(zones=zones, unopened_gilds=unopened, gold="1e50",
                        heroes={"7": {"level": "2000", "epicLevel": "670"}})
    state = saves[-1][1]
    action = next_action(state, [], saves)
    check = gild_review(state, GAME_DATA, action, observation=observe_run(state, saves))
    assert check.status == status
    assert (action.kind == "gilds") == (status != "ok")
    if unopened == 3:
        assert "0,45 %" in check.detail and "21 шт." in check.detail and "34 шт." in check.detail
    if unopened == 40:
        assert "быстро" in check.detail


def test_batch_adjusts_to_new_gild_count_and_uses_uninterrupted_boss_timer():
    saves = run_history(zones=[504] * 6, unopened_gilds=3, gold="1e50",
                        heroes={"7": {"level": "2000", "epicLevel": "1000"}})
    state = saves[-1][1]
    state["heroes"] = {"7": {"level": "2025", "epicLevel": "1000"}}
    pace = observe_run(state, saves)
    assert pace.elapsed == 0
    assert "31 шт." in gild_review(state, GAME_DATA, None, observation=pace).detail
    assert next_action(state, [], saves).kind != "gilds"
    state["unopened_gilds"] = 31
    assert next_action(state, [], saves).kind == "gilds"


@pytest.mark.parametrize(("outside", "step", "expected"), [(2, 0, False), (50, 0, True), (50, 10, False)])
def test_transfer_skips_tiny_gains_and_fast_progress(outside, step, expected):
    heroes = {"7": {"level": "2000", "epicLevel": "670", "upgradeDamageMultiplier": "20"},
              "20": {"level": "150", "epicLevel": str(outside)}}
    saves = run_history(zones=[504 + step * i for i in range(6)], heroes=heroes,
                        unopened_gilds=0, heroSouls="8000", gold="1e50",
                        ancients={"5": {"level": "2000"}, "16": {"level": "4000000"}})
    assert (next_action(saves[-1][1], [], saves).kind == "gilds") == expected


def test_small_batch_does_not_hide_a_large_transfer_to_the_new_carry():
    heroes = {"7": {"level": "2000", "epicLevel": "100", "upgradeDamageMultiplier": "20"},
              "20": {"level": "150", "epicLevel": "1"}}
    saves = run_history(offsets=[0], heroes=heroes, unopened_gilds=1, heroSouls="8000", gold="1e50",
                        ancients={"5": {"level": "2000"}, "16": {"level": "4000000"}})
    state = saves[-1][1]
    assert gild_review(state, GAME_DATA, None).status == "ok"
    heroes["20"]["epicLevel"] = "50"
    action = next_action(state, [], saves)
    assert "Перенесите" in action.title and "24 из 50" in action.reason
    assert "накоплено 1 шт." in action.reason


@pytest.mark.parametrize(("initial", "soul_factor", "per_gild", "donors", "limit"), [
    (100, 800, 40, [(10, 4), (0, 3)], 7),  # An interior maximum; buying all costs too much DPS.
    (500, 300, 10, [(200, 1), (0, 2)], 3),  # Losing a strong donor can outweigh the whole move.
    (5000, 100000, 30, [(100, 4), (0, 40)], 23),
    (100, 20000, 50, [(200, 1), (0, 10)], 11),  # Worst donor is depleted before weaker ones.
])
def test_grouped_search_matches_individual_transfers(initial, soul_factor, per_gild, donors, limit):
    ordered = sorted((loss for loss, n in donors for _ in range(n)), reverse=True)
    totals = [(initial + per_gild * i - sum(ordered[:i])) * (soul_factor - 80 * i)
              for i in range(limit + 1)]
    best = totals.index(max(totals))
    actual, ratio = _best_quantity(D(initial), D(soul_factor), D(per_gild), donors, limit)
    assert actual == best and ratio == D(totals[best]) / totals[0]


def test_gild_target_uses_the_developed_hero_when_the_next_chart_hero_is_weak():
    saves = run_history(offsets=[0], gold="4.31525e235", heroes={
        "37": {"level": "1525", "epicLevel": "2"}, "38": {"level": "200", "epicLevel": "5"}})
    assert gild_target(saves[0][1], GAME_DATA) == ("Молох", 1000, 1525, 5)


@pytest.mark.parametrize(("gold", "expected"), [("3e211", "gilds"), ("1e214", "hero")])
def test_wall_prefers_the_stronger_of_two_affordable_purchases(gold, expected):
    saves = run_history(zones=[2934] * 6, heroSouls="8779", gold=gold,
                        heroes={"36": {"level": "1175", "epicLevel": "2", "upgradeDamageMultiplier": "20"},
                                "7": {"level": "0", "epicLevel": "295"}},
                        ancients={"5": {"level": "13338"}, "16": {"level": "174645673"},
                                  "28": {"level": "13332"}})
    state = saves[-1][1]
    action = next_action(state, [], saves)
    check = gild_review(state, GAME_DATA, action, observation=observe_run(state, saves))
    assert action.kind == expected
    assert check.status == ("recommended" if expected == "gilds" else "ok")
    if expected == "gilds":
        assert check.detail == action.reason and "109 из 295" in action.reason
    else:
        assert "не меньший" in check.detail


@pytest.mark.parametrize(("balance", "status"), [("240", "recommended"), ("239", "unknown")])
def test_late_chart_full_transfer_still_works_with_its_estimation_limit(balance, status):
    saves = run_history(zones=[3999] * 6, gold="0", heroSouls=balance,
                        ancients={"5": {"level": "2000"}, "16": {"level": "4000000"}},
                        heroes={"20": {"level": "150", "epicLevel": "3"},
                                "47": {"level": "116000", "epicLevel": "7"}})
    state = saves[-1][1]
    check = gild_review(state, GAME_DATA, None, observation=observe_run(state, saves))
    assert check.status == status
    if status == "recommended":
        assert "всю позолоту" in check.label and "по таблице" in check.detail
