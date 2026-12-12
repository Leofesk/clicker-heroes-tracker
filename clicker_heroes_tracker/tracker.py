import hashlib
import json
import logging
import os
import sqlite3
import threading
from contextlib import closing
from decimal import MAX_EMAX, MIN_EMIN, ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation, localcontext
from functools import lru_cache
from pathlib import Path

from .decoder import LIMIT, decode
from .math_game import power
from .relics import relic_inventory

D = Decimal
log = logging.getLogger(__name__)
BALANCES = ("currentZoneHeight", "heroSouls", "ancientSouls", "ancientSoulsTotal",
            "rubies", "gold", "primalSouls")


def _steam_root():
    steam = Path(os.getenv("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Steam"
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
    except (ImportError, OSError):
        pass
    return steam


def sources():
    override = os.getenv("CH_SAVE")
    if override:
        return [Path(override).expanduser()]
    local = Path.home() / "AppData/LocalLow/Playsaurus/Clicker Heroes/playerSaveData.txt"
    steam = _steam_root()
    candidates = [local, *steam.glob("userdata/*/363970/remote/playerSaveData.txt"),
                  *steam.glob("userdata/*/363970/remote/clickerHeroSave.txt")]
    return [p for p in candidates if p.is_file()]


def _nonnegative(value):
    try:
        number = D(str(value)) if isinstance(value, float) else D(value)
    except (TypeError, ValueError, InvalidOperation):
        return None
    return number if number.is_finite() and number >= 0 else None


def _whole_or_none(value):
    number = _nonnegative(value)
    return int(number) if number is not None else None


@lru_cache(maxsize=4096)
def _amount_text(value):
    amount = _nonnegative(value)
    if amount is None:
        raise ValueError("Некорректное числовое поле сохранения")
    if not amount:
        return "0"
    # No Decimal.normalize(): its context would round a 29+ digit coefficient.
    if -6 <= amount.adjusted() <= 20:
        digits, exponent = format(amount, "f"), ""
    else:
        digits, exponent = format(amount, "E").split("E")
        exponent = "E" + exponent
    if "." in digits:
        digits = digits.rstrip("0").rstrip(".")
    return digits + exponent


def _ancient_souls(hero_souls):
    if hero_souls <= 1:
        return 0
    # floor(5 log10(x)) is the base-ten exponent of x**5. Raising just the
    # significand keeps exact powers of ten and their neighbours distinguishable.
    digits = hero_souls.as_tuple().digits
    mantissa = D((0, digits, 1 - len(digits)))
    with localcontext(prec=5 * len(digits)):
        return 5 * hero_souls.adjusted() + (mantissa ** 5).adjusted()


def _soul_sum(*amounts):
    # Preserve every input significand and leave guard digits for sums of
    # widely separated magnitudes without expanding e.g. 1e100000 into digits.
    precision = max(len(x.as_tuple().digits) for x in amounts) + 20
    with localcontext(prec=max(50, precision), rounding=ROUND_FLOOR, Emax=MAX_EMAX, Emin=MIN_EMIN):
        return sum(amounts, D(0))


def _souls_to_next_reward(total, next_total_as):
    exponent, remainder = divmod(next_total_as, 5)
    if exponent > MAX_EMAX:
        return None
    # 10**(n/5) only has five possible significands. Keep enough precision
    # for subtraction near a boundary and round the remaining price UP to a HS.
    with localcontext(prec=max(50, len(total.as_tuple().digits) + 20), Emax=MAX_EMAX, Emin=MIN_EMIN):
        threshold = (D(10) ** (D(remainder) / 5)).scaleb(exponent)
        return _amount_text((threshold - total).to_integral_value(rounding=ROUND_CEILING))


def _can_ascend(data, heroes, gold):
    if D(heroes.get("20", {}).get("level", 0)) < 150:
        return False
    upgrades = data.get("upgrades")
    if not isinstance(upgrades, dict):
        # Older exports lack purchased flags. Preserve the conservative estimate.
        return gold >= D("2.244e19")
    # IDs and fixed prices from build 6144. Walk backwards from ASCENSION
    # and stop at the first already purchased prerequisite.
    cost = D("1.92e19")
    for upgrade_id, price in (("83", "2.4e18"), ("82", "6e17"), ("76", "2.56e17"),
                              ("75", "3.2e16"), ("74", "8e15"), ("73", "3.2e15")):
        if upgrades.get(upgrade_id) is True:
            break
        if upgrade_id == "76" and D(heroes.get("18", {}).get("level", 0)) < 75:
            return None if gold >= cost else False
        cost += D(price)
    return gold >= cost


def _transcension_rewards(data, pending):
    sacrificed = _nonnegative(data.get("heroSoulsSacrificed"))
    previous = _nonnegative(data.get("ancientSoulsTotal"))
    rewards = {"sacrificed_hs": _amount_text(sacrificed) if sacrificed is not None else None,
               "as_banked": None, "as_now": None, "as_next_hs": None, "as_gain_runs": 0}
    if sacrificed is None or previous is None or previous != previous.to_integral_value():
        return rewards
    previous = int(previous)

    def payout(earned):
        return max(0, _ancient_souls(_soul_sum(sacrificed, earned)) - previous)

    # The archive stores cumulative HS at the start/end of each ascension.
    # It can omit older runs. Only count completed, documented gains.
    stats = data.get("stats", {})
    cycle_id = int(data["numberOfTranscensions"])
    cycle = stats.get("currentTranscension", {})
    if cycle.get("id") != cycle_id:
        cycle = stats.get("transcensions", {}).get(str(cycle_id), {})
    current_run = stats.get("currentAscension", {})
    if (current_run.get("transcensionId") == cycle_id and current_run.get("id") is not None
            and current_run["id"] == data.get("numAscensionsThisTranscension")):
        start = _nonnegative(current_run.get("heroSoulsStart"))
        if start is not None:
            rewards["as_at_run_start"] = payout(start)
    for run in cycle.get("ascensions", {}).values():
        if run.get("transcensionId", cycle_id) != cycle_id or run.get("endTime", 0) <= run.get("startTime", 0):
            continue
        start = _nonnegative(run.get("heroSoulsStart"))
        end = _nonnegative(run.get("heroSoulsEnd"))
        if start is not None and end is not None and payout(end) > payout(start):
            rewards["as_gain_runs"] += 1

    # Same held + invested estimate as the open Ancients Calculator. Since
    # 1.0e10 transcendence performs an ascension and includes pending HS.
    held = _nonnegative(data.get("heroSouls"))
    if held is not None:
        # Steam's GetTotalHeroSoulsSpent includes rerolls once, alongside the
        # investments recorded per ancient. Older saves can omit the counter.
        rerolls = _nonnegative(data["ancients"].get("rerollSoulsSpent", 0))
        if rerolls is None:
            return rewards
        holdings = [sacrificed, held, rerolls]
        for ancient in data["ancients"]["ancients"].values():
            spent = _nonnegative(ancient.get("spentHeroSouls"))
            if spent is None:
                return rewards
            holdings.append(spent)
        banked_total = _soul_sum(*holdings)
        rewards["as_banked"] = max(0, _ancient_souls(banked_total) - previous)
        if pending is not None:
            total = _soul_sum(*holdings, pending)
            rewards["as_total_hs"] = _amount_text(total)
            reward = max(0, _ancient_souls(total) - previous)
            rewards["as_now"] = reward
            rewards["as_next_hs"] = _souls_to_next_reward(total, previous + reward + 1)
    return rewards


def _unopened_gilds(data):
    record = _nonnegative(data.get("highestFinishedZonePersist"))
    claimed = _nonnegative(data.get("epicHeroReceivedUpTo"))
    if record is None or claimed is None or record != int(record) or claimed != int(claimed):
        return None
    # The first award is at 100. Some saves start the counter below 90.
    last = max(90, int(claimed))
    if last % 10 or last > max(90, int(record)):
        return None
    return max(0, int(record) // 10 - last // 10)


def read_state(data):
    def collection(outer, inner, *fields):
        return {str(int(key)): {f: _amount_text(entry.get(f, 0)) for f in fields}
                for key, entry in data[outer][inner].items()}

    heroes = collection("heroCollection", "heroes", "level", "epicLevel")
    for key, entry in data["heroCollection"]["heroes"].items():
        personal = _nonnegative(entry.get("upgradeDamageMultiplier"))
        if personal and personal >= 1:
            heroes[str(int(key))]["upgradeDamageMultiplier"] = _amount_text(personal)
    total_levels = sum((D(hero["level"]) for hero in heroes.values()), D(0))
    level_reward = (total_levels / 2000).to_integral_value(rounding="ROUND_FLOOR")
    # highestFinishedZone resets on ascension; highestFinishedZonePersist does not.
    run_zone = _whole_or_none(data.get("highestFinishedZone"))
    stats = data.get("stats", {}).get("currentAscension", {})
    started = _whole_or_none(stats.get("startTime")) or _whole_or_none(data.get("startTimestamp"))
    state = {key: _amount_text(data.get(key, 0)) for key in BALANCES}
    state.update(
        zone_record=max(int(data.get(k, 0)) for k in (
            "highestFinishedZone", "highestFinishedZonePersist", "transcendentHighestFinishedZone",
            "pretranscendentHighestFinishedZone")),
        pending=_amount_text(_soul_sum(D(state["primalSouls"]), level_reward)),
        power=_amount_text(power(D(state["ancientSoulsTotal"])) * 100 if data.get("transcendent") else 0),
        ascensions=int(data["numWorldResets"]),
        transcensions=int(data["numberOfTranscensions"]),
        heroes=heroes, ancients=collection("ancients", "ancients", "level"),
        outsiders=collection("outsiders", "outsiders", "level"),
        relic_inventory=relic_inventory(data),
        run_zone=run_zone,
        cycle_zone_record=_whole_or_none(data.get("highestFinishedZonePersist")),
        run_started_ms=started,
        run_number=_whole_or_none(data.get("numAscensionsThisTranscension")),
        play_seconds=_whole_or_none(data.get("totalPlayTime")),
    )
    unopened = _unopened_gilds(data)
    if unopened is not None:
        state["unopened_gilds"] = unopened
    state["can_ascend"] = _can_ascend(data, heroes, D(state["gold"]))
    state["can_transcend"] = state["transcensions"] > 0 or state["zone_record"] >= 300
    pending_known = "primalSouls" in data and all("level" in h for h in data["heroCollection"]["heroes"].values())
    state.update(_transcension_rewards(data, D(state["pending"]) if pending_known else None))
    return state


def game_events(data):
    stats = data.get("stats", {})
    records = list(stats.get("transcensions", {}).values())
    if stats.get("currentTranscension"):
        records.append(stats["currentTranscension"])
    for trans in records:
        tid = int(trans["id"])
        for run in trans.get("ascensions", {}).values():
            if int(run.get("endTime", 0)) > int(run.get("startTime", 0)):
                yield ("ascension", tid, int(run["id"]), int(run["startTime"]),
                       int(run["endTime"]), int(run["highestZoneEver"]),
                       str((D(run["heroSoulsEnd"]) - D(run["heroSoulsStart"])).to_integral_value()))
        if tid < int(data["numberOfTranscensions"]) and int(trans["endTime"]) > int(trans["startTime"]):
            yield ("transcension", tid, -1, int(trans["startTime"]), int(trans["endTime"]),
                   int(trans["highestZoneEver"]), str(D(trans["heroSoulsGained"]).to_integral_value()))


def _contains_snapshot(full, other):
    """A reread can add fields to an older snapshot, including relic details."""
    for key, value in other.items():
        if key not in full:
            return False
        if full[key] == value:
            continue
        if (key == "heroes" and value.keys() == full[key].keys()
                and all(all(full[key][hero].get(field) == amount for field, amount in entry.items())
                        for hero, entry in value.items())):
            continue
        if (key == "relic_inventory" and isinstance(value, dict) and "pieces" not in value
                and isinstance(full[key], dict) and "pieces" in full[key]
                and all(field in full[key] and full[key][field] == v for field, v in value.items())):
            continue
        return False
    return True


class History:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS snapshots (
                    id INTEGER PRIMARY KEY, observed INTEGER, state TEXT
                );
                CREATE INDEX IF NOT EXISTS snapshots_by_time ON snapshots(observed);
                CREATE TABLE IF NOT EXISTS events (
                    kind TEXT, cycle INTEGER, run INTEGER, started INTEGER,
                    ended INTEGER, zone INTEGER, souls TEXT,
                    PRIMARY KEY(kind, cycle, run, started)
                );
            """)

    @staticmethod
    def _snapshots(rows):
        """Coalesce consecutive compatible representations of one save at one timestamp."""
        snapshots = []
        for stamp, payload in rows:
            # Legacy collectors wrote 3, "3", "3.0" and exponents for the
            # same balance/level. Normalize on read as well as at ingestion:
            # the pace rules also compare collection levels between timestamps.
            state = json.loads(payload, parse_float=Decimal)
            for key in (*BALANCES, "pending", "power", "sacrificed_hs", "as_next_hs", "as_total_hs"):
                if state.get(key) is not None:
                    state[key] = _amount_text(state[key])
            for table in ("heroes", "ancients", "outsiders"):
                for entry in state.get(table, {}).values():
                    for field in ("level", "epicLevel", "upgradeDamageMultiplier"):
                        if field in entry:
                            entry[field] = _amount_text(entry[field])
            for key, value in state.items():
                if isinstance(value, Decimal) and value == value.to_integral_value():
                    state[key] = int(value)
            if snapshots and snapshots[-1][1] == state:
                continue
            if snapshots and snapshots[-1][0] == stamp:
                previous = snapshots[-1][1]
                if _contains_snapshot(state, previous):
                    snapshots[-1] = (stamp, state)
                    continue
                if _contains_snapshot(previous, state):
                    continue
            snapshots.append((stamp, state))
        return snapshots

    def ingest(self, data, observed):
        state = read_state(data)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = self._snapshots(db.execute("""
                SELECT observed, state FROM snapshots
                WHERE observed = (SELECT MAX(observed) FROM snapshots WHERE observed <= ?)
                ORDER BY id
            """, (observed,)))
            if not previous or previous[-1][1] != state:
                payload = json.dumps(state, sort_keys=True, separators=(",", ":"))
                db.execute("INSERT INTO snapshots(observed,state) VALUES (?,?)", (observed, payload))
            db.executemany("INSERT OR REPLACE INTO events VALUES (?,?,?,?,?,?,?)", game_events(data))

    def read(self, *, through=None):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")  # Both queries must see the same Watchdog transaction.
            snapshot_filter = "" if through is None else " WHERE observed <= ?"
            event_filter = "" if through is None else " WHERE ended < ?"
            snapshots = self._snapshots(db.execute(
                "SELECT observed,state FROM snapshots" + snapshot_filter + " ORDER BY observed,id",
                () if through is None else (through,)))
            events = [dict(row) for row in db.execute(
                "SELECT * FROM events" + event_filter + " ORDER BY ended,kind",
                () if through is None else ((through + 1) * 1000,))]
            # Historical rows may predate normalization of fractional save noise.
            for event in events:
                event["souls"] = str(D(event["souls"]).to_integral_value())
        return snapshots, events


SAVE_ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, sqlite3.Error)


def _legacy_history_matches(database, source):
    """Old databases have no source key. Require evidence before attaching one."""
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("SELECT observed,state FROM snapshots ORDER BY observed DESC,id DESC LIMIT 1").fetchone()
        if row is None:
            return True
        with source.open("rb") as stream:
            data = decode(stream.read(LIMIT + 1))
        current = read_state(data)
        _, last = History._snapshots([row])[0]
        if (last.get("run_started_ms") and current.get("run_started_ms") == last["run_started_ms"]
                and last["transcensions"] == current["transcensions"]):
            return True
        for kind, cycle, run, start, end, _, _ in game_events(data):
            if kind == "ascension" and cycle == last["transcensions"] and start == last.get("run_started_ms"):
                return True
            if db.execute("SELECT 1 FROM events WHERE kind=? AND cycle=? AND run=? AND started=? AND ended=?",
                          (kind, cycle, run, start, end)).fetchone():
                return True
        # Earliest versions stored neither the start time nor an archive for a first run.
        return _contains_snapshot(current, last) and int(source.stat().st_mtime) == row[0]


def history_path_for_source(directory, source):
    """Select one local history per save file without recording the original path."""
    path = source.resolve()
    identity = "path/" + os.path.normcase(str(path))
    for prefix, root in (("steam", _steam_root()), ("home", Path.home())):
        root = root.resolve()
        if path.is_relative_to(root):
            identity = prefix + "/" + os.path.normcase(str(path.relative_to(root)))
            break
    key = hashlib.sha256(os.fsencode(identity)).hexdigest()
    primary = directory / "history.sqlite"
    with closing(sqlite3.connect(directory / "sources.sqlite")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS sources "
                   "(id INTEGER PRIMARY KEY, source_key TEXT NOT NULL UNIQUE, primary_slot INTEGER UNIQUE)")
        saved = db.execute("SELECT id,primary_slot FROM sources WHERE source_key=?", (key,)).fetchone()
        if saved is None:
            free = db.execute("SELECT 1 FROM sources WHERE primary_slot=1").fetchone() is None
            use_primary = free and (not primary.exists() or _legacy_history_matches(primary, path))
            index = db.execute("SELECT COALESCE(MAX(id),0) + 1 FROM sources").fetchone()[0]
            # A partial backup can contain secondary files without their index.
            while not use_primary and (directory / f"history-{index}.sqlite").exists():
                index += 1
            db.execute("INSERT INTO sources (id,source_key,primary_slot) VALUES (?,?,?)",
                       (index, key, 1 if use_primary else None))
        else:
            index, use_primary = saved
    return primary if use_primary else directory / f"history-{index}.sqlite"


class SaveReader:
    def __init__(self, path, history):
        self.path = path
        self.history = history
        self._lock = threading.Lock()
        self._signature = None

    @property
    def signature(self):
        """File timestamp (ns) and size of the most recently ingested save."""
        with self._lock:
            return self._signature

    def refresh(self, *, force=False):
        """Check the file and return the modification time of the last valid read."""
        with self._lock:
            stat = self.path.stat()
            signature = stat.st_mtime_ns, stat.st_size
            if not force and self._signature == signature:
                return stat.st_mtime
            with self.path.open("rb") as file:
                stat = os.fstat(file.fileno())
                data = decode(file.read(LIMIT + 1))
            self.history.ingest(data, int(stat.st_mtime))
            self._signature = stat.st_mtime_ns, stat.st_size
            return stat.st_mtime


def monitor(reader):
    from watchdog.events import FileSystemEventHandler
    from watchdog.observers import Observer

    changed = threading.Event()

    class Handler(FileSystemEventHandler):
        def on_any_event(self, event):
            if not event.is_directory and event.event_type in {"created", "modified", "moved", "deleted"}:
                if any(Path(p) == reader.path for p in (event.src_path, event.dest_path) if p):
                    changed.set()

    class SaveObserver(Observer):
        def stop(self):
            super().stop()
            changed.set()  # Wake the poller even if no more saves arrive.

        def close(self):
            self.stop()
            self.join()
            worker.join()

    def collect():
        while observer.should_keep_running():
            try:
                reader.refresh()
            except SAVE_ERRORS as error:
                log.warning("Ошибка чтения сохранения (%s)", type(error).__name__)
            changed.wait(3)
            changed.clear()

    observer = SaveObserver()
    if reader.path.parent.is_dir():
        observer.schedule(Handler(), str(reader.path.parent))
    worker = threading.Thread(target=collect, name="ClickerHeroesSaveReader", daemon=True)
    observer.start()
    worker.start()
    return observer
