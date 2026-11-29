"""Responsive dashboard card assembled from one saved state."""
from html import escape
from pathlib import Path

from .decisions import number
from .pace_panel import ascension_income_html


def decision_card_html(state, assessment, *, style, badge, status_label, title, reason, pace,
                       upgrade="", stale=False):
    """The badge, pace and upgrade fragments are produced by local UI renderers."""
    metrics = [("Зона", number(state["currentZoneHeight"])), ("Души на балансе", number(state["heroSouls"]))]
    values = "".join(f"<div><dt>{label}</dt><dd>{value}</dd></div>" for label, value in metrics)
    reward = state.get("as_now")
    if reward is not None:
        gap = state.get("as_next_hs")
        next_soul = (f'<small>До +{number(reward + 1)} — ещё ≈{number(gap)} душ героев</small>'
                     if gap is not None else "")
        values += f"<div><dt>За Преодоление</dt><dd>≈{number(reward)} древн. душ{next_soul}</dd></div>"

    status = f'<span class="ch-state-label">{escape(status_label)}</span>' if status_label else ""
    income = ascension_income_html(assessment, pending=state["pending"], stale=stale)
    # A Streamlit fragment can outlive the script run that first created it.
    # Send the current stylesheet and its markup together on every refresh.
    css = (Path(__file__).parent / "assets" / "dashboard.css").read_text(encoding="utf-8")
    return (f'<style>{css}</style><section class="ch-advice" aria-label="Главная рекомендация" style="{escape(style, quote=True)}">'
            f'<div class="ch-advice-top"><div class="ch-lead"><div class="ch-action">'
            f'<div class="ch-action-head">{badge}<div>{status}<h2>{escape(title)}</h2></div></div>'
            f'<p>{escape(reason)}</p></div><dl class="ch-metrics">{values}</dl>{upgrade}</div>'
            f'{income}{pace}</div></section>')
