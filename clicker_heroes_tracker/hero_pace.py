"""Use observed boss clears to decide when buying hero levels can wait."""


def sustained_boss_progress(observation):
    """Check two successive windows of at least a minute for two boss clears per minute.

    All samples must stay at the frontier. A 30-second plateau or an autosave
    gap over 75 seconds interrupts the observation.
    """
    points = observation.samples
    if not points or not points[-1].at_frontier:
        return None

    end = newer = window_end = points[-1]
    last_on_zone = end.stamp
    for point in reversed(points[:-1]):
        gap = newer.stamp - point.stamp
        if not point.at_frontier or not 0 <= gap <= 75 or point.zone > newer.zone:
            return None
        if point.zone != newer.zone:
            if gap == 0:
                return None
            last_on_zone = point.stamp
        elif last_on_zone - point.stamp >= 30:
            return None
        newer = point

        # Anchor each minute to the closest actual save at or before its cutoff.
        elapsed = window_end.stamp - point.stamp
        if elapsed < 60:
            continue
        bosses = window_end.zone // 5 - point.zone // 5
        if bosses * 60 < 2 * elapsed:
            return None
        if window_end.stamp < end.stamp:
            return end.stamp - point.stamp, end.zone - point.zone
        window_end = point
    return None
