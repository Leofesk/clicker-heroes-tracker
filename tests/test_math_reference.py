from decimal import Decimal as D

import pytest

from clicker_heroes_tracker.decisions import number
from clicker_heroes_tracker.math_game import ANCIENTS, format_power, idle_plan, outsider_cost, outsider_plan, power


def test_compact_number_format_above_default_decimal_exponent_limit():
    assert number(D("1e1000000")) == "1.0000e1000000"


def test_ancient_labels_match_the_russian_steam_game():
    assert [ANCIENTS[i] for i in (4, 5, 8, 14, 16)] == [
        "Либертас", "Досвидос", "Мамона", "Даша", "Моргулис",
    ]


# When Siyalatas is already ahead, the reference uses a lower virtual tuning
# level to catch up affordable ancients while preserving purchased levels.
@pytest.mark.parametrize(('morgulis', 'budget', 'argaiv', 'siyalatas', 'cost', 'reserve'), [
    (True, 19, 12, 32, 12, 0),
    (False, 19, 11, 32, 0, 16),
    (True, 2646, 41, 41, 2584, 0),
    (False, 2646, 40, 40, 1046, 1600),
])
def test_idle_vs_reference_calculator(morgulis, budget, argaiv, siyalatas, cost, reserve):
    # At level 40, Argaiv costs T(40) - T(11) = 754, Siyalatas 292.
    # The remaining 1,600 souls cover the reserve in the no-Morgulis case.
    levels = {5: 32, 28: 11}
    if morgulis:
        levels[16] = 225
    targets, spent, bank = idle_plan(levels, D(budget), D(0), power(D(64)), 1200)
    assert (targets[28], targets[5], spent, bank) == (argaiv, siyalatas, cost, reserve)
    assert all(target >= levels[kind] for kind, target in targets.items())


# Driej's original JS with its default toggles and explicit zone overrides.
@pytest.mark.parametrize(('souls', 'zone', 'expected'), [
    (251, 5000, [0, 5, 39, 13, 12, 6, 1, 0, 3]),
    (10500, 168001, [0, 113, 366, 67, 35, 36, 13, 0, 7]),
    (21000, 200000, [0, 150, 1105, 124, 40, 0, 0, 0, 0]),
    (500000, 5460000, [0, 16, 64, 24, 999, 0, 0, 0, 0]),
])
def test_outsider_reference_across_stages(souls, zone, expected):
    plan = outsider_plan(souls, zone)
    assert list(plan.values()) == expected
    assert sum(outsider_cost(v, k) for k, v in plan.items()) == souls


@pytest.mark.parametrize(('souls', 'expected'), [(64, '2,4373%'), (124766, '24,9999%'), (124767, '25%')])
def test_power_display_truncation(souls, expected):
    assert format_power(power(D(souls)) * 100, souls) == expected
    assert format_power(D(0), souls) == '0%'


def test_large_idle_plan_can_actually_be_bought_even_at_ancient_caps():
    budget = 10 ** 1500
    current = {5: 32, 8: 22, 11: 4, 21: 8, 16: 1024}
    targets, spent, _ = idle_plan(current, D(budget), D(2), power(D(64)), 1200)
    assert targets[21] == 1498
    exact = 0
    for kind, level in targets.items():
        start, end = current[kind], int(level)
        if kind in (11, 21):
            raw = 2 ** (end + 1) - 2 ** (start + 1)
        elif kind == 16:
            raw = end - start
        else:
            raw = (end - start) * (end + start + 1) // 2
        # Two levels of Chor'gorloth; compute the ceil in integer arithmetic.
        exact += (raw * 9025 + 9999) // 10000
    assert exact <= int(spent) <= budget
