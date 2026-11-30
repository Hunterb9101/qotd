"""Production health check decisions, exercised without production access."""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

CHECK_PATH = Path(__file__).resolve().parents[2] / "infra" / "health-check" / "check.py"
_spec = importlib.util.spec_from_file_location("qotd_health_check", CHECK_PATH)
assert _spec is not None and _spec.loader is not None
check = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = check
_spec.loader.exec_module(check)

MONDAY = date(2026, 11, 30)
TUESDAY = date(2026, 12, 1)
SCHEDULER = check.SCHEDULER_IDENTITY


def _execution(state: str, *, at: datetime, creator: str = SCHEDULER, name: str = "run-1"):
    return check.Execution(name=name, creator=creator, created_at=at, state=state)


def _published(**overrides):
    return {"id": "game-1", "status": "published", "publication_mode": "automated", "answered": "true", **overrides}


SENT = [{"status": "sent"}]
MONDAY_PUBLISH = datetime(2026, 11, 30, 19, 0, tzinfo=UTC)  # 12:00 MST
TUESDAY_MORNING = datetime(2026, 12, 1, 14, 55, tzinfo=UTC)  # 07:55 MST


@pytest.mark.behavior("production-health-check")
def test_publication_passes_when_run_game_and_message_all_succeeded() -> None:
    ok, reasons = check.evaluate("publish", MONDAY, [_execution("succeeded", at=MONDAY_PUBLISH)], _published(), SENT)

    assert (ok, reasons) == (True, [])


@pytest.mark.behavior("production-health-check")
def test_publication_fails_for_a_failed_run_and_reports_it() -> None:
    ok, reasons = check.evaluate("publish", MONDAY, [_execution("failed", at=MONDAY_PUBLISH)], None, [])

    assert not ok
    assert reasons == [
        "qotd-publish: scheduled execution run-1 is failed",
        "no Game exists for 2026-11-30",
    ]


@pytest.mark.behavior("production-health-check")
def test_a_scheduler_that_never_fired_fails_even_with_a_manual_success() -> None:
    manual = _execution("succeeded", at=MONDAY_PUBLISH, creator="qotd.admin@gmail.com")
    yesterday = _execution("succeeded", at=datetime(2026, 11, 27, 19, 0, tzinfo=UTC), name="friday")

    ok, reasons = check.evaluate("publish", MONDAY, [manual, yesterday], _published(), SENT)

    assert not ok
    assert reasons == ["qotd-publish: no scheduled execution started on 2026-11-30 (the scheduler did not fire)"]


@pytest.mark.behavior("production-health-check")
def test_a_later_scheduled_retry_that_succeeded_counts_as_the_run() -> None:
    first = _execution("failed", at=MONDAY_PUBLISH, name="first")
    retry = _execution("succeeded", at=datetime(2026, 11, 30, 19, 20, tzinfo=UTC), name="retry")

    ok, _ = check.evaluate("publish", MONDAY, [retry, first], _published(), SENT)

    assert ok


@pytest.mark.behavior("production-health-check")
def test_execution_day_is_the_mountain_time_day() -> None:
    # 01:00 UTC Tuesday is still Monday evening in Denver.
    late = _execution("succeeded", at=datetime(2026, 12, 1, 1, 0, tzinfo=UTC))

    ok, _ = check.evaluate("publish", MONDAY, [late], _published(), SENT)

    assert ok


@pytest.mark.behavior("production-health-check")
@pytest.mark.parametrize(
    ("game", "outbound", "reason"),
    [
        (_published(status="pending"), SENT, "Game 2026-11-30 is pending, not published"),
        (_published(), [{"status": "pending"}], "publication Outbound Message for 2026-11-30 is not sent"),
        (_published(), [], "publication Outbound Message for 2026-11-30 is not sent"),
    ],
)
def test_publication_fails_for_an_unpublished_game_or_unsent_message(game, outbound, reason) -> None:
    ok, reasons = check.evaluate("publish", MONDAY, [_execution("succeeded", at=MONDAY_PUBLISH)], game, outbound)

    assert not ok
    assert reasons == [reason]


@pytest.mark.behavior("production-health-check")
def test_scoring_passes_when_the_previous_weekday_game_is_scored_and_reported() -> None:
    ok, reasons = check.evaluate(
        "scoring", TUESDAY, [_execution("succeeded", at=TUESDAY_MORNING)], _published(status="scored"), SENT
    )

    assert (ok, reasons) == (True, [])


@pytest.mark.behavior("production-health-check")
@pytest.mark.parametrize(
    ("game", "outbound", "reason"),
    [
        (None, [], "no Game exists for 2026-11-30"),
        (_published(), [], "Game 2026-11-30 is published, not scored"),
        (
            _published(status="pending", publication_mode="manual", answered="false"),
            [],
            "Game 2026-11-30 is pending, not scored (manual publication awaiting the Organizer)",
        ),
        (
            _published(publication_mode="manual", answered="false"),
            [],
            "Game 2026-11-30 is published, not scored (it has no Answer; the Organizer must send a set-answer instruction)",
        ),
        (_published(status="scored"), [], "Organizer scoring update for Game 2026-11-30 is not sent"),
    ],
)
def test_scoring_explains_why_the_previous_weekday_game_is_not_done(game, outbound, reason) -> None:
    ok, reasons = check.evaluate("scoring", TUESDAY, [_execution("succeeded", at=TUESDAY_MORNING)], game, outbound)

    assert not ok
    assert reasons == [reason]


@pytest.mark.behavior("production-health-check")
def test_monday_scoring_checks_fridays_game() -> None:
    morning = _execution("succeeded", at=datetime(2026, 11, 30, 14, 55, tzinfo=UTC))

    ok, reasons = check.evaluate("scoring", MONDAY, [morning], None, [])

    assert check.previous_weekday(MONDAY) == date(2026, 11, 27)
    assert reasons == ["no Game exists for 2026-11-27"]
    assert not ok


@pytest.mark.behavior("production-health-check")
@pytest.mark.parametrize("weekend_day", [date(2026, 11, 28), date(2026, 11, 29)])
@pytest.mark.parametrize("name", ["publish", "scoring"])
def test_weekends_pass_without_inspecting_production(weekend_day: date, name: str) -> None:
    ok, reasons = check.evaluate(name, weekend_day, [], None, [])

    assert ok
    assert reasons == [f"{weekend_day.isoformat()} is a weekend Day; nothing to check"]


@pytest.mark.behavior("production-health-check")
def test_execution_status_is_read_from_the_completed_condition() -> None:
    def raw(status: str | None) -> dict:
        conditions = [] if status is None else [{"type": "Completed", "status": status}]
        return {
            "metadata": {
                "name": "qotd-publish-abc",
                "creationTimestamp": "2026-11-30T19:00:26.1Z",
                "annotations": {"run.googleapis.com/creator": SCHEDULER},
            },
            "status": {"conditions": conditions},
        }

    assert [check.normalize_execution(raw(s)).state for s in ("True", "False", None)] == [
        "succeeded",
        "failed",
        "running",
    ]
    assert check.normalize_execution(raw("True")).created_at == datetime(2026, 11, 30, 19, 0, 26, 100000, tzinfo=UTC)


@pytest.mark.behavior("production-health-check")
def test_gathered_queries_never_select_player_data(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []

    def fake_run_json(command: list[str]):
        commands.append(command)
        if command[0] == "gcloud":
            return []
        if "games" in command[-1]:
            return [{"id": "game-1", "status": "published", "publication_mode": "automated", "answered": "true"}]
        return [{"status": "sent"}]

    monkeypatch.setattr(check, "_run_json", fake_run_json)
    check.gather("scoring", TUESDAY)

    queries = " ".join(command[-1] for command in commands if command[0] == "bq").lower()
    for column in ("email", "body_text", "recipient", "request", "response", "question_prompt"):
        assert column not in queries
    assert any("scoring-update:game-1" in " ".join(command) for command in commands)
