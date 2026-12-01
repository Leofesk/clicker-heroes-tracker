from dataclasses import replace
from decimal import Decimal as D

from clicker_heroes_tracker.calculator_ui import ancient_purchases_html
from clicker_heroes_tracker.purchase_plan import PurchasePlan, PurchaseRow


def test_future_checklist_shows_one_first_step_targets_costs_and_separate_completed_goals():
    first = PurchaseRow(5, "Досвидос", D(20), D(150), D(130), D(11115), "Урон в простое.", 1)
    second = PurchaseRow(16, "Моргулис", D(100), D(500), D(400), D(400), "После остальных.", 2)
    reached = PurchaseRow(4, "Либертас", D(48), D(48), D(0), D(0), "Золото в простое.")
    plan = PurchasePlan((first, second), (reached,), D(16000), D(11515), D(0), D(4485))
    html = ancient_purchases_html(plan, after_ascension=True, budget_parts=(D(320), D(15680)))
    assert html.count('class="ch-buy ch-buy-first"') == 1
    assert "Первая покупка после Вознесения" in html and "Первая покупка сейчас" not in html
    assert html.index("Досвидос") < html.index("Моргулис") < html.index("Либертас")
    assert "20 → 150" in html and "V · 130 ур." in html and "11 115" in html
    assert '<details class="ch-buy-done">' in html and html.count("✓") == 1
    assert "16 000" in html and "4 485" in html
    assert "320 на балансе + 15 680 за Вознесение" in html
    current = ancient_purchases_html(plan, after_ascension=False)
    assert "Первая покупка сейчас" in current and "после Вознесения" not in current


def test_exact_large_target_and_escaped_names_and_reasons():
    row = PurchaseRow(4, "<Либертас>", D(9), D("12345678901234567"), D("12345678901234558"),
                      D("1e1000"), "<script>выгода</script>", 1)
    plan = PurchasePlan((row,), (), D("2e1000"), row.cost, D(100), D("1e1000"))
    html = ancient_purchases_html(plan, after_ascension=False)
    assert "1.2345678901234567e16" in html and "Из остатка в резерве" in html
    assert "&lt;Либертас&gt;" in html and "&lt;script&gt;" in html
    assert "<script>" not in html and "✓" not in html
    empty = ancient_purchases_html(replace(plan, purchases=()), after_ascension=True)
    assert "дополнительных покупок" in empty and "Первая покупка" not in empty and "✓" not in empty


def test_scientific_display_keeps_the_exact_v_input():
    row = PurchaseRow(16, "Моргулис", D(9_753_745_673), D(189_901_593_729), D(180_147_848_056),
                      D(162_583_432_871), "После остальных.", 1)
    plan = PurchasePlan((row,), (), D(162_583_470_643), row.cost, D(0), D(37_772))
    html = ancient_purchases_html(plan, after_ascension=False, scientific=True)
    assert "9.7537e9 → 1.899e11" in html
    assert "1.6258e11" in html and "3.7772e4" in html
    assert "1.8015e11 ур. · V <code>180147848056</code>" in html
