import pytest

from clicker_heroes_tracker.decisions import hero_review, next_action
from .scenarios import run_history


def boss_saves(**changes):
    params = {"zones": [2104] * 6, "gold": "4.15294e157", "run_number": 2,
              "heroes": {"32": {"level": "1400", "epicLevel": "2"}},
              "ancients": {"11": {"level": "14"}}}
    return run_history(**(params | changes))


def test_wall_shows_hero_gold_gap_and_retry_when_cash_is_short():
    saves = boss_saves()
    action = next_action(saves[-1][1], [], saves)
    assert action.kind == "farm" and action.upgrades == (("Лилин", 1425),)
    assert "2104" in action.title and "1400 → 1425" in action.reason
    assert "7.5430e157" in action.reason and "повторите босса зоны 2105" in action.reason
    assert "1425" in hero_review(saves[-1][1], action).detail


def test_wall_buys_discounted_target_even_before_reaching_full_list_price():
    saves = boss_saves(gold="7.55e157")
    action = next_action(saves[-1][1], [], saves)
    assert action.kind == "hero" and action.upgrades == (("Лилин", 1425),)


def test_upgrading_the_carry_triggers_a_boss_retry_without_losing_the_reset_countdown():
    saves = boss_saves(offsets=range(0, 901, 60), zones=[2104] * 16,
                       ancients={"5": {"level": "1"}, "11": {"level": "14"}})
    for _, state in saves[10:]:
        state["heroes"] = {"32": {"level": "1425", "epicLevel": "2"}}
    before = next_action(saves[9][1], [], saves[:10])
    assert before.upgrades == (("Лилин", 1425),) and "6 мин активной игры" in before.reason
    after = next_action(saves[10][1], [], saves[:11])
    assert "Повторите попытку на боссе зоны 2105" == after.title
    assert "1 425" in after.reason and "5 мин активной игры" in after.reason
    assert next_action(saves[-1][1], [], saves).kind == "ascend"


@pytest.mark.parametrize("changes", [
    {"zones": [2104], "offsets": [0]},
    {"currentZoneHeight": "2050"},
    {"zones": [2101] * 6},
])
def test_saving_for_a_boss_requires_a_measured_stall_at_its_zone(changes):
    saves = boss_saves(**changes)
    assert not next_action(saves[-1][1], [], saves).upgrades
