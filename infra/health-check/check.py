"""Production health check for one weekday QOTD run.

Usage: python infra/health-check/check.py {publish,scoring} [--day YYYY-MM-DD]

Prints only run statuses, Game states, and reasons. It never selects Player
email addresses, Submission text, or AI request/response columns, because its
output lands in public GitHub Actions logs (see docs/data-handling.md).

This is ops tooling and deliberately does not import ``qotd``; the weekday rule
below replicates ``qotd.domain.dates.previous_game_day``.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

MOUNTAIN_TIME = ZoneInfo("America/Denver")
PROJECT_ID = "question-of-the-day-501919"
REGION = "us-central1"
DATASET = "qotd"
SCHEDULER_IDENTITY = f"qotd-scheduler@{PROJECT_ID}.iam.gserviceaccount.com"
JOB_FOR_CHECK = {"publish": "qotd-publish", "scoring": "qotd-morning"}


@dataclass(frozen=True)
class Execution:
    """The status-only view of one Cloud Run Job execution."""

    name: str
    creator: str
    created_at: datetime
    state: str  # "succeeded", "failed", or "running"


def is_weekday(value: date) -> bool:
    return value.weekday() < 5


def previous_weekday(value: date) -> date:
    candidate = value - timedelta(days=1)
    while not is_weekday(candidate):
        candidate -= timedelta(days=1)
    return candidate


def normalize_execution(raw: dict[str, Any]) -> Execution:
    """Reduce a `gcloud run jobs executions list --format=json` item to its status."""

    metadata = raw.get("metadata", {})
    status = raw.get("status", {})
    completed = next(
        (condition for condition in status.get("conditions", []) if condition.get("type") == "Completed"),
        None,
    )
    if completed is not None and completed.get("status") == "True":
        state = "succeeded"
    elif completed is not None and completed.get("status") == "False":
        state = "failed"
    else:
        state = "running"
    created_at = datetime.fromisoformat(metadata["creationTimestamp"].replace("Z", "+00:00"))
    return Execution(
        name=str(metadata.get("name", "")),
        creator=str(metadata.get("annotations", {}).get("run.googleapis.com/creator", "")),
        created_at=created_at,
        state=state,
    )


def _check_scheduled_run(job: str, day: date, executions: list[Execution]) -> list[str]:
    scheduled = sorted(
        (
            execution
            for execution in executions
            if execution.creator == SCHEDULER_IDENTITY and execution.created_at.astimezone(MOUNTAIN_TIME).date() == day
        ),
        key=lambda execution: execution.created_at,
    )
    if not scheduled:
        return [f"{job}: no scheduled execution started on {day.isoformat()} (the scheduler did not fire)"]
    latest = scheduled[-1]
    if latest.state == "succeeded":
        return []
    return [f"{job}: scheduled execution {latest.name} is {latest.state}"]


def evaluate(
    check: str,
    day: date,
    executions: list[Execution],
    game_row: dict[str, Any] | None,
    outbound_rows: list[dict[str, Any]],
) -> tuple[bool, list[str]]:
    """Return whether one health check passed, with a reason per unmet expectation.

    ``day`` is today's Mountain-time Day. For "scoring", ``game_row`` is the
    Game from the previous weekday Day and ``outbound_rows`` its Organizer
    scoring update; for "publish", today's Game and publication message.
    """

    if check not in JOB_FOR_CHECK:
        raise ValueError(f"unknown check: {check}")
    if not is_weekday(day):
        return True, [f"{day.isoformat()} is a weekend Day; nothing to check"]

    reasons = _check_scheduled_run(JOB_FOR_CHECK[check], day, executions)
    game_day = day if check == "publish" else previous_weekday(day)
    sent = any(row.get("status") == "sent" for row in outbound_rows)

    if game_row is None:
        reasons.append(f"no Game exists for {game_day.isoformat()}")
    elif check == "publish":
        if game_row.get("status") not in {"published", "scored"}:
            reasons.append(f"Game {game_day.isoformat()} is {game_row.get('status')}, not published")
        if not sent:
            reasons.append(f"publication Outbound Message for {game_day.isoformat()} is not sent")
    else:
        status = game_row.get("status")
        if status != "scored":
            detail = f"Game {game_day.isoformat()} is {status}, not scored"
            if status == "pending":
                detail += " (manual publication awaiting the Organizer)"
            elif not _truthy(game_row.get("answered")):
                detail += " (it has no Answer; the Organizer must send a set-answer instruction)"
            reasons.append(detail)
        elif not sent:
            reasons.append(f"Organizer scoring update for Game {game_day.isoformat()} is not sent")
    return not reasons, reasons


def _truthy(value: Any) -> bool:
    return value is True or str(value).lower() == "true"


def _run_json(command: list[str]) -> Any:
    output = subprocess.run(command, check=True, capture_output=True, text=True).stdout
    return json.loads(output) if output.strip() else []


def _bq(query: str, **parameters: str) -> list[dict[str, Any]]:
    command = ["bq", f"--project_id={PROJECT_ID}", "query", "--use_legacy_sql=false", "--format=json", "--quiet"]
    command += [f"--parameter={name}:STRING:{value}" for name, value in parameters.items()]
    return _run_json([*command, query])


def gather(check: str, day: date) -> tuple[list[Execution], dict[str, Any] | None, list[dict[str, Any]]]:
    """Read status-only production state. Never select Player-identifying columns."""

    raw = _run_json([
        "gcloud", "run", "jobs", "executions", "list", f"--job={JOB_FOR_CHECK[check]}",
        f"--region={REGION}", f"--project={PROJECT_ID}", "--limit=60", "--format=json",  # ~2 months, so a past --day can be re-checked
    ])
    executions = [normalize_execution(item) for item in raw]
    game_day = day if check == "publish" else previous_weekday(day)
    games = _bq(
        f"SELECT id, status, publication_mode, correct_option IS NOT NULL AS answered "
        f"FROM `{DATASET}.games` WHERE day = DATE(@day)",
        day=game_day.isoformat(),
    )
    game = games[0] if games else None
    key = f"publication:{game_day.isoformat()}" if check == "publish" else f"scoring-update:{game['id']}" if game else ""
    outbound = (
        _bq(f"SELECT status FROM `{DATASET}.outbound_messages` WHERE idempotency_key = @key", key=key) if key else []
    )
    return executions, game, outbound


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("check", choices=sorted(JOB_FOR_CHECK))
    parser.add_argument("--day", type=date.fromisoformat, default=None, help="Mountain-time Day (default: today)")
    args = parser.parse_args(argv)
    day = args.day or datetime.now(MOUNTAIN_TIME).date()

    executions, game, outbound = gather(args.check, day) if is_weekday(day) else ([], None, [])
    ok, reasons = evaluate(args.check, day, executions, game, outbound)
    print(f"check={args.check} day={day.isoformat()} result={'pass' if ok else 'fail'}")
    for reason in reasons:
        print(f"- {reason}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
