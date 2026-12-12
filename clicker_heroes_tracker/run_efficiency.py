"""Compare observed hourly rewards and forecast income across ascensions."""
from dataclasses import dataclass
from decimal import Decimal as D, InvalidOperation
from itertools import pairwise
from statistics import mean, median

from .hero_damage import HERO_PRICES, normalized_hero_damage, normalized_team_damage


@dataclass(frozen=True)
class RateComparison:
    continuation: D
    restart: D
    seconds: D
    runs: int
    purchases: int
    wait: int

    def detail(self, number):
        source = (f"После усиления героя ≈{number(self.continuation)} душ/ч "
                  f"(похожих покупок — {self.purchases})" if self.purchases else
                  f"Текущий темп за 5 мин — {number(self.continuation)} душ/ч")
        saving = f" Учтено накопление золота ≈{self.wait // 60}:{self.wait % 60:02d}." if self.wait else ""
        return (f"{source}.{saving} После Вознесения ≈{number(self.restart)} душ/ч. "
                f"Снова заработать столько же душ с нуля — около {round(self.seconds / 60)} мин "
                f"(забегов — {self.runs}).")


def _continuous(before, after):
    t, a = before
    u, b = after
    return (0 < u - t <= 120 and a.get("run_started_ms") and a["run_started_ms"] == b.get("run_started_ms")
            and a.get("transcensions") == b.get("transcensions")
            and a.get("run_zone") is not None and b.get("run_zone") is not None
            and a["run_zone"] <= b["run_zone"] and D(a["pending"]) <= D(b["pending"])
            and isinstance(a.get("play_seconds"), int) and isinstance(b.get("play_seconds"), int)
            and (b["play_seconds"] - a["play_seconds"]) * 5 >= (u - t) * 4)


def damage_ratio(state, levels):
    """Only apply the purchased levels, holding skills and gilds fixed."""
    changes = [(key, target) for key, target in levels if key in HERO_PRICES
               and target >= 200 and target // 25 > int(D(state["heroes"].get(key, {}).get("level", 0))) // 25]
    if not changes or any(int(k) > 40 and D(h["level"]) for k, h in state["heroes"].items()):
        return None
    team = normalized_team_damage(state)
    if not team:
        return None
    return 1 + sum(normalized_hero_damage(state, k, target) - normalized_hero_damage(state, k)
                   for k, target in changes) / team


def _observed_levels(before, after):
    for key, hero in after["heroes"].items():
        old = int(D(before["heroes"].get(key, {}).get("level", 0)))
        level = int(D(hero["level"]))
        if level <= old:
            continue
        # A burst of gold after a boss can buy more levels before the next
        # autosave. Match the imminent milestone separately from a bulk buy.
        milestone = (old // 25 + 1) * 25
        if old >= 200 and milestone - old <= 5:
            level = min(level, milestone)
        yield key, level


def _large_gild_gain(before, after, key):
    old = D(before["heroes"].get(key, {}).get("epicLevel", 0))
    new = D(after["heroes"].get(key, {}).get("epicLevel", 0))
    return old > 0 and new - old >= max(10, old * D(".03"))


def _purchase_rates(samples, zone, ratio, *, gild_hero=None):
    """Non-overlapping five-minute outcomes, including failed attempts."""
    blocked_until = 0
    for i, (stamp, before) in enumerate(samples):
        frontier = before.get("run_zone")
        if (stamp < blocked_until or not frontier or frontier % 5 != 4 or i + 1 == len(samples)
                or D(before.get("currentZoneHeight", 0)) not in (frontier, frontier + 1)
                or abs(frontier - zone) > 750 or D(before["pending"]) <= 0
                or not _continuous(samples[i], samples[i + 1])):
            continue
        # Skip routine purchases during the fast climb back to the frontier.
        start = i
        while start and stamp - samples[start][0] < 60:
            if samples[start - 1][1].get("run_zone") != frontier or not _continuous(samples[start - 1], samples[start]):
                break
            start -= 1
        if stamp - samples[start][0] < 60:
            continue
        after = samples[i + 1][1]
        if gild_hero:
            if not _large_gild_gain(before, after, gild_hero):
                continue
        else:
            levels = list(_observed_levels(before, after))
            if not levels or any(_large_gild_gain(before, after, key) for key, _ in levels):
                continue
            actual = damage_ratio(before, levels)
            if actual is None or not ratio / 3 <= actual <= ratio * 3 or actual < D("1.1"):
                continue
        for j in range(i + 1, len(samples)):
            if not _continuous(samples[j - 1], samples[j]):
                break
            end, result = samples[j]
            if end - stamp >= 300:
                blocked_until = end
                # Bound exceptional five-minute bursts at one extra payout.
                gain = min(D(1), D(result["pending"]) / D(before["pending"]) - 1)
                yield gain * 3600 / (end - stamp)
                break


def _legacy_gild_estimate(state, snapshots):
    """Old snapshots predate the game's claimed-zone counter in the tracker."""
    record = state.get("cycle_zone_record")
    if not record:
        return 0

    def surplus(sample):
        allocated = sum(int(D(h.get("epicLevel", 0))) for h in sample["heroes"].values())
        return allocated - max(0, sample["cycle_zone_record"] // 10 - 9)

    current = surplus(state)
    peak = max((surplus(s) for _, s in snapshots if s.get("cycle_zone_record")
                and s.get("transcensions") == state["transcensions"]), default=current)
    return max(0, peak) - current


def gild_opportunity(state, snapshots, key):
    worn = int(D(state["heroes"][key].get("epicLevel", 0)))
    if not worn:
        return None
    missing = state.get("unopened_gilds")
    if missing is None:
        missing = _legacy_gild_estimate(state, snapshots)
    if missing < max(10, worn * D(".03")):
        return None
    rates = list(_purchase_rates(snapshots, state["run_zone"], None, gild_hero=key))
    if len(rates) >= 2:
        return missing, len(rates), mean(rates) * D(state["pending"])


def compare_rates(state, events, snapshots, observation, ratio, wait=0):
    """Estimate marginal income. Pending souls are common to both choices."""
    zone = state.get("run_zone")
    if not zone or not snapshots or not observation.complete or not D(state["pending"]):
        return None
    cutoff = snapshots[-1][0]
    resets = {e["ended"]: e for e in events if e.get("kind") == "ascension"
              and e.get("ended") and e["ended"] <= cutoff * 1000 and e.get("zone")
              and abs(e["zone"] - zone) <= 750 and D(e.get("souls", 0)) > 0}
    if len(resets) < 2:
        return None
    times = []
    previous = None
    for stamp, sample in snapshots:
        start = sample.get("run_started_ms")
        event = resets.get(start)
        if not event or event["cycle"] != sample["transcensions"]:
            continue
        elapsed = stamp * 1000 - start
        if previous is None or previous[1].get("run_started_ms") != start:
            valid = 0 <= elapsed <= 120000
        else:
            valid = valid and _continuous(previous, (stamp, sample))
        previous = stamp, sample
        if valid and elapsed > 0 and D(sample["pending"]) >= D(event["souls"]):
            times.append(D(elapsed) / 1000)
            del resets[start]
    if len(times) < 2:
        return None
    pending = D(state["pending"])
    rates = []
    if ratio is not None:
        if ratio < D("1.1"):
            return None
        rates = list(_purchase_rates(snapshots, zone, ratio))
        if len(rates) < 5:
            return None
        continuation = pending * mean(rates) * 300 / (300 + wait)
    else:
        continuation = observation.gained_souls * 3600 / observation.elapsed
    seconds = median(times)
    return RateComparison(continuation, pending * 3600 / seconds, seconds, len(times), len(rates), wait)


@dataclass(frozen=True)
class RunEfficiency:
    recent_seconds: int
    recent_rate: D
    run_rate: D
    gained_souls: D
    recent_wall: int | None

    @property
    def slower_than_run(self):
        return self.recent_rate < self.run_rate

    def detail(self, number):
        minutes, seconds = divmod(self.recent_seconds, 60)
        duration = f"{minutes} мин" + (f" {seconds} с" if seconds else "")
        return (f"За последние {duration} прирост награды — {number(self.gained_souls)} душ "
                f"({number(self.recent_rate)} душ/ч). С начала забега с учётом пауз — "
                f"в среднем {number(self.run_rate)} душ/ч.")


def run_efficiency(state, observation):
    """Use a contiguous income observation, including the sample just before the five-minute cutoff."""
    points = observation.samples
    if not points or points[-1].stamp - points[0].stamp < 300:
        return None
    try:
        started_ms = D(state.get("run_started_ms"))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if (not started_ms.is_finite() or started_ms <= 0 or started_ms != started_ms.to_integral_value()
            or started_ms > points[0].stamp * 1000):
        return None
    end = points[-1]
    index = next(i for i in reversed(range(len(points))) if points[i].stamp <= end.stamp - 300)
    recent = points[index:]
    start = recent[0]
    if (not start.pending.is_finite() or not end.pending.is_finite()
            or start.pending < 0 or end.pending <= 0 or end.pending < start.pending):
        return None
    elapsed = end.stamp - start.stamp
    gained = end.pending - start.pending
    run_ms = end.stamp * 1000 - started_ms
    boss = next((later.zone + 1 for later, earlier in pairwise(reversed(recent))
                 if later.stamp > earlier.stamp and later.zone == earlier.zone and later.at_boss and earlier.at_boss),
                None)
    return RunEfficiency(elapsed, gained * 3600 / elapsed, end.pending * 3_600_000 / run_ms, gained, boss)
