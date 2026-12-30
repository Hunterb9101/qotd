"""Acceptance coverage for tracing a generated Question to its code version."""

from __future__ import annotations

import os
import subprocess
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from qotd.domain.models import Question
from qotd.external.storage.memory import InMemoryAdapter
from qotd.usecases.publish_game import publish_manual_game
from qotd.usecases.score_submissions import ScoreResponsesConfig, score_responses
from qotd.usecases.send_question import SendQuestionConfig, send_question
from tests.acceptance.harness.clock import FixedClock


FIRST_DAY = date(2026, 8, 10)
SECOND_DAY = date(2026, 8, 11)
OLD_COMMIT = "a" * 40
NEW_COMMIT = "b" * 40


def _question(day: date) -> Question:
    return Question(
        game_date=day.isoformat(), prompt="Which word represents A?",
        options={"A": "Alpha", "B": "Bravo", "C": "Charlie", "D": "Delta"}, correct_option="A",
        source_note="Source.", source_url="https://example.com/alpha",
    )


def _publish(state: InMemoryAdapter, day: date, code_commit: str | None) -> None:
    send_question(
        SendQuestionConfig(
            game_date=day, sender="organizer@example.com", gmail_user="organizer@example.com",
            oauth_client_id="client", oauth_client_secret="secret", oauth_refresh_token="token",
            google_group_email="players@example.com", state_store=state, dry_run=True,
            question_generator=lambda game_date, _state: _question(game_date),
            clock=FixedClock(datetime(2026, 8, day.day, 18, tzinfo=UTC)),
            usecase_run_id=f"run-{day.day}", code_commit=code_commit,
        ),
        fetch_messages=lambda _query: [],
    )


def _organizer_update(state: InMemoryAdapter, day: date) -> str:
    return score_responses(
        ScoreResponsesConfig(
            scoring_date=None, game_date=day, sender="organizer@example.com", organizer="organizer@example.com",
            gmail_user="organizer@example.com", oauth_client_id="client", oauth_client_secret="secret",
            oauth_refresh_token="token", state_store=state, dry_run=True,
            clock=FixedClock(datetime(2026, 8, day.day + 1, 14, tzinfo=UTC)),
        ),
        fetch_messages=lambda _query: [],
    ).organizer_update_body


@pytest.mark.behavior("question-generation-provenance")
def test_published_question_records_its_commit_and_use_case_run() -> None:
    state = InMemoryAdapter()

    _publish(state, FIRST_DAY, OLD_COMMIT)

    game = state.find_game(day=FIRST_DAY)
    assert game is not None
    generation = state.question_generations[game.id]
    assert (generation.code_commit, generation.usecase_run_id) == (OLD_COMMIT, "run-10")


@pytest.mark.behavior("question-generation-provenance")
def test_organizer_update_reports_only_a_changed_code_version() -> None:
    state = InMemoryAdapter()
    _publish(state, FIRST_DAY, OLD_COMMIT)
    _publish(state, SECOND_DAY, NEW_COMMIT)
    _publish(state, date(2026, 8, 12), NEW_COMMIT)

    assert "Code version: aaaaaaa\n" in _organizer_update(state, FIRST_DAY)
    assert "Code version: bbbbbbb (changed from aaaaaaa)\n" in _organizer_update(state, SECOND_DAY)
    assert "Code version: bbbbbbb\n" in _organizer_update(state, date(2026, 8, 12))


@pytest.mark.behavior("question-generation-provenance")
def test_manual_question_has_no_code_version() -> None:
    state = InMemoryAdapter()
    _publish(state, FIRST_DAY, OLD_COMMIT)
    published_at = datetime(2026, 8, 11, 18, tzinfo=UTC)
    game = publish_manual_game(
        state=state, game_day=SECOND_DAY, question=_question(SECOND_DAY), message_id="manual",
        published_at=published_at,
    )
    state.games[game.id] = replace(game, correct_option="A")

    assert game.id not in state.question_generations
    assert "Code version" not in _organizer_update(state, SECOND_DAY)


@pytest.mark.behavior("question-generation-provenance")
def test_question_is_published_when_the_commit_is_unknown() -> None:
    state = InMemoryAdapter()

    _publish(state, FIRST_DAY, None)

    game = state.find_game(day=FIRST_DAY)
    assert game is not None
    assert state.question_generations[game.id].code_commit is None
    assert "Code version" not in _organizer_update(state, FIRST_DAY)


@pytest.mark.behavior("question-generation-provenance")
def test_deployment_gives_every_job_its_commit(tmp_path: Path) -> None:
    log = tmp_path / "environments"
    gcloud = tmp_path / "gcloud"
    gcloud.write_text(
        '#!/usr/bin/env bash\nfor argument in "$@"; do\n'
        '  case "$argument" in --env-vars-file=*) echo "job $4"; cat "${argument#*=}" ;; esac\n'
        f'done >> "{log}"\n'
    )
    gcloud.chmod(0o755)

    subprocess.run(
        ["bash", "infra/cloud-run/deploy.sh"], check=True, capture_output=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "IMAGE_TAG": NEW_COMMIT,
             "MANAGE_SCHEDULERS": "false"},
    )

    environments = log.read_text().split("job ")[1:]
    assert [environment.splitlines()[0] for environment in environments] == ["qotd-morning", "qotd-publish"]
    assert all(f'\nQOTD_CODE_COMMIT: "{NEW_COMMIT}"\n' in environment for environment in environments)
    assert all("\nBIGQUERY_DATASET: qotd\n" in environment for environment in environments)
