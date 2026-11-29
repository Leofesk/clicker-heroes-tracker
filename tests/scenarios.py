"""Synthetic gameplay scenarios with a fixed clock, shared across test modules."""


def run_history(*, offsets=range(0, 301, 60), zones=None, rewards=None, **overrides):
    """Six saves in one run with five minutes of observed, active play by default."""
    offsets = list(offsets)
    first = 10_000
    snapshots = []
    for index, elapsed in enumerate(offsets):
        zone = zones[index] if zones is not None else 500
        pending = rewards[index] if rewards is not None else "5000"
        state = {
            "currentZoneHeight": str(zone), "run_zone": zone, "zone_record": 520,
            "pending": str(pending), "primalSouls": str(pending), "heroSouls": "0",
            "ancientSouls": "0", "ancientSoulsTotal": "64", "power": "2.4373",
            "rubies": "0", "gold": "1e30", "ascensions": 8, "transcensions": 1,
            "heroes": {"20": {"level": "150", "epicLevel": "0"}},
            "ancients": {"5": {"level": "1"}, "16": {"level": "1"}}, "outsiders": {},
            "run_started_ms": (first - 1800) * 1000, "play_seconds": 3600 + elapsed,
            "can_ascend": True, "can_transcend": True, "as_now": 0, "as_gain_runs": 0,
            **overrides,
        }
        snapshots.append((first + elapsed, state))
    return snapshots


def upgraded_run(*, before=2000, after=2100, reward=1_500_000, offsets=range(0, 661, 60), **changes):
    fields = {"gold": "1e71", "pending": str(reward), "primalSouls": str(reward),
              "ancients": {"5": {"level": "32"}, "16": {"level": "1024"}}, **changes}
    saves = run_history(offsets=offsets, **fields)
    for index, (_, state) in enumerate(saves):
        state["heroes"]["7"] = {"level": str(before if index < 6 else after), "epicLevel": "4"}
    return saves
