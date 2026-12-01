"""Russian checklist for manual Idle purchases based on the last save."""
from decimal import Decimal
from html import escape

from .purchase_plan import ORDER_NOTE, format_purchase_level


def _level(value):
    """Keep the exact level usable as a purchase target, even above 1e9."""
    value = Decimal(value)
    if value.adjusted() < 15:
        return format(value, ",.0f").replace(",", " ")
    return format_purchase_level(value)


def _scientific(value):
    if not value:
        return "0"
    coefficient, exponent = format(value, ".4E").split("E")
    return f"{coefficient.rstrip('0').rstrip('.')}e{int(exponent)}"


def _purchase_row(row, after_ascension, display, scientific):
    first = row.priority == 1
    priority = ""
    position = f'<span class="ch-buy-position" aria-hidden="true">{row.priority}.</span> '
    if first:
        first_label = "Первая покупка после Вознесения" if after_ascension else "Первая покупка сейчас"
        priority = f'<small class="ch-buy-priority">{first_label}</small>'
        position = ""
    quantity = format_purchase_level(row.add)
    if scientific:
        quantity = f'{display(row.add)} ур. · V <code>{quantity}</code>'
    else:
        quantity = f'V · {quantity} ур.'
    return (
        f'<li class="ch-buy{" ch-buy-first" if first else ""}"><div class="ch-buy-main">{priority}'
        f'<strong class="ch-buy-name">{position}{escape(row.name)}</strong>'
        f'<p class="ch-buy-reason">{escape(row.reason)}</p></div>'
        f'<div class="ch-buy-levels"><small>Сейчас → цель</small>'
        f'<b>{display(row.current)} → {display(row.target)}</b><span>{quantity}</span></div>'
        f'<div class="ch-buy-cost"><small>Цена в душах</small><b>{display(row.cost)}</b></div></li>'
    )


def ancient_purchases_html(plan, *, after_ascension, budget_parts=None, scientific=False):
    display = _scientific if scientific else _level
    title = "Покупки после Вознесения" if after_ascension else "Покупки на текущий баланс"
    balance = "Душ после Вознесения" if after_ascension else "Душ на балансе"
    totals = [(balance, plan.budget), ("На покупки", plan.spent), ("Останется", plan.remaining)]
    if plan.reserve:
        totals.append(("Из остатка в резерве", plan.reserve))
    breakdown = ""
    if after_ascension and budget_parts is not None:
        current_balance, reward = budget_parts
        breakdown = f'<small>{display(current_balance)} на балансе + {display(reward)} за Вознесение</small>'
    figures = "".join(f'<div><dt>{label}</dt><dd>{display(v)}{breakdown if label == balance else ""}</dd></div>'
                      for label, v in totals)
    rows = "".join(_purchase_row(row, after_ascension, display, scientific) for row in plan.purchases)
    purchases = (f'<ol class="ch-buy-list" aria-label="Порядок покупок патриархов">{rows}</ol>'
                 if rows else '<p class="ch-buy-empty">При этом бюджете дополнительных покупок по Idle-плану нет.</p>')
    order = ""
    if len(plan.purchases) > 1:
        order = ('<details class="ch-buy-order"><summary>Почему покупки идут в таком порядке</summary>'
                 f'<p>{escape(ORDER_NOTE)}</p></details>')
    reached = ""
    if plan.completed:
        items = "".join(
            f'<li><span class="ch-buy-tick" aria-hidden="true">✓</span><strong>{escape(row.name)}</strong>'
            f'<span>ур. {display(row.current)}</span></li>' for row in plan.completed
        )
        reached = (f'<details class="ch-buy-done"><summary>Уже достигли цели по сохранению ({len(plan.completed)})</summary>'
                   f'<ul>{items}</ul></details>')
    return (f'<section class="ch-purchases" aria-label="{title}"><h4 class="ch-buy-title">{title}</h4>'
            f'<dl class="ch-buy-totals">{figures}</dl>{purchases}{order}{reached}</section>')
