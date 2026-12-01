"""Compact, local-only charts for the observation that drives the farm advice."""
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from .decisions import number
from .math_game import ANCIENTS


MOSCOW = ZoneInfo("Europe/Moscow")


def clock_text(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}:{seconds:02d}"


def save_time(point):
    return datetime.fromtimestamp(point.stamp, MOSCOW).strftime("%H:%M:%S")


def percent_text(value):
    rounded = f"{value:.2f}"
    # Preserve which side of the decision boundary the actual value falls on.
    if rounded == "1.00" and value != 1:
        return "< 1 %" if value < 1 else "> 1 %"
    if rounded == "0.00" and value > 0:
        return "< 0,01 %"
    return rounded.rstrip("0").rstrip(".").replace(".", ",") + " %"


def step_plot(xs, values, tooltips, label):
    """Draw only real observations; leave the rest of a partial window empty."""
    ceiling = max(1, max(values))
    # Reserve a small margin so that the zero line and threshold both stay visible.
    def height(value):
        return 8 + 84 * float(value / ceiling)

    lines = [f'<i class="ch-threshold" style="bottom:{height(1):.3f}%"></i>']
    dots = []
    for index, (x, value, tip) in enumerate(zip(xs, values, tooltips)):
        y = height(value)
        if index:
            prev_x, prev_y = xs[index - 1], height(values[index - 1])
            lines.append(f'<i class="ch-step" style="left:{prev_x:.3f}%;width:{x-prev_x:.3f}%;'
                         f'bottom:{prev_y:.3f}%"></i>')
            if y != prev_y:
                lines.append(f'<i class="ch-rise" style="left:{x:.3f}%;bottom:{min(prev_y, y):.3f}%;'
                             f'height:{abs(y-prev_y):.3f}%"></i>')
        dots.append(f'<span class="ch-point" style="left:{x:.3f}%;bottom:{y:.3f}%" '
                    f'title="{escape(tip)}"></span>')
    return f'<div class="ch-plot" role="img" aria-label="{escape(label)}">{"".join(lines + dots)}</div>'


def ascension_income_html(assessment, *, pending=None, stale=False):
    window = assessment.observation
    if pending is None and window.samples:
        pending = window.samples[-1].pending
    if stale:
        status, period, tone = "Пауза", "Последняя запись · ожидаем новое сохранение", "waiting"
    elif not window.complete:
        status, tone = "Наблюдаем", "waiting"
        period = f"Собрано {clock_text(window.elapsed)} из {clock_text(window.window)}"
    else:
        period = f"{save_time(window.samples[0])}–{save_time(window.samples[-1])} МСК"
        if not window.samples[-1].pending:
            status, tone = "Нет награды", "waiting"
        elif assessment.slow_income:
            status, tone = "Прирост ≤ 1 %", "slow"
        else:
            status, tone = "Прирост > 1 %", "growing"
    delta = "Нужны два сохранения"
    if window.elapsed:
        delta = f"+{number(window.gained_souls)} душ"
        if window.samples[-1].pending:
            delta += f" ({assessment.growth_text})"
    target_label = f"Целевой уровень · {ANCIENTS[5]}"
    if assessment.first_run:
        target_label = "Первое Вознесение"
        if not assessment.first_boss_reward:
            levels = "Цель — души от первобытного босса после зоны 100"
        elif window.complete:
            levels = f"Новых зон за окно — {window.gained_zones} (порог ≤ 1)"
        else:
            levels = "Сравниваем продвижение и прирост награды за 15 минут"
    elif assessment.current_level is None or assessment.after_level is None:
        levels = "Нет расчёта для этого сохранения"
    else:
        levels = f"{number(assessment.current_level)} сейчас → {number(assessment.after_level)} после"
    pause = (f'<p class="ch-income-note">{escape(window.reset_reason)}</p>'
             if not stale and not window.complete and window.reset_reason else "")
    value = f"+{number(pending)}" if pending is not None else "—"
    return (f'<section class="ch-income" data-state="{tone}" aria-label="Расчёт Вознесения за 15 минут">'
            f'<header class="ch-income-head"><h3>Вознесение · 15 минут</h3>'
            f'<strong class="ch-income-status">{escape(status)}</strong></header>'
            f'<dl class="ch-income-data"><div class="ch-income-reward"><dt>Душ, если вознестись сейчас</dt>'
            f'<dd>{value}</dd></div><div><dt>Прирост награды</dt>'
            f'<dd class="{"ch-income-number" if window.elapsed else ""}">{escape(delta)}</dd></div>'
            f'<div><dt>{escape(target_label)}</dt>'
            f'<dd class="{"ch-income-number" if assessment.after_level is not None else ""}">{escape(levels)}</dd></div></dl>'
            f'<small class="ch-income-time">{escape(period)}</small>{pause}</section>')


def pace_html(observation, now, *, critical_stall=False, boss_hold_seconds=0):
    points = observation.samples
    elapsed = observation.elapsed
    if points and now - points[-1].stamp > 120:
        state, verdict, icon = "stale", "Пауза", "Ⅱ"
        hint = "Новых сохранений больше двух минут. На графиках последнее записанное окно."
    elif boss_hold_seconds and not critical_stall:
        state, verdict, icon = "slow", "Рекорд у босса без изменений", "↓"
        hint = f"У текущего босса рекорд держится не менее {clock_text(boss_hold_seconds)}. Графики показывают всё окно."
    elif not observation.complete:
        state, verdict, icon = "waiting", "Собираем данные", '<span class="ch-clock"></span>'
        hint = "Для оценки нужны пять минут наблюдений у рекорда текущего забега."
    elif observation.stalled and critical_stall:
        state, verdict, icon = "critical", "Застой 10 минут", "!"
        hint = "Не менее десяти минут без новых зон и прироста награды. Трекер рекомендует сброс."
    elif observation.stalled:
        state, verdict, icon = "slow", "Забег замедлился", "↓"
        hint = "За окно пройдено не больше одной новой зоны и прибавилось не больше 1 % текущей награды."
    else:
        state, verdict, icon = "moving", "Темп сохраняется", "✓"
        hint = "За окно пройдено больше одной новой зоны или прирост превысил 1 % текущей награды."
    head = (f'<aside class="ch-pace" data-state="{state}" aria-label="Темп за последние 5 минут">'
            '<header class="ch-pace-head"><h3>Темп героя · 5 минут</h3>'
            f'<strong class="ch-pace-status" title="{hint}">'
            f'<span class="ch-pace-icon" aria-hidden="true">{icon}</span>{verdict}</strong></header>')
    if not points:
        message = observation.reset_reason or "Для оценки нужен снимок у рекорда текущего забега."
        return head + f'<p class="ch-pace-note">{escape(message)}</p></aside>'

    first, last = points[0], points[-1]
    xs = [100 * (p.stamp - first.stamp) / max(observation.window, elapsed) for p in points]
    zones = [max(0, p.zone - first.zone) for p in points]
    percentages = [observation.percent_at(p) for p in points]
    tooltips = [
        f"{save_time(p)} МСК · рекорд {p.zone} (+{gain}) · "
        f"если вознестись {number(p.pending)} душ"
        + (f" · прирост {percent_text(percent)}" if last.pending else "")
        for p, gain, percent in zip(points, zones, percentages)
    ]
    zone_value = f"+{observation.gained_zones}" if elapsed else "—"
    zone_label = f"Рекорд {first.zone} → {last.zone}. Пунктир — одна новая зона."
    reward_value = percent_text(observation.reward_percent) if elapsed and last.pending else "—"
    if observation.reward_percent > 0 and reward_value[0].isdigit():
        reward_value = "+" + reward_value
    reward_label = (f"Прирост возможной награды за Вознесение. {number(first.pending)} → {number(last.pending)} душ. "
                    "Пунктир — 1 % награды в конце окна.")
    plots = []
    for series, title, value, threshold, data, label in (
        ("zones", "Новые зоны", zone_value, "Порог ≤ 1", zones, zone_label),
        ("reward", "Награда в душах", reward_value, "Порог ≤ 1 %", percentages, reward_label),
    ):
        if series == "reward" and not last.pending:
            plot = '<div class="ch-plot ch-plot-empty">Награда пока 0 душ</div>'
        else:
            plot = step_plot(xs, data, tooltips, label)
        plots.append(f'<figure class="ch-pace-chart" data-series="{series}">'
                     f'<figcaption><span>{title}</span><b>{escape(value)}</b></figcaption>{plot}'
                     f'<small title="{escape(label)}">{threshold}</small></figure>')

    duration = (f"Окно {clock_text(elapsed)}" if observation.complete else
                f"Собрано {clock_text(elapsed)} из {clock_text(observation.window)}")
    timing = (f'<div class="ch-pace-time"><span>{duration}</span>'
              f'<span>{save_time(first)}–{save_time(last)} МСК</span></div>')
    notes = []
    if state == "stale":
        notes.append("Больше двух минут без новых сохранений.")
        if observation.complete:
            notes.append("Последняя оценка — замедление." if observation.stalled else
                         "По последнему окну темп сохранялся.")
    elif not observation.complete and observation.reset_reason:
        notes.append(observation.reset_reason)
    note = f'<p class="ch-pace-note">{escape(" ".join(notes))}</p>' if notes else ""
    return head + '<div class="ch-pace-plots">' + "".join(plots) + "</div>" + timing + note + "</aside>"
