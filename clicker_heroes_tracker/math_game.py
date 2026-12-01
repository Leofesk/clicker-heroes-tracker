"""Offline e12 planning formulas. See README for reference and scope."""
import json
from decimal import Decimal as D, ROUND_CEILING, localcontext
from math import ceil, expm1, floor, isqrt, log, log10
from pathlib import Path

GAME_DATA = json.loads((Path(__file__).parent / "assets" / "game_data.json").read_text(encoding="utf-8"))
# Short names as printed in the Steam game's ru_RU localization.
ANCIENTS = {3: "Соломон", 4: "Либертас", 5: "Досвидос", 6: "Крисос", 7: "Тусия", 8: "Мамона", 9: "Мимзи",
            10: "Плутон", 11: "Догог", 12: "Фортуна", 13: "Атман", 14: "Даша",
            15: "Бааль", 16: "Моргулис", 17: "Хронос", 18: "Бубон", 19: "Фрагсворт",
            20: "Ваагур", 21: "Кумавакамару", 22: "Чаведо", 23: "Гекатонхейр",
            24: "Берсерк", 25: "Снайперино", 26: "Клептос", 27: "Энергон",
            28: "Аргаив", 29: "Джаггернаут", 30: "Ирис", 31: "Ревелк", 32: "Тиндагронн"}
OUTSIDERS = {1: "Xyliqil", 2: "Chor'gorloth", 3: "Phandoryss", 5: "Ponyboy",
             6: "Borb", 7: "Rhageist", 8: "K'Ariqua", 9: "Orphalas", 10: "Sen-Akhan"}
# Coefficient, decay, limit, offset, add decay term, hard cap.
DIMINISHING = {
    11: ("2.844", ".01", D(1)/99, "7.232", True, 3743),
    12: ("2.875", ".0025", D(10)/9, "9.3", False, 14972),
    13: ("2.832", ".013", D(4)/3, "6.613", False, 2880),
    14: ("2.877", ".002", D(100)/99, "9.63", False, 18715),
    17: ("2.75", ".034", D(2), "5.1", False, 1101),
    18: ("2.8", ".02", D(1), "5.94", True, 18715),
    21: ("2.844", ".01", D(1)/4, "7.014", True, 1498),
}


def power(souls):
    return D(".25") - D(".23") * (-D(".0003") * souls).exp()


def format_power(percent, souls):
    """Use the e12 display precision, including its near-cap behaviour."""
    if not percent:
        return "0%"
    if souls >= 124767:
        return "25%"
    value = min(D("24.9999"), percent.quantize(D(".0001"), rounding="ROUND_DOWN"))
    return format(value.normalize(), "f").replace(".", ",") + "%"


def purchase_cost(kind, current, target):
    """Bulk price before the Chor'gorloth discount, without cancellation."""
    if kind in DIMINISHING:
        return D((1 << (int(target) + 1)) - (1 << (int(current) + 1)))
    added = target - current
    if kind == 16:
        return added
    return added * (target + current + 1) / 2


def minimum_ancient_purchase(current):
    """Smallest level increment accepted by the Steam ancient purchase dialog."""
    return D(1).scaleb(max(0, current.adjusted() - 4))


def ancient_bulk_cost(kind, current, target, discount):
    """Price a bulk purchase, rounding up once after the outsider discount."""
    with localcontext(rounding=ROUND_CEILING):
        return (purchase_cost(kind, current, target) * discount).to_integral_value()


def idle_plan(levels, budget, chor, tp, zone):
    """Tune the core idle ancients together and reserve the Morgulis equivalent."""
    current = {int(k): D(v).to_integral_value(rounding="ROUND_FLOOR")
               for k, v in levels.items() if D(v) > 0}
    base = current.get(5, D(0))
    if not base:
        return {}, D(0), budget
    minimums = {kind: minimum_ancient_purchase(existing) for kind, existing in current.items()}
    ratio = (1 + D(".007368").ln() / (15 * D(10).ln())).sqrt()
    with localcontext(rounding=ROUND_CEILING):
        discount = D(".95") ** chor
    hp = D("1.55") if zone < 141 else D("1.145")
    if zone >= 501:
        hp += D(".001") * min(zone // 500, 400)
    alpha = (1 + tp).ln() * D("1.4067") / hp.ln()

    def candidate(level):
        targets = {}
        for kind, existing in current.items():
            target = existing
            if kind in (5, 28):
                target = level
            elif kind in (4, 8, 9):
                target = level * ratio
            elif kind == 16:
                target = level * level
            elif kind in DIMINISHING:
                coefficient, decay, limit, offset, add, cap = DIMINISHING[kind]
                c = D(coefficient)
                term = (-existing * D(decay)).exp()
                inner = limit + term if add else limit - term
                target = c * (level.ln() - inner.ln() * (D("1.4365") / c if kind == 14 else D(".5"))) - D(offset)
                if kind in (13, 21):
                    target = target - alpha.ln() * c / 2 if tp else level.ln() / D(2).ln()
                target = min(D(cap), target)
            target = target.to_integral_value(rounding="ROUND_CEILING")
            targets[kind] = target if target - existing >= minimums[kind] else existing
        # At astronomical balances a rounded-down total can approve unaffordable
        # levels. Price positive increments and round conservatively throughout.
        with localcontext(rounding=ROUND_CEILING):
            cost = sum((ancient_bulk_cost(k, current[k], target, discount)
                        for k, target in targets.items() if target > current[k]), D(0))
            reserve = level * level if 16 not in current else D(0)
        return targets, cost, reserve

    # The tuning level can be below purchased Siyalatas when cheaper ancients
    # lag behind. candidate() independently keeps each already-owned level.
    low = D(0)
    high = (base ** 2 + 2 * budget / discount).sqrt() + 2
    if 16 in current:
        high = min(high, (current[16] + budget / discount).sqrt() + 2)
    else:
        high = min(high, budget.sqrt() + 2)
    best = current, D(0), D(0)
    for _ in range(256):
        mid = ((high + low) / 2).to_integral_value(rounding="ROUND_FLOOR")
        if mid == 0 or mid < low or mid == high:
            break
        targets, cost, reserve = candidate(mid)
        with localcontext(rounding=ROUND_CEILING):
            fits = cost + reserve <= budget
        if fits:
            best = targets, cost, reserve
            if mid == low:
                break
            low = mid
        else:
            if mid == low:
                break
            high = mid
    return best


def outsider_cost(level, kind):
    return level if kind == 3 else level * (level + 1) // 2


def affordable(souls):
    return (isqrt(8 * max(0, int(souls)) + 1) - 1) // 2


def core(souls, tp, zone):
    if souls > 20000:
        left = souls - outsider_cost(150, 2)
        pony = affordable(left * 88 // 100)
        return {2: 150, 3: left - outsider_cost(pony, 5), 5: pony}
    chor = phan = pony = 0
    hp = min(1.545, 1.145 + zone / 500000)
    damage, cost = (1000, 1.22) if zone > 1200000 else (4.5 if zone > 168000 else 4, 1.07)
    scale = log10(hp) - log10(1.15) * log10(damage) / log10(cost) / 25
    while souls >= 1:
        if not pony:
            pony = 1
            souls -= 1
            continue
        if phan < 3:
            phan += 1
            souls -= 1
            continue
        p = 0.2 * log(1 + tp) * log10((phan + 2) / (phan + 1)) / scale
        if phan < 50:
            p += log(1.1) / phan
        c = -log(.95) / (chor + 1) if chor < min(souls, 150) else -1
        y = log((10 * (pony + 1)**2 + 1) / (10 * pony**2 + 1)) / (pony + 1) if pony < souls else -1
        if y >= max(p, c):
            pony += 1
            souls -= pony
        elif c >= p:
            chor += 1
            souls -= chor
        else:
            phan += 1
            souls -= 1
    return {2: chor, 3: phan, 5: pony}


def outsider_plan(souls, zone):
    """Driej progression allocation, using an explicit target zone."""
    if souls < 0 or not 100 <= zone <= 5460000:
        raise ValueError("Целевая зона должна быть от 100 до 5 460 000")
    tp = float(power(D(souls)))
    early = core(souls / 2, tp, 100) if souls <= 2000 else {2: 0, 5: 0}
    squared = (1 + tp)**2
    hs = 20 * (early[5]**2 * 10 + 1) * (squared + squared**2 + squared**3)
    k = max(1, floor((log10(hs) - early[2] * log10(.95)) / log10(2) - 3/log(2)) - 1)
    first_borb = ceil((1 / -expm1(-.025*k) - 1) * 8)
    levels = floor((log10(1 + tp) * zone / 5 + 3) / log10(2)) - 1
    nerfs = zone // 500
    kuma = -8 * expm1(-.025 * levels)
    cap = max(0, ceil((zone - 500) / 5000) if souls >= 10500 else
              ceil(((7.9 + nerfs * .1) / kuma - 1) / .125))
    borb = max(min(affordable(souls * 35 // 100), first_borb) if souls <= 2000 else 0,
               cap if souls >= 21000 else min(cap + 1, affordable(souls * (99 if souls >= 50 else 50) // 100)))
    borb = min(borb, affordable(souls - 5))
    left = souls - outsider_cost(borb, 6)
    share = min(souls, 100) if souls < 21000 else 0
    caps = {7: ceil((((75 + nerfs * 2) / (-75 * expm1(-.013 * levels))) - 1) / .25),
            8: ceil((((5 + nerfs * .4) / (-5 * expm1(-.002 * levels))) - 1) / .5),
            10: max(1, ceil(100 / (1 + .99999999 * expm1(-.006 * nerfs)) /
                            (1 - 99 * expm1(-.002 * levels)) - 1))}
    result = dict.fromkeys(OUTSIDERS, 0)
    result[6] = borb
    for kind, percent in ((7, 20), (8, 1), (10, 5)):
        result[kind] = min(max(0, caps[kind]), affordable(left * share * percent // 10000))
    left -= sum(outsider_cost(result[k], k) for k in (7, 8, 10))
    result.update(core(left, tp, zone))
    return result
