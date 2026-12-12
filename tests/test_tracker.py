import base64
import json
import os
import sys
import threading
import zlib
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

import pytest

from clicker_heroes_tracker.decoder import decode
from clicker_heroes_tracker.math_game import idle_plan, outsider_cost, outsider_plan, power
from clicker_heroes_tracker.reports import game_report
from clicker_heroes_tracker.tracker import History, SaveReader, history_path_for_source, monitor, read_state, sources


def test_deflate():
    data = b'{"heroSouls":1.23e1200}'
    raw = b"7e8bb5a89f2842ac4af01b3b7e228592" + base64.b64encode(zlib.compress(data, wbits=-15))
    assert decode(raw)["heroSouls"] == D("1.23e1200")
    with pytest.raises(ValueError):
        decode(raw[:-8])


def test_zlib_export_and_plain_json_preserve_huge_values():
    data = b'{"gold":7.81e16400}'
    raw = b"7a990d405d2c6fb93aa8fbb0ec1a3b23" + base64.urlsafe_b64encode(zlib.compress(data)).rstrip(b"=")
    assert decode(raw) == decode(b"\xef\xbb\xbf" + data) == {"gold": D("7.81e16400")}
    with pytest.raises(ValueError):
        decode(raw[:32] + base64.b64encode(zlib.compress(data) + b"trailing"))


def test_generated_steam_save_from_discovery_to_history(local_reader, monkeypatch):
    path, example, history, reader = local_reader
    monkeypatch.setenv("CH_SAVE", str(path))
    assert sources() == [path]
    run = dict(id=0, startTime=1000, endTime=2000, highestZoneEver=48,
               heroSoulsStart=3, heroSoulsEnd=12)
    cycle = {"id": 0, "ascensions": {"0": run}}
    example.update(primalSouls="211", highestFinishedZone=87,
                   heroCollection={"heroes": {"2": {"level": 1728}, "6": {"level": 320}}},
                   stats={"transcensions": {"0": cycle}, "currentTranscension": cycle})
    marker = "discard-this-private-field"
    example.update(account={"email": marker, "sessionToken": marker}, playerName=marker,
                   items={"equipmentSlots": 4, "slots": {"1": 10}, "items": {
                       "10": {"uid": 10, "name": marker, "imageId": 1, "bonusType1": 1, "bonus1Level": 8}}})
    body = json.dumps(example).encode("utf-8")
    steam_save = b"7e8bb5a89f2842ac4af01b3b7e228592" + base64.b64encode(zlib.compress(body, wbits=-15))
    path.write_bytes(steam_save)
    data = decode(sources()[0].read_bytes())
    state = read_state(data)
    assert (state["pending"], state["zone_record"]) == ("212", 87)
    reader.refresh(force=True)
    reader.refresh(force=True)
    assert path.read_bytes() == steam_save
    snapshots, events = history.read()
    assert len(snapshots) == 1 and snapshots[0][1] == state
    assert marker not in json.dumps([snapshots, events, game_report(snapshots, events)])
    assert [(e["kind"], e["zone"], e["souls"]) for e in events] == [("ascension", 48, "9")]
    exported = b"7a990d405d2c6fb93aa8fbb0ec1a3b23" + base64.b64encode(zlib.compress(body))
    assert read_state(decode(exported)) == state


def test_hero_personal_multiplier_is_optional_and_enriches_legacy_snapshot(local_reader):
    _, example, history, _ = local_reader
    raw_hero = {"level": 200, "epicLevel": 4}
    example["heroCollection"] = {"heroes": {"28": raw_hero}}
    history.ingest(example, 1000)
    raw_hero.update(upgradeDamageMultiplier="2.00e1", damageMultiplier="123456789", customName="private")
    history.ingest(example, 1000)
    snapshots, _ = history.read()
    assert len(snapshots) == 1
    assert snapshots[0][1]["heroes"]["28"] == {"level": "200", "epicLevel": "4", "upgradeDamageMultiplier": "20"}
    raw_hero["upgradeDamageMultiplier"] = "invalid"
    assert "upgradeDamageMultiplier" not in read_state(example)["heroes"]["28"]


def test_discovery_searches_only_supported_game_paths(tmp_path, monkeypatch):
    home = tmp_path / "home"
    programs = tmp_path / "applications"
    remote = programs / "Steam" / "userdata" / "123" / "363970" / "remote"
    local = home / "AppData" / "LocalLow" / "Playsaurus" / "Clicker Heroes" / "playerSaveData.txt"
    for path in (remote / "playerSaveData.txt", remote / "clickerHeroSave.txt", local,
                 programs / "Steam" / "userdata" / "123" / "456" / "remote" / "playerSaveData.txt"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    def no_registry(*args):
        raise OSError("Simulated missing Steam registry key")

    monkeypatch.setitem(sys.modules, "winreg", SimpleNamespace(HKEY_CURRENT_USER=0, OpenKey=no_registry))
    monkeypatch.delenv("CH_SAVE", raising=False)
    monkeypatch.setenv("ProgramFiles(x86)", str(programs))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    assert set(sources()) == {local, remote / "playerSaveData.txt", remote / "clickerHeroSave.txt"}


@pytest.mark.parametrize(("souls", "zone", "levels"), [
    (40, 1200, [0, 1, 8, 5, 5, 1, 0, 0, 0]),
    (100, 5000, [0, 2, 11, 9, 7, 4, 0, 0, 2]),
    (1000, 50000, [0, 21, 78, 28, 20, 11, 3, 0, 2]),
])
def test_outsider_reference(souls, zone, levels):
    result = outsider_plan(souls, zone)
    assert list(result.values()) == levels
    assert sum(outsider_cost(level, kind) for kind, level in result.items()) == souls


def test_power_and_idle():
    assert power(D(64)).quantize(D(".00000001")) == D(".02437388")
    targets, cost, reserve = idle_plan({5: "1", 16: "1"}, D(24), D(0), D(0), 100)
    assert targets == {5: D(4), 16: D(16)}
    assert (cost, reserve) == (D(24), 0)


def test_idle_large_budget():
    budget = D("1e1500")
    targets, spent, reserve = idle_plan({5: "1", 4: "1"}, budget, D(0), D(0), 100)
    assert targets[5] > D("1e749")
    assert spent > 0 and reserve > 0
    assert spent + reserve <= budget


@pytest.fixture
def local_reader(tmp_path):
    path = tmp_path / "playerSaveData.txt"
    data = {
        "currentZoneHeight": 20,
        "heroCollection": {"heroes": {}},
        "ancients": {"ancients": {}},
        "outsiders": {"outsiders": {}},
        "numWorldResets": 1,
        "numberOfTranscensions": 0,
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    history = History(tmp_path / "history.sqlite")
    return path, data, history, SaveReader(path, history)


@pytest.mark.parametrize(("record", "claimed", "expected"), [
    (99, 0, 0), (100, 0, 1), (109, 100, 0), (110, 100, 1),
    (342, 310, 3), (342, 340, 0), (342, None, None),
    (342, 350, None), (342, 311, None), (None, 90, None),
])
def test_unopened_gilds_use_cycle_record_and_claimed_milestones(local_reader, record, claimed, expected):
    _, data, history, _ = local_reader
    data.update(highestFinishedZonePersist=record, epicHeroReceivedUpTo=claimed,
                highestFinishedZone=20, extraGildsAwarded=18, purchasedGilds=18)
    if record is None:
        del data["highestFinishedZonePersist"]
    history.ingest(data, 1000)
    snapshots, _ = history.read()
    assert snapshots[-1][1].get("unopened_gilds") == expected


def test_manual_refresh_with_unchanged_file_metadata(local_reader):
    path, data, history, reader = local_reader
    reader.refresh()
    original = path.stat()
    data["currentZoneHeight"] = 21
    path.write_text(json.dumps(data), encoding="utf-8")
    os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
    reader.refresh()
    assert history.read()[0][-1][1]["currentZoneHeight"] == "20"

    reader.refresh(force=True)
    reader.refresh(force=True)
    snapshots, _ = history.read()
    assert [state["currentZoneHeight"] for _, state in snapshots] == ["20", "21"]


def test_two_sources_are_isolated_on_concurrent_first_launch(tmp_path):
    sources = [tmp_path / leaf / "playerSaveData.txt" for leaf in ("sample-one", "sample-two")]
    barrier = threading.Barrier(2)

    def claim(source):
        barrier.wait(timeout=5)
        return history_path_for_source(tmp_path, source)

    with ThreadPoolExecutor(max_workers=2) as workers:
        paths = list(workers.map(claim, sources))
    assert paths[0] != paths[1] and tmp_path / "history.sqlite" in paths
    for source, database in zip(sources, paths):
        assert history_path_for_source(tmp_path, source) == database
        assert source.parent.name.encode() not in (tmp_path / "sources.sqlite").read_bytes()


def test_user_profile_move_reuses_the_same_source_key(tmp_path, monkeypatch):
    suffix = Path("AppData/LocalLow/Playsaurus/Clicker Heroes/playerSaveData.txt")
    for directory in ("sample-profile", "different-profile-location"):
        home = tmp_path / directory
        monkeypatch.setattr(Path, "home", staticmethod(lambda path=home: path))
        assert history_path_for_source(tmp_path, home / suffix) == tmp_path / "history.sqlite"


def test_legacy_history_is_claimed_only_by_its_matching_run(local_reader):
    path, data, history, reader = local_reader
    data.update(startTimestamp=235000)
    path.write_text(json.dumps(data), encoding="utf-8")
    reader.refresh()
    # An unrelated source opens the tracker first and must not see the old journal.
    other = path.with_name("unrelated.txt")
    other.write_text(json.dumps(dict(data, startTimestamp=760000)), encoding="utf-8")
    directory = history.path.parent
    # A partial backup can contain a secondary history but no source index.
    orphan = History(directory / "history-1.sqlite")
    orphan.ingest(data, 500)
    separate = History(history_path_for_source(directory, other))
    assert separate.path != orphan.path and separate.read() == ([], [])
    SaveReader(other, separate).refresh()
    # The original save progressed while the tracker was closed.
    path.write_text(json.dumps(dict(data, currentZoneHeight=26)), encoding="utf-8")
    assert history_path_for_source(directory, path) == history.path
    reader.refresh(force=True)
    assert [s["currentZoneHeight"] for _, s in history.read()[0]] == ["20", "26"]
    assert len(separate.read()[0]) == 1 and history_path_for_source(directory, other) == separate.path


def test_incomplete_save_does_not_claim_a_legacy_database(local_reader):
    path, data, history, reader = local_reader
    data.update(startTimestamp=235000)
    path.write_text(json.dumps(data), encoding="utf-8")
    reader.refresh()
    path.write_bytes(b"{")
    with pytest.raises(ValueError):
        history_path_for_source(history.path.parent, path)
    path.write_text(json.dumps(data), encoding="utf-8")
    assert history_path_for_source(history.path.parent, path) == history.path


def test_manual_refresh_recovers_after_incomplete_or_missing_save(local_reader):
    path, data, history, reader = local_reader
    reader.refresh(force=True)
    previous = history.read()
    path.write_bytes(b'{"currentZoneHeight":')
    with pytest.raises(ValueError):
        reader.refresh(force=True)
    assert history.read() == previous

    path.unlink()
    with pytest.raises(FileNotFoundError):
        reader.refresh(force=True)
    assert history.read() == previous

    data["currentZoneHeight"] = 22
    path.write_text(json.dumps(data), encoding="utf-8")
    reader.refresh(force=True)
    assert history.read()[0][-1][1]["currentZoneHeight"] == "22"


@pytest.mark.parametrize("value", ["NaN", "-Infinity", "-1"])
def test_invalid_metric_keeps_the_previous_snapshot(local_reader, value):
    path, data, history, reader = local_reader
    reader.refresh()
    previous = history.read()
    path.write_text(json.dumps({**data, "rubies": value}), encoding="utf-8")
    with pytest.raises(ValueError):
        reader.refresh(force=True)
    assert history.read() == previous


def test_background_reader_handles_replacement_and_closes(local_reader, monkeypatch):
    path, data, history, reader = local_reader
    recorded = threading.Event()
    workers = set()
    original = reader.refresh

    def refresh():
        workers.add(threading.current_thread())
        original()
        recorded.set()

    monkeypatch.setattr(reader, "refresh", refresh)
    observer = monitor(reader)
    try:
        assert recorded.wait(7)
        recorded.clear()
        replacement = path.with_suffix(".tmp")
        replacement.write_text(json.dumps({**data, "currentZoneHeight": 987}), encoding="utf-8")
        os.replace(replacement, path)
        # Multiple file events can refer to the preceding version.
        for _ in range(5):
            assert recorded.wait(7)
            recorded.clear()
            if history.read()[0][-1][1]["currentZoneHeight"] == "987":
                break
        assert [s["currentZoneHeight"] for _, s in history.read()[0]] == ["20", "987"]
    finally:
        observer.close()
    assert not observer.is_alive() and workers and all(not w.is_alive() for w in workers)
