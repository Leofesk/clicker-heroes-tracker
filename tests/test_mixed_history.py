import json
import sqlite3
from contextlib import closing

import pytest

from clicker_heroes_tracker.tracker import History, read_state


@pytest.fixture
def save():
    return {
        "currentZoneHeight": 226, "highestFinishedZone": 226,
        "highestFinishedZonePersist": 226, "gold": "100000",
        "heroCollection": {"heroes": {}}, "ancients": {"ancients": {}},
        "outsiders": {"outsiders": {}}, "numWorldResets": 6,
        "numberOfTranscensions": 1, "totalPlayTime": 1000,
    }


def old_tracker_write(history, data, observed):
    # An already running version can still insert records using its original schema.
    fields = ("currentZoneHeight", "heroSouls", "ancientSouls", "ancientSoulsTotal",
              "rubies", "gold", "primalSouls", "zone_record", "pending", "power",
              "ascensions", "transcensions", "heroes", "ancients", "outsiders")
    state = read_state(data)
    legacy = {field: state[field] for field in fields}
    with closing(sqlite3.connect(history.path)) as db, db:
        db.execute("INSERT INTO snapshots(observed,state) VALUES (?,?)",
                   (observed, json.dumps(legacy)))


def test_old_tracker_writes_before_and_after_current_reader(tmp_path, save):
    history = History(tmp_path / "history.sqlite")
    old_tracker_write(history, save, 100)
    history.ingest(save, 100)
    old_tracker_write(history, save, 100)
    history.ingest(save, 100)
    assert history.read()[0] == [(100, read_state(save))]
    with closing(sqlite3.connect(history.path)) as db:
        # All historical raw rows remain. The final forced read added no copy.
        assert db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 3


def test_preserve_changes_within_same_second(tmp_path, save):
    history = History(tmp_path / "history.sqlite")
    progressed = {**save, "rubies": 1}
    played_longer = {**progressed, "totalPlayTime": 1001}
    for item in (save, progressed, played_longer, save):
        history.ingest(item, 100)
        old_tracker_write(history, item, 100)
    assert history.read()[0] == [(100, read_state(item))
                                 for item in (save, progressed, played_longer, save)]


def test_late_legacy_row_does_not_replace_newer_observation(tmp_path, save):
    history = History(tmp_path / "history.sqlite")
    updated = {**save, "highestFinishedZone": 227, "currentZoneHeight": 228}
    history.ingest(save, 100)
    history.ingest(updated, 130)
    old_tracker_write(history, save, 100)
    snapshots, _ = history.read()
    assert snapshots == [(100, read_state(save)), (130, read_state(updated))]


def test_restored_file_only_shows_its_saves_and_completed_events(tmp_path, save):
    history = History(tmp_path / "history.sqlite")
    history.ingest(save, 100)
    history.ingest({**save, "rubies": 25}, 200)
    with closing(sqlite3.connect(history.path)) as db, db:
        db.executemany("INSERT INTO events VALUES(?,?,?,?,?,?,?)", [
            ("ascension", 0, 0, 50000, 100997, 123, "999.999999999995"),
            ("ascension", 0, 1, 101001, 175000, 154, "99"),
        ])
    snapshots, events = history.read(through=100)
    assert snapshots == [(100, read_state(save))]
    assert [(e["run"], e["souls"]) for e in events] == [(0, "1000")]
    assert len(history.read()[1]) == 2


def test_numeric_spelling_in_old_and_new_saves_preserves_one_window(tmp_path, save):
    from clicker_heroes_tracker.decisions import observe_run

    history = History(tmp_path / "history.sqlite")
    save.update(ancientSouls="0", ancientSoulsTotal="42")
    save["outsiders"] = {"outsiders": {"2": {"level": "3"}}}
    save["ancients"] = {"ancients": {"5": {"level": "50"}}}
    current = read_state(save)
    with closing(sqlite3.connect(history.path)) as db, db:
        for index in range(6):
            state = {**current, "play_seconds": current["play_seconds"] + 60 * index}
            legacy = {**state, "ancientSouls": "0.0", "ancientSoulsTotal": "42e0",
                      "ancients": {"5": {"level": 50.0}}, "outsiders": {"2": {"level": "3.000"}}}
            del legacy["cycle_zone_record"]
            for version in (legacy, state, legacy) if index % 2 == 0 else (state, legacy, state):
                db.execute("INSERT INTO snapshots(observed,state) VALUES(?,?)",
                           (100 + 60 * index, json.dumps(version)))
    snapshots, _ = history.read()
    assert len(snapshots) == 6
    assert all(s["cycle_zone_record"] == current["cycle_zone_record"] for _, s in snapshots)
    assert observe_run(snapshots[-1][1], snapshots).complete

    # A reread at a later timestamp must not insert a formatting-only change.
    original_rows = 18
    save.update(ancientSouls="0.00", ancientSoulsTotal="4.200e1", totalPlayTime="1300.0")
    save["outsiders"]["outsiders"]["2"]["level"] = "3e0"
    history.ingest(save, 500)
    with closing(sqlite3.connect(history.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == original_rows


def test_numeric_dedup_is_lossless_for_long_mantissas(tmp_path, save):
    history = History(tmp_path / "history.sqlite")
    prefix = "1.123456789012345678901234567890123456"
    history.ingest({**save, "gold": prefix + "1e54321"}, 100)
    history.ingest({**save, "gold": prefix + "100e54321"}, 100)
    history.ingest({**save, "gold": prefix + "2e54321"}, 100)
    ss, _ = history.read()
    assert [s["gold"] for _, s in ss] == [prefix + "1E+54321", prefix + "2E+54321"]


def test_rereading_old_relic_counts_enriches_only_the_same_save(save):
    state = read_state(save)
    counts = {"capacity": 4, "equipped": 1, "bag": 0, "idle_bonuses": []}
    old = dict(state, relic_inventory=counts)
    detailed = dict(state, relic_inventory={**counts, "pieces": [{"slot": 1, "bonuses": {"3": "1"}}]})
    upgraded = dict(state, relic_inventory={**counts, "pieces": [{"slot": 1, "bonuses": {"3": "2"}}]})
    rows = [(100, json.dumps(s)) for s in (old, detailed, old, upgraded)]
    assert History._snapshots(rows) == [(100, detailed), (100, upgraded)]
