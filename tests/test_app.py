import json
import logging
from pathlib import Path
import shutil

import streamlit as st
from streamlit.testing.v1 import AppTest


def test_dashboard_refreshes_and_recovers_from_an_incomplete_save(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    for filename in ("app.py", "VERSION"):
        shutil.copy(root / filename, tmp_path / filename)
    shutil.copytree(root / "clicker_heroes_tracker", tmp_path / "clicker_heroes_tracker",
                    ignore=shutil.ignore_patterns("__pycache__"))

    source = tmp_path / "game.txt"
    save = {"currentZoneHeight": 17, "heroCollection": {"heroes": {}}, "ancients": {"ancients": {}},
            "outsiders": {"outsiders": {}}, "numWorldResets": 0, "numberOfTranscensions": 0}
    source.write_text(json.dumps(save), encoding="utf-8")
    monkeypatch.setenv("CH_SAVE", str(source))
    # Preserve pytest's log handlers while running the app in this process.
    monkeypatch.setattr(logging, "basicConfig", lambda **_kwargs: None)
    app = AppTest.from_file(str(tmp_path / "app.py"), default_timeout=20)
    try:
        app.run()
        assert not app.exception
        assert len(app.tabs) == 5
        assert (root / "VERSION").read_text().strip() in app.title[0].value
        assert any("Автообновление каждые 5 с" in c.value for c in app.caption)
        assert all(b.label != "Обновить данные" for b in app.button)
        assert not app.metric and not app.code
        assert not app.get("vega_lite_chart")

        journal = tmp_path / "data" / "history.recommendations.jsonl"
        initial = json.loads(journal.read_text(encoding="utf-8"))
        assert initial["zone"] == "17"
        assert not initial["card"]["stale"]
        assert any(initial["card"]["title"] in e.proto.body for e in app.get("html"))
        assert initial["checks"] and "elapsed_s" in initial["income"]
        app.run()
        assert not app.exception
        assert len(journal.read_text(encoding="utf-8").splitlines()) == 1

        app.session_state.tracker_tab = "Калькуляторы"
        app.run()
        notation = app.toggle(key="ancient_scientific_notation")
        assert not notation.value
        notation.set_value(True).run()
        assert app.toggle(key="ancient_scientific_notation").value

        app.session_state.tracker_tab = "Обзор"
        app.run()
        assert app.metric[0].value == "17"
        app.session_state.tracker_tab = "Экспорт"
        app.run()
        assert len(app.code) == 1 and not app.metric
        app.session_state.tracker_tab = "Аналитика"
        app.run()
        assert app.get("vega_lite_chart")
        app.selectbox[1].select("Вознесение").run()
        app.session_state.tracker_tab = "Что делать сейчас"
        app.run()
        assert app.selectbox[1].value == "Вознесение"

        source.write_bytes(b"{")
        app.run()
        assert not app.exception
        assert any("сейчас недоступно" in w.value for w in app.warning)
        assert any("Ожидаем новое сохранение" in e.proto.body for e in app.get("html"))
        latest = json.loads(journal.read_text(encoding="utf-8").splitlines()[-1])
        assert latest["observed"] == initial["observed"]
        assert latest["card"]["stale"] and latest["card"]["title"] == "Ожидаем новое сохранение"

        save["currentZoneHeight"] = 18
        source.write_text(json.dumps(save), encoding="utf-8")
        app.run()
        assert not app.exception
        latest = json.loads(journal.read_text(encoding="utf-8").splitlines()[-1])
        assert latest["zone"] == "18" and not latest["card"]["stale"]
    finally:
        st.cache_resource.clear()
