import json
from decimal import Decimal

from clicker_heroes_tracker.decisions import Action, AscensionAssessment, RunObservation
from clicker_heroes_tracker.recommendation_log import RecommendationJournal


def test_journal_retries_failed_writes_and_rotates_complete_rows(tmp_path, caplog):
    directory = tmp_path / "data"
    journal = RecommendationJournal(directory / "history-2.sqlite")
    journal.maxBytes = 1
    window = RunObservation((), 900, "")
    assessment = AscensionAssessment(window, None, None, False)
    action = Action("hero", "Герой", "Уровень", (("Герой", Decimal(10)),))

    def record(stamp, version="1.1.0"):
        journal.record(stamp, {}, action, window, assessment, (),
                       version=version, title=action.title, reason=action.reason, status="recommended", stale=False)

    try:
        record(1)
        record(1)
        assert caplog.text.count("Ошибка записи журнала рекомендаций") == 1
        directory.mkdir()
        record(1)
        record(1)
        record(1, "1.2.0")
    finally:
        journal.close()

    path = directory / "history-2.recommendations.jsonl"
    current = json.loads(path.read_text(encoding="utf-8"))
    assert (current["observed"], current["version"]) == (1, "1.2.0")
    previous = json.loads(path.with_name(path.name + ".1").read_text(encoding="utf-8"))
    assert previous["observed"] == 1
    assert previous["version"] == "1.1.0"
    assert previous["action"]["upgrades"] == [["Герой", "10"]]
    assert not path.with_name(path.name + ".2").exists()
