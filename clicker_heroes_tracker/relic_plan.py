"""Manual equipment and junk-pile decisions for an Idle build."""
from dataclasses import dataclass
from decimal import Decimal as D

from .math_game import ANCIENTS
from .relics import RELIC_ANCIENTS


# Bonus IDs, not ancient IDs. Preserve idle damage/gold, primal chance and
# monsters per zone. The other passive effects can help, but do different jobs.
PRIORITY = {1, 24, 17, 27}
PASSIVE = PRIORITY | {3, 5, 7, 13, 14, 16, 18, 19, 21, 22}
PRIORITY_EFFECTS = {1: "урон в простое", 24: "золото в простое", 17: "шанс первобытного босса",
                    27: "сокращение числа монстров в зоне"}
DAMAGE = {1, 7, 14}
GOLD = {16, 18, 19, 21, 22, 24}


@dataclass(frozen=True)
class RelicRow:
    slot: int
    action: str
    detail: str
    status: str


@dataclass(frozen=True)
class RelicMove:
    bag_slot: int
    equip_slot: int
    reason: str


@dataclass(frozen=True)
class RelicPlan:
    status: str
    title: str
    detail: str
    rows: tuple[RelicRow, ...]
    moves: tuple[RelicMove, ...]
    can_salvage: bool
    salvage_note: str


def _levels(piece):
    return {int(key): D(value) for key, value in piece["bonuses"].items()}


def _format(amount):
    if amount.adjusted() >= 10 or amount.adjusted() <= -4:
        return format(amount, ".3g").replace(".", ",")
    return format(amount, ".3f").rstrip("0").rstrip(".").replace(".", ",")


def _changes(before, after):
    return {k: after.get(k, 0) - before.get(k, 0) for k in sorted(before.keys() | after.keys())
            if after.get(k, 0) != before.get(k, 0)}


def _effect_text(changes, bases):
    # Show starting totals for economic tradeoffs, where the same three levels
    # can be the player's entire bonus or a tiny fraction of 5,000 levels.
    tradeoff = set()
    for group in (DAMAGE, GOLD):
        if any(changes.get(k, 0) < 0 for k in group):
            tradeoff.update(group)

    def label(key, value):
        amount = _format(abs(value))
        approx = "" if D(amount.replace(",", ".")) == abs(value) else "≈"
        text = f"{ANCIENTS[RELIC_ANCIENTS[key]]} {approx}{'+' if value > 0 else '−'}{amount}"
        if key in tradeoff:
            before = bases[key] - 1
            text += f" ({_format(before)} → {_format(before + value)})"
        return text

    ordered = sorted(changes, key=lambda k: (changes[k] < 0, k not in PRIORITY, k))
    return ", ".join(label(key, changes[key]) for key in ordered) + "."


def _covered_losses(changes, bases):
    """Compare proportional level losses with gains in the same area of play.

    Ratios of (1 + total levels) are a loadout preference, not gold or DPS.
    Never trade substantial gild/DPS or gold levels for a tiny priority gain.
    Utility losses (e.g. boss time) may be covered by a passive goal in any area.
    """
    for group, gains in ((DAMAGE, DAMAGE), (GOLD, GOLD), (PASSIVE - DAMAGE - GOLD, PASSIVE)):
        losses = [k for k in group if changes.get(k, 0) < 0]
        if losses:
            gain = max((1 + changes[k] / bases[k] for k in gains if changes.get(k, 0) > 0), default=1)
            loss = D(1)
            for key in losses:
                loss *= bases[key] / max(D(1), bases[key] + changes[key])
            if gain < loss:
                return False
    return True


def _upgrade(changes):
    """No exchange of one priority effect for another. Passive tradeoffs are explicit."""
    priority = [value for key, value in changes.items() if key in PRIORITY]
    if any(value < 0 for value in priority):
        return False
    if priority:
        return True
    passive = [value for key, value in changes.items() if key in PASSIVE]
    return bool(passive) and min(passive) > 0


def _choose_moves(pieces, capacity, ancients):
    # Assign each bag item to at most one slot. Four slots give only 16 masks
    # even for a large bag, and a replacement never uses an earlier move's item.
    worn = {p["slot"]: p for p in pieces if p["slot"] <= capacity}
    effects = {p["slot"]: _levels(p) for p in pieces if p["known"]}
    bases = {}
    for key in PASSIVE:
        base = D(ancients.get(str(RELIC_ANCIENTS[key]), {}).get("level", 0))
        bases[key] = 1 + base + sum(effects.get(s, {}).get(key, 0) for s in worn)
    # First fill empty slots. Among permissible assignments prefer gains large
    # relative to the ancient's existing levels. This is a tie-break for the
    # build preference, not a prediction of DPS or souls per hour.
    empty_score = (0, D(0), D(0), 0)
    plans = {0: (empty_score, ())}
    for piece in pieces:
        origin = piece["slot"]
        if origin <= capacity or not piece["known"]:
            continue
        previous = list(plans.items())
        for slot in range(1, capacity + 1):
            if slot in worn and (not worn[slot]["known"] or worn[slot].get("protected", True)
                                 or piece.get("protected", True)):
                continue
            diff = _changes(effects.get(slot, {}), effects[origin])
            if slot in worn and (not _upgrade(diff) or not _covered_losses(diff, bases)):
                continue
            strength = sum(v / bases[k] for k, v in diff.items() if k in PRIORITY)
            extra = sum(v / bases[k] for k, v in diff.items() if k in PASSIVE - PRIORITY)
            gain = (int(slot not in worn), strength, extra, -1)
            bit = 1 << (slot - 1)
            for mask, (score, pairs) in previous:
                if mask & bit:
                    continue
                total = tuple(a + b for a, b in zip(score, gain))
                occupied = mask | bit
                if occupied not in plans or total > plans[occupied][0]:
                    plans[occupied] = (total, pairs + ((origin, slot),))
    # Several individually acceptable moves can spend the same remaining
    # fraction of a bonus. Recheck their combined effect on the actual set.
    for _, pairs in sorted(plans.values(), key=lambda p: p[0], reverse=True):
        combined = {}
        for origin, slot in pairs:
            for key, change in _changes(effects.get(slot, {}), effects[origin]).items():
                combined[key] = combined.get(key, 0) + change
        if _covered_losses(combined, bases):
            break
    moves = []
    for origin, slot in pairs:
        diff = _changes(effects.get(slot, {}), effects[origin])
        priorities = [label for k, label in PRIORITY_EFFECTS.items() if diff.get(k, 0) > 0]
        if diff.get(16, 0) > 0:
            priorities.append("шанс сундука")
        if slot not in worn:
            why = "Ячейка свободна. Можно добавить бонусы предмета."
        elif priorities:
            why = "Приоритет этой замены для Idle — " + " и ".join(priorities) + "."
        else:
            why = "Пассивные бонусы улучшаются при сохранении приоритетных эффектов Idle."
        if diff:
            why += " Изменения уровней — " + _effect_text(diff, bases)
        moves.append(RelicMove(origin, slot, why))
    return tuple(moves)


def _redundant(piece, equipped, capacity):
    # One better copy cannot rule out wearing both at once. If every one
    # of four equipped items covers ALL its effects, there is no slot where
    # this spare could improve the current bonuses, even in a specialized set.
    if piece.get("protected", True) or not piece["known"] or len(equipped) < capacity:
        return False
    wanted = _levels(piece)
    for other in equipped:
        if not other["known"] or other.get("rarity") is None or other["rarity"] < piece["rarity"]:
            return False
        levels = _levels(other)
        if any(levels.get(k, 0) < v for k, v in wanted.items()):
            return False
    return True


def _reserve_reason(piece, equipped):
    if piece.get("protected", True) or not piece["known"]:
        return "У этой реликвии особые или непроверенные свойства."
    if all(p["known"] for p in equipped):
        absent = {k: v for k, v in _levels(piece).items()
                  if not any(str(k) in p["bonuses"] for p in equipped)}
        if absent:
            return "Вещь даёт бонусы, которых нет в выбранном комплекте. " + _effect_text(absent, {})
    return "В другом комплекте могут пригодиться её бонусы или дополнительный экземпляр."


def plan_relics(inventory, ancients=None):
    if not inventory or inventory.get("complete") is not True or inventory.get("capacity") != 4:
        return RelicPlan("unknown", "Проверьте реликвии в игре",
                         "Для сравнения нужен полный список занятых ячеек и предметов.", (), (), False,
                         "Отложите распыление до полной проверки сумки.")
    pieces = sorted(inventory["pieces"], key=lambda p: p["slot"])
    capacity = inventory["capacity"]
    by_slot = {piece["slot"]: piece for piece in pieces}
    moves = _choose_moves(pieces, capacity, ancients or {})
    final = {s: p for s, p in by_slot.items() if s <= capacity}
    incoming = {move.bag_slot: move for move in moves}
    outgoing = {move.equip_slot: move for move in moves}
    for move in moves:
        final[move.equip_slot] = by_slot[move.bag_slot]
    equipped = list(final.values())
    rows = []
    surplus = 0
    for piece in pieces:
        slot = piece["slot"]
        if slot in incoming:
            move = incoming[slot]
            action, detail, status = f"Наденьте в ячейку {move.equip_slot}", move.reason, "recommended"
        elif slot in outgoing:
            replacement = by_slot[outgoing[slot].bag_slot]
            action, detail, status = "Снимите", f"На это место наденьте «{replacement['name']}».", "recommended"
            if not _redundant(piece, equipped, capacity):
                detail += " Снятую вещь сохраните как альтернативу."
        elif slot <= capacity:
            action, status = "Оставьте надетой", "ok" if piece["known"] else "unknown"
            detail = ("" if piece["known"]
                      else "Эффекты этой вещи определены не полностью.")
        elif _redundant(piece, equipped, capacity):
            action, status = "Кандидат на распыление", "ok"
            detail = "Каждая из четырёх выбранных реликвий даёт как минимум те же бонусы и не уступает в редкости."
            surplus += 1
        else:
            action, status = "Сохраните в сумке", "unknown" if not piece["known"] else "ok"
            detail = _reserve_reason(piece, equipped)
        rows.append(RelicRow(slot, action, detail, status))
    bag_count = sum(p["slot"] > capacity for p in pieces)
    can_salvage = not moves and bag_count > 0 and bag_count == surplus
    if moves:
        first = moves[0]
        name = by_slot[first.bag_slot]["name"]
        target = by_slot.get(first.equip_slot)
        title = (f"Наденьте «{name}» вместо «{target['name']}»" if target
                 else f"Наденьте «{name}» в ячейку {first.equip_slot}")
        status, detail = "recommended", first.reason
        if len(moves) > 1:
            detail += f" В списке ниже ещё замен — {len(moves) - 1}."
        selected = {piece["slot"] for piece in equipped}
        remaining = [piece for piece in pieces if piece["slot"] not in selected]
        alternative = next((piece for piece in remaining if not _redundant(piece, equipped, capacity)), None)
        if alternative:
            salvage = (f"Пока не распыляйте сумку. После замены сохраните «{alternative['name']}» "
                       "как запасной вариант. Через Вознесение можно перенести только четыре надетые реликвии.")
        elif remaining:
            salvage = ("Сначала наденьте выбранные реликвии. После нового сохранения трекер проверит, "
                       "что в сумке остались только лишние предметы.")
        else:
            salvage = "После экипировки выбранных реликвий сумка опустеет."
    elif can_salvage:
        status, title = "recommended", "Распылите лишние реликвии из сумки"
        detail = f"В сумке {surplus} шт. Все их текущие бонусы покрывает каждая из четырёх надетых вещей."
        salvage = "Можно распылить всю текущую сумку. Вы получите кузнечные ядра."
    elif not bag_count:
        status, title = "ok", "Оставьте текущую экипировку"
        detail = f"Надето {len(final)} из {capacity}. Сумка пуста."
        salvage = "В сумке пока нечего распылять."
    else:
        unknown = any(not p["known"] for p in pieces)
        status = "unknown" if unknown else "ok"
        title = "Сохраните реликвии до проверки" if unknown else "Оставьте текущую экипировку"
        detail = ("Часть свойств реликвий не удалось прочитать." if unknown else
                  "Среди вещей в сумке нет замены по приоритетам Idle. Сохраните альтернативные бонусы.")
        if bag_count == 1 and not unknown:
            spare = next(p for p in pieces if p["slot"] > capacity)
            detail = f"Оставьте «{spare['name']}» в сумке. " + _reserve_reason(spare, equipped)
        salvage = ("Массовое распыление затронет и запасные вещи. Перед Вознесением реликвия, "
                   "которую хотите сохранить, должна быть в одном из четырёх слотов экипировки.")
    return RelicPlan(status, title, detail, tuple(rows), moves, can_salvage, salvage)
