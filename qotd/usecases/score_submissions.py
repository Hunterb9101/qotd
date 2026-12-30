"""Score Player Submissions and report results."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict

from qotd.domain.dates import MOUNTAIN_TIME, next_scoring_day, previous_game_day, question_subject
from qotd.domain.clock import Clock, SystemClock
from qotd.domain.models import ScoreboardLine, OPTION_LABELS, SubmissionCandidate, StoredQuestion
from qotd.domain.canonical import (
    OUTBOUND_PENDING,
    SCORE_EVENT_AUTOMATIC,
    Game,
    OutboundMessage,
    ScoreEvent,
    Submission,
    gmail_message_key,
    new_id,
)
from qotd.domain.scoring import (
    AnswerInterpretation,
    ScoredReply,
    ScoringResult,
    parse_deterministic_answer,
    parse_iso_datetime,
    select_latest_eligible_replies,
)
from qotd.external.email.core import ParsedEmailMessage
from qotd.external.email.runtime import GmailAdapter, build_organizer_update_body, search_messages, send_gmail_message
from qotd.external.llm.core import LLMClient
from qotd.external.storage.canonical import CanonicalState
from qotd.usecases.get_question_history import load_question_for_game_date
from qotd.usecases.deliver_outbound_message import deliver_outbound_message


MessageFetcher = Callable[[str], list[ParsedEmailMessage]]
AnswerInterpreterFactory = Callable[[StoredQuestion], Callable[[str], AnswerInterpretation]]
DEFAULT_INTERPRET_ANSWER_PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "interpret_answer.md"
REPLY_SUBJECT_PREFIX_RE = re.compile(r"^(?:(?:re|fw|fwd):\s*)+", re.IGNORECASE)


class AnswerInterpretationOutput(BaseModel):
    """Structured answer interpretation returned by an LLM."""

    model_config = ConfigDict(extra="forbid")

    option: Literal["A", "B", "C", "D", "UNKNOWN"]
    needs_review: bool


@dataclass(frozen=True)
class LLMAnswerInterpreter:
    """Interpret freeform QOTD replies using a provider-neutral LLM client."""

    llm_client: LLMClient
    question: StoredQuestion
    prompt_path: Path = DEFAULT_INTERPRET_ANSWER_PROMPT_PATH
    max_output_tokens: int = 200
    usecase_run_id: str = ""

    def __call__(self, body_text: str) -> AnswerInterpretation:
        """Interpret one Player Submission as A/B/C/D/UNKNOWN."""

        payload = {
            "question": {
                "prompt": self.question.prompt,
                "options": {label: self.question.options[label] for label in OPTION_LABELS},
            },
            "reply_text": body_text,
        }
        data = self.llm_client.create_structured_response(
            prompt_path=self.prompt_path,
            payload=payload,
            response_model=AnswerInterpretationOutput,
            schema_name="qotd_answer_interpretation",
            max_output_tokens=self.max_output_tokens,
            use_case="score_responses",
            usecase_run_id=self.usecase_run_id or new_id(),
        )
        needs_review = data.needs_review or data.option == "UNKNOWN"
        return AnswerInterpretation(option=data.option, needs_review=needs_review)


@dataclass(frozen=True)
class ScoreResponsesConfig:
    """Runtime config for the morning response scoring workflow."""

    scoring_date: date | None
    sender: str
    organizer: str
    gmail_user: str
    oauth_client_id: str
    oauth_client_secret: str
    oauth_refresh_token: str
    state_store: object
    game_date: date | None = None
    answer_interpreter_factory: AnswerInterpreterFactory | None = None
    dry_run: bool = False
    usecase_run_id: str | None = None
    clock: Clock = field(default_factory=SystemClock)


@dataclass(frozen=True)
class ScoreResponsesResult:
    """Result of the response scoring workflow."""

    question: StoredQuestion
    scoring: ScoringResult
    reply_count: int
    organizer_update_body: str
    organizer_message_id: str
    gmail_query: str
    skipped_reason: str | None = None


def today_mountain(clock: Clock | None = None) -> date:
    """Return today's date in Mountain time."""

    return (clock or SystemClock()).now().astimezone(MOUNTAIN_TIME).date()


def gmail_reply_query(*, game_date: date, scoring_date: date) -> str:
    """Build a dated Gmail search query for QOTD replies."""

    # Gmail date search is day-granular; exact send/cutoff times are filtered in code.
    after = game_date.strftime("%Y/%m/%d")
    before = (scoring_date + timedelta(days=1)).strftime("%Y/%m/%d")
    return f'subject:"{question_subject(game_date)}" after:{after} before:{before}'


def is_question_reply_subject(subject: str, *, game_date: str) -> bool:
    """Return whether a reply subject belongs to the dated QOTD question."""

    normalized = REPLY_SUBJECT_PREFIX_RE.sub("", subject.strip())
    return normalized == question_subject(game_date)


def collect_reply_candidates(
    messages: list[ParsedEmailMessage],
    *,
    question: StoredQuestion,
    sender: str,
) -> list[SubmissionCandidate]:
    """Convert parsed messages into reply candidates for a question."""

    question_sent_at = parse_iso_datetime(question.created_at)
    candidates: list[SubmissionCandidate] = []
    for parsed in messages:
        if parsed.sender_email == sender.lower():
            continue
        if not is_question_reply_subject(parsed.subject, game_date=question.game_date):
            continue
        if parsed.sent_at is not None and parsed.sent_at.replace(tzinfo=parsed.sent_at.tzinfo or UTC) <= question_sent_at:
            continue
        try:
            candidates.append(GmailAdapter.build_reply_candidate(parsed, game_date=question.game_date))
        except ValueError:
            continue
    return candidates


def retained_submissions(state: CanonicalState, *, starts_on: date, ends_on: date) -> dict[str, Submission]:
    """Return retained Submissions for a range of Days, keyed by source message."""

    return {
        item.source_message_key: item
        for item in state.find_submissions_between(starts_on=starts_on, ends_on=ends_on)
    }


def collect_submissions(
    *, state: CanonicalState, game: Game, replies: list[SubmissionCandidate], collected_at: datetime,
    retained: dict[str, Submission],
) -> dict[str, Submission]:
    """Persist newly discovered Player Submissions, including late and superseded records.

    Each write is a multi-second BigQuery transaction, so replies in ``retained`` are not written again.
    """

    submissions: dict[str, Submission] = {}
    for reply in replies:
        message_key = gmail_message_key(reply.gmail_message_id)
        if message_key in retained:
            submissions[message_key] = retained[message_key]
            continue
        player = state.create_or_find_player(email=reply.sender_email)
        received_at = parse_iso_datetime(reply.received_at)
        recorded = state.record_submission(
            Submission(
                id=new_id(), source_message_key=message_key, game_id=game.id,
                player_id=player.id, body_text=reply.body_text, received_at=received_at,
                is_eligible=received_at < game.deadline_at, created_at=collected_at, updated_at=collected_at,
            )
        )
        submissions[recorded.source_message_key] = recorded
    return submissions


def collect_recent_submissions(
    *, state: CanonicalState, fetch_messages: MessageFetcher, scoring_day: date, sender: str,
    collected_at: datetime,
) -> None:
    """Collect recent late Submissions for the current and preceding Series."""

    current_start = scoring_day.replace(day=1)
    preceding_start = (current_start - timedelta(days=1)).replace(day=1)
    retained = retained_submissions(state, starts_on=preceding_start, ends_on=scoring_day)
    for game in state.find_games_between(starts_on=preceding_start, ends_on=scoring_day):
        if game.status == "pending" or game.question_prompt is None or game.question_options is None:
            continue
        question = StoredQuestion(
            game_date=game.day.isoformat(), prompt=game.question_prompt, options=game.question_options,
            correct_option=game.correct_option or "", source_note=game.answer_source_note or "",
            source_url=game.answer_source_url or "", source=game.publication_mode,
            gmail_message_id=game.publication_message_key or "", created_at=(game.published_at or game.created_at).isoformat(),
        )
        replies = collect_reply_candidates(
            fetch_messages(gmail_reply_query(game_date=game.day, scoring_date=scoring_day)), question=question, sender=sender
        )
        collect_submissions(
            state=state, game=game, replies=replies, collected_at=collected_at, retained=retained
        )


def collect_submissions_for_day(
    *, state: CanonicalState, game_day: date, sender: str, fetch_messages: MessageFetcher,
    clock: Clock | None = None,
) -> tuple[Submission, ...]:
    """Collect a specified Day's Submissions for an audit without scoring its Game."""

    game = state.find_game(day=game_day)
    if game is None:
        raise RuntimeError(f"No Game found for {game_day.isoformat()}")
    question = load_question_for_game_date(state, game_day)
    current_time = (clock or SystemClock()).now()
    replies = collect_reply_candidates(
        fetch_messages(
            gmail_reply_query(game_date=game_day, scoring_date=current_time.astimezone(MOUNTAIN_TIME).date())
        ),
        question=question,
        sender=sender,
    )
    return tuple(
        collect_submissions(
            state=state, game=game, replies=replies, collected_at=current_time,
            retained=retained_submissions(state, starts_on=game_day, ends_on=game_day),
        ).values()
    )


def score_responses(
    config: ScoreResponsesConfig,
    *,
    fetch_messages: MessageFetcher | None = None,
) -> ScoreResponsesResult:
    """Collect, score, persist, and send the organizer scoring update."""

    current_time = config.clock.now()
    usecase_run_id = config.usecase_run_id or new_id()
    if config.game_date is None:
        scoring_date = config.scoring_date or today_mountain(config.clock)
        game_date = previous_game_day(scoring_date)
    else:
        game_date = config.game_date
        scoring_date = config.scoring_date or next_scoring_day(game_date)

    if not isinstance(config.state_store, CanonicalState):
        raise TypeError("canonical Game state is required")
    question = load_question_for_game_date(config.state_store, game_date)
    query = gmail_reply_query(game_date=game_date, scoring_date=scoring_date)
    if fetch_messages is None and config.dry_run:
        def fetch_messages(_query: str) -> list[ParsedEmailMessage]:
            return []
    if fetch_messages is None:
        def fetch_messages(gmail_query: str) -> list[ParsedEmailMessage]:
            return search_messages(
                user_id=config.gmail_user,
                oauth_client_id=config.oauth_client_id,
                oauth_client_secret=config.oauth_client_secret,
                oauth_refresh_token=config.oauth_refresh_token,
                query=gmail_query,
            )
    collect_recent_submissions(
        state=config.state_store, fetch_messages=fetch_messages, scoring_day=scoring_date, sender=config.sender,
        collected_at=current_time,
    )
    if not question.correct_option:
        body = (
            f"QOTD scoring skipped for {question.game_date}.\n\n"
            "The Game does not have an Answer yet. "
            "Send an Answer instruction before rerunning scoring.\n\n"
            "Expected template:\n"
            "Action: set-answer\n"
            f"Day: {question.game_date}\n"
            "Correct option: C\n"
            "Source URL: https://example.com/source-for-answer\n"
        )
        game = config.state_store.find_game(day=game_date)
        if game is None:
            raise RuntimeError(f"No Game found for {game_date.isoformat()}")
        existing_intent = config.state_store.find_outbound_message(idempotency_key=f"missing-answer:{game.id}")
        intent = existing_intent or config.state_store.record_outbound_message(
                OutboundMessage(
                    id=new_id(),
                    idempotency_key=f"missing-answer:{game.id}",
                    message_type="organizer_scoring_update",
                    recipient=config.organizer,
                    subject=f"QOTD scoring skipped - {game_date.isoformat()}",
                    body_text=body,
                    status=OUTBOUND_PENDING,
                    created_at=current_time,
                    game_id=game.id,
                )
        )
        if config.dry_run:
            organizer_message_id = intent.id
        else:
            assert fetch_messages is not None
            organizer_message_id = deliver_outbound_message(
                state=config.state_store,
                intent=intent,
                sender=config.sender,
                fetch_messages=fetch_messages,
                send_message=lambda message: send_gmail_message(
                    message, user_id=config.gmail_user, oauth_client_id=config.oauth_client_id,
                    oauth_client_secret=config.oauth_client_secret, oauth_refresh_token=config.oauth_refresh_token,
                ),
                is_new=existing_intent is None,
                clock=config.clock,
            )
        return ScoreResponsesResult(
            question=question,
            scoring=ScoringResult(
                game_date=question.game_date,
                correct=(),
                incorrect=(),
                needs_review=(),
                skipped_processing_keys=(),
                standings=(),
            ),
            reply_count=0,
            organizer_update_body=body,
            organizer_message_id=organizer_message_id,
            gmail_query=query,
            skipped_reason="missing_correct_answer",
        )
    if fetch_messages is None:
        def fetch_messages(gmail_query: str) -> list[ParsedEmailMessage]:
            return search_messages(
                user_id=config.gmail_user,
                oauth_client_id=config.oauth_client_id,
                oauth_client_secret=config.oauth_client_secret,
                oauth_refresh_token=config.oauth_refresh_token,
                query=gmail_query,
            )

    replies = collect_reply_candidates(fetch_messages(query), question=question, sender=config.sender)
    interpret_answer = None
    if config.answer_interpreter_factory is not None:
        ai_interpret_answer = config.answer_interpreter_factory(question)
        if isinstance(ai_interpret_answer, LLMAnswerInterpreter):
            ai_interpret_answer = replace(ai_interpret_answer, usecase_run_id=usecase_run_id)

        def interpret_answer(body_text: str) -> AnswerInterpretation:
            deterministic = parse_deterministic_answer(body_text)
            if not deterministic.needs_review:
                return deterministic
            return ai_interpret_answer(body_text)

    scoring_interpreter = parse_deterministic_answer if interpret_answer is None else interpret_answer
    game = config.state_store.find_game(day=game_date)
    if game is None:
        raise RuntimeError(f"No Game found for {game_date.isoformat()}")
    submissions_by_message_key = collect_submissions(
        state=config.state_store, game=game, replies=replies, collected_at=current_time,
        retained=retained_submissions(config.state_store, starts_on=game_date, ends_on=game_date),
    )
    events: list[ScoreEvent] = []
    scored_event_emails: list[tuple[ScoreEvent, str]] = []
    correct: list[ScoredReply] = []
    incorrect: list[ScoredReply] = []
    needs_review: list[ScoredReply] = []
    selected_replies = select_latest_eligible_replies(replies, cutoff_at=game.deadline_at)
    for reply in selected_replies.values():
        submission = submissions_by_message_key[gmail_message_key(reply.gmail_message_id)]
        interpretation = scoring_interpreter(submission.body_text)
        points = int(not interpretation.needs_review and interpretation.option == question.correct_option)
        event = ScoreEvent(
            id=new_id(),
            idempotency_key=f"automatic:{game.id}:{submission.id}",
            player_id=submission.player_id,
            series_id=game.series_id,
            event_type=SCORE_EVENT_AUTOMATIC,
            points_delta=points,
            created_at=current_time,
            game_id=game.id,
            submission_id=submission.id,
        )
        events.append(event)
        email = next(reply.sender_email for reply in replies if gmail_message_key(reply.gmail_message_id) == submission.source_message_key)
        gmail_message_id = next(reply.gmail_message_id for reply in replies if gmail_message_key(reply.gmail_message_id) == submission.source_message_key)
        scored_reply = ScoredReply(
            email=email,
            gmail_message_id=gmail_message_id,
            interpreted_option=interpretation.option,
            points_awarded=points,
            needs_review=interpretation.needs_review,
        )
        (needs_review if interpretation.needs_review else correct if points else incorrect).append(scored_reply)
        scored_event_emails.append((event, email))
    standings = _scoreboard_after_events(
        state=config.state_store, game=game, scored_event_emails=scored_event_emails,
    )
    scoring = ScoringResult(
        game_date=question.game_date,
        correct=tuple(correct),
        incorrect=tuple(incorrect),
        needs_review=tuple(needs_review),
        skipped_processing_keys=(),
        standings=standings,
    )
    generations = config.state_store.find_recent_question_generations(through=game_date)
    is_generated = bool(generations) and generations[0].game_id == game.id
    body = build_organizer_update_body(
        question,
        scoring,
        code_commit=generations[0].code_commit if is_generated else None,
        previous_code_commit=generations[1].code_commit if is_generated and len(generations) > 1 else None,
    )
    update_key = f"scoring-update:{game.id}"
    existing_intent = config.state_store.find_outbound_message(idempotency_key=update_key)
    intent = existing_intent or OutboundMessage(
        id=new_id(),
        idempotency_key=update_key,
        message_type="organizer_scoring_update",
        recipient=config.organizer,
        subject=f"QOTD scoring update - {game_date.isoformat()}",
        body_text=body,
        status=OUTBOUND_PENDING,
        created_at=current_time,
        game_id=game.id,
    )
    config.state_store.score_game(
        replace(game, scored_at=current_time),
        score_events=tuple(events),
        outbound_messages=() if existing_intent is not None else (intent,),
    )
    if config.dry_run:
        organizer_message_id = intent.id
    else:
        assert fetch_messages is not None
        organizer_message_id = deliver_outbound_message(
            state=config.state_store,
            intent=intent,
            sender=config.sender,
            fetch_messages=fetch_messages,
            send_message=lambda message: send_gmail_message(
                message, user_id=config.gmail_user, oauth_client_id=config.oauth_client_id,
                oauth_client_secret=config.oauth_client_secret, oauth_refresh_token=config.oauth_refresh_token,
            ),
            is_new=existing_intent is None,
            clock=config.clock,
        )
    return ScoreResponsesResult(
        question=question,
        scoring=scoring,
        reply_count=len(replies),
        organizer_update_body=body,
        organizer_message_id=organizer_message_id,
        gmail_query=query,
    )


def _scoreboard_after_events(
    *, state: CanonicalState, game: Game, scored_event_emails: list[tuple[ScoreEvent, str]],
) -> tuple[ScoreboardLine, ...]:
    """Render the Scoreboard that the scoring transaction will commit."""

    scores = {entry.email: entry.score for entry in state.read_scoreboard(series_id=game.series_id)}
    for event, email in scored_event_emails:
        scores[email] = scores.get(email, 0) + event.points_delta
    return tuple(
        ScoreboardLine(series=game.day.strftime("%m%y"), email=email, points=points)
        for email, points in sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    )
