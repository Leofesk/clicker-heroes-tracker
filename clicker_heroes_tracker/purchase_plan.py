"""Purchase order for the goals and reserve returned by the local Idle calculator."""
from dataclasses import dataclass, replace
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, localcontext

from .math_game import ANCIENTS, ancient_bulk_cost


ORDER_NOTE = ("Сначала идут урон в простое и золото. Среди этих покупок первым указан патриарх, "
              "у которого куплена наименьшая доля целевого уровня. Затем идут позолота и бонусы "
              "продвижения. Моргулис получает свою долю после остальных покупок.")

# Within each group the order here breaks ties. Only ancients optimized by
# idle_plan have targets worth reporting. Skill ancients keep their old level.
_EFFECTS = {
    5: (0, "Увеличивает урон героев в режиме простоя."),
    4: (0, "В простое даёт больше золота на покупку уровней героев."),
    8: (0, "Увеличивает количество выпадающего золота."),
    9: (0, "Увеличивает добычу золота из сундуков."),
    28: (1, "Усиливает урон позолоченных героев."),
    13: (2, "Повышает шанс встретить первобытного босса с наградой в душах."),
    21: (2, "Уменьшает число монстров, нужных для прохождения обычной зоны."),
    11: (2, "Снижает цену найма и покупки уровней героев за золото."),
    12: (2, "Повышает шанс получить десятикратное золото."),
    14: (2, "Повышает шанс появления сундука с золотом."),
    18: (2, "Уменьшает запас здоровья боссов."),
    17: (2, "Даёт больше времени на победу над боссом."),
    16: (3, "Усиливает бонус душ героев к урону. Покупайте после остальных целей "
            "и остановитесь на указанном уровне."),
}


def format_purchase_level(value):
    """Preserve the exact level in a format accepted by the game's V dialog."""
    value = D(value)
    if value.adjusted() < 15:
        return format(value, ".0f")
    coefficient, exponent = format(value, "E").split("E")
    if "." in coefficient:
        coefficient = coefficient.rstrip("0").rstrip(".")
    return f"{coefficient}e{int(exponent)}"


@dataclass(frozen=True)
class PurchaseRow:
    id: int
    name: str
    current: D
    target: D
    add: D
    cost: D
    reason: str
    priority: int | None = None


@dataclass(frozen=True)
class PurchasePlan:
    purchases: tuple[PurchaseRow, ...]
    completed: tuple[PurchaseRow, ...]
    budget: D
    spent: D
    reserve: D
    remaining: D


def _order(row):
    group = _EFFECTS[row.id][0]
    share = row.current / row.target if group == 0 else D(0)
    return group, share, tuple(_EFFECTS).index(row.id)


def plan_purchases(state, budget, plan):
    """Price the remaining steps to the supplied goals using the snapshot's owned levels."""
    targets, _, reserve = plan
    budget = D(budget)
    purchases, completed = [], []
    chor = D(state["outsiders"].get("2", {}).get("level", 0))
    # Use the calculator's price rounding and original summation order, then
    # sort for display. This matters above the active Decimal precision.
    with localcontext(rounding=ROUND_CEILING):
        discount = D(".95") ** chor
        for kind, target in targets.items():
            ancient = state["ancients"].get(str(kind))
            if kind not in _EFFECTS or ancient is None:
                continue
            current = D(ancient["level"]).to_integral_value(rounding=ROUND_FLOOR)
            if current <= 0:
                continue
            target = D(target)
            add = max(D(0), target - current)
            cost = ancient_bulk_cost(kind, current, target, discount) if add else D(0)
            _, reason = _EFFECTS[kind]
            row = PurchaseRow(kind, ANCIENTS[kind], current, target, add, cost, reason)
            if add:
                purchases.append(row)
            else:
                completed.append(row)
        spent = sum((row.cost for row in purchases), D(0))
    ordered = sorted(purchases, key=_order)
    return PurchasePlan(tuple(replace(row, priority=i) for i, row in enumerate(ordered, 1)),
                        tuple(completed), budget, spent, D(reserve), budget - spent)
