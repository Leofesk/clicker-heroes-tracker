from clicker_heroes_tracker.decisions import number
from clicker_heroes_tracker.transcension_plan import repeat_run_detail


def test_repeating_the_just_completed_push_does_not_count_new_pending_souls_twice():
    state = {"run_number": 6, "transcensions": 2, "as_at_run_start": 18, "as_now": 18,
             "ancientSoulsTotal": "46", "as_total_hs": "9800000000000", "pending": "1650000000000",
             "as_next_hs": "200000000000"}
    previous = {"kind": "ascension", "cycle": 2, "run": 5, "souls": "7500000000000",
                "started": 1000, "ended": 6367000}
    assert "за 1 ч 46 мин), Преодоление даст +19" in repeat_run_detail(state, [previous], number)
    previous["cycle"] = 1
    assert "повторит" not in repeat_run_detail(state, [previous], number)


def test_playing_another_run_before_reset_banks_the_pending_reward_first():
    state = {"transcensions": 2, "as_at_run_start": 13, "as_now": 18, "ancientSoulsTotal": "46",
             "as_total_hs": "8143290727411", "pending": "7506845161264", "as_next_hs": "1856709272589"}
    detail = repeat_run_detail(state, [], number)
    assert "Преодоление даст +19" in detail
    assert "Для +19 нужно ещё 1.8567e12" in detail and "для +20 — 7.7056e12" in detail
    del state["as_total_hs"]
    assert repeat_run_detail(state, [], number) == "До +19 осталось заработать 1.8567e12 душ героев."
