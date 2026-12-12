"""Record the recommendation card alongside the timestamp used by the snapshot history."""
import json
import logging
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler


def window_summary(observation):
    return {
        "elapsed_s": observation.elapsed,
        "gained_zones": observation.gained_zones,
        "gained_souls": str(observation.gained_souls),
        "complete": observation.complete,
        "reset_reason": observation.reset_reason,
    }


class RecommendationJournal(RotatingFileHandler):
    def __init__(self, history_path):
        super().__init__(
            history_path.with_suffix(".recommendations.jsonl"), maxBytes=8 * 1024 * 1024,
            backupCount=7, encoding="utf-8", delay=True)
        self.previous = None
        self.write_failed = False

    def handleError(self, record):
        # Propagate write and rotation errors to record(), which retries on the next refresh.
        raise

    def record(self, observed, state, action, observation, ascension, checks, *, version, title, reason, status, stale):
        entry = {
            "version": version,
            "observed": observed,
            "cycle": state.get("transcensions"),
            "run": state.get("run_number"),
            "run_started_ms": state.get("run_started_ms"),
            "zone": state.get("currentZoneHeight"),
            "run_zone": state.get("run_zone"),
            "unopened_gilds": state.get("unopened_gilds"),
            "hero_souls": state.get("heroSouls"),
            "pending_souls": state.get("pending"),
            "gold": state.get("gold"),
            "can_ascend": state.get("can_ascend"),
            "pace": window_summary(observation),
            "income": window_summary(ascension.observation),
            "action": {"kind": action.kind, "title": action.title, "reason": action.reason,
                       "upgrades": [[name, str(level)] for name, level in action.upgrades]},
            "card": {"status": status, "title": title, "reason": reason, "stale": stale},
            "checks": [{"kind": c.kind, "status": c.status, "label": c.label,
                        **({"detail": c.detail} if c.status != "ok" or c.kind == "gilds" else {})} for c in checks],
        }
        if action.kind == "optional_hero":
            entry["action"]["purchase_detail"] = action.purchase_detail
        # The cached tracker is shared by browser tabs. Keep the comparison and write together.
        with self.lock:
            if entry == self.previous:
                return
            row = {"logged_at": datetime.now(timezone.utc).isoformat(), **entry}
            message = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
            try:
                self.emit(logging.makeLogRecord({"msg": message}))
            except OSError as error:
                if not self.write_failed:
                    logging.getLogger(__name__).warning("Ошибка записи журнала рекомендаций (%s)", type(error).__name__)
                self.write_failed = True
                return
            self.previous = entry
            self.write_failed = False
