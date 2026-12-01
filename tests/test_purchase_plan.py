from decimal import Decimal as D

import pytest

from clicker_heroes_tracker.decisions import plan_ancients
from clicker_heroes_tracker.math_game import ANCIENTS, DIMINISHING
from clicker_heroes_tracker.purchase_plan import plan_purchases


def state_with(levels, chor=2):
    return {"ancients": {str(k): {"level": str(v)} for k, v in levels.items()},
            "outsiders": {"2": {"level": str(chor)}}, "power": "2.4373", "cycle_zone_record": 1200}


def test_lagging_gold_precedes_secondary_bonuses_and_morgulis_is_last():
    state = state_with({16: 1024, 13: 2, 5: 32, 28: 19, 4: 6, 8: 2, 9: 31, 12: 300, 15: 1})
    budget = D(700_000)
    targets, spent, reserve = base = plan_ancients(state, budget)
    result = plan_purchases(state, budget, base)
    ids = [row.id for row in result.purchases]
    assert ids[:4] == [8, 4, 5, 9]
    assert ids.index(28) > ids.index(5) and ids.index(13) > ids.index(28)
    assert ids[-1] == 16
    assert [r.priority for r in result.purchases] == list(range(1, len(ids) + 1))
    assert all(r.target == targets[r.id] and r.add == r.target - r.current > 0
               and r.reason and r.name == ANCIENTS[r.id] for r in result.purchases)
    assert result.spent == sum(r.cost for r in result.purchases) == spent
    assert result.budget == budget and result.remaining == budget - spent >= result.reserve == reserve
    assert {r.id for r in result.completed} == {12}
    assert result.completed[0].priority is None
    assert 15 not in ids


@pytest.mark.parametrize("budget", [D(100), D(500_000), D("1e1000")])
def test_rows_match_discounted_calculator_prices_and_reserve_without_morgulis(budget):
    state = state_with({4: 18, 5: 32, 8: 22, 13: 6, 21: 8, 28: 12})
    base = plan_ancients(state, budget)
    result = plan_purchases(state, budget, base)
    assert result.spent == base[1] and result.reserve == base[2] <= result.remaining
    for row in result.purchases:
        before, after = int(row.current), int(row.target)
        if row.id in DIMINISHING:
            price = 2 ** (after + 1) - 2 ** (before + 1)
        else:
            price = (after - before) * (before + after + 1) // 2
        exact_discounted = (price * 9025 + 9999) // 10000
        assert int(row.cost) >= exact_discounted
        if budget < D("1e20"):
            assert int(row.cost) == exact_discounted


def test_current_save_completes_equal_or_surpassed_targets_and_prices_only_the_rest():
    state = state_with({4: 10, 5: 21, 8: 20, 15: 99, 16: 0}, chor=0)
    saved_targets = {4: D(11), 5: D(20), 8: D(20), 9: D(5), 15: D(99), 16: D(3)}
    plan = plan_purchases(state, 20, (saved_targets, D(14), D(0)))
    assert [(r.id, r.current, r.target, r.add, r.cost) for r in plan.purchases] == [(4, 10, 11, 1, 11)]
    assert [(r.id, r.add, r.cost) for r in plan.completed] == [(5, 0, 0), (8, 0, 0)]
    assert plan.remaining == 9


def test_no_siyalatas_has_no_plan_or_completed_targets():
    state = state_with({4: 7})
    budget = D(123)
    result = plan_purchases(state, budget, plan_ancients(state, budget))
    assert result.purchases == result.completed == ()
    assert result.remaining == result.reserve == budget and result.spent == 0


@pytest.mark.parametrize("balance", [7_120_628, 9_024_999, 9_025_000])
def test_steam_morgulis_purchase_requires_a_full_minimum_batch(balance):
    # At exponent 11, Steam rejects quantities below 10,000,000 even via V.
    # The next valid square target is exactly one minimum batch away.
    target = 400_000**2
    state = state_with({5: 500_000, 16: target - 10_000_000})
    result = plan_purchases(state, balance, plan_ancients(state, balance))
    if balance < 9_025_000:
        assert not result.purchases
    else:
        assert [(row.id, row.add, row.target, row.cost) for row in result.purchases] == [
            (16, 10_000_000, target, 9_025_000),
        ]
