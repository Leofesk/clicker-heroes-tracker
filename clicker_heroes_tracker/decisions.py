"""Choose one manual next step for the idle build from the most recent save."""
from bisect import bisect_right
from dataclasses import dataclass, replace
from decimal import Decimal as D, InvalidOperation, localcontext
from itertools import groupby
from operator import itemgetter

from .gild_plan import TRANSFER_PRICE, best_gild_transfer
from .hero_pace import sustained_boss_progress
from .hero_damage import (BASE_DAMAGE, EARLY_HIRE_COSTS, HERO_PRICES, effective_ancient_level,
                          gild_multiplier_step, late_damage_pair, normalized_hero_damage, normalized_team_damage,
                          supports_damage_comparison)
from .math_game import ANCIENTS, GAME_DATA, OUTSIDERS, affordable, idle_plan, outsider_cost, outsider_plan
from .purchase_plan import format_purchase_level, plan_purchases
from .relic_plan import plan_relics
from .run_efficiency import compare_rates, damage_ratio, gild_opportunity, run_efficiency
from .transcension_plan import repeat_run_detail


def number(value):
    value = D(value)
    if value.copy_abs() < 10**9:
        return f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", " ")
    return f"{value:.4e}".replace("e+", "e")


def is_first_run_after_transcension(state):
    return (state.get("transcensions") or 0) > 0 and state.get("run_number") == 0


@dataclass(frozen=True)
class Action:
    kind: str
    title: str
    reason: str
    upgrades: tuple = ()
    purchase_detail: str = ""
    rate_note: str = ""


# The initial e12 gild-chart stages have a single damage hero. The later
# Wepwawet/Betty rotation needs separate rules.
HERO_STAGES = [
    (int(threshold), hero_id, GAME_DATA["heroes"][hero_id], 2425 if hero_id == "7" else 1500)
    for hero_id, _, threshold in GAME_DATA["gilds"] if int(threshold) < 280
]


def _hero_price_factor(state):
    # Steam's HeroCostFormula1 applies Dogcog to the whole purchase.
    dogcog = effective_ancient_level(state, "11", "19")
    return D("0.0000000001") + D("0.9999999999") * (-dogcog / 100).exp()


def _hero_stage(state):
    gold = D(state["gold"])
    if gold >= D("1e280") or late_damage_pair(state) or any(int(hero_id) > 40 and D(hero["level"]) > 0
                                  for hero_id, hero in state["heroes"].items()):
        return None
    for stage in reversed(HERO_STAGES):
        threshold, hero_id, _, _ = stage
        entry = state["heroes"].get(hero_id)
        level = int(D(entry["level"])) if entry is not None else 0
        switch_level = 725 if hero_id == "28" else 1000
        if level >= switch_level:
            return stage
        if gold.adjusted() < threshold:
            continue
        if hero_id == "7" or entry is None or _hero_levels_cost(hero_id, level, switch_level,
                                                               _hero_price_factor(state)) <= gold:
            return stage


def _hero_levels_cost(hero_id, current, target, price_factor):
    return (HERO_PRICES[hero_id] * (D("1.07") ** target - D("1.07") ** current)
            / D(".07") * price_factor).to_integral_value(rounding="ROUND_FLOOR")


def _hero_purchase_title(name, current, target):
    if current:
        return f"Поднимите уровень героя «{name}» до {target}"
    return f"Наймите героя «{name}»" + (f" и поднимите его до уровня {target}" if target > 1 else "")


def _hero_skill_detail(heroes):
    if any("upgradeDamageMultiplier" not in entry for key, entry in heroes.items()
           if key in HERO_PRICES and D(entry["level"]) > 0):
        return "Личные улучшения оценены по текущим уровням героев."
    return "Учтены уже купленные личные улучшения и текущая позолота."


def _early_damage_levels(level):
    milestones = max(0, level // 25 - 7)
    thousands = level // 1000
    return level * 4 ** (milestones - thousands) * 10 ** thousands


def _first_run_hero(state):
    """Compare affordable purchases by estimated increase in automatic damage."""
    gold = D(state["gold"])
    heroes = state["heroes"]
    if gold >= D("1e35") or any(int(key) >= 27 and D(entry["level"]) > 0 for key, entry in heroes.items()):
        return None
    best_gain = 0
    best = None
    upcoming = None
    price_factor = _hero_price_factor(state)
    for hero_id in EARLY_HIRE_COSTS:
        base_dps = BASE_DAMAGE[hero_id]
        if hero_id not in heroes:
            continue
        entry = heroes[hero_id]
        level = int(D(entry["level"]))
        gild = 1 + D(".5") * D(entry.get("epicLevel", 0))
        hire_cost = _hero_levels_cost(hero_id, 0, 1, price_factor)
        if hire_cost > gold:
            # Compare saving for the next hire if already at least halfway there.
            if upcoming is None and level == 0 and gold * 2 >= hire_cost:
                upcoming = hero_id, hire_cost, base_dps * gild
            continue
        # Even the cheapest hero costs over 1e35 for the step from 1200 to 1201.
        candidates = range(level + 1, 1201)
        count = bisect_right(candidates, gold, key=lambda end: _hero_levels_cost(hero_id, level, end, price_factor))
        if not count:
            continue
        target = level + count
        if target >= 200 and target // 25 > level // 25:
            target = target // 25 * 25
        gain = base_dps * (_early_damage_levels(target) - _early_damage_levels(level))
        gain *= gild
        if gain > best_gain:
            best_gain = gain
            best = hero_id, level, target
    if best is None and "2" in heroes and all(D(heroes[k]["level"]) == 0 for k in EARLY_HIRE_COSTS if k in heroes):
        first_hire = _hero_levels_cost("2", 0, 1, price_factor)
        return Action("farm", f"Накопите {number(first_hire)} золота на героя «Лесной кот»",
                      f"У вас {number(gold)} золота. Убивайте монстров кликами до найма первого героя с автоатакой.")
    if upcoming:
        next_id, hire_cost, hire_gain = upcoming
        # Spending now delays the hire. Save when that single level offers
        # more damage per gold than the strongest currently affordable bundle.
        if best is None or hire_gain * _hero_levels_cost(*best, price_factor) > best_gain * hire_cost:
            name = GAME_DATA["heroes"][next_id]
            return Action("farm", f"Накопите золото на героя «{name}»",
                          f"На найм нужно до {number(hire_cost)} золота, у вас {number(gold)}. "
                          f"Осталось собрать {number(hire_cost - gold)}. Приберегите золото для найма.")
    if best is None:
        # Gold can be nearly exhausted just after a purchase. Show the nearest
        # available level as a savings goal until a damage comparison is possible.
        costs = []
        for key in EARLY_HIRE_COSTS.keys() & heroes.keys():
            current = int(D(heroes[key]["level"]))
            if current < 1200:
                costs.append((_hero_levels_cost(key, current, current + 1, price_factor), key, current + 1))
        if not costs:
            return None
        price, key, target = min(costs)
        name = GAME_DATA["heroes"][key]
        title = f"Накопите на уровень {target} героя «{name}»" if target > 1 else f"Накопите на найм героя «{name}»"
        return Action("farm", title, f"Ближайшая по цене покупка для автоатаки стоит до {number(price)} золота. "
                      f"У вас {number(gold)}. Осталось собрать {number(price - gold)}.")
    hero_id, level, target = best
    name = GAME_DATA["heroes"][hero_id]
    price = _hero_levels_cost(hero_id, level, target, price_factor)
    title = _hero_purchase_title(name, level, target)
    return Action("hero", title, f"Уровень {level} → {target}. Нужно до {number(price)} золота, у вас {number(gold)}. "
                  "Расчёт прибавки к автоатаке учитывает базовый урон героя, множители уровней и позолоту.",
                  ((name, D(target)),))


def _compare_hero_purchases(state, route_id, *, hire_only=False, waiting=False):
    """Compare every represented auto-attacker on the same gold budget."""
    heroes = state["heroes"]
    if not supports_damage_comparison(state):
        return None
    gold, factor = D(state["gold"]), _hero_price_factor(state)
    options = []
    for key, entry in heroes.items():
        if key not in HERO_PRICES:
            continue
        current = int(D(entry["level"]))
        # Even with maximum Dogcog discount level 10000 costs more than the
        # route's upper limit of 1e280 gold. End at Wepwawet's level-1500
        # unlock; buying its separate skill starts the Betty rotation.
        limit = 1500 if key == "40" else 10000
        if current >= limit or _hero_levels_cost(key, current, current + 1, factor) > gold:
            continue
        levels = range(current + 1, limit + 1)
        target = current + bisect_right(levels, gold, key=lambda end: _hero_levels_cost(key, current, end, factor))
        gain = normalized_hero_damage(state, key, target) - normalized_hero_damage(state, key)
        options.append((gain, key, current, target))
    if not options:
        return None
    options.sort(key=lambda option: option[0], reverse=True)
    best_gain, key, current, target = options[0]
    if best_gain <= 0 or (hire_only and current):
        return None
    if not current and (hire_only or waiting):
        # While saving for a route milestone, interrupt only for a hire
        # worth at least the carry's next single level.
        carry_level = int(D(heroes.get(route_id, {}).get("level", 0)))
        if carry_level:
            next_gain = (normalized_hero_damage(state, route_id, carry_level + 1)
                         - normalized_hero_damage(state, route_id))
            if best_gain < next_gain:
                return None
    if current and len(options) == 1 and key == route_id:
        # Preserve the route milestone and its savings/retry policy when
        # there is no other purchase to compare.
        return None
    if current and all(end < 200 or start // 25 == end // 25 for _, _, start, end in options):
        return None
    total = normalized_team_damage(state)

    def damage_gain(gain):
        fraction = gain / total
        if fraction < D(".01"):
            return f"+{fraction * 100:.3g}%"
        return f"×{number(1 + fraction)}"

    name = GAME_DATA["heroes"][key]
    cost = _hero_levels_cost(key, current, target, factor)
    title = _hero_purchase_title(name, current, target)
    detail = f"Уровень {current} → {target} за {number(cost)} золота. На балансе {number(gold)}. "
    if total:
        detail += f"Оценка изменения общего автоурона — {damage_gain(best_gain)}. "
    else:
        detail += "Герой начнёт наносить урон автоатакой. "
    if len(options) > 1:
        second_gain, other, _, other_level = options[1]
        ratio = f" ({damage_gain(second_gain)})" if total else ""
        detail += (f"Следующий по урону вариант на тот же баланс — «{GAME_DATA['heroes'][other]}», "
                   f"уровень {other_level}{ratio}. ")
    detail += _hero_skill_detail(heroes)
    return Action("hero", title, detail, ((name, D(target)),))


def hero_upgrade(state, *, stalled=False):
    stage = _hero_stage(state)
    if stage is None:
        return _first_run_hero(state) if is_first_run_after_transcension(state) else None
    _, hero_id, hero, cap = stage
    entry = state["heroes"].get(hero_id)
    if entry is None:
        return _compare_hero_purchases(state, hero_id, hire_only=True)
    current = int(D(entry["level"]))
    gold = D(state["gold"])
    price_factor = _hero_price_factor(state)
    switch_level = 725 if hero_id == "28" else 1000
    for target in range(cap, max(199, current), -25):
        if (not stalled and target - current < 100 and target // 1000 == current // 1000
                and not current < switch_level <= target):
            break
        price = _hero_levels_cost(hero_id, current, target, price_factor)
        if price <= gold:
            compared = _compare_hero_purchases(state, hero_id)
            if compared:
                return compared
            title = _hero_purchase_title(hero, current, target)
            zone = state.get("run_zone")
            next_step = (f"После покупки атакуйте босса зоны {(zone // 5 + 1) * 5}."
                         if zone is not None else "После покупки продолжите продвижение к боссу.")
            why = "Забег замедлился. " if stalled else ""
            multiplier = 4
            if target % 1000 == 0:
                multiplier = 10
            elif hero_id != "7" and 525 <= target <= 725:
                multiplier = 5
            return Action("hero", title, why + f"Сейчас уровень {current}. На уровне {target} срабатывает "
                          f"множитель ×{multiplier} к личному урону героя. На покупку нужно до {number(price)} "
                          f"золота, у вас {number(gold)}. " + next_step,
                          ((hero, D(target)),))
    return _compare_hero_purchases(state, hero_id, hire_only=True)


def at_boss_frontier(state):
    zone = state.get("run_zone")
    return zone is not None and (zone + 1) % 5 == 0 and zone <= D(state["currentZoneHeight"]) <= zone + 1


def at_boss_wall(state, observation):
    return observation.stalled and at_boss_frontier(state)


def _late_carry(state):
    if not late_damage_pair(state):
        return None
    hero_id = max(("39", "40"), key=lambda key: normalized_hero_damage(state, key))
    if normalized_hero_damage(state, hero_id) * 2 >= normalized_team_damage(state):
        return hero_id


def _boss_hero_plan(state, income):
    """Choose the nearest damage milestone on the established hero route."""
    stage = _hero_stage(state)
    if stage is None:
        # A buy here keeps the current gilds. Compare transfers separately.
        hero_id = _late_carry(state)
        if hero_id is None:
            return None
        name, cap = GAME_DATA["heroes"][hero_id], 9000
    else:
        _, hero_id, name, cap = stage
    heroes = state["heroes"]
    zone = state["run_zone"]
    retry = f"После покупки повторите босса зоны {zone + 1}."

    def compared_purchase(*, hire_only=False, waiting=False):
        if stage is None:
            return None
        compared = _compare_hero_purchases(state, stage[1], hire_only=hire_only, waiting=waiting)
        if compared:
            return Action("hero", compared.title, f"{compared.reason} {retry}", compared.upgrades)

    if hero_id not in heroes:
        return compared_purchase(hire_only=True)
    current = int(D(heroes[hero_id]["level"]))
    target = max(200, (current // 25 + 1) * 25)
    limit = cap
    if target > cap:
        if stage is None:
            return None
        index = HERO_STAGES.index(stage) + 1
        if index >= len(HERO_STAGES):
            return compared_purchase(hire_only=True)
        _, hero_id, name, _ = HERO_STAGES[index]
        if hero_id not in heroes:
            return compared_purchase(hire_only=True)
        current = int(D(heroes[hero_id]["level"]))
        target = 725 if hero_id == "28" else 1000
        limit = target

    price_factor = _hero_price_factor(state)

    def milestone_cost(level):
        return _hero_levels_cost(hero_id, current, level, price_factor)

    gold = D(state["gold"])
    milestones = range(target, limit + 1, 25)
    affordable_count = bisect_right(milestones, gold, key=milestone_cost)
    if affordable_count:
        target = milestones[affordable_count - 1]
    price = milestone_cost(target)
    compared = compared_purchase(waiting=not affordable_count)
    if compared:
        return compared
    choice = ((name, D(target)),)
    price_note = (f"«{name}», уровень {current} → {target}. Для покупки нужно до {number(price)} золота, "
                  f"на балансе {number(gold)}.")
    age = income.boss_hold_seconds
    if age:
        minutes, seconds = divmod(age, 60)
        price_note = f"Рекорд зоны {zone} держится как минимум {minutes} мин {seconds} с. " + price_note
    if price <= gold:
        return Action("hero", _hero_purchase_title(name, current, target), f"{price_note} {retry}", choice)
    return Action("farm", f"Фармите зону {zone} для прокачки героя «{name}» до уровня {target}",
                  f"{price_note} Осталось накопить до {number(price - gold)}. {retry}", choice)


def _hero_changed(old, later):
    if old["heroes"] == later["heroes"]:
        return False
    changed_gilds = set()
    for hero_id in old["heroes"].keys() | later["heroes"].keys():
        before = old["heroes"].get(hero_id, {})
        after = later["heroes"].get(hero_id, {})
        if before == after:
            continue
        earlier_level = int(D(before.get("level", 0)))
        level = int(D(after.get("level", 0)))
        if not earlier_level and level and hero_id in HERO_PRICES:
            return True
        if ("upgradeDamageMultiplier" in before and "upgradeDamageMultiplier" in after
                and before["upgradeDamageMultiplier"] != after["upgradeDamageMultiplier"] and level > 0):
            return True
        early_purchase = (hero_id in EARLY_HIRE_COSTS and is_first_run_after_transcension(later)
                          and max(earlier_level, level) < 200 and earlier_level != level)
        if early_purchase or (max(earlier_level, level) >= 200 and earlier_level // 25 != level // 25):
            return True
        if D(before.get("epicLevel", 0)) != D(after.get("epicLevel", 0)):
            changed_gilds.add(hero_id)
    if changed_gilds:
        # Near a stage transition either carry can still supply the damage.
        # Keep the conservative reset until the chart identifies an owned hero.
        for snapshot in (old, later):
            row = _gild_purchase_row(snapshot, GAME_DATA)
            if not row or D(snapshot["heroes"].get(row[0], {}).get("level", 0)) <= 0 or row[0] in changed_gilds:
                return True
    return False


def _equipped_relics_changed(old, later):
    before, after = old.get("relic_inventory"), later.get("relic_inventory")
    if before is None or after is None:
        return False
    if any(before.get(k) != after.get(k) for k in ("equipped", "idle_bonuses")):
        return True
    if "pieces" not in before or "pieces" not in after:
        return False

    def equipment(inventory):
        return sorted(sorted(item["bonuses"].items()) for item in inventory["pieces"]
                      if item["slot"] <= inventory["capacity"])

    return equipment(before) != equipment(after)


def plan_ancients(state, budget):
    levels = {k: entry["level"] for k, entry in state["ancients"].items()}
    discount_level = D(state["outsiders"].get("2", {}).get("level", 0))
    cycle_zone = state.get("cycle_zone_record")
    if cycle_zone is None:
        cycle_zone = state.get("run_zone") or state["zone_record"]
    return idle_plan(levels, D(budget), discount_level, D(state["power"]) / 100, cycle_zone)


@dataclass(frozen=True)
class ObservationPoint:
    stamp: int
    zone: int
    pending: D
    selected_zone: int | None = None

    @property
    def at_frontier(self):
        return self.selected_zone in (self.zone, self.zone + 1)

    @property
    def at_boss(self):
        return (self.zone + 1) % 5 == 0 and self.at_frontier


@dataclass(frozen=True)
class RunObservation:
    samples: tuple[ObservationPoint, ...]
    window: int
    reset_reason: str

    @property
    def elapsed(self):
        return self.samples[-1].stamp - self.samples[0].stamp if self.samples else 0

    @property
    def boss_hold_seconds(self):
        """Time witnessed at this boss or the zone immediately before it."""
        if not self.samples:
            return 0
        last = self.samples[-1]
        first = last
        for point in reversed(self.samples):
            if point.zone != last.zone or not point.at_boss:
                break
            first = point
        return last.stamp - first.stamp

    @property
    def complete(self):
        return self.elapsed >= self.window

    @property
    def gained_zones(self):
        return max(0, self.samples[-1].zone - self.samples[0].zone) if self.samples else 0

    @property
    def gained_souls(self):
        return self.samples[-1].pending - self.samples[0].pending if self.samples else D(0)

    @property
    def reward_percent(self):
        return self.percent_at(self.samples[-1]) if self.samples else D(0)

    def percent_at(self, point):
        """Cumulative gain as a share of the final payout used by the stall rule."""
        if not self.samples or not self.samples[-1].pending:
            return D(0)
        return (point.pending - self.samples[0].pending) / self.samples[-1].pending * 100

    @property
    def moving(self):
        return bool(self.elapsed and (self.gained_zones > 1 or self.gained_souls > self.samples[-1].pending / 100))

    @property
    def stalled(self):
        return self.complete and not self.moving

    @property
    def progress(self):
        if self.complete:
            return self.elapsed, self.gained_zones, self.gained_souls
        return None


def _timed_saves(snapshots):
    # Prefer the enriched representation when two tracker versions saw one write.
    for _, rows in groupby(reversed(snapshots), key=itemgetter(0)):
        rows = list(rows)
        complete = [r for r in rows if r[1].get("run_zone") is not None and r[1].get("play_seconds") is not None]
        yield from complete or rows


def _same_run(old, current):
    return (old.get("ascensions") is not None and old["ascensions"] == current.get("ascensions")
            and old.get("transcensions") is not None and old["transcensions"] == current.get("transcensions")
            and (old.get("run_number") is None or current.get("run_number") is None
                 or old["run_number"] == current["run_number"])
            and (not old.get("run_started_ms") or old["run_started_ms"] == current.get("run_started_ms")))


def observe_run(state, snapshots, window=300, *, income_only=False, require_frontier=False):
    """Income observations span purchases. First-run timing also requires play near the frontier."""
    if not snapshots:
        return RunObservation((), window, "Ожидаем первое сохранение.")
    if state.get("run_zone") is None:
        return RunObservation((), window, "В последнем сохранении нет рекорда текущего забега.")
    end = last_stamp = snapshots[-1][0]
    later = state
    points = []
    reason = ""
    for stamp, old in _timed_saves(snapshots):
        gap = last_stamp - stamp
        if not _same_run(old, state):
            reason = "Начался новый забег."
            break
        if not 0 <= gap <= 120:
            reason = "Между сохранениями был перерыв."
            break
        frontier = old.get("run_zone")
        old_play, later_play = old.get("play_seconds"), later.get("play_seconds")
        if (type(frontier) is not int or frontier < 0 or type(old_play) is not int
                or old_play < 0 or type(later_play) is not int or later_play < 0):
            reason = "Для оценки темпа нужны сохранения с рекордом забега и игровым таймером."
            break
        if not income_only:
            if _equipped_relics_changed(old, later):
                reason = "Отсчёт начался заново после изменения экипировки реликвий."
                break
            if old["ancients"] != later["ancients"] or old["outsiders"] != later["outsiders"] or _hero_changed(old, later):
                reason = "Отсчёт начался заново после изменения уровней или позолоты."
                break
        selected_value = old.get("currentZoneHeight")
        selected = int(D(selected_value)) if selected_value is not None else None
        if not income_only or require_frontier:
            if selected is None:
                reason = "В сохранении отсутствует выбранная зона."
                break
            if selected + 1 < frontier:
                reason = "Темп измеряется у рекорда забега. В сохранении выбрана более ранняя зона."
                break
        try:
            pending = D(old["pending"])
        except (KeyError, TypeError, InvalidOperation):
            pending = D("NaN")
        if not pending.is_finite() or pending < 0:
            reason = "В снимке отсутствует корректная ожидаемая награда."
            break
        if ((frontier is not None and later.get("run_zone") is not None and frontier > later["run_zone"])
                or (points and pending > points[-1].pending)):
            reason = "Рекорд зоны или ожидаемая награда уменьшились."
            break
        if (later_play - old_play) * 5 < gap * 4:
            reason = "По игровому таймеру между сохранениями была пауза."
            break
        points.append(ObservationPoint(stamp, frontier, pending, selected))
        if end - stamp >= window:
            break
        last_stamp, later = stamp, old
    return RunObservation(tuple(reversed(points)), window, reason)


def recent_progress(state, snapshots, window=300):
    return observe_run(state, snapshots, window).progress


def outsider_purchase(state):
    remaining = int(D(state["ancientSouls"]))
    if remaining <= 0:
        return None
    total = int(D(state["ancientSoulsTotal"]))
    targets = outsider_plan(total, max(100, min(state["zone_record"], 5460000)))
    purchases = []
    spent = 0
    for kind in (6, 7, 8, 10, 2, 5, 3):
        level = int(D(state["outsiders"].get(str(kind), {}).get("level", 0)))
        invested = outsider_cost(level, kind)
        cap = invested + remaining if kind == 3 else affordable(invested + remaining)
        target = min(cap, targets[kind])
        if target > level:
            cost = outsider_cost(target, kind) - invested
            spent += cost
            remaining -= cost
            purchases.append((OUTSIDERS[kind], D(target)))
    if purchases:
        return Action("outsiders", "Прокачайте чужаков",
                      f"На эти уровни хватит уже доступных древних душ. Стоимость — {number(spent)}.",
                      tuple(purchases))
    return None


def _gild_row(state, game):
    """Use the chart and retain a carry whose level already qualifies for its stage."""
    gold = D(state["gold"])
    row = next((r for r in reversed(game["gilds"]) if gold > 0 and gold.adjusted() >= int(r[2])), None)
    # Spending most of the gold on a later carry must not move its gilds back
    # to Samurai. Levels persist for the remainder of the current ascension.
    stage = _hero_stage(state)
    if stage is not None and (row is None or int(row[2]) < 280):
        row = next(r for r in game["gilds"] if int(r[2]) == stage[0])
    # Later rotations can return to the same hero repeatedly. A qualifying
    # owned carry is stronger evidence of the stage than gold left after a buy.
    if any(int(k) >= 41 and D(v["level"]) > 0 for k, v in state["heroes"].items()):
        gold_stage = int(row[2]) if row else -1
        for candidate in reversed(game["gilds"]):
            threshold = int(candidate[2])
            if threshold <= gold_stage or threshold < 500:
                break
            required = D(candidate[1].split("-")[0].replace(",", ""))
            entry = state["heroes"].get(candidate[0], {})
            if D(entry.get("level", 0)) >= required:
                row = candidate
                break
    return row


def _gild_purchase_row(state, game):
    """Among developed carries on the supported route, prefer the larger gain per gild."""
    if late_damage_pair(state):
        hero = max(("40", "39"), key=lambda key: normalized_hero_damage(state, key, gilds=0))
        return next((r for r in reversed(game["gilds"]) if r[0] == hero
                     and D(r[1].replace(",", "")) <= D(state["heroes"][hero]["level"])), None)
    row = _gild_row(state, game)
    if not row or int(row[2]) >= 280 or not supports_damage_comparison(state):
        return row
    available = []
    for candidate in game["gilds"]:
        hero_id, levels, threshold = candidate
        if int(threshold) >= 280:
            break
        required = D(levels.split("-")[0].replace(",", ""))
        if D(state["heroes"].get(hero_id, {}).get("level", 0)) >= required:
            available.append(candidate)
    # Gilds multiply ungilded DPS by the same increment on every hero.
    return max(available, key=lambda r: normalized_hero_damage(state, r[0], gilds=0), default=row)


def gild_target(state, game):
    row = _gild_purchase_row(state, game)
    if not row:
        return None
    return _gild_target_levels(state, game, row)


def _gild_target_levels(state, game, row):
    hero_id, levels, _ = row
    entry = state["heroes"].get(hero_id, {})
    count = sum(D(h["epicLevel"]) for h in state["heroes"].values()) - D(entry.get("epicLevel", 0))
    return game["heroes"][hero_id], D(levels.split("-")[0].replace(",", "")), D(entry.get("level", 0)), count


def _gild_batch(state, game, row, observation, income):
    unopened = state["unopened_gilds"]
    label = f"Позолота · накоплено {number(unopened)} шт."
    open_label = f"Откройте позолоту · {number(unopened)} шт."
    pace = income or observation
    stuck = pace is not None and pace.boss_hold_seconds >= 300
    fast = pace is not None and sustained_boss_progress(pace) is not None
    if not row and state["transcensions"]:
        return Check("gilds", label, "ok", "Копите позолоту до выбора основного героя.")
    if not state["transcensions"]:
        if fast:
            return Check("gilds", label, "ok", "Боссы проходятся быстро. Пока копите позолоту.")
        return Check("gilds", open_label, "recommended", "Откройте награды в игре. Пока оставьте их на получателях.")
    name, required, level, _ = _gild_target_levels(state, game, row)
    if level < required:
        return Check("gilds", label, "ok", f"Копите до уровня {number(required)} героя «{name}».")
    worn = D(state["heroes"][row[0]]["epicLevel"])
    step = gild_multiplier_step(state)
    base = 1 + worn * step
    percent = unopened * step * 100 / base
    gain = number(percent).replace(".", ",") if percent >= D(".01") else "< 0,01"
    detail = f"Если все награды получит «{name}», прирост урона героя составит {gain} %. "
    slowed = observation is not None and observation.stalled
    if not fast and percent >= (3 if stuck or slowed else 5):
        if stuck:
            detail = "Босс не пройден за пять минут. " + detail
        return Check("gilds", open_label, "recommended",
                     detail + "После автосохранения трекер проверит, сколько позолот выгодно перенести.")

    def threshold(pct):
        return number((base * pct / (100 * step)).to_integral_value(rounding="ROUND_CEILING"))

    if fast:
        detail += "Боссы проходятся быстро. Пока копите позолоту."
    elif percent < 3:
        detail += f"Копите до {threshold(3)} шт. для 3 % при замедлении или до {threshold(5)} шт. для 5 %."
    else:
        detail += f"Откройте при замедлении или накопите {threshold(5)} шт. для 5 %."
    return Check("gilds", label, "ok", detail)


def gild_review(state, game, action, *, observation=None, income=None):
    label = "Позолота"
    unopened = state.get("unopened_gilds")
    if unopened and (not action or action.kind not in {"ascend", "transcend", "consider_transcension"}):
        row = _gild_purchase_row(state, game)
        batch = _gild_batch(state, game, row, observation, income)
        if batch.status != "ok" or not row or not state["transcensions"]:
            return batch
        # A new unopened reward must not hide a profitable transfer after a carry switch.
        _, _, _, outside = _gild_target_levels(state, game, row)
        pace = income or observation
        if outside and (pace is None or not sustained_boss_progress(pace)):
            transfer = _transfer_review(state, game, action, observation, row, min_gain=D(".05"))
            if transfer.status == "recommended":
                return replace(transfer, detail=f"{transfer.detail} {batch.label}. {batch.detail}")
        return batch
    if not state["transcensions"]:
        return Check("gilds", label, "ok", "До первого Преодоления оставьте позолоту у текущих героев.")
    row = _gild_purchase_row(state, game)
    if not row:
        return Check("gilds", label, "ok", "До первого перехода по таблице позолоты выгоднее сохранить души.")
    pace = income or observation
    if unopened == 0 and pace is not None and sustained_boss_progress(pace):
        return Check("gilds", label, "ok", "Боссы проходятся быстро. Отложите перенос позолоты.")
    return _transfer_review(state, game, action, observation, row, min_gain=D(".03") if unopened == 0 else D(0))


def _transfer_review(state, game, action, observation, row, *, min_gain=D(0)):
    label = "Позолота"
    hero, required, level, count = _gild_target_levels(state, game, row)
    if count == 0:
        return Check("gilds", label, "ok", f"Для переноса на героя «{hero}» нет позолот у других героев.")
    if level < required:
        return Check("gilds", label, "ok", f"Пока сохраняйте позолоту. Ориентир для героя «{hero}» — уровень {number(required)}.")
    if action and action.kind == "consider_transcension":
        return Check("gilds", label, "ok", "Вернитесь к переносу позолоты, если продолжите этот цикл.")
    if action and action.kind in ("ascend", "transcend"):
        return Check("gilds", label, "ok", "Сохраните души до сброса и следующего расчёта.")
    balance = D(state["heroSouls"])
    _, spent, reserve = plan_ancients(state, balance)
    # Keep the bank for the current Siyalatas level even if the planner could
    # not afford any upgrades and consequently returned a zero reserve.
    if D(state["ancients"].get("16", {}).get("level", 0)) == 0:
        reserve = max(reserve, D(state["ancients"].get("5", {}).get("level", 0)) ** 2)
    free = max(D(0), balance - spent - reserve)
    affordable = int(count) if free >= count * TRANSFER_PRICE else int(free) // TRANSFER_PRICE
    budget = (f"После покупок патриархов и резерва доступно {number(free)} душ. "
              f"По {TRANSFER_PRICE} душ за штуку хватит на {number(affordable)} из {number(count)} позолот.")
    if not affordable:
        return Check("gilds", label, "ok", f"Отложите перенос на героя «{hero}». {budget}")
    early = "unopened_gilds" in state and (observation is None or not observation.stalled)
    if not early and (observation is None or not observation.complete):
        return Check("gilds", label, "unknown", f"{budget} Для оценки замедления нужны пять минут наблюдений.")
    compare_hero = action is not None and action.kind == "hero"
    if ((not early and not observation.stalled) or (action and action.kind == "outsiders")
            or (compare_hero and not early and not at_boss_frontier(state))):
        return Check("gilds", label, "ok", f"{budget} Проверьте перенос при подтверждённом замедлении после прокачки.")
    estimate = best_gild_transfer(state, row[0], affordable)
    if estimate is None:
        if early or state.get("unopened_gilds"):
            return Check("gilds", label, "ok", "На этом этапе перенос по таблице проверим при замедлении.")
        if compare_hero:
            return Check("gilds", label, "ok", f"{budget} Сначала купите уровни героя. Для этой стадии "
                         "нет проверенного сравнения покупок по урону.")
        if affordable < count or int(row[2]) < 265 or supports_damage_comparison(state):
            return Check("gilds", label, "unknown", f"{budget} Для расчёта выгоды переноса недостаточно данных об уроне.")
        qty = affordable
        explanation = "Полный перенос выбран по таблице позолоты для поздней стадии. Прогноз изменения урона недоступен."
    else:
        qty, ratio = estimate
        if ratio - 1 < min_gain:
            return Check("gilds", label, "ok", "Копите позолоту для более крупного переноса.")
        if qty and compare_hero:
            if len(action.upgrades) != 1:
                return Check("gilds", label, "ok", f"{budget} Сначала выполните рекомендацию по героям.")
            name, target_level = action.upgrades[0]
            hero_id = next((key for key, title in game["heroes"].items() if title == name), None)
            if hero_id is None:
                return Check("gilds", label, "unknown", f"{budget} Не удалось сопоставить урон выбранного героя.")
            team = normalized_team_damage(state)
            gain = normalized_hero_damage(state, hero_id, level=target_level) - normalized_hero_damage(state, hero_id)
            if team <= 0 or ratio <= 1 + gain / team:
                return Check("gilds", label, "ok", f"{budget} Покупка уровней героя «{name}» за золото "
                             "даёт команде не меньший расчётный прирост автоатаки.")
        increase = (ratio - 1) * 100
        percent = number(increase).replace(".", ",") if increase >= D(".01") else "< 0,01"
        explanation = (f"Расчётный прирост автоатаки команды — {percent} %. Оценка учитывает потерю бонуса "
                       "от потраченных душ и вариант, при котором сильнейшие герои отдают позолоту первыми.")
        if qty and "upgradeDamageMultiplier" not in state["heroes"][row[0]]:
            explanation += f" В этом снимке личные улучшения героя «{hero}» оценены по нижней границе."
    if not qty:
        return Check("gilds", label, "ok", f"{budget} С учётом потери душ и позолоты у других героев "
                     f"расчёт не подтверждает рост урона от переноса на героя «{hero}».")
    partial = qty < count
    if partial and not early and not at_boss_wall(state, observation):
        return Check("gilds", label, "ok", f"{budget} Частичный перенос стоит проверить при остановке у босса.")
    cost = qty * TRANSFER_PRICE
    title = ("Перенесите часть позолоты" if partial else "Перенесите всю позолоту") + f" на героя «{hero}»"
    return Check("gilds", title, "recommended",
                 f"Перенесите {number(qty)} из {number(count)} шт. по {TRANSFER_PRICE} душ за штуку. "
                 f"Стоимость — {number(cost)} душ, остаток на балансе — {number(balance - cost)}. {explanation}")


@dataclass(frozen=True)
class UpgradeOutcome:
    hero: str
    before_level: int
    after_level: int
    first: ObservationPoint
    last: ObservationPoint
    stop_reason: str

    @property
    def elapsed(self):
        return self.last.stamp - self.first.stamp

    @property
    def gained_zones(self):
        return self.last.zone - self.first.zone

    @property
    def gained_souls(self):
        return self.last.pending - self.first.pending


def _upgrade_interruption(old, later):
    for hero_id, hero in later["heroes"].items():
        previous = old["heroes"].get(hero_id, {})
        before, after = D(previous.get("level", 0)), D(hero["level"])
        if before != after:
            name = GAME_DATA["heroes"].get(hero_id, f"ID {hero_id}")
            return f"В следующем снимке изменился уровень героя «{name}» ({number(before)} → {number(after)})."
    if old["heroes"] != later["heroes"]:
        return "В следующем снимке изменилось распределение позолоты или состав героев."
    if old["ancients"] != later["ancients"]:
        return "В следующем снимке изменилась прокачка патриархов."
    return "В следующем снимке изменилась прокачка чужаков."


def last_upgrade_outcome(snapshots):
    """Observe a carry milestone from its first recorded new level to the next interruption."""
    if not snapshots:
        return None
    state = snapshots[-1][1]
    saves = _timed_saves(snapshots)
    later_stamp, later = next(saves)
    end_stamp, end = later_stamp, later
    stop_reason = ""
    for stamp, old in saves:
        if not _same_run(old, state):
            break
        if (old.get("run_zone") is None or later.get("run_zone") is None
                or old.get("play_seconds") is None or later.get("play_seconds") is None
                or old["run_zone"] > later["run_zone"] or old["play_seconds"] > later["play_seconds"]
                or D(old["pending"]) > D(later["pending"])):
            break
        heroes_changed = old["heroes"] != later["heroes"]
        if heroes_changed:
            # The purchase can use up the gold that identified the hero's stage.
            for snapshot in (later, old):
                stage = _hero_stage(snapshot)
                hero_id = stage[1] if stage else _late_carry(snapshot)
                if hero_id not in old["heroes"] or hero_id not in later["heroes"]:
                    continue
                name = GAME_DATA["heroes"][hero_id]
                before = int(D(old["heroes"][hero_id]["level"]))
                after = int(D(later["heroes"][hero_id]["level"]))
                if after < before:
                    return None
                if after >= 200 and after // 25 > before // 25:
                    first = ObservationPoint(later_stamp, later["run_zone"], D(later["pending"]))
                    last = ObservationPoint(end_stamp, end["run_zone"], D(end["pending"]))
                    return UpgradeOutcome(name, before, after, first, last, stop_reason)
        gap = later_stamp - stamp
        if gap > 120 or (later["play_seconds"] - old["play_seconds"]) * 5 < gap * 4:
            end_stamp, end = stamp, old
            stop_reason = "Наблюдение завершено перед перерывом в игре или в записях."
        elif _equipped_relics_changed(old, later):
            end_stamp, end = stamp, old
            stop_reason = "В следующем снимке изменилась экипировка реликвий."
        elif heroes_changed or old["ancients"] != later["ancients"] or old["outsiders"] != later["outsiders"]:
            end_stamp, end = stamp, old
            stop_reason = _upgrade_interruption(old, later)
        later_stamp, later = stamp, old
    return None


@dataclass(frozen=True)
class AscensionAssessment:
    observation: RunObservation
    current_level: D | None
    after_level: D | None
    can_ascend: bool
    first_run: bool = False
    first_boss_reward: bool = False

    @property
    def _minimum_start_reward(self):
        points = self.observation.samples
        if not points or not points[-1].pending:
            return None
        end = points[-1].pending
        with localcontext(prec=max(28, len(end.as_tuple().digits) + 2)):
            return end * D(".99")

    @property
    def _income_boundary(self):
        minimum = self._minimum_start_reward
        return minimum.compare(self.observation.samples[0].pending) if minimum is not None else None

    @property
    def within_income_limit(self):
        boundary = self._income_boundary
        return boundary is not None and boundary <= 0

    @property
    def slow_income(self):
        return self.observation.complete and self.within_income_limit

    @property
    def strong_gain(self):
        if self.current_level is None or self.after_level is None or self.current_level <= 0:
            return False
        with localcontext(prec=max(28, len(self.current_level.as_tuple().digits) + 1)):
            return self.after_level >= 2 * self.current_level

    @property
    def ready(self):
        if self.first_run:
            return self.can_ascend and self.first_run_payoff
        return self.can_ascend and self.slow_income and self.strong_gain

    @property
    def first_run_payoff(self):
        return self.first_boss_reward and self.slow_income and self.observation.gained_zones <= 1

    @property
    def decision_wait_seconds(self):
        """Earliest qualifying window if the current payout and frontier stay fixed."""
        eligible = self.first_boss_reward if self.first_run else self.strong_gain
        minimum = self._minimum_start_reward
        if not self.can_ascend or not eligible or minimum is None:
            return None
        obs = self.observation
        last = obs.samples[-1]
        # The income rule compares endpoints. Small payouts after the threshold
        # was reached need not postpone the decision by another full window.
        start = next(point for point in obs.samples if point.pending >= minimum
                     and (not self.first_run or last.zone - point.zone <= 1))
        return max(0, start.stamp + obs.window - last.stamp)

    def wait_detail(self, *, early_option=False):
        wait = self.decision_wait_seconds
        if not wait:
            return ""
        minutes, seconds = divmod(wait, 60)
        duration = f"{minutes} мин" if minutes else ""
        if seconds:
            duration = (duration + f" {seconds} с").strip()
        condition = "рекорд и награда сохранятся" if self.first_run else "награда сохранится"
        if early_option:
            return f"Если {condition}, через {duration} активной игры сработает и правило 15 минут."
        return (f"До решения о Вознесении — ещё {duration} активной игры, если {condition}. "
                "Трекер проверит условия при следующем автосохранении после этого срока.")

    @property
    def growth_text(self):
        obs = self.observation
        pct = number(obs.reward_percent).replace(".", ",")
        if pct == "1" and self._income_boundary:
            return "< 1 %" if self._income_boundary < 0 else "> 1 %"
        if pct == "0" and obs.gained_souls:
            return "< 0,01 %"
        return pct + " %"

    def resumed_progress_note(self):
        if self.first_run or not self.ready:
            return ""
        points = self.observation.samples
        latest = points[-1]
        # Use the uninterrupted income window: buying levels at a wall does
        # not invalidate the earlier observations of the same frontier.
        for zone, group in groupby(points, key=lambda point: point.zone):
            plateau = list(group)
            last = plateau[-1]
            held = last.stamp - plateau[0].stamp
            if latest.zone > zone and latest.stamp - last.stamp <= 120 and held >= 300:
                minutes, seconds = divmod(held, 60)
                return (f"Продвижение возобновилось. Рекорд держался не менее {minutes} мин {seconds} с, "
                        f"затем вырос с {zone} до {latest.zone} (+{latest.zone - zone}).")
        return ""

    def reason(self):
        obs = self.observation
        minutes, seconds = divmod(obs.elapsed, 60)
        duration = f"{minutes} мин" + (f" {seconds} с" if seconds else "")
        income = (f"За {duration} пройдено новых зон — {obs.gained_zones}. "
                  f"Награда за Вознесение — {number(obs.samples[0].pending)} → {number(obs.samples[-1].pending)} душ. "
                  f"Прирост — {number(obs.gained_souls)} душ ({self.growth_text} от конечной награды, порог 1 %).")
        if self.first_run:
            return income + " После первого Вознесения эти души можно потратить на призыв и прокачку патриархов."
        detail = (income + f" По Idle-плану целевой уровень патриарха «{ANCIENTS[5]}» на текущий баланс — "
                  f"{number(self.current_level)}, после Вознесения — {number(self.after_level)}.")
        return " ".join(filter(None, (detail, self.resumed_progress_note())))


def assess_ascension(state, snapshots):
    first_run = is_first_run_after_transcension(state)
    observation = observe_run(state, snapshots, window=900, income_only=True, require_frontier=first_run)
    can_ascend = state.get("can_ascend") is True
    if first_run:
        # Omeet at zone 100 yields one soul. Hero levels also add to pending,
        # so use the separate boss payout to detect a productive later boss.
        first_boss_reward = (state.get("run_zone") or 0) >= 105 and D(state.get("primalSouls") or 0) > 1
        return AscensionAssessment(observation, None, None, can_ascend, first_run, first_boss_reward)
    balance = D(state["heroSouls"])
    current, _, _ = plan_ancients(state, balance)
    try:
        pending = D(state["pending"])
    except (KeyError, TypeError, InvalidOperation):
        pending = D("NaN")
    after = None
    if pending.is_finite() and pending >= 0 and 5 in current:
        after = current[5]
        if pending:
            targets, _, _ = plan_ancients(state, balance + pending)
            after = targets[5]
    return AscensionAssessment(observation, current.get(5), after, can_ascend)


def relic_reset_detail(inventory, relic_plan, kind):
    if not inventory:
        return ""
    if kind in {"transcend", "consider_transcension"} and (inventory["equipped"] or inventory["bag"]):
        return "При Преодолении исчезнут все реликвии, включая надетые, и кузнечные ядра."
    if kind != "ascend":
        return ""
    if inventory.get("complete") is False:
        return ("Перед Вознесением проверьте экипировку и сумку в игре. "
                "В сохранении удалось опознать не все предметы. После сброса останутся только надетые.")
    if not inventory["bag"]:
        return ""
    if "pieces" not in inventory:
        return ("Перед сбросом наденьте реликвии, которые хотите сохранить. "
                "Игра предложит переработать оставшуюся сумку целиком.")
    if relic_plan.moves:
        return f"Перед Вознесением подготовьте экипировку. {relic_plan.title.rstrip('.')}. В новый забег перейдут только надетые вещи."
    return relic_plan.salvage_note


def _productive_runs(state):
    completed = state.get("as_gain_runs")
    if completed is None:
        return None, False
    before = state.get("as_at_run_start")
    if before is None:
        before = state.get("as_banked")
    gain = state.get("as_now")
    return completed, before is not None and gain is not None and gain > before


def _productive_transcension(state, events, *, early=False):
    """Choose a reset at a qualifying decision point in the early TP strategy."""
    gain = state.get("as_now")
    if (not state.get("can_transcend") or gain is None or gain <= 0 or not state["transcensions"]
            or D(state["power"]) >= 24):
        return None
    completed, productive_now = _productive_runs(state)
    if completed is None or completed + productive_now < 3:
        return None
    total = completed + productive_now
    progress = f"Завершено Вознесений с приростом древних душ в этом цикле — {completed}."
    if productive_now:
        progress += f" Текущий забег тоже принёс прирост. Вместе с ним таких забегов — {total}."
    reward = f"Прямое Преодоление сейчас даст {number(gain)} древних душ"
    if D(state.get("pending", 0)) > 0:
        reward += " с учётом ожидаемых душ за Вознесение"
    parts = [progress, reward + "."]
    optional = total == 3 or early
    if optional and productive_now and state.get("can_ascend") and D(state.get("pending", 0)) > 0:
        parts.append(f"Чтобы остаться в этом цикле, можно вознестись за {number(state['pending'])} душ "
                     "героев и пройти ещё один забег.")
    elif optional:
        parts.append("Можно продолжить начавшийся забег и вернуться к Преодолению позже.")
    parts.append(repeat_run_detail(state, events, number))
    reason = " ".join(filter(None, parts))
    if optional:
        return Action("consider_transcension", f"Можно сделать Преодоление за {number(gain)} древних душ", reason)
    return Action("transcend", "Сделайте Преодоление", reason)


def _long_boss_stall(state, snapshots, observation, ascension):
    if not (observation.stalled and ascension.slow_income and ascension.can_ascend
            and ascension.observation.boss_hold_seconds >= 900
            and ascension.current_level and ascension.after_level
            and ascension.after_level >= D("1.5") * ascension.current_level):
        return False
    pace = observe_run(state, snapshots, window=1800, income_only=True, require_frontier=True)
    return pace.boss_hold_seconds >= 1800 and pace.gained_souls == 0


def _compare_farming(state, events, action, observation, ascension, relic_plan, snapshots):
    efficiency = run_efficiency(state, ascension.observation)
    if efficiency is None:
        return action
    compared = efficiency.detail(number)
    points = observation.samples
    slow_zone = observation.stalled and points[-1].selected_zone == points[-1].zone + 1
    # Give a just-purchased hero milestone its first retry on a supported route.
    extended = not ascension.strong_gain and _long_boss_stall(state, snapshots, observation, ascension)
    if not (efficiency.slower_than_run and ascension.can_ascend and (ascension.strong_gain or extended)
            and (efficiency.recent_wall or slow_zone) and points and points[-1].at_frontier
            and (observation.elapsed or _hero_stage(state) is None)):
        return Action(action.kind, action.title, f"{action.reason} {compared}", action.upgrades)
    zone = state["run_zone"]
    held = ascension.observation.boss_hold_seconds
    if extended:
        frontier = (f"У босса {zone + 1} за 30 минут активной игры награда не выросла. "
                    "При такой задержке достаточно роста цели на 50%, чтобы рассмотреть Вознесение.")
    elif held:
        minutes, seconds = divmod(held, 60)
        frontier = f"У босса {zone + 1} рекорд стоит {minutes}:{seconds:02d} или дольше."
    elif efficiency.recent_wall:
        frontier = f"После задержки у босса {efficiency.recent_wall} рекорд достиг зоны {zone}."
    else:
        frontier = f"Новых зон за {observation.elapsed // 60} мин — {observation.gained_zones}."
    transcend = _productive_transcension(state, events, early=True)
    if transcend:
        return Action(transcend.kind, transcend.title, f"{compared} {frontier} {transcend.reason}")
    plan = (f"Цель патриарха «{ANCIENTS[5]}» по Idle-плану вырастет с {number(ascension.current_level)} "
            f"до {number(ascension.after_level)}.")
    purchase = action.reason if action.upgrades else ""
    wait = ascension.wait_detail(early_option=True)
    reminder = relic_reset_detail(state.get("relic_inventory"), relic_plan, "ascend")
    return Action("consider_ascension", f"Можно вознестись сейчас за {number(state['pending'])} душ",
                  " ".join(filter(None, (compared, frontier, plan, purchase, wait, reminder))))


def _gold_wait(state, snapshots, observation, key, target):
    start = observation.samples[0].stamp
    before = next(s for t, s in reversed(snapshots) if t == start)
    level = int(D(state["heroes"][key]["level"]))
    old = int(D(before["heroes"].get(key, {}).get("level", 0)))
    if old > level:
        return None
    factor = _hero_price_factor(state)
    gold = D(state["gold"])
    income = gold - D(before["gold"]) + _hero_levels_cost(key, old, level, factor)
    if income <= 0:
        return None
    remaining = _hero_levels_cost(key, level, target, factor) - gold
    seconds = remaining * observation.elapsed / income
    if 0 < seconds <= 300:
        return int(seconds.to_integral_value(rounding="ROUND_CEILING"))
    return None


def _rate_choice(state, events, snapshots, observation, hero):
    ratio, wait = None, 0
    if hero and hero.upgrades:
        name, target = hero.upgrades[0]
        key = next(k for k, title in GAME_DATA["heroes"].items() if title == name)
        if hero.kind == "farm":
            wait = _gold_wait(state, snapshots, observation, key, int(target))
        if wait is not None:
            ratio = damage_ratio(state, [(key, int(target))])
            if ratio is None or ratio < D("1.1"):
                return None
    rates = compare_rates(state, events, snapshots, observation, ratio, wait or 0)
    if rates is None:
        return None
    detail = rates.detail(number)
    if ratio is not None and rates.continuation > rates.restart * D("1.2"):
        return replace(hero, reason=f"{detail} {hero.reason}", rate_note=detail)
    if ratio is not None:
        detail += f" Проверена покупка «{hero.upgrades[0][0]}» до уровня {number(hero.upgrades[0][1])}."
        if rates.continuation > rates.restart:
            detail += " Перевес не превышает запас в 20%, поэтому действует правило 15 минут."
    elif hero and hero.upgrades:
        detail += " На следующий рубеж героя пока не хватает золота."
    return Action("ascend", "Сделайте Вознесение", detail, rate_note=detail)


def _gild_retry(state, events, snapshots):
    """One bounded retry from the first qualifying 15-minute window."""
    if not at_boss_frontier(state) or not late_damage_pair(state):
        return None
    history = observe_run(state, snapshots, window=1080, income_only=True)
    last = history.samples[-1]
    first = next(p for p in history.samples if p.pending >= last.pending * D(".99"))
    remaining = 1080 - (last.stamp - first.stamp)
    if remaining <= 0:
        return None
    # Freeze the decision at the original deadline. Later gold and newly
    # opened gilds must neither create a second trial nor cut this one short.
    i = len(snapshots) - 1
    while i and snapshots[i - 1][0] >= first.stamp + 900:
        i -= 1
    prior = snapshots[:i + 1]
    before = prior[-1][1]
    if before.get("run_zone") != last.zone or not before.get("can_ascend"):
        return None
    pace = observe_run(before, prior)
    if not at_boss_wall(before, pace):
        return None
    key = _late_carry(before)
    if not key:
        return None
    level = int(D(before["heroes"][key]["level"]))
    target = (level // 25 + 1) * 25
    wait = _gold_wait(before, prior, pace, key, target)
    if wait is None or wait > 180:
        return None
    opportunity = gild_opportunity(before, prior, key)
    if not opportunity:
        return None
    missing, count, rate = opportunity
    rates = compare_rates(before, events, prior, pace, None)
    rate = rate * 300 / (300 + wait)
    if not rates or rate <= rates.restart * D("1.2"):
        return None
    name = GAME_DATA["heroes"][key]
    check = ""
    if state.get("unopened_gilds"):
        check = f"Откройте позолоту в игре — {number(state['unopened_gilds'])} шт. "
    elif "unopened_gilds" not in state and state["heroes"][key].get("epicLevel") == before["heroes"][key].get("epicLevel"):
        check = (f"Возможный запас позолоты по рекорду цикла — около {missing} шт. "
                 "Проверьте награды в игре и откройте доступные. ")
    if D(state["heroes"][key]["level"]) < target:
        check += f"Цель для героя «{name}» — уровень {target}. "
    detail = (f"После усиления с позолотой ≈{number(rate)} душ/ч, после Вознесения ≈{number(rates.restart)} душ/ч. "
              f"Похожих эпизодов — {count}. Уверенность низкая.")
    return Action("farm", f"Повторите бой с боссом зоны {last.zone + 1} · осталось {remaining // 60}:{remaining % 60:02d}",
                  f"{check}Включите продвижение. {detail}", rate_note=detail)


def _recent_trial(events, snapshots, income):
    """Reconstruct a recommended purchase from the evidence available before it."""
    for i in range(len(snapshots) - 1, 0, -1):
        stamp, after = snapshots[i]
        if stamp <= income.samples[0].stamp:
            break
        before = snapshots[i - 1][1]
        if (before["heroes"] == after["heroes"] or not at_boss_frontier(before)
                or not any(int(D(h["level"])) // 25 > int(D(before["heroes"].get(key, {}).get("level", 0))) // 25
                           for key, h in after["heroes"].items())):
            continue
        prior = snapshots[:i]
        pace = observe_run(before, prior)
        if not at_boss_wall(before, pace):
            continue
        assessment = assess_ascension(before, prior)
        if not assessment.ready:
            continue
        offer = _boss_hero_plan(before, assessment.observation)
        if not offer or not offer.upgrades:
            continue
        name, target = offer.upgrades[0]
        if not any(GAME_DATA["heroes"].get(key) == name and D(h["level"]) >= target
                   for key, h in after["heroes"].items()):
            continue
        choice = _rate_choice(before, events, prior, pace, offer)
        if choice and choice.kind in {"hero", "farm"}:
            elapsed = snapshots[-1][0] - stamp
            if elapsed >= 300:
                note = "После усиления прошло пять минут. Прирост за 15 минут по-прежнему не превышает 1%."
                return Action("ascend", "Сделайте Вознесение", note, rate_note=note)
            return Action("farm", f"Проверьте усиление героя «{name}»",
                          f"После покупки прошло {elapsed // 60}:{elapsed % 60:02d} из 5:00. "
                          f"Прогноз до покупки — {choice.rate_note}", rate_note=choice.rate_note)


def next_action(state, events, snapshots, *, observation=None, ascension=None, relic_plan=None):
    observation = observation or observe_run(state, snapshots)
    ascension = ascension or assess_ascension(state, snapshots)
    action = _progression_action(state, events, snapshots, observation=observation, ascension=ascension)
    relics = state.get("relic_inventory")
    relic_plan = relic_plan or plan_relics(relics, state.get("ancients"))
    if action.kind == "farm" and ascension.first_run_payoff and state.get("can_ascend") is False:
        return action  # Gold is being saved for the first Ascension.
    if action.kind == "farm" and action.rate_note:
        return action
    if relics and relics["bag"]:
        if (action.kind == "farm" and relic_plan.moves and relics["equipped"] < relics["capacity"]
                and not observation.stalled and not action.upgrades):
            return Action("relics", relic_plan.title, relic_plan.detail)
        if (action.kind in {"farm", "optional_hero"} and "pieces" not in relics
                and relics["equipped"] < relics["capacity"] and not observation.stalled):
            return Action("relics", "Наденьте реликвию из сумки",
                          f"Занято мест экипировки — {relics['equipped']} из {relics['capacity']}. "
                          f"В сумке {relics['bag']}. Откройте реликвии в игре и поставьте предмет в свободное место, "
                          "чтобы его бонус действовал в этом забеге.")
    if action.kind == "farm" and not ascension.first_run:
        action = _compare_farming(state, events, action, observation, ascension, relic_plan, snapshots)
    if action.kind in {"ascend", "transcend", "consider_transcension"}:
        reminder = relic_reset_detail(relics, relic_plan, action.kind)
        if reminder:
            return replace(action, reason=f"{action.reason} {reminder}")
    if action.kind in {"farm", "hero"} and ascension.observation.boss_hold_seconds:
        wait = ascension.wait_detail()
        if wait:
            return replace(action, reason=f"{action.reason} {wait}")
    if action.kind == "farm":
        _, outlook = _ascension_outlook(state, ascension)
        return Action(action.kind, action.title, action.reason + " " + outlook, action.upgrades)
    return action


def _progression_action(state, events, snapshots, *, observation, ascension):
    balance = D(state["heroSouls"])
    zone = state.get("run_zone")
    stalled = observation.stalled
    gain = state.get("as_now")
    if state.get("can_transcend") and gain is not None and gain > 0:
        why = None
        if state["transcensions"] == 0:
            why = "Босс зоны 300 побеждён. Первое Преодоление откроет чужаков."
        elif D(state["power"]) < 24:
            if ascension.ready or stalled or (zone is not None and zone < 100):
                direct = _productive_transcension(state, events)
                if direct:
                    return direct
        elif stalled and zone is not None:
            # At high TP use the player's last two completed pushes in this cycle.
            previous = [e["zone"] for e in events if e["kind"] == "ascension"
                        and e["cycle"] == state["transcensions"] and e["zone"] > 0][-2:]
            if len(previous) == 2 and max(*previous, zone) - min(*previous, zone) <= max(1, zone // 100):
                why = (f"Два прошлых забега завершились на зонах {previous[0]} и {previous[1]}. "
                       f"Текущий снова замедлился у зоны {zone}.")
        if why:
            return Action("transcend", "Сделайте Преодоление",
                          f"{why} Ожидаемая награда сейчас — {number(gain)} древних душ.")

    outsiders = outsider_purchase(state)
    if outsiders:
        return outsiders
    boss_plan = _boss_hero_plan(state, ascension.observation) if at_boss_wall(state, observation) else None
    if ascension.ready:
        if not ascension.first_run:
            retry = _gild_retry(state, events, snapshots)
            if retry:
                return retry
            trial = _recent_trial(events, snapshots, ascension.observation)
            if trial:
                return trial
            if at_boss_wall(state, observation):
                choice = _rate_choice(state, events, snapshots, observation, boss_plan)
                if choice:
                    return choice
        return Action("ascend", "Сделайте Вознесение", ascension.reason())
    if ascension.first_run_payoff and state.get("can_ascend") is False:
        title = ("Поднимите Аменхотепа до уровня 150" if D(state["heroes"].get("20", {}).get("level", 0)) < 150
                 else "Накопите золото на улучшения для Вознесения Аменхотепа")
        return Action("farm", title, ascension.reason())
    hero = boss_plan or hero_upgrade(state, stalled=stalled)
    # Spending souls or unlocking Ascension can take priority while saving gold.
    if "unopened_gilds" in state or (stalled and (at_boss_frontier(state) or hero is None)):
        gilds = gild_review(state, GAME_DATA, hero, observation=observation, income=ascension.observation)
        if gilds.status in {"recommended", "critical"}:
            return Action("gilds", gilds.label, gilds.detail)
    fast_progress = None
    if hero and (boss_plan is None or hero.kind == "hero"):
        if hero.kind == "hero" and boss_plan is None:
            fast_progress = sustained_boss_progress(ascension.observation)
        if fast_progress is None:
            return hero
    ancient_plan = plan_ancients(state, balance)
    if ancient_plan[1] > 0:
        purchases = plan_purchases(state, balance, ancient_plan).purchases
        first = purchases[0]
        return Action("ancients",
                      f"Поднимите уровень патриарха «{first.name}» до {format_purchase_level(first.target)}",
                      f"Зажмите V, нажмите кнопку повышения уровня и введите {format_purchase_level(first.add)}. "
                      f"Покупка стоит {format_purchase_level(first.cost)} душ. {first.reason}",
                      tuple((row.name, row.target) for row in purchases))

    current = int(D(state["currentZoneHeight"]))
    if zone is None:
        next_boss = max(5, (current + 4) // 5 * 5)
        return Action("farm", f"Пройдите босса зоны {next_boss}",
                      f"Сейчас открыта зона {current}. Для оценки продвижения нужен рекорд текущего забега.")
    if current + 1 < zone:
        return Action("farm", f"Вернитесь к зоне {zone + 1}",
                      f"Сейчас открыта зона {current}. В этом забеге уже пройдена зона {zone}.")
    if ascension.slow_income and ascension.strong_gain and state.get("can_ascend") is False:
        amenhotep = D(state["heroes"].get("20", {}).get("level", 0))
        title = ("Повысьте Аменхотепа до уровня 150" if amenhotep < 150 else
                 "Накопите золото на Вознесение Аменхотепа")
        return Action("farm", title, ascension.reason())
    if boss_plan:
        return boss_plan
    if fast_progress:
        elapsed, zones = fast_progress
        minutes, seconds = divmod(elapsed, 60)
        duration = f"{minutes} мин" + (f" {seconds} с" if seconds else "")
        return Action("optional_hero", "Продолжайте продвижение",
                      f"За {duration} пройдено зон — {zones}. Пока боссы проходят в таком темпе, "
                      "можно оставить текущего героя. В строке «Герои» есть расчёт покупки на имеющееся золото.",
                      hero.upgrades, f"{hero.title}. {hero.reason}")
    held = ascension.observation.boss_hold_seconds
    if held:
        minutes, seconds = divmod(held, 60)
        reason = f"Рекорд держится на зоне {zone} не менее {minutes} мин {seconds} с."
        stage = _hero_stage(state)
        carry = stage[1] if stage else _late_carry(state)
        if observation.elapsed < held and not observation.complete and carry and D(state["heroes"].get(carry, {}).get("level", 0)) > 0:
            level = number(state["heroes"][carry]["level"])
            minutes, seconds = divmod(observation.elapsed, 60)
            return Action("farm", f"Повторите попытку на боссе зоны {zone + 1}",
                          f"{reason} «{GAME_DATA['heroes'][carry]}» уже на уровне {level}. Для оценки продвижения с текущей прокачкой "
                          f"собрано {minutes}:{seconds:02d} из {observation.window // 60}:00.")
        if late_damage_pair(state):
            reason += " При замедлении за пять минут трекер проверит стоимость следующего рубежа урона."
        elif stage is None:
            reason += " Для этой стадии у трекера пока нет расчёта следующего усиления героя."
        wait = ascension.decision_wait_seconds
        if wait:
            minutes, seconds = divmod(wait, 60)
            return Action("farm", f"У босса {zone + 1} · до проверки Вознесения {minutes}:{seconds:02d}", reason)
        return Action("farm", f"Забег замедлился у босса зоны {zone + 1}", reason)
    title = ("Продолжайте текущий забег" if observation.moving else
             f"Продолжайте забег до босса зоны {(zone // 5 + 1) * 5}")
    reason = f"Пройдена зона {zone}."
    if observation.elapsed:
        minutes, seconds = divmod(observation.elapsed, 60)
        duration = f"{minutes} мин" + (f" {seconds} с" if seconds else "")
        reason = (f"За {duration} пройдено новых зон — {observation.gained_zones}."
                  if observation.gained_zones else f"За {duration} рекорд забега остался на зоне {zone}.")
    return Action("farm", title, reason)


@dataclass(frozen=True)
class Check:
    kind: str
    label: str
    status: str
    detail: str


def hero_review(state, action):
    if action.kind == "optional_hero":
        name, level = action.upgrades[0]
        return Check("hero", f"Герои · {name} → {number(level)} по желанию", "ok", action.purchase_detail)
    if action.kind == "hero" or (action.kind == "farm" and action.upgrades):
        stage = _hero_stage(state)
        if stage is None or action.upgrades[0][0] != stage[2] or action.kind == "farm":
            return Check("hero", "Герои", "recommended" if action.kind == "hero" else "ok", action.title + ".")
        level = state["heroes"][stage[1]]["level"]
        _, target = action.upgrades[0]
        detail = f"{stage[2]} · уровень {number(level)} → {target}."
        return Check("hero", "Герои", "recommended", detail)
    if action.kind in {"ascend", "transcend"}:
        return Check("hero", "Герои", "ok", "Уровни героев сбросятся. Выполните рекомендованный сброс.")
    if action.kind == "consider_transcension":
        return Check("hero", "Герои", "ok", "Героев можно прокачивать дальше, если продолжите забег.")
    if action.kind == "outsiders":
        return Check("hero", "Герои", "unknown", "План героев пересчитается после прокачки чужаков.")
    stage = _hero_stage(state)
    if stage is None and is_first_run_after_transcension(state) and action.kind == "farm":
        purchase = _first_run_hero(state)
        if purchase and purchase.title == action.title:
            return Check("hero", "Герои", "ok", purchase.title + ".")
    if stage is None or stage[1] not in state["heroes"]:
        if late_damage_pair(state):
            return Check("hero", "Герои", "ok", "Уровни Гога и Упуаута проверим при замедлении у босса.")
        return Check("hero", "Герои", "unknown", "Для текущей стадии нет подтверждённого плана прокачки за золото.")
    _, hero_id, name, _ = stage
    current = number(state["heroes"][hero_id]["level"])
    return Check("hero", "Герои", "ok", f"{name} — уровень {current}. "
                 "Крупной покупки по текущему плану не требуется.")


def _farm_status(state, observation, action, boss_hold_seconds):
    progress = observation.progress
    if action.kind == "optional_hero":
        return "ok", action.reason
    if action.kind == "hero":
        detail = "После покупки уровней включите продвижение и попробуйте ближайшего босса."
        if progress is not None and progress[1] <= 1:
            detail = f"За {progress[0] // 60} мин. продвижение — {progress[1]} зон. " + detail
        return "recommended", detail
    zone = state.get("run_zone")
    if zone is None:
        return "unknown", "Рекорд текущего забега появится со следующим игровым сохранением."
    if action.kind in {"ascend", "transcend"}:
        return "ok", f"Забег достиг зоны {zone}. Следующий шаг — сброс, указанный выше."
    if action.kind == "consider_ascension":
        return "ok", "Последние минуты снизили средний доход душ за забег."
    if action.kind == "consider_transcension":
        return "ok", "Можно продолжить этот цикл и увеличить награду за Преодоление."
    current = int(D(state["currentZoneHeight"]))
    if current + 1 < zone:
        return "recommended", f"Вы на зоне {current}. Вернитесь к продвижению на зоне {zone + 1}."
    if action.kind == "farm" and boss_hold_seconds:
        return "recommended", action.title + "."
    if progress is None:
        if observation.moving:
            return "ok", "После последнего усиления или начала наблюдения уже виден прирост."
        return "unknown", f"Рекорд забега — {zone}. Для оценки темпа нужны пять минут наблюдений."
    duration, gained, souls = progress
    detail = (f"За {duration // 60} мин. пройдено зон — {gained}, "
              f"прибавка к награде за Вознесение — {number(souls)} душ.")
    if observation.stalled:
        return "recommended", detail + " " + action.title + "."
    return "ok", detail


def _ancient_status(state, action):
    ancient = state.get("ancients", {}).get("5", {})
    if D(ancient.get("level", 0)) <= 0:
        if is_first_run_after_transcension(state) and D(state["heroSouls"]) == 0:
            return "ok", ("После первого Вознесения вы сможете потратить полученные души героев. "
                          f"Ожидаемая награда сейчас — {number(state['pending'])}.")
        return "unknown", f"Для расчёта целевых уровней Idle нужен патриарх «{ANCIENTS[5]}»."
    balance = D(state["heroSouls"])
    if action.kind in {"ascend", "transcend"}:
        return "ok", f"Сохраните {number(balance)} душ. Вернитесь к прокачке после сброса."
    if action.kind == "consider_transcension":
        return "ok", f"На балансе {number(balance)} душ. План патриархов пригодится, если продолжите цикл."
    if action.kind == "ancients":
        return "recommended", action.reason
    if action.kind in {"hero", "gilds"} and balance > 0:
        _, spent, _ = plan_ancients(state, balance)
        if spent > 0:
            return "recommended", (f"По текущему бюджету можно потратить {number(spent)} "
                                   "душ на патриархов по Idle-плану.")
    if action.kind == "outsiders" and balance > 0:
        # The next outsider purchase can change the price of ancient levels.
        return "unknown", "Пересчитаем доступные уровни после прокачки чужаков."
    return "ok", (f"{ANCIENTS[5]} — уровень {number(ancient['level'])}. На балансе {number(balance)} "
                  "душ. Дополнительных покупок по текущему Idle-плану нет.")


def _ascension_status(state, ascension, action, urgency):
    reward = number(state["pending"])
    if action.kind == "transcend":
        return "ok", f"Преодоление само засчитает Вознесение и ожидаемые {reward} душ."
    if action.kind == "consider_transcension":
        if state.get("can_ascend") and D(state["pending"]) > 0:
            return "ok", f"Обычное Вознесение даст {reward} душ героев для следующего забега в этом цикле."
        return "ok", "Преодоление доступно прямо сейчас. Можно также продолжить текущий забег."
    if action.kind == "ascend":
        status, timing = urgency
        if ascension.first_run:
            return status, f"Используйте «Вознесение» Аменхотепа, чтобы получить {reward} душ. {timing}".strip()
        return status, (f"Используйте «Вознесение» Аменхотепа, чтобы получить {reward} душ. "
                        f"После сброса откройте план патриархов на вкладке «Калькуляторы». {timing}").strip()
    if action.kind == "consider_ascension":
        return "recommended", action.reason
    if action.kind == "outsiders":
        return "ok", "Сначала используйте доступные древние души. Цена патриархов может измениться."
    return _ascension_outlook(state, ascension)


def _ascension_outlook(state, ascension):
    """Explain the reset using its own availability, permanent gains and income window."""
    if ascension.first_run:
        zone = state.get("run_zone")
        if zone is None:
            return "unknown", "Для оценки первого Вознесения нужен рекорд текущего забега."
        if not ascension.first_boss_reward:
            if zone < 100:
                return "ok", "Первый ориентир после Преодоления — босс зоны 100."
            if zone < 110:
                return "ok", "Продвигайтесь к боссу зоны 110, чтобы увеличить награду за первое Вознесение."
            return "unknown", "Ожидаем награду от первобытного босса после зоны 100."
        obs = ascension.observation
        reward = number(state["pending"])
        if not obs.complete:
            return "ok", (f"За первое Вознесение накоплено {reward} душ. Для оценки замедления "
                          f"у рекорда собрано {obs.elapsed // 60}:{obs.elapsed % 60:02d} из 15:00.")
        if not ascension.first_run_payoff:
            return "ok", (f"Продолжайте забег. За {obs.elapsed // 60} мин пройдено новых зон — {obs.gained_zones}, "
                          f"прирост награды — {ascension.growth_text}. Накоплено {reward} душ.")
        if state.get("can_ascend") is None:
            return "unknown", f"Накоплено {reward} душ. Проверьте в игре доступность улучшения «Вознесение»."
        return "ok", f"Забег замедлился. Для получения {reward} душ откройте «Вознесение» Аменхотепа."
    if state.get("can_ascend") is None:
        return "unknown", "Для проверки Вознесения нужны свежие данные об Аменхотепе и золоте."
    if state["can_ascend"] is False:
        level = D(state["heroes"].get("20", {}).get("level", 0))
        if level < 150:
            return "ok", f"Аменхотеп — уровень {number(level)}. Вознесение открывается на уровне 150."
        return "unknown", (f"Вознесение пока недоступно. Аменхотеп — уровень {number(level)}, "
                           f"золото на покупку его улучшений — {number(state['gold'])}.")
    if D(state["pending"]) == 0:
        return "ok", "За Вознесение сейчас начислится 0 душ."
    if ascension.current_level is None or ascension.after_level is None:
        return "unknown", f"Для сравнения уровней по Idle-плану нужен патриарх «{ANCIENTS[5]}»."
    plan_note = ""
    if not ascension.strong_gain:
        plan_note = (f" Цель патриарха «{ANCIENTS[5]}» сейчас — {number(ascension.current_level)}, "
                     f"после Вознесения — {number(ascension.after_level)}. Обычный порог — удвоение цели.")
    obs = ascension.observation
    minutes, seconds = divmod(obs.elapsed, 60)
    if not obs.complete:
        status = "unknown" if ascension.strong_gain else "ok"
        detail = (f"Для оценки Вознесения собрано {minutes}:{seconds:02d} из 15:00. "
                  "Полный интервал дохода ещё не записан.")
        return status, detail + plan_note
    duration = f"{minutes} мин" + (f" {seconds} с" if seconds else "")
    if obs.gained_souls:
        detail = (f"За {duration} награда за Вознесение выросла на {number(obs.gained_souls)} душ "
                  f"({ascension.growth_text} от конечной награды).")
    else:
        detail = f"За {duration} награда за Вознесение осталась прежней — {number(obs.samples[-1].pending)} душ (прирост 0 %)."
    if not ascension.slow_income:
        detail += " Это выше порога 1 % для Вознесения."
    return "ok", detail + plan_note


def _transcension_status(state, events, progress, action, urgency):
    gain = state.get("as_now")
    if state.get("can_transcend") is False:
        return "ok", f"Рекорд — {state['zone_record']}. Для первого Преодоления пройдите зону 300."
    if gain is None or state.get("can_transcend") is None:
        return "unknown", "В сохранении недостаточно данных для оценки награды за Преодоление."
    if action.kind == "transcend":
        status, timing = urgency
        return status, f"{action.reason} {timing}".strip()
    if action.kind == "consider_transcension":
        return "recommended", action.reason
    if gain == 0:
        return "ok", "Прогноз награды за Преодоление — 0 древних душ. Сохраните текущий цикл."
    detail = f"Прогноз награды — {number(gain)} древних душ."
    if D(state["power"]) < 24:
        count, productive_now = _productive_runs(state)
        if count is None:
            return "unknown", detail + " Пока нет истории прироста древних душ по Вознесениям."
        detail += f" Завершено Вознесений с приростом награды — {count}."
        if productive_now:
            detail += f" С учётом текущего забега — {count + 1}."
        if count + productive_now >= 3:
            comparison = repeat_run_detail(state, events, number)
            if comparison:
                detail += " " + comparison
        if count + productive_now >= 3 and progress is None:
            return "unknown", detail + " Собираем данные о скорости забега."
        return "ok", detail + " Сохраните текущий цикл."
    previous = [e["zone"] for e in events if e["kind"] == "ascension"
                and e["cycle"] == state["transcensions"] and e["zone"] > 0][-2:]
    if len(previous) < 2:
        return "unknown", detail + " Для сравнения на этой силе Преодоления нужны два завершённых забега."
    if progress is None:
        return "unknown", detail + " Для сравнения с завершёнными забегами нужен темп текущего забега."
    return "ok", detail + f" Последние забеги завершились на зонах {previous[0]} и {previous[1]}. Сохраните цикл."


def _outsider_status(state, action):
    if "ancientSouls" not in state or "outsiders" not in state:
        return "unknown", "Нужны остаток древних душ и текущие уровни чужаков."
    balance = number(state["ancientSouls"])
    if action.kind == "outsiders":
        return "recommended", f"Свободно {balance} древних душ. {action.reason}"
    if action.kind == "transcend":
        return "ok", f"На балансе {balance} древних душ. Распределите души после Преодоления."
    if action.kind == "consider_transcension":
        return "ok", f"На балансе {balance} древних душ. План чужаков обновится, если сделаете Преодоление."
    if D(state["ancientSouls"]) == 0:
        return "ok", "Свободных древних душ — 0. Текущие уровни оставьте как есть."
    return "ok", f"Сохраните {balance} древних душ. На доступное улучшение по плану их пока не хватает."


def recommendation_checks(state, events, snapshots, action, *, observation=None, ascension=None, relic_plan=None):
    observation = observation or observe_run(state, snapshots)
    ascension = ascension or assess_ascension(state, snapshots)
    progress = observation.progress
    urgency = ("recommended", "")
    if action.kind in {"ascend", "transcend"}:
        longer = recent_progress(state, snapshots, window=600)
        if longer is not None and longer[1] == 0 and longer[2] == 0:
            urgency = ("critical", f"За {longer[0] // 60} мин. не прибавилось ни зон, ни душ за Вознесение.")
    ascension_status, ascension_detail = _ascension_status(state, ascension, action, urgency)
    ascension_label = "Вознесение — пока отложите"
    if action.kind == "ascend":
        ascension_label = "Вознесение — сделайте сейчас"
    elif action.kind == "consider_ascension":
        ascension_label = "Вознесение — можно сделать сейчас"
    elif action.kind == "consider_transcension" or ascension_status == "unknown":
        ascension_label = "Вознесение"
    inventory = state.get("relic_inventory")
    relic_plan = relic_plan or plan_relics(inventory, state.get("ancients"))
    if action.kind in {"transcend", "consider_transcension"} and inventory and (inventory["equipped"] or inventory["bag"]):
        relic_check = Check("relics", "Реликвии", "ok",
                            relic_reset_detail(inventory, relic_plan, action.kind))
    else:
        label = "Реликвии" if relic_plan.status == "ok" else f"Реликвии · {relic_plan.title}"
        relic_check = Check("relics", label, relic_plan.status, relic_plan.detail)
    return (
        Check("farm", "Фарм", *_farm_status(state, observation, action, ascension.observation.boss_hold_seconds)),
        Check("ancients", "Патриархи", *_ancient_status(state, action)),
        Check("ascend", ascension_label, ascension_status, ascension_detail),
        Check("transcend", "Преодоление — можно сделать сейчас" if action.kind == "consider_transcension" else "Преодоление",
              *_transcension_status(state, events, progress, action, urgency)),
        Check("outsiders", "Чужаки", *_outsider_status(state, action)),
        relic_check,
    )
