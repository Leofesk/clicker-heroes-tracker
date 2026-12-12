"""Estimate team autoattack after a targeted transfer at 80 hero souls per gild."""
from decimal import Decimal as D

from .hero_damage import (effective_ancient_level, late_damage_pair, normalized_hero_damage,
                          normalized_team_damage, supports_damage_comparison)


TRANSFER_PRICE = 80


def _best_quantity(team, soul_factor, recipient_gain, donors, limit):
    """Evaluate the worst donor order. Work per hero, even for millions of gilds."""
    initial = best = team * soul_factor
    best_count = moved = 0
    for donor_gain, donor_count in sorted(donors, reverse=True):
        size = min(donor_count, limit - moved)
        if size <= 0:
            break
        gain = recipient_gain - donor_gain
        candidates = [size]
        # Within this donor's block the result at n transfers is
        # (team + n*gain) * (soul_factor - 80*n). Check both integers
        # around its maximum as well as the end of the block.
        if gain > 0:
            peak = (soul_factor / TRANSFER_PRICE - team / gain) / 2
            if 0 < peak < size:
                candidates = [int(peak), int(peak) + 1, size]
        for n in candidates:
            damage = (team + n * gain) * (soul_factor - TRANSFER_PRICE * n)
            if damage > best:
                best, best_count = damage, moved + n
        moved += size
        team += size * gain
        soul_factor -= TRANSFER_PRICE * size
    return best_count, best / initial


def best_gild_transfer(state, recipient, limit):
    """Return quantity and estimated team DPS ratio, or None outside the supported route."""
    if not supports_damage_comparison(state) and not (recipient in {"39", "40"} and late_damage_pair(state)):
        return None
    heroes = state["heroes"]
    if "upgradeDamageMultiplier" not in heroes[recipient]:
        # Older saves omit personal upgrade multipliers. Bound the recipient
        # at its unupgraded damage while the shared model uses the unlocked
        # skills as an upper bound for teammates with missing multipliers.
        recipient_entry = {**heroes[recipient], "upgradeDamageMultiplier": "1"}
        state = {**state, "heroes": {**heroes, recipient: recipient_entry}}
    team = normalized_team_damage(state)
    if team <= 0:
        return None

    def damage_per_gild(hero_id):
        return (normalized_hero_damage(state, hero_id, gilds=1)
                - normalized_hero_damage(state, hero_id, gilds=0))

    donors = []
    for hero_id, hero in state["heroes"].items():
        count = int(D(hero.get("epicLevel", 0)))
        if hero_id != recipient and count:
            # Unhired heroes have no automatic damage to lose.
            loss = damage_per_gild(hero_id) if D(hero["level"]) > 0 and hero_id != "1" else D(0)
            donors.append((loss, count))
    morgulis = effective_ancient_level(state, "16", "14")
    soul_factor = 10 + D(state["heroSouls"]) + D("1.1") * morgulis
    return _best_quantity(team, soul_factor, damage_per_gild(recipient), donors, limit)
