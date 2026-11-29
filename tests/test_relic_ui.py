from types import SimpleNamespace

from clicker_heroes_tracker.relic_ui import relic_items_html


def test_item_verdicts_match_slots_and_mass_salvage_only_appears_with_the_plan():
    inventory = {"capacity": 4, "equipped": 1, "bag": 1, "complete": True, "pieces": [
        {"slot": 5, "name": "Кольцо <новое>", "bonuses": {"24": "8"}, "level": 6, "salvage_cores": 60},
        {"slot": 2, "name": "Перстень", "bonuses": {"24": "4"}, "level": 4, "salvage_cores": 20},
    ]}
    plan = SimpleNamespace(rows=[
        SimpleNamespace(slot=2, action="Оставьте", detail="Бонус действует", status="ok"),
        SimpleNamespace(slot=5, action="Наденьте", detail="Свободна ячейка 1", status="recommended"),
    ], salvage_note="Сначала экипируйте кольцо.")
    html = relic_items_html(inventory, plan, fold=True)
    assert html.index("Экипировка · 1") < html.index("Перстень") < html.index("Сумка · 1") < html.index("Кольцо &lt;новое&gt;")
    assert "Либертас +8" in html and "Свободна ячейка 1" in html and plan.salvage_note in html
    assert "Кузнечных ядер за всю текущую сумку — 60" in html
    assert "Кузнечных ядер" not in relic_items_html(dict(inventory, complete=False), plan)
    transcend = relic_items_html(inventory, plan, transcend=True)
    assert "Либертас +8" in transcend
    assert "Наденьте" not in transcend and plan.salvage_note not in transcend and "ядер" not in transcend
    assert relic_items_html(None, plan) == ""
