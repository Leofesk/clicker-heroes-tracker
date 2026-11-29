"""Visible relics in a Clicker Heroes 1.0e12 save, without item identifiers."""

from ctypes import c_float
from decimal import Decimal, InvalidOperation
from math import ceil

# Offline copy of itemBonusTypes, itemImages and their Steam ru_RU labels.
# The real name is reconstructed from game data so a free-text save field
# can never leak a custom identifier into history or exported reports.
_BONUSES = {
    1: (5, "Простой"),
    2: (19, "Гнев"),
    3: (17, "Время"),
    4: (22, "Стимуляция"),
    5: (31, "Удача"),
    6: (30, "Видение"),
    7: (28, "Усиление"),
    8: (27, "Подзарядка"),
    9: (26, "Воровство"),
    10: (25, "Точность"),
    11: (24, "Ярость"),
    12: (23, "Грохот"),
    13: (18, "Эпидемия"),
    14: (16, "Смерть"),
    15: (15, "Убийство"),
    16: (14, "Обнаружение"),
    17: (13, "Душа"),
    18: (12, "Шанс"),
    19: (11, "Экономия"),
    20: (10, "Изобилие"),
    21: (9, "Богатство"),
    22: (8, "Жадность"),
    24: (4, "Свобода"),
    25: (3, "Мудрость"),
    26: (29, "Момент"),
    27: (21, "Тени"),
    28: (20, "Нетерпение"),
}
RELIC_ANCIENTS = {key: ancient for key, (ancient, _) in _BONUSES.items()}

# Image ID -> category, displayed Russian name, allowed rarity range.
_APPEARANCES = {
    1: ("default", "Медальон", 1, 8),
    2: ("sword", "Ржавый клинок", 1, 3),
    3: ("gloves", "Перчатки Странника", 1, 3),
    4: ("sword", "Гнев небес", 5, 8),
    5: ("gloves", "Ледяные перчатки", 3, 6),
    6: ("gloves", "Боевые перчатки", 1, 3),
    7: ("gloves", "Дубовые перчатки", 4, 8),
    8: ("gloves", "Медвежья лапа", 6, 8),
    9: ("gloves", "Огненная длань", 5, 8),
    10: ("gloves", "Рукавицы", 5, 8),
    11: ("gloves", "Небесный приказ", 7, 8),
    12: ("sword", "Клинок атаки", 6, 8),
    13: ("sword", "Багряный клинок", 6, 8),
    14: ("sword", "Ятаган", 1, 4),
    15: ("sword", "Меч мастера", 3, 6),
    16: ("sword", "Облачный серп", 4, 8),
    17: ("sword", "Рунический клинок", 1, 5),
    18: ("sword", "Игла", 5, 8),
    19: ("sword", "Клинок тьмы", 3, 5),
    20: ("sword", "Гладий", 1, 3),
    21: ("sword", "Палаш", 1, 3),
    22: ("sword", "Стальное перо", 4, 7),
    23: ("amulet", "Четки", 1, 3),
    24: ("amulet", "Древние духи", 1, 4),
    25: ("amulet", "Флюорит", 2, 5),
    26: ("amulet", "Нефритовый кулон", 3, 5),
    27: ("amulet", "Медное солнце", 3, 6),
    28: ("amulet", "Облачный камень", 4, 7),
    29: ("amulet", "Сингалит", 2, 4),
    30: ("amulet", "Акулий клык", 6, 8),
    31: ("amulet", "Палец гиганта", 6, 8),
    32: ("amulet", "Орб галактики", 5, 8),
    33: ("amulet", "Меховушка", 2, 5),
    34: ("amulet", "Магнит смешения", 1, 3),
    35: ("amulet", "Глиняный кулон", 1, 3),
    36: ("helm", "Шлем спартанца", 1, 3),
    37: ("helm", "Шлем гладиатора", 1, 4),
    38: ("helm", "Шлем скитальца", 3, 6),
    39: ("helm", "Шлем претора", 4, 6),
    40: ("helm", "Королевский шлем", 5, 8),
    41: ("helm", "Шлем атаки", 6, 8),
    42: ("helm", "Шлем зверя", 2, 5),
    43: ("helm", "Багряный шлем", 2, 5),
    44: ("helm", "Темная защита", 4, 6),
    45: ("helm", "Хранитель", 6, 8),
    46: ("helm", "Небесные врата", 6, 8),
    47: ("helm", "Шляпа ронина", 1, 3),
    48: ("helm", "Зимний шлем", 2, 5),
    49: ("ring", "Медное кольцо", 1, 4),
    50: ("ring", "Гранатовый перстень", 1, 4),
    51: ("ring", "Нефритовый перстень", 2, 5),
    52: ("ring", "Медный перстень", 1, 3),
    53: ("ring", "Жабий перстень", 2, 4),
    54: ("ring", "Фиолетовая волна", 3, 6),
    55: ("ring", "Перстень с черепом", 5, 8),
    56: ("ring", "Золотой оникс", 3, 6),
    57: ("ring", "Галактика", 6, 8),
    58: ("ring", "Серебряный азурит", 1, 4),
    59: ("ring", "Золотой изумруд", 3, 5),
    60: ("ring", "Золотой рубин", 2, 4),
    61: ("ring", "Зеленая волна", 3, 6),
}

IDLE_BONUSES = {1: "Siyalatas", 24: "Libertas"}
_SALVAGE_MULTIPLIER = {1: 0.5, 2: 0.75, 3: 1, 4: 1.25, 5: 1.5, 6: 1.75, 7: 2.2, 8: 2.6}


def _integer(value):
    if type(value) is int:
        return value
    if isinstance(value, str) and len(value) <= 20 and value.isascii() and value.isdecimal():
        return int(value)
    return None


def _bonus_level(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        return None
    try:
        amount = Decimal(str(value))
    except (ValueError, InvalidOperation):
        return None
    return amount if amount.is_finite() and amount >= 0 else None


def _salvage_cores(level, rarity):
    multiplier = _SALVAGE_MULTIPLIER.get(rarity)
    if level is None or not 1 <= level <= 0xFFFFFFFF or multiplier is None:
        return None
    # ItemsController.GetSalvagePoints multiplies the uint32 level by 10,
    # converts to Single, multiplies by its Single rarity factor, then ceils.
    base = c_float((level * 10) & 0xFFFFFFFF).value
    return ceil(c_float(base * c_float(multiplier).value).value)


def _piece(slot, item):
    level = _integer(item.get("level"))
    rarity = _integer(item.get("rarity"))
    appearance = _APPEARANCES.get(_integer(item.get("imageId")))
    first = _BONUSES.get(_integer(item.get("bonusType1")))
    name = (f"{appearance[1]} [{first[1]}]" if appearance and first else
            appearance[1] if appearance else f"Реликвия в ячейке {slot}")
    # Only compare the four standard positive bonus lines. Preserve incomplete
    # or unrecognised pieces on the inventory screen without ranking them.
    bonuses = {}
    known = True
    for n in range(1, 5):
        kind = _integer(item.get(f"bonusType{n}", 0))
        amount = _bonus_level(item.get(f"bonus{n}Level", 0))
        if kind == 0 and amount == 0:
            continue
        if kind not in RELIC_ANCIENTS or amount is None or not amount or str(kind) in bonuses:
            known = False
        if kind is not None and kind > 0 and amount is not None and amount > 0:
            bonuses[str(kind)] = str(amount)
    known = known and bool(bonuses)
    ordinary = (appearance and first and item.get("type") == appearance[0] and rarity is not None
                and appearance[2] <= rarity <= appearance[3] and level is not None and level > 0
                and item.get("name") == name and "6" not in bonuses and "25" not in bonuses)
    return {"slot": slot, "name": name, "level": level, "rarity": rarity,
            "salvage_cores": _salvage_cores(level, rarity), "bonuses": bonuses,
            "known": known, "protected": not (known and ordinary)}


def relic_inventory(raw):
    container = raw.get("items")
    if not isinstance(container, dict):
        return None
    capacity = _integer(container.get("equipmentSlots"))
    slots, items = container.get("slots"), container.get("items")
    if capacity != 4 or not isinstance(slots, dict) or not isinstance(items, dict):
        return None

    pieces, seen, seen_slots, bonuses = [], set(), set(), set()
    complete = True
    # Earlier equipped references take precedence when a corrupted save lists
    # one item in two slots. Never offer a salvage action for such a snapshot.
    ordered = sorted(slots.items(), key=lambda pair: _integer(pair[0]) or 0)
    for key, reference in ordered:
        slot = _integer(key)
        if reference is None or reference == -1:
            continue
        uid = _integer(reference)
        item = items.get(str(uid))
        if (slot is None or not 1 <= slot <= 200 or slot in seen_slots or uid is None or uid in seen
                or not isinstance(item, dict) or _integer(item.get("uid")) != uid):
            complete = False
            continue
        seen.add(uid)
        seen_slots.add(slot)
        pieces.append(_piece(slot, item))
        if slot <= capacity:
            for line in range(1, 5):
                bonus_type = _integer(item.get(f"bonusType{line}"))
                if bonus_type in IDLE_BONUSES:
                    bonuses.add(IDLE_BONUSES[bonus_type])

    equipped = sum(p["slot"] <= capacity for p in pieces)
    # SalvageAllJunk also destroys *unslotted* items. A plan based only on
    # numbered slots cannot safely approve salvaging in that case.
    complete = complete and len(seen) == len(items)
    return {"capacity": capacity, "equipped": equipped, "bag": len(pieces) - equipped,
            "idle_bonuses": sorted(bonuses), "pieces": pieces, "complete": complete}
