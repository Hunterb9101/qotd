"""Manual Score Event workflow."""

from __future__ import annotations

import calendar
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from email.message import EmailMessage
from typing import Callable

from qotd.domain.contacts import normalize_email_addresses
from qotd.domain.canonical import (
    INSTRUCTION_APPLIED,
    INSTRUCTION_REJECTED,
    OUTBOUND_PENDING,
    OutboundMessage,
    OrganizerInstruction, Player, ScoreEvent, SCORE_EVENT_MANUAL,
    gmail_message_key,
    new_id,
)
from qotd.domain.dates import QUESTION_SUBJECT_PREFIX, monthly_series
from qotd.domain.models import ManualScoreEvent, ScoreboardLine
from qotd.presentation.emails import MANUAL_SCORE_EVENT_RESULT_SUBJECT, ORGANIZER_OUTCOME_SUBJECTS
from qotd.usecases.ports import ParsedEmailMessage
from qotd.external.email.runtime import build_organizer_email, mark_gmail_message_read, search_messages, send_gmail_message
from qotd.usecases.ports import CanonicalState
from qotd.usecases.record_score_event import ManualScoreEventRequest, record_score_event
from qotd.usecases.parse_organizer_instruction import QUOTED_HISTORY_PREFIXES, parse_organizer_instruction_payload
from qotd.usecases.deliver_outbound_message import deliver_outbound_message


@dataclass(frozen=True)
class ManualScoreEventConfig:
    """Configuration for recording one manual Score Event."""

    email: str
    points_delta: int
    reason: str
    state_store: object
    game_date: date | None = None
    series: str | None = None
    source_gmail_message_id: str = ""
    idempotency_key: str | None = None
    organizer_instruction: OrganizerInstruction | None = None
    dry_run: bool = False


@dataclass(frozen=True)
class ManualScoreEventResult:
    """Result of a manual Score Event attempt."""

    manual_score_event: ManualScoreEvent
    player_score: ScoreboardLine
    scoreboard: tuple[ScoreboardLine, ...]
    applied: bool



@dataclass(frozen=True)
class ParsedManualScoreEventRequest:
    """Structured Manual Score Event data parsed from an Organizer Instruction."""

    player_email: str
    points_delta: int
    reason: str
    game_date: date | None = None
    series: str | None = None
    source_gmail_message_id: str = ""
    idempotency_key: str | None = None


@dataclass(frozen=True)
class ProcessManualScoreEventEmailsConfig:
    """Configuration for processing Manual Score Event Organizer Instructions."""

    sender: str
    gmail_user: str
    organizer_emails: tuple[str, ...]
    oauth_client_id: str
    oauth_client_secret: str
    oauth_refresh_token: str
    state_store: CanonicalState
    query: str = "is:unread"
    max_results: int = 25
    dry_run: bool = False


@dataclass(frozen=True)
class ManualScoreEventEmailProcessingResult:
    """Result for one Manual Score Event Organizer Instruction."""

    message_id: str
    sender_email: str
    accepted: bool
    response_message_id: str
    status: str
    manual_score_event_result: ManualScoreEventResult | None = None


@dataclass(frozen=True)
class ProcessManualScoreEventEmailsResult:
    """Summary of one Manual Score Event processing run."""

    searched_query: str
    processed: tuple[ManualScoreEventEmailProcessingResult, ...]


def score_event_series(*, game_date: date | None, series: str | None) -> str:
    """Resolve the Series for a manual Score Event."""

    if game_date is None and series is None:
        raise ValueError("either game_date or series is required")
    if game_date is not None and series is not None:
        raise ValueError("provide only one of game_date or series")
    if series is not None:
        if len(series) != 4 or not series.isdigit():
            raise ValueError("series must use MMYY format")
        return series
    assert game_date is not None
    return monthly_series(game_date)


def build_manual_score_event_idempotency_key(
    *,
    email: str,
    reason: str,
    game_date: date | None,
    series: str,
) -> str:
    """Build the default idempotency key for a manual Score Event."""

    period = game_date.isoformat() if game_date is not None else series
    return f"manual:{period}:{email}:{reason}"


def question_exists(records: list[dict[str, object]], *, game_date: date) -> bool:
    """Return whether a stored question exists for a game date."""

    expected = game_date.isoformat()
    return any(record.get("game_date") == expected for record in records)


def parse_manual_score_event_email(body_text: str) -> ParsedManualScoreEventRequest:
    """Parse a plain-text Manual Score Event Organizer Instruction."""

    payload = parse_organizer_instruction_payload(body_text)
    if payload.action != "record-score-event":
        raise ValueError("Action must be record-score-event")
    fields = payload.fields

    player = fields.get("player", "")
    points_text = fields.get("points", "")
    reason = fields.get("reason", "")
    if not player:
        raise ValueError("Player is required")
    if not points_text:
        raise ValueError("Points is required")
    if not reason:
        raise ValueError("Reason is required")

    try:
        points_delta = int(points_text)
    except ValueError as error:
        raise ValueError("Points must be an integer") from error

    game_date_text = fields.get("day", "")
    month_text = fields.get("month", "")
    series_text = fields.get("series", "")
    if game_date_text and (month_text or series_text):
        raise ValueError("Use either Day or Series, not both")
    if month_text and series_text:
        raise ValueError("Use either Month or Series, not both")
    if not game_date_text and not month_text and not series_text:
        raise ValueError("Day or Series is required")

    game_date = date.fromisoformat(game_date_text) if game_date_text else None
    series = None
    if month_text:
        series = parse_month_series(month_text)
    elif series_text:
        series = series_text

    return ParsedManualScoreEventRequest(
        player_email=player,
        points_delta=points_delta,
        reason=reason,
        game_date=game_date,
        series=series,
        source_gmail_message_id=fields.get("gmail message id", ""),
        idempotency_key=fields.get("idempotency key") or None,
    )


def parse_month_series(value: str) -> str:
    """Parse MMYY or YYYY-MM month text into an MMYY score series."""

    stripped = value.strip()
    if len(stripped) == 4 and stripped.isdigit():
        return stripped
    month_date = date.fromisoformat(f"{stripped}-01")
    return monthly_series(month_date)


def record_manual_score_event(config: ManualScoreEventConfig) -> ManualScoreEventResult:
    """Record one manual Score Event and return the updated Scoreboard."""

    normalized_emails = normalize_email_addresses([config.email])
    if not normalized_emails:
        raise ValueError("email is required")
    email = normalized_emails[0]
    reason = config.reason.strip()
    if not reason:
        raise ValueError("reason is required")
    if config.points_delta == 0:
        raise ValueError("points_delta cannot be 0")

    series = score_event_series(game_date=config.game_date, series=config.series)
    idempotency_key = config.idempotency_key or build_manual_score_event_idempotency_key(
        email=email,
        reason=reason,
        game_date=config.game_date,
        series=series,
    )
    if isinstance(config.state_store, CanonicalState):
        if config.game_date is not None:
            game = config.state_store.find_game(day=config.game_date)
            if game is None:
                raise ValueError(f"no Game exists for {config.game_date.isoformat()}")
            series_id = game.series_id
        else:
            month = date(2000 + int(series[2:]), int(series[:2]), 1)
            series_record = config.state_store.create_or_find_series(
                name=month.strftime("%Y-%m"),
                starts_on=month,
                ends_on=month.replace(day=calendar.monthrange(month.year, month.month)[1]),
            )
            series_id = series_record.id
        source_message_id = config.source_gmail_message_id or idempotency_key
        instruction = config.organizer_instruction or OrganizerInstruction(
            id=new_id(), source_message_key=gmail_message_key(source_message_id), sender_email="organizer",
            subject="Manual Score Event", received_at=datetime.now(UTC), action="record-score-event",
            status=INSTRUCTION_APPLIED, processed_at=datetime.now(UTC),
        )
        existing_instruction = config.state_store.find_organizer_instruction(
            source_message_key=instruction.source_message_key
        )
        if existing_instruction is not None:
            scoreboard = config.state_store.read_scoreboard(series_id=series_id)
            player_score = next((item.score for item in scoreboard if item.email == email), 0)
            manual_score_event = ManualScoreEvent(
                series=series, email=email, points_delta=config.points_delta,
                source_gmail_message_id=source_message_id, idempotency_key=f"manual:{instruction.source_message_key}",
                reason=reason, created_at=existing_instruction.processed_at.isoformat(),
            )
            scoreboard_lines = tuple(ScoreboardLine(series=series, email=item.email, points=item.score) for item in scoreboard)
            return ManualScoreEventResult(
                manual_score_event=manual_score_event, player_score=ScoreboardLine(series=series, email=email, points=player_score),
                scoreboard=scoreboard_lines, applied=False,
            )
        event = record_score_event(
            state=config.state_store,
            request=ManualScoreEventRequest(
                player_email=email,
                points_delta=config.points_delta,
                reason=reason,
                series_id=series_id,
                organizer_instruction=instruction,
                game_day=config.game_date,
            ),
            created_at=datetime.now(UTC),
        )
        scoreboard = config.state_store.read_scoreboard(series_id=series_id)
        player_score = next(item.score for item in scoreboard if item.player_id == event.player_id)
        manual_score_event = ManualScoreEvent(
            series=series, email=email, points_delta=config.points_delta,
            source_gmail_message_id=source_message_id, idempotency_key=event.idempotency_key,
            reason=reason, created_at=event.created_at.isoformat(),
        )
        scoreboard_lines = tuple(ScoreboardLine(series=series, email=item.email, points=item.score) for item in scoreboard)
        return ManualScoreEventResult(
            manual_score_event=manual_score_event,
            player_score=ScoreboardLine(series=series, email=email, points=player_score),
            scoreboard=scoreboard_lines,
            applied=True,
        )
    raise TypeError("canonical Game state is required")


def _prepare_manual_score_event(
    config: ManualScoreEventConfig,
) -> tuple[Player, ScoreEvent, ManualScoreEventResult]:
    """Prepare a Manual Score Event and its response before the atomic commit."""

    if not isinstance(config.state_store, CanonicalState):
        raise TypeError("canonical Game state is required")
    normalized_emails = normalize_email_addresses([config.email])
    if not normalized_emails:
        raise ValueError("email is required")
    email = normalized_emails[0]
    reason = config.reason.strip()
    if not reason:
        raise ValueError("reason is required")
    if config.points_delta == 0:
        raise ValueError("points_delta cannot be 0")
    series = score_event_series(game_date=config.game_date, series=config.series)
    if config.game_date is not None:
        game = config.state_store.find_game(day=config.game_date)
        if game is None:
            raise ValueError(f"no Game exists for {config.game_date.isoformat()}")
        series_id = game.series_id
    else:
        month = date(2000 + int(series[2:]), int(series[:2]), 1)
        series_record = config.state_store.create_or_find_series(
            name=month.strftime("%Y-%m"), starts_on=month,
            ends_on=month.replace(day=calendar.monthrange(month.year, month.month)[1]),
        )
        series_id, game = series_record.id, None
    source_message_id = config.source_gmail_message_id or (config.idempotency_key or "manual-score-event")
    instruction = config.organizer_instruction
    if instruction is None:
        raise ValueError("an Organizer Instruction is required")
    player = Player(id=new_id(), email=email)
    event = ScoreEvent(
        id=new_id(), idempotency_key=f"manual:{instruction.source_message_key}", player_id=player.id,
        series_id=series_id, event_type=SCORE_EVENT_MANUAL, points_delta=config.points_delta,
        created_at=datetime.now(UTC), game_id=game.id if game else None,
        organizer_instruction_id=instruction.id, reason=reason,
    )
    existing = config.state_store.find_organizer_instruction(source_message_key=instruction.source_message_key)
    scoreboard = list(config.state_store.read_scoreboard(series_id=series_id))
    current_scores = {line.email: line.score for line in scoreboard}
    applied = existing is None
    if applied:
        current_scores[email] = current_scores.get(email, 0) + config.points_delta
    player_score = current_scores.get(email, 0)
    scoreboard_lines = tuple(
        ScoreboardLine(series=series, email=item_email, points=points)
        for item_email, points in sorted(current_scores.items(), key=lambda item: (-item[1], item[0]))
    )
    manual = ManualScoreEvent(
        series=series, email=email, points_delta=config.points_delta, source_gmail_message_id=source_message_id,
        idempotency_key=event.idempotency_key, reason=reason, created_at=event.created_at.isoformat(),
    )
    return player, event, ManualScoreEventResult(
        manual_score_event=manual, player_score=ScoreboardLine(series=series, email=email, points=player_score),
        scoreboard=scoreboard_lines, applied=applied,
    )


def build_manual_score_event_response_body(
    *,
    request_message: ParsedEmailMessage,
    result: ManualScoreEventResult | None,
    error: str | None = None,
) -> str:
    """Build the Organizer response body for a Manual Score Event request."""

    if error is not None:
        return (
            "Manual Score Event request rejected.\n\n"
            f"Message: {request_message.message_id}\n"
            f"Reason: {error}\n\n"
            "Expected template:\n"
            "Action: record-score-event\n"
            "Player: person@example.com\n"
            "Day: 2026-07-08\n"
            "Points: 1\n"
            "Reason: unclear_answer_accepted\n"
            "Gmail message ID: msg_123\n"
        )

    if result is None:
        raise ValueError("result is required when error is not provided")
    status = "Skipped duplicate" if not result.applied else "Applied"
    scoreboard = "\n".join(f"- {score.email}: {score.points}" for score in result.scoreboard)
    return (
        f"{status} Manual Score Event.\n\n"
        f"Player: {result.player_score.email}\n"
        f"Series: {result.player_score.series}\n"
        f"Points delta: {result.manual_score_event.points_delta}\n"
        f"Reason: {result.manual_score_event.reason}\n"
        f"Idempotency key: {result.manual_score_event.idempotency_key}\n"
        f"Updated Score: {result.player_score.points}\n\n"
        "Current Scoreboard:\n"
        f"{scoreboard or '(none)'}\n"
    )


def process_manual_score_event_emails(
    config: ProcessManualScoreEventEmailsConfig,
    *,
    fetch_messages: Callable[[str], list[ParsedEmailMessage]] | None = None,
    send_message: Callable[[EmailMessage], str] | None = None,
    mark_message_handled: Callable[[str], None] | None = None,
) -> ProcessManualScoreEventEmailsResult:
    """Process Manual Score Event Organizer Instructions from approved Organizers."""

    approved_senders = set(normalize_email_addresses(config.organizer_emails))
    if not approved_senders:
        raise ValueError("at least one organizer email is required")

    fetch = fetch_messages or (
        lambda query: search_messages(
            user_id=config.gmail_user,
            oauth_client_id=config.oauth_client_id,
            oauth_client_secret=config.oauth_client_secret,
            oauth_refresh_token=config.oauth_refresh_token,
            query=query,
            max_results=config.max_results,
        )
    )
    send = send_message or (
        lambda message: send_gmail_message(
            message,
            user_id=config.gmail_user,
            oauth_client_id=config.oauth_client_id,
            oauth_client_secret=config.oauth_client_secret,
            oauth_refresh_token=config.oauth_refresh_token,
        )
    )
    mark_handled = mark_message_handled or (
        lambda message_id: mark_gmail_message_read(
            message_id,
            user_id=config.gmail_user,
            oauth_client_id=config.oauth_client_id,
            oauth_client_secret=config.oauth_client_secret,
            oauth_refresh_token=config.oauth_refresh_token,
        )
    )

    processed: list[ManualScoreEventEmailProcessingResult] = []
    for message in fetch(config.query):
        if message.subject in ORGANIZER_OUTCOME_SUBJECTS or message.subject.startswith(QUESTION_SUBJECT_PREFIX):
            continue
        normalized_sender = normalize_email_addresses([message.sender_email])
        sender_email = normalized_sender[0] if normalized_sender else message.sender_email
        if sender_email not in approved_senders:
            continue

        manual_score_event_result: ManualScoreEventResult | None = None
        error: str | None = None
        instruction = OrganizerInstruction(
            id=new_id(),
            source_message_key=gmail_message_key(message.message_id),
            sender_email=sender_email,
            subject=message.subject,
            received_at=message.sent_at or datetime.now(UTC),
            action=_instruction_action(message.body_text),
            status=INSTRUCTION_APPLIED,
            processed_at=datetime.now(UTC),
        )

        try:
            request = parse_manual_score_event_email(message.body_text)
            event_config = ManualScoreEventConfig(
                    email=request.player_email,
                    points_delta=request.points_delta,
                    reason=request.reason,
                    state_store=config.state_store,
                    game_date=request.game_date,
                    series=request.series,
                    source_gmail_message_id=message.message_id,
                    idempotency_key=request.idempotency_key,
                    organizer_instruction=instruction,
                    dry_run=config.dry_run,
                )
            player, event, manual_score_event_result = _prepare_manual_score_event(event_config)
        except ValueError as exc:
            error = str(exc)

        response_body = build_manual_score_event_response_body(
            request_message=message,
            result=manual_score_event_result,
            error=error,
        )
        response = build_organizer_email(
            sender=config.sender,
            organizer=sender_email,
            subject=MANUAL_SCORE_EVENT_RESULT_SUBJECT,
            body=response_body,
        )
        response_message_id = f"dry-run:{message.message_id}"
        if not config.dry_run:
            if isinstance(config.state_store, CanonicalState):
                outcome_key = f"score-event-outcome:{message.message_id}"
                existing_intent = config.state_store.find_outbound_message(idempotency_key=outcome_key)
                intent = OutboundMessage(
                    id=new_id(), idempotency_key=outcome_key, message_type="organizer_instruction_outcome",
                    recipient=sender_email, subject=str(response["Subject"]), body_text=response_body,
                    status=OUTBOUND_PENDING, created_at=datetime.now(UTC), organizer_instruction_id=instruction.id,
                )
                if error is not None:
                    rejected_instruction = OrganizerInstruction(
                        id=instruction.id, source_message_key=instruction.source_message_key,
                        sender_email=instruction.sender_email, subject=instruction.subject,
                        received_at=instruction.received_at, action=instruction.action,
                        status=INSTRUCTION_REJECTED, processed_at=instruction.processed_at, rejection_reason=error,
                    )
                    config.state_store.record_organizer_instruction_outcome(
                        instruction=rejected_instruction, outbound_message=intent
                    )
                else:
                    assert manual_score_event_result is not None
                    recorded_event, applied = config.state_store.record_manual_score_event_instruction(
                        player=player, instruction=instruction, event=event, outbound_message=intent
                    )
                    manual_score_event_result = replace(
                        manual_score_event_result,
                        manual_score_event=replace(
                            manual_score_event_result.manual_score_event,
                            idempotency_key=recorded_event.idempotency_key,
                            created_at=recorded_event.created_at.isoformat(),
                        ),
                        applied=applied,
                    )
                intent = config.state_store.find_outbound_message(idempotency_key=outcome_key) or intent
                response_message_id = deliver_outbound_message(
                    state=config.state_store, intent=intent, sender=config.sender, fetch_messages=fetch,
                    send_message=send, is_new=existing_intent is None,
                )
            else:
                response_message_id = send(response)
            mark_handled(message.message_id)

        processed.append(
            ManualScoreEventEmailProcessingResult(
                message_id=message.message_id,
                sender_email=sender_email,
                accepted=error is None,
                response_message_id=response_message_id,
                status=error or ("skipped_duplicate" if manual_score_event_result and not manual_score_event_result.applied else "applied"),
                manual_score_event_result=manual_score_event_result,
            )
        )

    return ProcessManualScoreEventEmailsResult(
        searched_query=config.query,
        processed=tuple(processed),
    )


def _instruction_action(body_text: str) -> str:
    """Return an action label even when the initial payload is malformed."""

    for raw_line in body_text.splitlines():
        line = raw_line.strip()
        if not line or line.casefold().startswith(QUOTED_HISTORY_PREFIXES):
            break
        name, separator, value = line.partition(":")
        if separator and name.strip().casefold() == "action":
            return value.strip().casefold() or "unknown"
    return "unknown"
