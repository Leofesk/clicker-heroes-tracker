import json
import logging
from datetime import datetime, timezone
from decimal import Decimal as D
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st

from clicker_heroes_tracker.calculator_ui import ancient_purchases_html
from clicker_heroes_tracker.dashboard_card import decision_card_html
from clicker_heroes_tracker.decisions import (assess_ascension, at_boss_wall, gild_review, gild_target, hero_review, last_upgrade_outcome,
                       next_action, number as pretty, observe_run, plan_ancients, recommendation_checks, relic_reset_detail)
from clicker_heroes_tracker.math_game import ANCIENTS, GAME_DATA as GAME, OUTSIDERS, format_power, outsider_plan
from clicker_heroes_tracker.outsider_checklist import outsider_plan_html
from clicker_heroes_tracker.pace_panel import pace_html
from clicker_heroes_tracker.purchase_plan import plan_purchases
from clicker_heroes_tracker.recommendation_log import RecommendationJournal
from clicker_heroes_tracker.relic_plan import plan_relics
from clicker_heroes_tracker.relic_ui import relic_items_html
from clicker_heroes_tracker.reports import LABELS, compare_current_run, event_rows, game_report, soul_scale, timeline_points
from clicker_heroes_tracker.tracker import SAVE_ERRORS, History, SaveReader, history_path_for_source, monitor, sources

ROOT = Path(__file__).resolve().parent
PACKAGE = ROOT / "clicker_heroes_tracker"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
STATUS = {
    "ok": ("✓", "В порядке", "#052012", "#45e98c"),
    "recommended": ('<span class="ch-arrow ch-arrow-diagonal" aria-hidden="true"></span>',
                    "Рекомендуется", "#291b00", "#ffd044"),
    "critical": ("!", "Критично", "#300508", "#ff747e"),
    "continue": ('<span class="ch-arrow" aria-hidden="true"></span>',
                 "Забег продолжается", "#08233b", "#78ccff"),
    "unknown": ('<span class="ch-clock" aria-hidden="true"></span>', "Нужны данные", "#101b2a", "#b2c5dd"),
}
st.set_page_config(page_title="Clicker Heroes Tracker", layout="wide")
st.set_option("client.toolbarMode", "viewer")


def release_tracker(resource):
    for item in resource[2:]:
        item.close()


@st.cache_resource(on_release=release_tracker)
def open_tracker(path):
    store = ROOT / "data"
    store.mkdir(exist_ok=True)
    logging.basicConfig(filename=store / "tracker.log", encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", force=True)
    history = History(history_path_for_source(store, path))
    reader = SaveReader(path, history)
    return history, reader, monitor(reader), RecommendationJournal(history.path)


def analytics_chart(points, axis, field, label, *, chronological=False):
    st.markdown(f"**{label}**")
    if chronological:
        same_day = points[0]["description"][:10] == points[-1]["description"][:10]
        x_axis = {"field": "time_msk", "type": "temporal", "scale": {"type": "utc"},
                  "title": "Время сохранения (МСК)",
                  "axis": {"format": "%H:%M" if same_day else "%d.%m %H:%M", "tickCount": 4, "labelOverlap": True}}
        mark = {"type": "line", "point": True, "interpolate": "step-after"}
    else:
        x_axis = {"field": "order", "type": "ordinal", "sort": "ascending",
                  "title": "Завершённые Вознесения по порядку"}
        mark = {"type": "bar"}
    st.vega_lite_chart(points, {"height": 210, "mark": mark, "encoding": {
        **({"detail": {"field": "segment", "type": "nominal"}} if chronological else {}),
        "x": x_axis, "y": {"field": field, "type": "quantitative", "title": axis,
                           "scale": {"zero": not chronological}},
        "tooltip": [
            {"field": "description", "type": "nominal", "title": "Сохранение" if chronological else "Забег"},
            {"field": field + "_text", "type": "nominal", "title": label},
        ],
    }})


def duration(seconds):
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return (f"{hours} ч " if hours else "") + f"{minutes} мин {seconds:02d} с"


def show_run_comparison(comparison):
    st.subheader("Что изменилось после Вознесения")
    previous, current = comparison.previous_number, comparison.run_number
    match = comparison.same_zone
    if match is None:
        st.info("Для сравнения нужна хотя бы одна пройденная зона, сохранённая в обоих забегах.")
    else:
        zone = pretty(match.zone)
        pct = match.change_percent
        if pct is None:
            reward_change = "—<small>В прошлом забеге было 0 душ</small>"
        elif pct == 0:
            reward_change = "0 %"
        elif pct.copy_abs() < D("0.01"):
            reward_change = "Рост &lt; 0,01 %" if pct > 0 else "Снижение &lt; 0,01 %"
        else:
            sign = "+" if pct > 0 else "−"
            reward_change = sign + pretty(pct.copy_abs()).replace(".", ",") + " %"
        seconds = match.current_elapsed_s - match.previous_elapsed_s
        timing_change = "За то же время"
        if seconds:
            timing_change = duration(abs(seconds)) + (" раньше" if seconds < 0 else " позже")
        frontier = ""
        if comparison.current_zone is not None and comparison.current_zone > match.zone:
            frontier = f"<small>Текущий забег уже на зоне {pretty(comparison.current_zone)}</small>"
        st.html(
            '<div class="ch-comparison"><table>'
            f'<caption>Сравнение на зоне {zone}{frontier}</caption>'
            '<thead><tr><th scope="col">Забег</th><th scope="col">Души при Вознесении</th>'
            '<th scope="col">Время от старта</th></tr></thead><tbody>'
            f'<tr><th scope="row">Забег {previous}<small>Прошлый</small></th>'
            f'<td>{pretty(match.previous_souls)}</td><td>{duration(match.previous_elapsed_s)}</td></tr>'
            f'<tr><th scope="row">Забег {current}<small>Текущий</small></th>'
            f'<td>{pretty(match.current_souls)}</td><td>{duration(match.current_elapsed_s)}</td></tr></tbody>'
            f'<tfoot><tr><th scope="row">Разница</th><td>{reward_change}</td><td>{timing_change}</td></tr></tfoot>'
            '</table><p>Значения взяты из первого сохранения на этой зоне в каждом забеге. '
            'Время включает паузы.</p></div>'
        )
    previous_zone = pretty(comparison.previous_zone) if comparison.previous_zone is not None else "—"
    st.html(
        f'<section class="ch-run-final"><strong>Итог забега {previous}</strong>'
        f'<span>Рекорд зоны <b>{previous_zone}</b></span>'
        f'<span>Получено душ <b>{pretty(comparison.previous_souls)}</b></span></section>'
    )
    status = comparison.return_state
    if status == "pending":
        st.caption(f"До рекорда предыдущего забега осталось пройти зон — {pretty(comparison.zones_left)}.")
    elif status == "upper_only":
        st.caption(f"Через {duration(comparison.latest_s)} после старта прежний рекорд уже был достигнут. "
                   "Первый подходящий снимок сделан после прохождения зоны.")
    elif status in {"gap", "bounded"}:
        interval = f"от {duration(comparison.earliest_s)} до {duration(comparison.latest_s)}"
        note = " Между этими записями был перерыв." if status == "gap" else ""
        st.caption(f"Возврат к прежнему рекорду занял {interval} от начала забега по времени сохранений.{note}")
    else:
        st.caption("В истории недостаточно данных, чтобы измерить время возврата к прежнему рекорду.")


def show_analytics(snapshots, events, *, visible):
    cycles = sorted({s["transcensions"] for _, s in snapshots} | {e["cycle"] for e in events},
                    reverse=True)
    cycle = st.selectbox("Цикл Преодоления", [None, *cycles],
                         format_func=lambda n: "Все циклы" if n is None else f"Цикл {n + 1}")
    if not visible:
        # Keep both filter widgets mounted so switching tabs preserves selections.
        st.selectbox("Тип события", ["Все события", *LABELS.values()])
        return
    comparison = compare_current_run(snapshots, events, cycle)
    if comparison:
        show_run_comparison(comparison)
    elif cycle in (None, snapshots[-1][1]["transcensions"]):
        st.subheader("Что изменилось после Вознесения")
        st.caption("Для сравнения в истории нужна запись о предыдущем Вознесении этого цикла.")
    points = timeline_points(snapshots, cycle)
    st.subheader("Ход игры по сохранениям")
    if points:
        zones, rewards = st.columns(2)
        with zones:
            analytics_chart(points, "Текущая зона", "zone", "Зона", chronological=True)
        with rewards:
            analytics_chart(points, "log₁₀(1 + души)", "pending",
                            "Возможная награда за Вознесение", chronological=True)
    else:
        st.info("Снимков этого цикла пока нет. Завершённые события из журнала игры приведены ниже.")

    selected_events = [e for e in events if cycle is None or cycle == e["cycle"]]
    rows = event_rows(selected_events)
    runs = []
    for row in rows:
        if row["Событие"] == LABELS["ascension"]:
            rate = row["Душ героев в час"]
            runs.append({"order": len(runs) + 1,
                         "description": f"Цикл {row['Цикл']}, забег {row['Забег']}, {row['Завершение (МСК)']} МСК",
                         "souls": soul_scale(row["Души героев за период"]), "souls_text": row["Души героев за период"],
                         "rate": soul_scale(rate) if rate != "—" else None, "rate_text": rate})
    st.subheader("Сравнение завершённых Вознесений")
    if runs:
        gains, efficiency = st.columns(2)
        with gains:
            analytics_chart(runs, "log₁₀(1 + души)", "souls", "Получено душ")
        with efficiency:
            analytics_chart(runs, "log₁₀(1 + души/ч)", "rate", "Душ в час")
        st.caption("Души в час учитывают полную длительность забега, включая время вне игры. "
                   "Наведите указатель на точку или столбец, чтобы увидеть исходное значение.")
    else:
        st.info("Графики забегов появятся после первого записанного Вознесения в выбранном цикле.")

    st.subheader("История событий")
    tracked = sum(e["kind"] == "ascension" for e in events)
    total = snapshots[-1][1]["ascensions"]
    st.caption(f"По всем циклам в журнале {tracked} завершённых Вознесений. Счётчик игры — {total}. "
               "Для отсутствующих записей длительность и награда неизвестны. "
               "У Преодоления сумма отражает души героев за весь цикл.")
    kind = st.selectbox("Тип события", ["Все события", *LABELS.values()])
    shown = [row for row in reversed(rows) if kind == "Все события" or row["Событие"] == kind]
    if shown:
        st.dataframe(shown, hide_index=True)
    else:
        st.caption("В журнале пока нет событий для выбранных фильтров.")


def show_overview(observed, state, action, inventory, relic_plan):
    metrics = [("Текущая зона", state["currentZoneHeight"]), ("Рекорд зоны", state["zone_record"]),
               ("Души на балансе", state["heroSouls"]), ("Если вознестись сейчас", state["pending"]),
               ("Древние души", state["ancientSouls"]), ("Рубины", state["rubies"])]
    for column, (name, value) in zip(st.columns(len(metrics)), metrics):
        column.metric(name, pretty(value))
    st.write(f"Сила Преодоления **{format_power(D(state['power']), D(state['ancientSoulsTotal']))}** · "
             f"Всего древних душ **{pretty(state['ancientSoulsTotal'])}**")
    with st.expander("Из чего складывается награда за Вознесение"):
        levels = sum(int(D(row["level"])) for row in state["heroes"].values())
        from_levels, towards_next = divmod(levels, 2000)
        st.markdown(f"К моменту сохранения игра записала **{pretty(state['primalSouls'])}** ожидающих душ. "
                    f"Ещё **{pretty(from_levels)}** дадут за **{pretty(levels)}** суммарных уровней героев. "
                    f"Итого при Вознесении **+{pretty(state['pending'])}** к балансу.")
        st.caption(f"Каждые 2 000 уровней героев приносят одну дополнительную душу. "
                   f"До следующей такой души осталось уровней — {pretty(2000 - towards_next)}. "
                   "[Руководство Playsaurus по Вознесению](https://blog.clickerheroes.com/when-to-ascend-in-clicker-heroes/)")
    st.subheader("Реликвии")
    if datetime.now(timezone.utc).timestamp() - observed > 120:
        written_at = datetime.fromtimestamp(observed, ZoneInfo("Europe/Moscow"))
        st.caption(f"Разбор по сохранению от {written_at:%d.%m.%Y %H:%M:%S} МСК.")
    transcending = action.kind in {"transcend", "consider_transcension"}
    if transcending:
        overview_note = relic_reset_detail(inventory, relic_plan, "transcend") or relic_plan.detail
    else:
        overview_note = relic_plan.detail
    st.html(f'<p>{escape(overview_note)}</p>')
    items = relic_items_html(inventory, relic_plan, transcend=transcending)
    if items:
        st.html(items)
    for field, title, names in (("heroes", "Герои", GAME["heroes"]),
                                 ("ancients", "Патриархи", ANCIENTS),
                                 ("outsiders", "Чужаки", OUTSIDERS)):
        st.subheader(title)
        if field == "heroes" and "unopened_gilds" in state:
            st.caption(f"Неоткрытая позолота — {pretty(state['unopened_gilds'])} шт.")
        st.dataframe([{"Имя": names.get(k, names.get(int(k), f'ID {k}')),
                       "Уровень": pretty(v["level"]),
                       **({"Позолота": pretty(v["epicLevel"])} if field == "heroes" else {})}
                      for k, v in sorted(state[field].items(), key=lambda item: int(item[0]))
                      if field != "outsiders" or int(k) in OUTSIDERS or D(v["level"]) > 0],
                     hide_index=True)


def ancient_budget_key(state):
    return f"ancient_budget_{state['transcensions']}_{state['ascensions']}_{state.get('run_started_ms')}"


def show_ancient_calculator(state, action, *, visible):
    budget_key = ancient_budget_key(state)
    if budget_key not in st.session_state:
        st.session_state[budget_key] = "После Вознесения" if action.kind in {"ascend", "consider_ascension"} else "Сейчас"
    mode = st.radio("Когда покупать уровни", ["Сейчас", "После Вознесения"],
                    index=None, key=budget_key, horizontal=True)
    scientific = st.toggle("Экспоненциальная запись (1.23e6)",
                           value=st.session_state.get("ancient_scientific_preference", False),
                           key="ancient_scientific_notation")
    st.session_state.ancient_scientific_preference = scientific
    if not visible:
        return
    future = mode == "После Вознесения"
    balance = D(state["heroSouls"])
    budget = balance + D(state["pending"]) if future else balance
    result = plan_ancients(state, budget)
    if not result[0]:
        st.write(f"Для расчёта нужен патриарх «{ANCIENTS[5]}» — он повышает урон в простое.")
    else:
        plan = plan_purchases(state, budget, result)
        st.caption("Зажмите V при нажатии кнопки повышения уровня и введите указанное количество уровней.")
        st.html(CALCULATOR_STYLE + ancient_purchases_html(
            plan, after_ascension=future, budget_parts=(balance, D(state["pending"])), scientific=scientific))
        with st.expander("Когда работают бонусы Idle"):
            st.markdown(f"{ANCIENTS[5]} повышает урон героев, а {ANCIENTS[4]} увеличивает добычу золота в режиме Idle. "
                        "Для такого забега снимите автокликер с монстра и дайте героям атаковать самостоятельно. "
                        "Автокликер можно поставить на покупку уровней героя. "
                        "Из сохранения видно, какие патриархи куплены. Состояние Idle в момент просмотра трекер определить не может. "
                        "[Руководство Playsaurus по Idle](https://blog.clickerheroes.com/clicker-heroes-idle-dps-the-ultimate-guide/)")


def show_outsider_calculator(state, *, visible):
    st.caption("План после полного перераспределения. Модель Driej ориентирована на продвижение зон.")
    souls = st.text_input("Бюджет древних душ", str(int(D(state["ancientSoulsTotal"]))))
    zone = st.number_input("Целевая зона", 100, 5460000,
                           min(5460000, max(100, state["zone_record"])))
    try:
        requested_budget = int(souls)
    except ValueError:
        requested_budget = None
    if st.button("Рассчитать чужаков"):
        try:
            if requested_budget is None or requested_budget < 0:
                raise ValueError
            st.session_state.outsider_result = (requested_budget, zone, outsider_plan(requested_budget, zone))
        except (ValueError, ArithmeticError):
            st.session_state.pop("outsider_result", None)
            st.error("Введите целое неотрицательное число древних душ.")
    if not visible:
        return
    result = st.session_state.get("outsider_result")
    if result and (requested_budget, zone) == result[:2]:
        budget, target, plan = result
        st.html(CALCULATOR_STYLE + outsider_plan_html(state, budget, target, plan))
    elif result:
        st.caption("Бюджет или цель изменились. Нажмите «Рассчитать чужаков» для нового плана.")


def show_gild_calculator(state, gilds):
    if "unopened_gilds" in state:
        st.metric("Неоткрытая позолота", pretty(state["unopened_gilds"]))
    target = gild_target(state, GAME)
    if target:
        hero, required, level, moved = target
        st.caption(f"Цель для позолоты с учётом уровней героев и золота — герой «{hero}», ориентир {pretty(required)}. "
                   f"Сейчас уровень {pretty(level)}, позолот у других героев — {pretty(moved)}.")
    st.write(gilds.detail)
    with st.expander("Как читать числа вида 1e35"):
        st.write("1e35 — единица с 35 нулями. 2e35 вдвое больше, а 1e36 в десять раз больше. "
                 "Сначала сравните степени после e. При одинаковой степени сравните числа перед e.")


CALCULATOR_STYLE = "<style>" + (PACKAGE / "assets" / "calculator.css").read_text(encoding="utf-8") + "</style>"


def dashboard_revision():
    return tuple(path.stat().st_mtime_ns for path in
                 (ROOT / "app.py", ROOT / "VERSION", PACKAGE / "dashboard_card.py", PACKAGE / "pace_panel.py",
                  PACKAGE / "decisions.py", PACKAGE / "reports.py"))


def open_ancient_plan(budget_key, mode):
    st.session_state.tracker_tab = "Калькуляторы"
    st.session_state.calculator_section = "Патриархи"
    st.session_state[budget_key] = mode


def status_style(status):
    _, _, ink, accent = STATUS[status]
    return f"--ch-ink:{ink};--ch-accent:{accent}"


def status_badge(status):
    icon, name, _, _ = STATUS[status]
    return f'<span class="ch-dot" role="img" aria-label="{name}" title="{name}">{icon}</span>'


def show_checks(checks, inventory, relic_plan, *, optional_hero=False):
    rows = []
    for check in checks:
        attention = check.status != "ok"
        detail = f"<p>{escape(check.detail)}</p>" if attention or check.kind == "gilds" else ""
        if optional_hero and check.kind == "hero":
            detail = (f'<details class="ch-upgrade"><summary>Расчёт покупки</summary>'
                      f'<p>{escape(check.detail)}</p></details>')
        if attention and check.kind == "relics":
            detail += relic_items_html(inventory, relic_plan, fold=True)
        hint = f'<small aria-hidden="true">{STATUS["unknown"][1]}</small>' if check.status == "unknown" else ""
        rows.append(
            f'<li class="{"ch-attention" if attention else "ch-ok"}" style="{status_style(check.status)}">'
            f'{status_badge(check.status)}<div><div class="ch-check-title"><strong>{escape(check.label)}</strong>'
            f'{hint}</div>{detail}</div></li>'
        )
    st.html('<div class="ch-checklist"><ul aria-label="Рекомендации по сохранению">'
            + "".join(rows) + "</ul></div>")


def upgrade_note(upgrade):
    if not upgrade:
        return ""
    recorded = datetime.fromtimestamp(upgrade.first.stamp, ZoneInfo("Europe/Moscow")).strftime("%H:%M МСК")
    label = f"{upgrade.hero} {pretty(upgrade.before_level)} → {pretty(upgrade.after_level)}"
    if upgrade.elapsed:
        detail = (f"За {duration(upgrade.elapsed)} пройдено зон — {pretty(upgrade.gained_zones)}, "
                  f"прирост награды — {pretty(upgrade.gained_souls)} душ.")
    elif upgrade.stop_reason:
        detail = "Между усилением и следующим изменением есть только один снимок."
    else:
        detail = "Ждём второй снимок, чтобы измерить прирост зон и душ."
    return (f'<details class="ch-upgrade"><summary>После усиления героя · <b>{escape(label)}</b></summary>'
            f'<p>Новый уровень записан в {recorded}. {escape(detail)} {escape(upgrade.stop_reason)}</p></details>')


def show_recommendations(observed, state, events, snapshots, observation, ascension, action, gilds, upgrade,
                         relic_plan, *, save_available, journal):
    checks = recommendation_checks(state, events, snapshots, action, observation=observation, ascension=ascension,
                                   relic_plan=relic_plan)
    checks = (*checks, hero_review(state, action), gilds)
    inventory = state.get("relic_inventory")
    priority = {"critical": 0, "recommended": 1, "unknown": 2, "ok": 3}
    overall = min((check.status for check in checks), key=priority.get)
    if overall == "unknown" and action.kind in {"farm", "optional_hero"}:
        overall = "continue"
    now = datetime.now(timezone.utc).timestamp()
    stale = not save_available or now - observed > 120
    title, reason = action.title, action.reason
    when = datetime.fromtimestamp(observed, ZoneInfo("Europe/Moscow")).strftime("%d.%m %H:%M:%S МСК")
    if stale:
        overall = "unknown"
        title = "Ожидаем новое сохранение"
        reason = f"Последняя запись — {when}. После следующего автосохранения здесь появится актуальный совет."
    elif action.kind == "ascend" and not ascension.first_run:
        income = ascension.observation
        gain = (f"прибавилось всего {pretty(income.gained_souls)} душ" if income.gained_souls
                else "награда осталась прежней")
        reason = (f"За {duration(income.elapsed)} {gain}. Заберите души и поднимите "
                  f"уровень патриарха «{ANCIENTS[5]}» до {pretty(ascension.after_level)} по Idle-плану.")
        if action.rate_note:
            reason = action.rate_note + " " + reason
        elif at_boss_wall(state, observation):
            reason += " Надёжного сравнения двух темпов нет. Решение по правилу 15 минут."
        progress_note = ascension.resumed_progress_note()
        if progress_note:
            reason += " " + progress_note
        before_ascension = relic_reset_detail(inventory, relic_plan, action.kind)
        if before_ascension:
            reason += " " + before_ascension
    pace = pace_html(observation, now,
                     boss_hold_seconds=ascension.observation.boss_hold_seconds,
                     critical_stall=overall == "critical" and action.kind in {"ascend", "transcend"})
    st.html(decision_card_html(
        state, ascension, style=status_style(overall), badge=status_badge(overall),
        status_label="" if overall == "ok" else STATUS[overall][1],
        title=title, reason=reason, pace=pace, upgrade=upgrade_note(upgrade), stale=stale))
    journal.record(observed, state, action, observation, ascension, checks,
                   version=VERSION, title=title, reason=reason, status=overall, stale=stale)
    with st.expander(f"Советы по записи от {when}") if stale else st.container():
        if stale:
            st.write(f"Совет на момент записи — **{action.title}**. {action.reason}")
        if action.kind == "outsiders" and not stale:
            # These purchases use the current balance; the calculator models a full respec.
            st.write(" · ".join(f"{name} → {pretty(level)}" for name, level in action.upgrades))
        future_plan = action.kind in {"ascend", "consider_ascension"} and ascension.after_level is not None
        if not stale and (action.kind == "ancients" or future_plan):
            st.button("Открыть план патриархов", on_click=open_ancient_plan,
                      args=(ancient_budget_key(state),
                            "После Вознесения" if future_plan else "Сейчас"))
        if not stale:
            st.subheader("Рекомендации по сохранению")
        primary_check = {"consider_ascension": "ascend", "consider_transcension": "transcend"}.get(action.kind, action.kind)
        show_checks(sorted(checks, key=lambda c: (c.kind != primary_check, priority[c.status])), inventory, relic_plan,
                    optional_hero=action.kind == "optional_hero")
    with st.expander("Как выбран совет · правила и источники"):
        if ascension.first_run:
            st.markdown("**Первый забег после Преодоления.** В начале забега трекер сравнивает, сколько урона "
                        "дадут доступные за текущее золото уровни героев. Для первого Вознесения он ждёт награды "
                        "от первобытного босса после зоны 100 и проверяет доступность способности Аменхотепа. "
                        "У рекорда забега за 15 минут активной игры должно прибавиться не больше одной зоны "
                        "и не больше 1% награды. Покупки уровней входят в эти 15 минут.")
        st.markdown("**Темп героя.** Если два интервала подряд у рекорда проходят хотя бы по два босса в минуту, "
                    "покупку можно отложить. Цена и выигрыш в уроне видны в строке «Герои». "
                    "За 5 минут трекер проверяет пройденные зоны и награду. Если пройдено не больше "
                    "одной новой зоны и прибавилось не больше 1% награды, он ищет доступное усиление. "
                    "Позолота основного героя запускает отсчёт заново. Если основной герой определён, "
                    "позолота остальных героев сохраняет накопленное время. "
                    "При замедлении перед боссом трекер указывает следующий рубеж прокачки по плану героя.")
        st.markdown("**Вознесение по Idle-плану в остальных забегах.** За отдельные 15 минут трекер измеряет, сколько душ прибавилось к возможной награде. "
                    "Он учитывает весь этот период, включая покупки уровней и переносы позолоты. Если прирост не превышает "
                    f"1% от награды в конце окна, трекер сравнивает целевые уровни патриарха «{ANCIENTS[5]}» на текущий баланс и на баланс "
                    "после сброса. Когда вторая цель минимум вдвое выше первой и способность Аменхотепа доступна, "
                    "по умолчанию пора вознестись. При остановке у босса трекер проверяет альтернативу. "
                    "Если прогноз после покупки героя выше темпа нового забега более чем на 20%, "
                    "он предлагает купить уровни и даёт пять минут на проверку. "
                    "Раньше этого срока может появиться вариант **«Можно вознестись сейчас»**. "
                    "Он учитывает остановки у боссов и замедление на обычной зоне. Если доход за последние пять минут "
                    "в душах за час опустился ниже среднего с начала забега, карточка показывает оба темпа и выгоду сброса. "
                    "Пауза в игре, новый забег "
                    "или разрыв записей больше двух минут начинают новый отсчёт. Пороги выбраны для трекера. "
                    "[Руководство Playsaurus по Вознесению](https://blog.clickerheroes.com/when-to-ascend-in-clicker-heroes/)")
        st.markdown("**Прогноз душ в час.** Для героя берём прирост за пять минут после похожих покупок "
                    "у боссов в пределах 750 зон. Для нового забега берём медианное время от сброса "
                    "до повторного заработка прежней награды, включая разгон. Нужно хотя бы пять "
                    "покупок и два забега без перерыва. Души, доступные уже сейчас, в прирост не входят. "
                    "Если золота на покупку мало, сравниваем текущий темп с новым забегом.")
        st.markdown("Если у одного босса за 30 минут активной игры награда не выросла, а герой по-прежнему "
                    "замедлен, трекер предложит рассмотреть Вознесение уже при росте цели патриарха на 50%.")
        st.markdown("**Позолота.** С зоны 100 каждые десять новых зон дают награду. Трекер сравнивает "
                    "рекорд цикла с последней зоной получения позолоты. Пока боссы проходятся быстро, копите награды. "
                    "Ориентир для открытия — 5% урона основного героя или 3% при замедлении. "
                    "У босса действует тот же минимум 3%. При быстром продвижении перенос откладывается. "
                    "После автосохранения он проверяет получателей, стоимость переноса и прирост урона. "
                    "Для старых снимков без счётчика доступна только оценка. Перед Вознесением при близком "
                    "рубеже Гога или Упуаута возможна одна дополнительная попытка до трёх минут.")
        st.markdown("Первое Преодоление открывается после босса зоны 300. При силе ниже 24% трекер "
                    "считает забеги, поднявшие награду в древних душах. Преодоление само забирает ожидающие души, "
                    "поэтому текущий забег тоже входит в сравнение. После третьего результативного забега "
                    "карточка предлагает выбрать между Преодолением и ещё одним забегом. "
                    "После четвёртого при замедлении она советует Преодоление. Начиная с 24% "
                    "он сравнивает достигнутые зоны последних забегов с текущим темпом. "
                    "[Руководство Playsaurus](https://blog.clickerheroes.com/when-should-you-transcend-zone-300-and-beyond-explained/) · "
                    "[Гайд сообщества](https://ch.jehare.nl/guide/)")
        st.markdown("Цели покупок используют ваш баланс и текущие уровни. "
                    "[Калькулятор патриархов](https://clickerheroes.dev/tools/ancients-calculator) · "
                    "[Планировщик чужаков Driej](https://driej.github.io/Clicker-Heroes-Outsiders/) · "
                    "[Таблица позолоты](https://github.com/magnus-allison/clicker-heroes-save-editor/blob/main/lib/gilding-chart.ts)")
        st.markdown("**Реликвии.** Трекер сверяет бонусные уровни патриархов по каждому предмету. "
                    "Для Idle он старается сохранить урон и золото в простое, шанс первобытного босса "
                    "и сокращение числа монстров в зоне. При обмене бонусами урона или золота "
                    "он сравнивает относительные изменения уровней в той же группе с учётом надетых вещей. "
                    "Это правило подбора комплекта. Фактический доход зависит и от хода забега. "
                    "В игре переработка уничтожает всю сумку. После перестановки дождитесь нового сохранения "
                    "и сверьте состав сумки перед переработкой. "
                    "[Руководство Playsaurus по реликвиям](https://blog.clickerheroes.com/forge-cores-in-clicker-heroes-how-to-upgrade-relics-right/) · "
                    "[Справочник бонусов реликвий](https://clickerheroes.dev/tools/relic-viewer)")
        st.markdown("Для следующей древней души трекер учитывает ранее пожертвованные души героев, "
                    "текущий баланс, вложения в патриархов и ожидаемую награду за этот забег. "
                    "Близость к следующей душе сама по себе не повод делать Преодоление. "
                    "[Формула Playsaurus](https://blog.clickerheroes.com/ancient-souls-per-transcension-how-to-maximize-your-gain/)")
    if datetime.now(timezone.utc).timestamp() - st.session_state.get("saved_at", observed) > 300:
        st.info("Сохранению больше 5 минут. Офлайн-прогресс появится после запуска игры и её следующего автосохранения.")


st.title(f"Clicker Heroes Tracker :gray-badge[{VERSION}]")


def check_save():
    checked = datetime.now(ZoneInfo("Europe/Moscow"))
    refresh_note = f"Автообновление каждые 5 с · Проверено {checked:%H:%M:%S} МСК"
    refresh_status = st.empty()
    path = st.session_state.get("save_path")
    if path is None or not path.is_file():
        paths = sources()
        if paths:
            path = paths[0].absolute()
            if st.session_state.get("save_path") != path:
                st.session_state.pop("saved_at", None)
                st.session_state.pop("outsider_result", None)
            st.session_state.save_path = path
    if path is None:
        refresh_status.caption(refresh_note)
        st.warning("Автосохранение не найдено. Запустите игру или задайте полный путь переменной CH_SAVE.")
        return

    try:
        history, reader, _, journal = open_tracker(path)
        # A hot reload may leave the previous reader and worker in the resource cache.
        if type(reader) is not SaveReader or type(journal) is not RecommendationJournal:
            open_tracker.clear(path)
            history, reader, _, journal = open_tracker(path)
    except SAVE_ERRORS as error:
        refresh_status.caption(refresh_note)
        logging.warning("Ошибка открытия источника (%s)", type(error).__name__)
        st.warning("Пока не удалось открыть сохранение и его историю. Трекер повторит проверку через 5 секунд.")
        return
    save_available = False
    try:
        saved_at = reader.refresh(force=st.session_state.get("opened_save") != path)
        st.session_state.opened_save = path
        st.session_state.saved_at = saved_at
        save_available = True
    except SAVE_ERRORS as error:
        logging.warning("Ошибка обновления (%s)", type(error).__name__)
        st.warning("Сохранение сейчас недоступно. На панели последний успешно прочитанный снимок.")
    through = st.session_state.get("saved_at")
    saved_label = ""
    if through is not None:
        written = datetime.fromtimestamp(through, ZoneInfo("Europe/Moscow"))
        saved_label = f" · Сохранение {written:%d.%m.%Y %H:%M:%S} МСК"
    refresh_status.caption(refresh_note + saved_label)
    return path, history, reader, journal, through, save_available


@st.fragment(run_every="5s")
def poll_save(loaded_revision):
    if loaded_revision != dashboard_revision():
        st.rerun()
    result = check_save()
    key = None
    if result is not None:
        path, _, reader, _, through, available = result
        now = datetime.now(timezone.utc).timestamp()
        observed = st.session_state.get("displayed_observed")
        key = (path, through, reader.signature, available, observed is not None and now - observed > 120,
               through is not None and now - through > 300)
    # Leave the dashboard and its scroll position alone between saves. Refresh
    # it once when a save, availability or time-dependent notice changes.
    changed = st.session_state.get("last_poll", key) != key
    st.session_state.last_poll = key
    if changed:
        st.rerun()
    return result


def dashboard(path, history, reader, journal, through, save_available):
    try:
        snapshots, events = history.read(through=int(through) if through is not None else None)
    except SAVE_ERRORS as error:
        logging.warning("Ошибка чтения истории (%s)", type(error).__name__)
        st.warning("Не удалось прочитать историю. Трекер повторит проверку через 5 секунд.")
        st.session_state.last_poll = None
        return
    if snapshots:
        _, latest = snapshots[-1]
        old_inventory = latest.get("relic_inventory")
        old_format = "relic_inventory" not in latest or (isinstance(old_inventory, dict) and "pieces" not in old_inventory)
    if snapshots and save_available and old_format and st.session_state.get("relic_enrichment") != (path, through):
        st.session_state.relic_enrichment = (path, through)
        try:
            through = reader.refresh(force=True)
            snapshots, events = history.read(through=int(through))
        except SAVE_ERRORS as error:
            logging.warning("Не удалось обновить старый снимок (%s)", type(error).__name__)
    if not snapshots:
        st.info("Ожидание первого сохранения. Ошибки чтения записываются в data/tracker.log.")
        return
    observed, state = snapshots[-1]
    st.session_state.displayed_observed = observed
    observation = observe_run(state, snapshots)
    ascension = assess_ascension(state, snapshots)
    inventory = state.get("relic_inventory")
    relic_plan = plan_relics(inventory, state.get("ancients"))
    action = next_action(state, events, snapshots, observation=observation, ascension=ascension, relic_plan=relic_plan)
    gilds = gild_review(state, GAME, action, observation=observation, income=ascension.observation)
    upgrade = last_upgrade_outcome(snapshots)
    advice, timeline, overview, calculators, export = st.tabs(
        ["Что делать сейчас", "Аналитика", "Обзор", "Калькуляторы", "Экспорт"],
        key="tracker_tab", on_change="rerun")
    with advice:
        show_recommendations(observed, state, events, snapshots, observation, ascension, action, gilds, upgrade,
                             relic_plan, save_available=save_available, journal=journal)
        if journal.write_failed:
            st.session_state.last_poll = None  # Retry the journal write at the next poll.
    if overview.open:
        with overview:
            show_overview(observed, state, action, inventory, relic_plan)
    with timeline:
        show_analytics(snapshots, events, visible=timeline.open)
    with calculators:
        st.session_state.setdefault("calculator_section", "Патриархи")
        section = st.segmented_control("Раздел калькулятора", ["Патриархи", "Чужаки", "Позолота"],
                                       key="calculator_section", required=True)
        if section == "Чужаки":
            show_outsider_calculator(state, visible=calculators.open)
        elif section == "Позолота":
            if calculators.open:
                show_gild_calculator(state, gilds)
        else:
            show_ancient_calculator(state, action, visible=calculators.open)
    with export:
        if not export.open:
            return
        report = json.dumps(game_report(snapshots, events, action=action, upgrade=upgrade, relic_plan=relic_plan),
                            ensure_ascii=False, separators=(",", ":"))
        st.download_button("Скачать отчёт JSON", report, "clicker-heroes-report.json", "application/json")
        st.caption("Для отправки в ChatGPT нажмите значок копирования в правом верхнем углу блока.")
        st.code(report, language="json", wrap_lines=True, height=320)


save = poll_save(dashboard_revision())
if save is not None:
    dashboard(*save)
