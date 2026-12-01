import pytest

from clicker_heroes_tracker.decisions import assess_ascension, hero_review, next_action, observe_run, recommendation_checks
from clicker_heroes_tracker.pace_panel import pace_html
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
    assert before.kind == "consider_ascension" and "1400 → 1425" in before.reason
    assert "6 мин активной игры" in before.reason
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


def test_recent_advance_does_not_hide_late_game_boss_or_anticipate_ascension():
    saves = boss_saves(offsets=range(0, 331, 30), zones=[4164, 4168, 4169, 4172] + [4174] * 8,
                       gold="3.6139e289", heroes={"40": {"level": "1872"}},
                       ancients={"5": {"level": "1"}})
    saves[4][1]["currentZoneHeight"] = "4175"
    first = next_action(saves[4][1], [], saves[:5])
    assert "до проверки Вознесения" not in first.title
    state = saves[-1][1]
    ascension = assess_ascension(state, saves)
    observation = observe_run(state, saves)
    held = ascension.observation.boss_hold_seconds
    assert observation.complete and observation.moving and held == 210
    action = next_action(state, [], saves)
    assert action.kind == "consider_ascension" and "5 000 душ" in action.title
    assert "У босса 4175 рекорд стоит 3:30" in action.reason and "9 мин 30 с" in action.reason
    assert "0 душ/ч" in action.reason
    checks = {c.kind: c for c in recommendation_checks(state, [], saves, action)}
    assert checks["farm"].status == "ok" and checks["ascend"].status == "recommended"
    assert "можно сделать сейчас" in checks["ascend"].label
    panel = pace_html(observation, saves[-1][0], boss_hold_seconds=held)
    assert "Рекорд у босса без изменений" in panel and "Темп сохраняется" not in panel


def test_boss_hold_survives_upgrade_but_ends_on_detour_or_new_record():
    saves = boss_saves(offsets=range(0, 391, 30), zones=[4144] * 13 + [4151],
                       gold="1e288", heroes={"40": {"level": "1798"}})
    for _, state in saves[6:]:
        state["heroes"] = {"40": {"level": "1804"}}
    action = next_action(saves[10][1], [], saves[:11])
    assert "4145" in action.title and "5 мин 0 с" in action.reason
    assert assess_ascension(saves[-1][1], saves).observation.boss_hold_seconds == 0
    saves[9][1]["currentZoneHeight"] = "3000"
    assert assess_ascension(saves[10][1], saves[:11]).observation.boss_hold_seconds == 0


def test_missing_selected_zone_breaks_boss_evidence_but_preserves_income():
    saves = boss_saves()
    del saves[-2][1]["currentZoneHeight"]
    income = assess_ascension(saves[-1][1], saves).observation
    assert income.elapsed == 300 and income.boss_hold_seconds == 0
    assert observe_run(saves[-1][1], saves).elapsed == 0
