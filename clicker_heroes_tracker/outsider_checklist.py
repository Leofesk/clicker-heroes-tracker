"""Render Driej's supplied targets against the Outsiders in the current save."""
from decimal import Decimal
from html import escape

from .decisions import number
from .math_game import OUTSIDERS, affordable, outsider_cost


# The first seven match the spending order in decisions.outsider_purchase.
# The last two can have invested souls even though the model targets zero.
ORDER = (6, 7, 8, 10, 2, 5, 3, 9, 1)
EFFECT = {
    1: "Усиливает бонусы режима Idle.",
    2: "Уменьшает стоимость прокачки патриархов.",
    3: "Увеличивает урон героев.",
    5: "Увеличивает награду в душах героев за первобытных боссов.",
    6: "Усиливает сокращение числа монстров на зону.",
    7: "Усиливает бонус к шансу встретить первобытного босса.",
    8: "Усиливает снижение здоровья боссов.",
    9: "Усиливает прибавку ко времени боя с боссом.",
    10: "Усиливает бонус к шансу встретить сундук.",
}


def _row(kind, label, reason, levels, price_label, cost, *, first=False):
    return (f'<li class="ch-buy{" ch-buy-first" if first else ""}"><div class="ch-buy-main">'
            f'<small class="ch-buy-priority">{label}</small>'
            f'<strong class="ch-buy-name">{escape(OUTSIDERS[kind])}</strong>'
            f'<p class="ch-buy-reason">{reason}</p></div>'
            f'<div class="ch-buy-levels"><small>Сейчас → цель</small><b>{levels}</b></div>'
            f'<div class="ch-buy-cost"><small>{price_label}</small><b>{number(cost)}</b></div></li>')


def outsider_plan_html(state, budget, zone, plan):
    """Show purchases funded by one wallet and the separate full-respec scenario."""
    total = int(Decimal(state["ancientSoulsTotal"]))
    wallet = int(Decimal(state["ancientSouls"]))
    remaining = wallet
    spent_from_zero = 0
    purchases, allocation, matching = [], [], []
    has_higher_target = False
    for kind in ORDER:
        current = int(Decimal(state["outsiders"].get(str(kind), {}).get("level", 0)))
        target = plan[kind]
        invested = outsider_cost(current, kind)
        price = outsider_cost(target, kind)
        spent_from_zero += price
        name = escape(OUTSIDERS[kind])
        if current == target:
            matching.append(f"{name} — {number(target)}")
            continue

        levels = f"{number(current)} → {number(target)}"
        if target < current:
            label = "Снизить при перераспределении"
            reason = f"В плане высвобождается древних душ — {number(invested - price)}."
        else:
            has_higher_target = True
            label = "Поднять при перераспределении"
            reason = EFFECT[kind]
            if budget == total and remaining:
                available = invested + remaining
                reachable = min(target, available if kind == 3 else affordable(available))
                if reachable > current:
                    cost = outsider_cost(reachable, kind) - invested
                    remaining -= cost
                    first = not purchases
                    note = reason
                    if reachable < target:
                        note += f" Полная цель плана — {number(target)}."
                    purchases.append(_row(kind, "Купить сначала" if first else "Купить затем", note,
                                          f"{number(current)} → {number(reachable)}", "Цена покупки", cost,
                                          first=first))
        allocation.append(_row(kind, label, reason, levels, "Цена цели с нуля", price))

    parts = ['<section class="ch-purchases" aria-label="Распределение древних душ">',
             f'<p>Целевая зона <b>{number(zone)}</b> · бюджет плана <b>{number(budget)}</b> древних душ.</p>']
    if budget != total:
        parts.append(f'<p>Расчёт для заданного бюджета. В сохранении заработано древних душ — {number(total)}, '
                     f'свободно — {number(wallet)}.</p>')
    elif purchases:
        parts.extend(('<h4 class="ch-buy-title">Покупки на свободные древние души</h4>',
                      f'<p>На балансе {number(wallet)} · на покупки {number(wallet - remaining)} · '
                      f'останется {number(remaining)}.</p>',
                      '<ol class="ch-buy-list" aria-label="Порядок покупок">' + "".join(purchases) + '</ol>'))
    elif has_higher_target:
        parts.append(f'<p>Свободно древних душ — {number(wallet)}. Текущего остатка недостаточно '
                     'для повышения уровня по этому плану.</p>')

    title = "План после полного перераспределения"
    if purchases:
        parts.append(f'<details class="ch-buy-done"><summary>{title}</summary>')
    else:
        parts.append(f'<h4 class="ch-buy-title">{title}</h4>')
    parts.append(f'<p>Вложить по плану {number(spent_from_zero)} древних душ · '
                 f'останется {number(budget - spent_from_zero)}.</p>')
    if allocation:
        parts.append('<ul class="ch-buy-list" aria-label="Цели после перераспределения">'
                     + "".join(allocation) + '</ul>')
    else:
        parts.append('<p>✓ Все уровни чужаков уже совпадают с планом.</p>')
    if matching:
        parts.append(f'<details class="ch-buy-done"><summary>Уже по плану ({len(matching)})</summary>'
                     f'<p>{" · ".join(matching)}</p></details>')
    if purchases:
        parts.append('</details>')
    return "".join(parts) + '</section>'
