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
        assert app.metric[0].value == "17"

        source.write_bytes(b"{")
        app.run()
        assert not app.exception
        assert any("сейчас недоступно" in w.value for w in app.warning)
        assert any("Ожидаем новое сохранение" in e.proto.body for e in app.get("html"))
        assert app.metric[0].value == "17"

        save["currentZoneHeight"] = 18
        source.write_text(json.dumps(save), encoding="utf-8")
        app.run()
        assert not app.exception
        assert app.metric[0].value == "18"
    finally:
        st.cache_resource.clear()
