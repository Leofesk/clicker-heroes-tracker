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
