"""Item-by-item comparison for the dashboard and the saved equipment overview."""
from decimal import Decimal
from html import escape

from .math_game import ANCIENTS
from .relics import RELIC_ANCIENTS


_STYLE = """<style>
.ch-relics { max-width: 64rem; container-type: inline-size; }
.ch-relics summary { cursor: pointer; width: fit-content; font-weight: 600; }
.ch-relics summary:focus-visible { outline: 2px solid currentColor; outline-offset: .2rem; }
.ch-relics .ch-relic-group { margin: .85rem 0 0; font-size: .91rem; font-weight: 700; }
.ch-relics dl { padding: 0; margin: .25rem 0 0; }
.ch-relic-row { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr);
    gap: .3rem 1.35rem; align-items: start; padding: .6rem 0;
    border-top: 1px solid color-mix(in srgb, currentColor 18%, transparent); }
.ch-relic-row dt, .ch-relic-row dd { padding: 0; margin: 0; }
.ch-relic-row b, .ch-relic-row small { display: block; overflow-wrap: anywhere; }
.ch-relic-row b { font-size: .95rem; line-height: 1.35; }
.ch-relic-row small { font-size: .84rem; line-height: 1.4; }
.ch-relic-place { color: color-mix(in srgb, currentColor 75%, transparent); }
.ch-relic-action { display: inline-block; font-size: .83rem; font-weight: 650; padding: .05rem .45rem;
    border-radius: .28rem; margin-bottom: .15rem; }
.ch-relic-action[data-state="ok"] { background: #a1ebbc; color: #103922; }
.ch-relic-action[data-state="recommended"] { background: #ffd97a; color: #342400; }
.ch-relic-action[data-state="unknown"] { background: #d4dfeb; color: #15283c; }
.ch-relics .ch-relic-salvage { border-left: .18rem solid currentColor; padding: .3rem .65rem;
    margin: .5rem 0 .2rem; font-size: .9rem; line-height: 1.45; }
@container (max-width: 32rem) {
    .ch-relic-row { grid-template-columns: minmax(0, 1fr); }
}
</style>"""


def _row(piece, row):
    effects = []
    for bonus, amount in piece["bonuses"].items():
        name = ANCIENTS.get(RELIC_ANCIENTS.get(int(bonus)), f"Эффект №{bonus}")
        value = Decimal(amount)
        shown = f"{value:.2f}".rstrip("0").rstrip(".") if value.adjusted() < 9 else f"{value:.4g}"
        if not Decimal(shown) and value:
            amount_text = "< +0,01"
        else:
            sign = "+" if Decimal(shown) == value else "≈ +"
            amount_text = sign + shown.replace(".", ",")
        effects.append(f"{name} {amount_text} ур.")
    bonuses = " · ".join(effects) or "Бонусы не указаны"
    location = f"Ячейка {piece['slot']}"
    if piece.get("level") is not None:
        location += f" · ур. {piece['level']}"
    bonus_line = f'<small>{escape(bonuses)}</small>'
    decision = (f'<span class="ch-relic-action" data-state="{escape(row.status, quote=True)}">'
                f'{escape(row.action)}</span><small>{escape(row.detail)}</small>' if row else bonus_line)
    return (f'<div class="ch-relic-row"><dt><small class="ch-relic-place">{escape(location)}</small>'
            f'<b>{escape(piece["name"])}</b>{bonus_line if row else ""}</dt><dd>{decision}</dd></div>')


def relic_items_html(inventory, plan, *, fold=False, transcend=False):
    """The checklist can fold item details, the inventory tab shows them immediately."""
    if not inventory or not inventory.get("pieces"):
        return ""
    pieces = sorted(inventory["pieces"], key=lambda piece: piece["slot"])
    verdicts = {} if transcend else {row.slot: row for row in plan.rows}
    capacity = inventory["capacity"]
    groups = []
    for equipped, label in ((True, f"Экипировка · {inventory['equipped']} из {capacity}"),
                            (False, f"Сумка · {inventory['bag']}")):
        rows = "".join(_row(piece, verdicts.get(piece["slot"])) for piece in pieces
                       if (piece["slot"] <= capacity) == equipped)
        if rows:
            groups.append(f'<h4 class="ch-relic-group">{label}</h4><dl>{rows}</dl>')
    if not transcend and inventory["bag"]:
        salvage = plan.salvage_note
        prices = [piece.get("salvage_cores") for piece in pieces if piece["slot"] > capacity]
        if (inventory.get("complete") and len(prices) == inventory["bag"] and
                all(type(price) is int and price >= 0 for price in prices)):
            reward = format(sum(prices), ",").replace(",", " ")
            salvage += f" Кузнечных ядер за всю текущую сумку — {reward}."
        if salvage:
            groups.append(f'<p class="ch-relic-salvage">{escape(salvage.strip())}</p>')
    content = "".join(groups)
    if fold:
        label = "Посмотреть предметы" if transcend else "Что делать с каждым предметом"
        content = f'<details><summary>{label}</summary>{content}</details>'
    return _STYLE + f'<div class="ch-relics">{content}</div>'
