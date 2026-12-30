"""Acceptance coverage for an automated daily Game cycle."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from qotd.domain.canonical import GAME_SCORED, Submission, gmail_message_key
from qotd.domain.models import Question
from qotd.domain.scoring import AnswerInterpretation
from qotd.external.email.core import ParsedEmailMessage
from qotd.external.storage.memory import InMemoryAdapter
from qotd.usecases.score_submissions import ScoreResponsesConfig, score_responses
from qotd.usecases.send_question import SendQuestionConfig, send_question
from tests.acceptance.harness.clock import FixedClock


def _question(day: date, prompt: str) -> Question:
    return Question(
        game_date=day.isoformat(),
        prompt=prompt,
        options={"A": "Alpha", "B": "Bravo", "C": "Charlie", "D": "Delta"},
        correct_option="A",
        source_note="A reliable source confirms Alpha.",
        source_url="https://example.com/alpha",
    )


def _send_config(
    *, state: InMemoryAdapter, game_day: date, clock: FixedClock, prompt: str
) -> SendQuestionConfig:
    return SendQuestionConfig(
        game_date=game_day,
        sender="organizer@example.com",
        gmail_user="organizer@example.com",
        oauth_client_id="client",
        oauth_client_secret="secret",
        oauth_refresh_token="token",
        google_group_email="players@example.com",
        state_store=state,
        question_generator=lambda day, _state: _question(day, prompt),
        dry_run=True,
        clock=clock,
    )


@pytest.mark.behavior("daily-game-cycle")
def test_automated_daily_game_cycle_scores_submissions_and_recaps_results() -> None:
    game_day = date(2026, 8, 10)
    scoring_day = date(2026, 8, 11)
    publication_clock = FixedClock(datetime(2026, 8, 10, 18, tzinfo=UTC))
    scoring_clock = FixedClock(datetime(2026, 8, 11, 14, tzinfo=UTC))
    next_publication_clock = FixedClock(datetime(2026, 8, 11, 18, tzinfo=UTC))
    state = InMemoryAdapter(clock=publication_clock)

    publication = send_question(
        _send_config(
            state=state,
            game_day=game_day,
            clock=publication_clock,
            prompt="Which radio call-sign alphabet word represents A?",
        ),
        fetch_messages=lambda _query: [],
    )

    assert publication.recipient_count == 1
    assert "Which radio call-sign alphabet word represents A?" in publication.email_body
    assert all(f"{label}." in publication.email_body for label in "ABCD")
    assert "The Answer" not in publication.email_body

    subject = "QOTD - 08-10-26"
    replies = [
        ParsedEmailMessage(
            "ada-first", "ada-thread", "ada@example.com", subject,
            datetime(2026, 8, 10, 20, tzinfo=UTC), "B",
        ),
        ParsedEmailMessage(
            "ada-latest", "ada-thread", "ada@example.com", f"Re: {subject}",
            datetime(2026, 8, 11, 12, 59, tzinfo=UTC), "The first option, Alpha",
        ),
        ParsedEmailMessage(
            "ben-answer", "ben-thread", "ben@example.com", f"Re: {subject}",
            datetime(2026, 8, 11, 12, 30, tzinfo=UTC), "B",
        ),
        ParsedEmailMessage(
            "grace-late", "grace-thread", "grace@example.com", f"Re: {subject}",
            datetime(2026, 8, 11, 13, 0, tzinfo=UTC), "A",
        ),
        ParsedEmailMessage(
            "lin-review", "lin-thread", "lin@example.com", f"Re: {subject}",
            datetime(2026, 8, 11, 12, 45, tzinfo=UTC), "Either A or B",
        ),
    ]

    def scripted_interpreter(body_text: str) -> AnswerInterpretation:
        if body_text == "The first option, Alpha":
            return AnswerInterpretation(option="A", needs_review=False)
        return AnswerInterpretation(option="UNKNOWN", needs_review=True)

    scoring = score_responses(
        ScoreResponsesConfig(
            scoring_date=scoring_day,
            game_date=game_day,
            sender="organizer@example.com",
            organizer="organizer@example.com",
            gmail_user="organizer@example.com",
            oauth_client_id="client",
            oauth_client_secret="secret",
            oauth_refresh_token="token",
            state_store=state,
            answer_interpreter_factory=lambda _question: scripted_interpreter,
            dry_run=True,
            clock=scoring_clock,
        ),
        fetch_messages=lambda _query: replies,
    )

    game = state.find_game(day=game_day)
    assert game is not None
    assert game.status == GAME_SCORED
    assert game.deadline_at == datetime(2026, 8, 11, 7, tzinfo=game.deadline_at.tzinfo)
    assert {item.ineligibility_reason for item in state.submissions.values()} == {None, "late", "superseded"}
    assert len(state.score_events) == 3
    assert [reply.email for reply in scoring.scoring.correct] == ["ada@example.com"]
    assert [reply.email for reply in scoring.scoring.incorrect] == ["ben@example.com"]
    assert [reply.email for reply in scoring.scoring.needs_review] == ["lin@example.com"]
    assert "Answer: A. Alpha" in scoring.organizer_update_body
    assert "- ada@example.com" in scoring.organizer_update_body
    assert "- ben@example.com: B" in scoring.organizer_update_body
    assert "- lin@example.com: UNKNOWN" in scoring.organizer_update_body
    assert "- grace@example.com: 0" in scoring.organizer_update_body

    following_publication = send_question(
        _send_config(
            state=state,
            game_day=scoring_day,
            clock=next_publication_clock,
            prompt="Which radio call-sign alphabet word represents B?",
        ),
        fetch_messages=lambda _query: [],
    )

    assert "The Answer on 2026-08-10 is A. Alpha" in following_publication.email_body
    assert "Points earned:\n- ada@example.com" in following_publication.email_body
    assert "1. ada@example.com — 1" in following_publication.email_body
    assert "2. ben@example.com — 0" in following_publication.email_body
    assert "3. grace@example.com — 0" in following_publication.email_body
    assert "4. lin@example.com — 0" in following_publication.email_body
    assert "Which radio call-sign alphabet word represents B?" in following_publication.email_body


class _WriteCountingAdapter(InMemoryAdapter):
    """Record which source messages scoring writes as Submissions."""

    def __init__(self, *, clock: FixedClock) -> None:
        super().__init__(clock=clock)
        self.written: list[str] = []

    def record_submission(self, submission: Submission) -> Submission:
        self.written.append(submission.source_message_key)
        return super().record_submission(submission)


@pytest.mark.behavior("daily-game-cycle")
def test_daily_scoring_records_only_submissions_that_are_not_already_retained() -> None:
    days = (date(2026, 8, 10), date(2026, 8, 11), date(2026, 8, 12))
    state = _WriteCountingAdapter(clock=FixedClock(datetime(2026, 8, 10, 18, tzinfo=UTC)))
    mailbox: list[ParsedEmailMessage] = []

    def reply(message_id: str, email: str, day: date, sent_at: datetime) -> None:
        mailbox.append(
            ParsedEmailMessage(message_id, "thread", email, f"Re: QOTD - {day:%m-%d-%y}", sent_at, "A")
        )

    def publish_and_score(game_day: date, scoring_day: date) -> list[str]:
        send_question(
            _send_config(
                state=state, game_day=game_day, prompt="Which word represents A?",
                clock=FixedClock(datetime(2026, 8, game_day.day, 18, tzinfo=UTC)),
            ),
            fetch_messages=lambda _query: [],
        )
        reply(f"ada-{game_day.day}", "ada@example.com", game_day, datetime(2026, 8, game_day.day, 20, tzinfo=UTC))
        state.written.clear()
        score_responses(
            ScoreResponsesConfig(
                scoring_date=scoring_day, game_date=game_day, sender="organizer@example.com",
                organizer="organizer@example.com", gmail_user="organizer@example.com",
                oauth_client_id="client", oauth_client_secret="secret", oauth_refresh_token="token",
                state_store=state, dry_run=True,
                clock=FixedClock(datetime(2026, 8, scoring_day.day, 14, tzinfo=UTC)),
            ),
            fetch_messages=lambda _query: mailbox,
        )
        return list(state.written)

    assert publish_and_score(days[0], days[1]) == [gmail_message_key("ada-10")]

    reply("grace-late", "grace@example.com", days[0], datetime(2026, 8, 11, 15, tzinfo=UTC))

    assert sorted(publish_and_score(days[1], days[2])) == sorted(
        [gmail_message_key("ada-11"), gmail_message_key("grace-late")]
    )
    late = next(
        item for item in state.submissions.values() if item.source_message_key == gmail_message_key("grace-late")
    )
    assert late.ineligibility_reason == "late"
    assert [event.points_delta for event in state.score_events.values()] == [1, 1]
