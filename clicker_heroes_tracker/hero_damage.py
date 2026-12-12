"""Comparable auto-attack DPS, with factors shared by all heroes factored out."""
from decimal import Decimal as D


EARLY_HIRE_COSTS = {str(hero_id): D(price) for hero_id, price in enumerate((
    "50", "250", "1000", "4000", "20000", "1e5", "4e5", "2.5e6", "1.5e7",
    "1e8", "8e8", "6.5e9", "5e10", "4.5e11", "4e12", "3.6e13", "3.2e14",
    "2.7e15", "2.4e16", "3e17", "9e18", "3.5e20", "1.4e22", "4.2e24", "2.1e27",
), start=2)}
HERO_PRICES = {**EARLY_HIRE_COSTS, "27": D("1e40"),
               **{str(i): D(10) ** (55 + 15 * (i - 28)) for i in range(28, 41)}}


def _base_damage(hero_id, price):
    base = (price / 10 * (1 - D(".0188") * min(hero_id, 14)) ** hero_id).to_integral_value(rounding="ROUND_CEILING")
    if hero_id >= 27:
        base *= D(5).scaleb(-4 - 2 * (hero_id - 27))
    return base


BASE_DAMAGE = {key: _base_damage(int(key), cost) for key, cost in HERO_PRICES.items()}

# Steam's upgradeHeroPercent entries. For legacy snapshots we assume already
# unlocked personal skills were bought, keeping them fixed for both choices.
_STANDARD = ((10, 100), (25, 100), (50, 100), (75, 150))
_RANGER = (*_STANDARD[:3], (100, 150))
_PERSONAL = {
    3: (*_STANDARD[:3], (125, 150)), 5: _STANDARD[:3], 6: (), 8: _STANDARD[:3],
    10: ((25, 125), (50, 125)), 14: _STANDARD[1:], 16: (),
    18: ((10, 125), (25, 125), (50, 125)), 20: _STANDARD[:1], 21: _STANDARD[:3],
    22: (*_STANDARD[:3], (100, 100)), 23: (*_STANDARD[:3], (125, 100)),
    24: ((10, 100), (50, 100), (75, 100)), 25: ((25, 100), (75, 100)), 26: _STANDARD[:2],
    **dict.fromkeys(range(27, 38), _RANGER),
    38: (*_STANDARD[:2], (50, 250)), 39: (*_STANDARD[:2], (50, 250)), 40: ((25, 200), (100, 250)),
}


def effective_ancient_level(state, ancient_id, relic_bonus_id):
    base = D(state.get("ancients", {}).get(ancient_id, {}).get("level", 0))
    inventory = state.get("relic_inventory") or {}
    return base + sum(D(piece["bonuses"].get(relic_bonus_id, 0)) for piece in inventory.get("pieces", ())
                      if piece["slot"] <= inventory["capacity"])


def late_damage_pair(state):
    """Compare owned Gog and Wepwawet with their actual personal upgrades."""
    heroes = state["heroes"]
    return (D(state["gold"]) < D("1e500")
            and D(heroes.get("40", {}).get("level", 0)) >= 5000
            and all("upgradeDamageMultiplier" in heroes.get(key, {}) for key in ("39", "40"))
            and not any(int(key) > 40 and D(entry["level"]) for key, entry in heroes.items()))


def supports_damage_comparison(state):
    # The Wepwawet/Betty rotation and subsequent heroes use other upgrades.
    heroes = state["heroes"]
    return (D(heroes.get("40", {}).get("level", 0)) < 1500
            and all(key in HERO_PRICES or key == "1" or not D(entry["level"]) for key, entry in heroes.items()))


def gild_multiplier_step(state):
    return D(".5") + D(".02") * effective_ancient_level(state, "28", "7")


def normalized_hero_damage(state, hero_id, level=None, gilds=None):
    if hero_id == "1":  # Cid has click damage only.
        return D(0)
    entry = state["heroes"].get(hero_id, {})
    current = int(D(entry.get("level", 0)))
    level = current if level is None else int(level)
    if not level:
        return D(0)
    kind = int(hero_id)
    if "upgradeDamageMultiplier" in entry:
        personal = D(entry["upgradeDamageMultiplier"])
    else:
        personal = D(1)
        for required, percent in _PERSONAL.get(kind, _STANDARD):
            if required <= current:
                personal *= 1 + D(percent) / 100
    thousands = min(level // 1000, 8)
    fives = min(max((level - 500) // 25, 0), 9) if kind >= 27 else 0
    fours = max(0, level // 25 - 7 - thousands - fives)
    milestones = D(4)**fours * D(5)**fives * D(10)**thousands
    gilds = D(entry.get("epicLevel", 0)) if gilds is None else D(gilds)
    gild_bonus = 1 + gilds * gild_multiplier_step(state)
    return BASE_DAMAGE[hero_id] * level * personal * milestones * gild_bonus


def normalized_team_damage(state):
    return sum((normalized_hero_damage(state, key) for key in state["heroes"]), D(0))
