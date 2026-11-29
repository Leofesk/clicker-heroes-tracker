from html import unescape

from clicker_heroes_tracker.math_game import OUTSIDERS, outsider_plan
from clicker_heroes_tracker.outsider_checklist import outsider_plan_html


def snapshot(levels, free, total):
    return {"outsiders": {str(i): {"level": str(n)} for i, n in levels.items()},
            "ancientSouls": str(free), "ancientSoulsTotal": str(total)}


def targets(levels):
    return {**dict.fromkeys(OUTSIDERS, 0), **levels}


def test_first_purchase_and_next_purchase_share_one_wallet():
    # Borb level 1 costs 1 from zero. Its next level costs 2.
    # Phandoryss costs one per level and can use the one remaining soul.
    state = snapshot({6: 1, 1: 2}, free=3, total=7)
    html = unescape(outsider_plan_html(state, 7, 1234, targets({6: 2, 3: 4})))
    immediate, respec = html.split("<summary>План после полного перераспределения</summary>")
    assert immediate.index("Borb") < immediate.index("Phandoryss")
    assert "1 → 2" in immediate and "0 → 1" in immediate
    assert "Полная цель плана — 4" in immediate and "0 → 4" not in immediate
    assert "на покупки 3" in immediate and "останется 0" in immediate
    assert "Цена покупки</small><b>2</b>" in immediate
    assert "Xyliqil" not in immediate
    assert "Xyliqil" in respec and "2 → 0" in respec and "Снизить при перераспределении" in respec
    assert "высвобождается древних душ — 3" in respec
    assert "Цена цели с нуля</small><b>3</b>" in respec and "0 → 4" in respec


def test_unspent_souls_cannot_include_hypothetical_refunds():
    state = snapshot({1: 2}, free=0, total=3)
    html = outsider_plan_html(state, 3, 100, targets({6: 2}))
    assert "Купить сначала" not in html and "Свободно древних душ — 0" in html
    assert "0 → 2" in html and "2 → 0" in html
    assert "Цена цели с нуля" in html


def test_hypothetical_budget_is_never_treated_as_cash_in_hand():
    state = snapshot({}, free=3, total=3)
    html = outsider_plan_html(state, 100, 5000, outsider_plan(100, 5000))
    assert "бюджет плана <b>100</b>" in html and "Целевая зона <b>5 000</b>" in html
    assert "В сохранении заработано древних душ — 3, свободно — 3" in html
    assert "Купить сначала" not in html and "Цена покупки" not in html
    assert "План после полного перераспределения" in html


def test_existing_levels_and_zero_allocations_do_not_propose_purchases():
    state = snapshot({3: 2}, free=0, total=2)
    html = outsider_plan_html(state, 2, 100, targets({3: 2}))
    assert "Все уровни чужаков уже совпадают" in html
    assert "Phandoryss — 2" in html and "Xyliqil — 0" in html
    assert "Купить сначала" not in html and "ch-buy-first" not in html


def test_forecast_handles_large_decimals_and_escaped_english_names():
    state = snapshot({}, free=0, total=0)
    budget = 10**100
    html = outsider_plan_html(state, budget, 5460000, targets({2: 1, 3: budget - 1}))
    assert "Chor&#x27;gorloth" in html and "Phandoryss" in html
    assert "1.0000e100" in html and "останется 0" in html
