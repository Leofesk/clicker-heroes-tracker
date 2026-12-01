"""Compare the certain Ancient Soul payout with repeating an observed run."""
from decimal import Decimal as D

from .tracker import _ancient_souls, _soul_sum, _souls_to_next_reward


def repeat_run_detail(state, events, number):
    gain = state.get("as_now")
    gap = state.get("as_next_hs")
    if gain is None or gap is None:
        return ""
    next_step = f"До +{gain + 1} осталось заработать {number(gap)} душ героев."
    total = state.get("as_total_hs")
    if total is None:
        return next_step
    total = D(total)
    earned = int(D(state["ancientSoulsTotal"]))
    following = _souls_to_next_reward(total, earned + gain + 2)
    if following is not None:
        next_step = f"Для +{gain + 1} нужно ещё {number(gap)} душ героев, для +{gain + 2} — {number(following)}."
    pending = D(state["pending"])
    baseline = state.get("as_at_run_start", state.get("as_banked"))
    if baseline is not None and gain > baseline and pending > 0:
        # A regular Ascension now would bank this run's reward before the next one.
        extra = pending
        scenario = f"Если следующий забег принесёт столько же, сколько текущий ({number(pending)} душ)"
    else:
        current_run = state.get("run_number")
        previous = next((e for e in reversed(events) if e["kind"] == "ascension"
                         and e["cycle"] == state["transcensions"] and current_run is not None
                         and e["run"] == current_run - 1), None)
        if previous is None or previous["ended"] <= previous["started"]:
            return next_step
        reward = D(previous["souls"])
        if reward <= pending:
            return next_step
        extra = _soul_sum(reward, pending.copy_negate())
        minutes = (previous["ended"] - previous["started"]) // 60000
        hours, minutes = divmod(minutes, 60)
        duration = f"{hours} ч {minutes} мин" if hours else f"{minutes} мин"
        scenario = f"Если этот забег повторит прошлый результат ({number(reward)} душ за {duration})"
    payout = _ancient_souls(_soul_sum(total, extra)) - earned
    return f"{next_step} {scenario}, Преодоление даст +{payout} древних душ."
