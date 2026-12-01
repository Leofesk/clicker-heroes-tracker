"""Compare observed ascension rewards per wall-clock hour within one run."""
from dataclasses import dataclass
from decimal import Decimal as D, InvalidOperation
from itertools import pairwise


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
