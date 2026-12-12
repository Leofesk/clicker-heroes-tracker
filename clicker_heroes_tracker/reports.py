"""Analytics rows and a compact export of gameplay fields."""
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime
from decimal import MAX_EMAX, MIN_EMIN, Decimal as D, localcontext
from operator import itemgetter
from zoneinfo import ZoneInfo

from .math_game import ANCIENTS, GAME_DATA
from .relic_plan import plan_relics

LABELS = {"ascension": "Вознесение", "transcension": "Преодоление"}
MOSCOW = ZoneInfo("Europe/Moscow")


@dataclass(frozen=True)
class SameZoneComparison:
    zone: int
    previous_souls: D
    current_souls: D
    previous_elapsed_s: int
    current_elapsed_s: int

    @property
    def change_percent(self):
        if not self.previous_souls:
            return None
        with localcontext(Emax=MAX_EMAX, Emin=MIN_EMIN):
            return (self.current_souls - self.previous_souls) / self.previous_souls * 100


@dataclass(frozen=True)
class RunComparison:
    run_number: int
    previous_number: int
    previous_zone: int | None
    current_zone: int | None
    previous_souls: D
    return_state: str
    earliest_s: int | None
    latest_s: int | None
    same_zone: SameZoneComparison | None = None

    @property
    def zones_left(self):
        if self.current_zone is not None and self.previous_zone is not None:
            return max(0, self.previous_zone - self.current_zone)
        return None


def _return_bounds(snapshots, current, goal):
    """Bracket the first recorded crossing on the current save branch."""
    frontier = current.get("run_zone")
    if not goal or frontier is None:
        return "unknown", None, None
    if frontier < goal:
        return "pending", None, None
    started = current.get("run_started_ms")
    if not started:
        return "unknown", None, None

    crossed = None
    later_frontier, later_play = frontier, current.get("play_seconds")
    for stamp, old in reversed(snapshots):
        if (old["transcensions"] != current["transcensions"] or old["ascensions"] != current["ascensions"]
                or old.get("run_started_ms") not in (None, started)
                or (current.get("run_number") is not None and old.get("run_number") not in (None, current["run_number"]))
                or (stamp + 1) * 1000 <= started):
            break
        previous_frontier, previous_play = old.get("run_zone"), old.get("play_seconds")
        if ((previous_frontier is not None and previous_frontier > later_frontier)
                or (later_play is not None and previous_play is not None and previous_play > later_play)):
            break  # A restore can reuse a run id. Keep evidence only on this branch.
        if previous_play is not None:
            later_play = previous_play
        if previous_frontier is None:
            # Older snapshots stored only the selected zone. Playing above the
            # goal proves it was passed. Farming below it proves nothing.
            selected = old.get("currentZoneHeight")
            if selected is not None and D(selected) > goal:
                if D(selected) - 1 > later_frontier:
                    break
                crossed = stamp
            continue
        later_frontier = previous_frontier
        if previous_frontier >= goal:
            crossed = stamp
        elif crossed is not None:
            # SQLite stores the file mtime truncated to whole seconds. Round bounds outwards.
            lower = max(0, (stamp * 1000 - started) // 1000)
            upper = crossed + 1 - started // 1000
            return ("bounded" if crossed - stamp <= 120 else "gap"), lower, upper
    if crossed is not None:
        return "upper_only", None, crossed + 1 - started // 1000
    return "unknown", None, None


def _first_zone_saves(snapshots, *, cycle, ascensions, run, started, ended, final_zone):
    """First observed reward and elapsed wall time at each frontier on the final branch."""
    end_second = ended // 1000 if ended is not None else None
    stop = (len(snapshots) if end_second is None else
            bisect_right(snapshots, end_second, key=itemgetter(0)))
    first = {}
    later_zone, later_play, later_souls = final_zone, None, None
    for index in range(stop - 1, -1, -1):
        stamp, state = snapshots[index]
        if (stamp + 1) * 1000 <= started:
            break
        if (state["transcensions"] != cycle or state["ascensions"] != ascensions
                or state.get("run_number") not in (None, run)
                or state.get("run_started_ms") not in (None, started)):
            if stamp == end_second and not first:
                continue  # Both sides of the ascension can share one file timestamp.
            break
        zone, played = state.get("run_zone"), state.get("play_seconds")
        souls = D(state["pending"]) if state.get("pending") is not None else None
        if ((zone is not None and later_zone is not None and zone > later_zone)
                or (played is not None and later_play is not None and played > later_play)
                or (souls is not None and later_souls is not None and souls > later_souls)):
            break  # A restored save can reuse both the start time and the run number.
        if played is not None:
            later_play = played
        if souls is not None:
            later_souls = souls
        if zone is not None:
            later_zone = zone
            if zone > 0 and souls is not None:
                first[zone] = (souls, max(0, (stamp * 1000 - started) // 1000))
    return first


def _same_zone_comparison(snapshots, current, previous):
    started = current.get("run_started_ms")
    if started is None or not current.get("run_zone"):
        return None
    old = _first_zone_saves(snapshots, cycle=previous["cycle"], ascensions=current["ascensions"] - 1,
                            run=previous["run"], started=previous["started"], ended=previous["ended"],
                            final_zone=previous["zone"] or None)
    if not old:
        return None
    new = _first_zone_saves(snapshots, cycle=current["transcensions"], ascensions=current["ascensions"],
                            run=previous["run"] + 1, started=started, ended=None,
                            final_zone=current["run_zone"])
    zone = max(old.keys() & new.keys(), default=None)
    if zone is None:
        return None
    old_souls, old_elapsed = old[zone]
    new_souls, new_elapsed = new[zone]
    return SameZoneComparison(zone, old_souls, new_souls, old_elapsed, new_elapsed)


def compare_current_run(snapshots, events, cycle=None):
    """Compare only the live run and its direct predecessor in the same transcension."""
    if not snapshots:
        return None
    stamp, current = snapshots[-1]
    current_cycle = current["transcensions"]
    run, started = current.get("run_number"), current.get("run_started_ms")
    if (cycle is not None and cycle != current_cycle) or run == 0:
        return None

    candidates = [e for e in events if e["kind"] == "ascension" and e["cycle"] == current_cycle
                  and e["started"] < e["ended"] < (stamp + 1) * 1000
                  and (started is None or e["ended"] <= started)
                  and (e["run"] == run - 1 if run is not None else e["ended"] == started)]
    if len(candidates) > 1:
        # Imported branches can contain different ascensions with the same in-game id.
        candidates = [e for e in candidates if e["ended"] == started]
    if len(candidates) != 1:
        return None
    previous = candidates[0]
    goal = previous["zone"] if previous["zone"] > 0 else None
    status, lower, upper = _return_bounds(snapshots, current, goal)
    return RunComparison(previous["run"] + 2, previous["run"] + 1, goal, current.get("run_zone"),
                         D(previous["souls"]), status, lower, upper,
                         _same_zone_comparison(snapshots, current, previous))


def event_rows(events):
    previous = {}
    rows = []
    for e in events:
        souls = D(e["souls"])
        seconds = D(e["ended"] - e["started"]) / 1000
        delta = "—"
        if e["kind"] == "ascension":
            last = previous.get(e["cycle"])
            if last and last["run"] + 1 == e["run"]:
                delta = str(souls - D(last["souls"]))
            previous[e["cycle"]] = e
        rows.append({"Событие": LABELS[e["kind"]], "Цикл": e["cycle"] + 1,
                     "Забег": str(e["run"] + 1) if e["kind"] == "ascension" else "—",
                     "Завершение (МСК)": datetime.fromtimestamp(e["ended"] / 1000, MOSCOW).strftime("%d.%m.%Y %H:%M:%S"),
                     "Зона": e["zone"], "Души героев за период": str(souls), "К прошлому забегу": delta,
                     "Душ героев в час": str(souls * 3600 / seconds) if seconds > 0 else "—"})
    return rows


def _continues_timeline(before, after):
    for key in ("transcensions", "ascensions", "run_number", "run_started_ms"):
        if before.get(key) is not None and after.get(key) is not None and before[key] != after[key]:
            return False
    # A user may farm an earlier selected zone. Only a decreasing run record,
    # play timer or pending reward indicates that an older save was restored.
    for key in ("run_zone", "play_seconds", "pending"):
        if before.get(key) is not None and after.get(key) is not None and D(before[key]) > D(after[key]):
            return False
    return True


def timeline_points(snapshots, cycle=None):
    points = []
    segment = 0
    previous = None
    for stamp, state in snapshots:
        if cycle is not None and state["transcensions"] != cycle:
            previous = None
            continue
        if previous is None or stamp - previous[0] > 120 or not _continues_timeline(previous[1], state):
            segment += 1
        previous = stamp, state
        local = datetime.fromtimestamp(stamp, MOSCOW)
        zone = int(D(state["currentZoneHeight"]))
        # Plot Moscow wall time on a UTC scale so the browser timezone cannot move the ticks.
        wall_time_ms = int(stamp + local.utcoffset().total_seconds()) * 1000
        points.append({"time_msk": wall_time_ms, "segment": str(segment), "description": local.strftime("%d.%m.%Y %H:%M:%S МСК"),
                       "zone": zone, "zone_text": str(zone), "pending": soul_scale(state["pending"]),
                       "pending_text": str(state["pending"])})
    return points


def soul_scale(value):
    """Chart log10(1 + value) without converting game balances to floats."""
    amount = D(value)
    if not amount.is_finite() or amount < 0:
        return None
    if amount.adjusted() >= 28:
        return float(amount.log10())
    return float((1 + amount).log10())


def game_report(snapshots, events, *, action=None, upgrade=None, relic_plan=None):
    stamp, state = snapshots[-1]
    fields = ("currentZoneHeight", "zone_record", "run_zone", "cycle_zone_record", "unopened_gilds", "heroSouls", "pending", "primalSouls",
              "ancientSouls", "ancientSoulsTotal", "rubies", "gold", "power", "ascensions", "transcensions",
              "run_number", "run_started_ms", "play_seconds", "can_ascend", "can_transcend", "as_now", "as_banked",
              "as_gain_runs", "as_at_run_start", "sacrificed_hs", "as_next_hs", "as_total_hs")
    safe = {k: state[k] for k in fields if k in state}
    relics = state.get("relic_inventory")
    if relics is not None:
        safe["relic_inventory"] = {k: relics[k] for k in ("capacity", "equipped", "bag")}
        safe["relic_inventory"]["idle_bonuses"] = [
            name for name in ("Siyalatas", "Libertas") if name in relics.get("idle_bonuses", [])
        ]
        if "pieces" in relics:
            inventory = safe["relic_inventory"]
            inventory["complete"] = relics.get("complete", False)
            inventory["pieces"] = []
            for item in relics["pieces"]:
                piece = {field: item[field] for field in ("slot", "name", "level", "rarity", "salvage_cores", "known", "protected")
                         if field in item}
                piece["bonuses"] = {k: v for k, v in item.get("bonuses", {}).items() if str(k).isdigit()}
                inventory["pieces"].append(piece)
    for group in ("heroes", "ancients", "outsiders"):
        allowed = ("level", "epicLevel") if group == "heroes" else ("level",)
        safe[group] = {k: {f: row[f] for f in allowed if f in row} for k, row in state.get(group, {}).items()
                       if str(k).isdigit()}
    for key, row in safe["ancients"].items():
        if int(key) in ANCIENTS:
            row["название"] = ANCIENTS[int(key)]
    for key, row in safe["heroes"].items():
        if key in GAME_DATA["heroes"]:
            row["название"] = GAME_DATA["heroes"][key]
    columns = ("transcensions", "ascensions", "currentZoneHeight", "run_zone", "pending", "heroSouls")
    samples = [[t, *(s.get(f) for f in columns)] for t, s in snapshots]
    event_fields = ("kind", "cycle", "run", "started", "ended", "zone", "souls")
    report = {"игра": "Clicker Heroes 1", "время_сохранения_unix": stamp, "состояние": safe,
              "история": {"поля": ["unix_s", *columns], "снимки": samples},
              "события": [{k: e[k] for k in event_fields} for e in events]}
    if action:
        report["совет_на_момент_сохранения"] = {"действие": action.title, "почему": action.reason}
        if action.kind == "optional_hero":
            report["совет_на_момент_сохранения"]["покупка_по_желанию"] = action.purchase_detail
    if relics is not None and "pieces" in relics and (action is None or action.kind != "transcend"):
        plan = relic_plan or plan_relics(relics, state.get("ancients"))
        report["реликвии_для_idle"] = {
            "совет": plan.title, "почему": plan.detail, "сумка": plan.salvage_note,
            "замены": [{"из_ячейки": move.bag_slot, "в_ячейку": move.equip_slot, "почему": move.reason}
                       for move in plan.moves],
        }
    if upgrade:
        report["после_усиления_героя"] = {
            "герой": upgrade.hero, "уровень_до": upgrade.before_level, "уровень_после": upgrade.after_level,
            "начало_unix": upgrade.first.stamp, "конец_unix": upgrade.last.stamp,
            "пройдено_зон": upgrade.gained_zones if upgrade.elapsed else None,
            "прирост_ожидающих_душ": str(upgrade.gained_souls) if upgrade.elapsed else None,
            "причина_конца_наблюдения": upgrade.stop_reason or None,
        }
    return report
