"""CLI for QOTD workflows."""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, dataclass
from datetime import date
from email.message import EmailMessage

from qotd.domain.dates import current_game_date, previous_game_day
from qotd.usecases.ports import ParsedEmailMessage
from qotd.external.llm.openai import build_openai_llm_client
from qotd.external.storage.bigquery import build_bigquery_state_store
from qotd.external.email.gmail import mark_gmail_message_read, search_messages, send_gmail_message
from qotd.usecases.organizer_instructions.api import ANSWER_INSTRUCTION_QUERY, ProcessSetAnswerEmailsConfig, process_set_answer_emails
from qotd.usecases.organizer_instructions.api import (
    ManualScoreEventConfig,
    ProcessManualScoreEventEmailsConfig,
    process_manual_score_event_emails,
    record_manual_score_event,
)
from qotd.usecases.scoring.api import (
    LLMAnswerInterpreter,
    ScoreResponsesConfig,
    collect_submissions_for_day,
    score_responses,
)
from qotd.usecases.history.api import MissingQuestionError
from qotd.usecases.publication.api import SendQuestionConfig, send_question
from qotd.usecases.publication.api import LLMTopicDiscoverer
from qotd.usecases.publication.api import (
    GenerateQuestionSamplesConfig,
    GenerateResearchedQuestionConfig,
    LLMQuestionEvaluator,
    LLMQuestionGenerator,
    generate_question_samples,
    generate_researched_question,
)


DEFAULT_BIGQUERY_DATASET = "qotd"
DEFAULT_OPENAI_INTERPRETER_MODEL = "gpt-5.4"
DEFAULT_OPENAI_GENERATOR_MODEL = "gpt-5.4-mini"
DEFAULT_OPENAI_WEB_SEARCH_MODEL = "gpt-5.4-mini"


def parse_date(value: str) -> date:
    """Parse an ISO date argument."""

    return date.fromisoformat(value)


def nonblank_text(value: str) -> str:
    """Parse a required non-blank text argument."""

    cleaned = value.strip()
    if not cleaned:
        raise argparse.ArgumentTypeError("must not be blank")
    return cleaned


def positive_int(value: str) -> int:
    """Parse an integer greater than zero."""

    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def env_value(name: str, fallback: str | None = None) -> str:
    """Read a required environment variable or return a fallback."""

    value = os.environ.get(name, fallback)
    if not value:
        raise SystemExit(f"Missing required environment variable: {name}")
    return value


def add_google_options(parser: argparse.ArgumentParser) -> None:
    """Add shared Google OAuth and BigQuery options."""

    parser.add_argument("--oauth-client-id", default=os.environ.get("GOOGLE_OAUTH_CLIENT_ID", ""))
    parser.add_argument("--oauth-client-secret", default=os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", ""))
    parser.add_argument("--oauth-refresh-token", default=os.environ.get("GOOGLE_OAUTH_REFRESH_TOKEN", ""))
    parser.add_argument("--google-cloud-project", default=os.environ.get("GOOGLE_CLOUD_PROJECT", ""))
    parser.add_argument("--bigquery-dataset", default=os.environ.get("BIGQUERY_DATASET", DEFAULT_BIGQUERY_DATASET))


def require_google_options(args: argparse.Namespace) -> None:
    """Require Google OAuth and BigQuery settings."""

    if not args.oauth_client_id:
        args.oauth_client_id = env_value("GOOGLE_OAUTH_CLIENT_ID")
    if not args.oauth_client_secret:
        args.oauth_client_secret = env_value("GOOGLE_OAUTH_CLIENT_SECRET")
    if not args.oauth_refresh_token:
        args.oauth_refresh_token = env_value("GOOGLE_OAUTH_REFRESH_TOKEN")
    if not args.google_cloud_project:
        args.google_cloud_project = env_value("GOOGLE_CLOUD_PROJECT")
    if not args.bigquery_dataset:
        args.bigquery_dataset = env_value("BIGQUERY_DATASET", DEFAULT_BIGQUERY_DATASET)


def require_sender_options(args: argparse.Namespace) -> None:
    """Populate email identity options from the required sender setting."""

    sender = args.sender or env_value("QOTD_SENDER")
    args.sender = sender
    if hasattr(args, "gmail_user") and not args.gmail_user:
        args.gmail_user = sender
    if hasattr(args, "organizer") and isinstance(args.organizer, str) and not args.organizer:
        args.organizer = sender


@dataclass(frozen=True)
class GmailMailbox:
    """The organizer's Gmail mailbox, bound to one command's credentials.

    ``qotd.cli`` is the composition root: use cases receive these bound
    operations and never see Gmail or OAuth credentials.
    """

    user_id: str
    oauth_client_id: str
    oauth_client_secret: str
    oauth_refresh_token: str
    max_results: int = 100

    def fetch(self, query: str) -> list[ParsedEmailMessage]:
        return search_messages(
            user_id=self.user_id, oauth_client_id=self.oauth_client_id,
            oauth_client_secret=self.oauth_client_secret, oauth_refresh_token=self.oauth_refresh_token,
            query=query, max_results=self.max_results,
        )

    def send(self, message: EmailMessage) -> str:
        return send_gmail_message(
            message, user_id=self.user_id, oauth_client_id=self.oauth_client_id,
            oauth_client_secret=self.oauth_client_secret, oauth_refresh_token=self.oauth_refresh_token,
        )

    def mark_read(self, message_id: str) -> None:
        mark_gmail_message_read(
            message_id, user_id=self.user_id, oauth_client_id=self.oauth_client_id,
            oauth_client_secret=self.oauth_client_secret, oauth_refresh_token=self.oauth_refresh_token,
        )


def gmail_mailbox(args: argparse.Namespace, *, max_results: int = 100) -> GmailMailbox:
    """Bind the organizer mailbox for a command from its parsed options."""

    return GmailMailbox(
        user_id=args.gmail_user, oauth_client_id=args.oauth_client_id,
        oauth_client_secret=args.oauth_client_secret, oauth_refresh_token=args.oauth_refresh_token,
        max_results=max_results,
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the QOTD command parser."""

    parser = argparse.ArgumentParser(prog="qotd")
    subparsers = parser.add_subparsers(dest="command", required=True)

    publish_parser = subparsers.add_parser("publish-question", help="Generate and publish today's QOTD Question")
    publish_parser.add_argument("--date", type=parse_date, default=current_game_date())
    publish_parser.add_argument("--google-group-email", default=os.environ.get("QOTD_GOOGLE_GROUP_EMAIL", ""))
    publish_parser.add_argument("--sender", default=os.environ.get("QOTD_SENDER", ""))
    publish_parser.add_argument("--gmail-user", default=os.environ.get("QOTD_SENDER", ""))
    publish_parser.add_argument("--openai-api-key", default=os.environ.get("OPENAI_API_KEY", ""))
    publish_parser.add_argument(
        "--openai-generator-model",
        default=os.environ.get("OPENAI_GENERATOR_MODEL", DEFAULT_OPENAI_GENERATOR_MODEL),
    )
    publish_parser.add_argument(
        "--openai-web-search-model",
        default=os.environ.get("OPENAI_WEB_SEARCH_MODEL", DEFAULT_OPENAI_WEB_SEARCH_MODEL),
    )
    add_google_options(publish_parser)
    publish_parser.add_argument("--dry-run", action="store_true")

    samples_parser = subparsers.add_parser(
        "generate-samples",
        help="Generate reviewable question candidates without sending or storing them",
    )
    samples_parser.add_argument("--topic", required=True, type=nonblank_text)
    samples_parser.add_argument("--count", required=True, type=positive_int)
    samples_parser.add_argument("--date", type=parse_date, default=current_game_date())
    samples_parser.add_argument("--category", type=nonblank_text, default="General Knowledge")
    samples_parser.add_argument("--openai-api-key", default=os.environ.get("OPENAI_API_KEY", ""))
    samples_parser.add_argument(
        "--openai-generator-model",
        default=os.environ.get("OPENAI_GENERATOR_MODEL", DEFAULT_OPENAI_GENERATOR_MODEL),
    )
    add_google_options(samples_parser)
    score_parser = subparsers.add_parser("score-responses", help="Collect and score QOTD replies")
    score_parser.add_argument("--scoring-date", type=parse_date, default=None)
    score_parser.add_argument("--game-date", type=parse_date, default=None)
    score_parser.add_argument("--sender", default=os.environ.get("QOTD_SENDER", ""))
    score_parser.add_argument("--organizer", default=os.environ.get("QOTD_SENDER", ""))
    score_parser.add_argument("--gmail-user", default=os.environ.get("QOTD_SENDER", ""))
    score_parser.add_argument("--openai-api-key", default=os.environ.get("OPENAI_API_KEY", ""))
    score_parser.add_argument(
        "--openai-interpreter-model",
        default=os.environ.get("OPENAI_INTERPRETER_MODEL", DEFAULT_OPENAI_INTERPRETER_MODEL),
    )
    score_parser.add_argument("--disable-ai-answer-interpreter", action="store_true")
    score_parser.add_argument(
        "--skip-if-missing-question",
        action="store_true",
        help="Exit successfully when the requested Game has not been published",
    )
    add_google_options(score_parser)
    score_parser.add_argument("--dry-run", action="store_true")

    collect_parser = subparsers.add_parser("collect-submissions", help="Collect a Day's Player Submissions without scoring")
    collect_parser.add_argument("--date", required=True, type=parse_date)
    collect_parser.add_argument("--sender", default=os.environ.get("QOTD_SENDER", ""))
    collect_parser.add_argument("--gmail-user", default=os.environ.get("QOTD_SENDER", ""))
    add_google_options(collect_parser)

    adjust_parser = subparsers.add_parser("record-score-event", help="Record a manual Score Event")
    adjust_parser.add_argument("--email", required=True)
    period_group = adjust_parser.add_mutually_exclusive_group(required=True)
    period_group.add_argument("--date", dest="game_date", type=parse_date)
    period_group.add_argument("--series")
    adjust_parser.add_argument("--points", dest="points_delta", type=int, required=True)
    adjust_parser.add_argument("--reason", required=True)
    adjust_parser.add_argument("--gmail-message-id", default="")
    adjust_parser.add_argument("--idempotency-key", default=None)
    add_google_options(adjust_parser)
    adjust_parser.add_argument("--dry-run", action="store_true")

    email_adjust_parser = subparsers.add_parser(
        "process-score-events",
        help="Process manual Score Event Organizer Instructions",
    )
    email_adjust_parser.add_argument("--sender", default=os.environ.get("QOTD_SENDER", ""))
    email_adjust_parser.add_argument("--gmail-user", default=os.environ.get("QOTD_SENDER", ""))
    email_adjust_parser.add_argument("--organizer", action="append", default=[])
    email_adjust_parser.add_argument("--query", default="is:unread")
    email_adjust_parser.add_argument("--max-results", type=int, default=25)
    add_google_options(email_adjust_parser)
    email_adjust_parser.add_argument("--dry-run", action="store_true")

    set_answer_parser = subparsers.add_parser(
        "process-set-answers",
        help="Process Organizer Answer instructions",
    )
    set_answer_parser.add_argument("--sender", default=os.environ.get("QOTD_SENDER", ""))
    set_answer_parser.add_argument("--gmail-user", default=os.environ.get("QOTD_SENDER", ""))
    set_answer_parser.add_argument("--organizer", action="append", default=[])
    set_answer_parser.add_argument("--query", default=ANSWER_INSTRUCTION_QUERY)
    set_answer_parser.add_argument("--max-results", type=int, default=25)
    add_google_options(set_answer_parser)
    set_answer_parser.add_argument("--dry-run", action="store_true")
    return parser


def main() -> None:
    """Run the selected command."""

    parser = build_parser()
    args = parser.parse_args()

    if args.command == "publish-question":
        require_sender_options(args)
        require_google_options(args)
        state_store = build_bigquery_state_store(
            project_id=args.google_cloud_project,
            dataset=args.bigquery_dataset,
            oauth_client_id=args.oauth_client_id,
            oauth_client_secret=args.oauth_client_secret,
            oauth_refresh_token=args.oauth_refresh_token,
        )
        def generate_question(game_date: date, _state_store: object):
            llm_client = build_openai_llm_client(
                api_key=args.openai_api_key,
                model=args.openai_generator_model,
                state=state_store,
            )
            llm_generator = LLMQuestionGenerator(
                llm_client=llm_client,
                use_web_search=True,
            )
            topic_discovery_client = build_openai_llm_client(
                api_key=args.openai_api_key,
                model=args.openai_web_search_model,
                state=state_store,
            )
            return generate_researched_question(
                GenerateResearchedQuestionConfig(game_date=game_date),
                search_client=LLMTopicDiscoverer(llm_client=topic_discovery_client),
                generate_question=llm_generator,
                evaluate_question=LLMQuestionEvaluator(llm_client=llm_client),
            ).candidate.question

        mailbox = gmail_mailbox(args)
        send_result = send_question(
            SendQuestionConfig(
                game_date=args.date,
                sender=args.sender,
                state_store=state_store,
                google_group_email=args.google_group_email,
                question_generator=generate_question,
                dry_run=args.dry_run,
            ),
            # A dry run publishes without mailbox reads, so it skips the manual-Question check.
            fetch_messages=None if args.dry_run else mailbox.fetch,
            send_message=mailbox.send,
        )
        print(
            f"Stored question for {send_result.record.game_date}: "
            f"{send_result.record.gmail_message_id} ({send_result.recipient_count} recipients)"
        )
        if args.dry_run:
            print()
            print(send_result.email_body)

    elif args.command == "generate-samples":
        if not args.openai_api_key:
            parser.error("generate-samples requires OPENAI_API_KEY or --openai-api-key")
        require_google_options(args)
        state_store = build_bigquery_state_store(
            project_id=args.google_cloud_project,
            dataset=args.bigquery_dataset,
            oauth_client_id=args.oauth_client_id,
            oauth_client_secret=args.oauth_client_secret,
            oauth_refresh_token=args.oauth_refresh_token,
        )
        llm_client = build_openai_llm_client(
            api_key=args.openai_api_key,
            model=args.openai_generator_model,
            state=state_store,
        )
        candidates = generate_question_samples(
            GenerateQuestionSamplesConfig(
                topic=args.topic,
                sample_count=args.count,
                game_date=args.date,
                category=args.category,
            ),
            generate_question=LLMQuestionGenerator(
                llm_client=llm_client,
                use_web_search=True,
            ),
            evaluate_question=LLMQuestionEvaluator(llm_client=llm_client),
        )
        print(json.dumps({"topic": args.topic, "candidates": [asdict(item) for item in candidates]}, indent=2))

    elif args.command == "collect-submissions":
        require_sender_options(args)
        require_google_options(args)
        state_store = build_bigquery_state_store(
            project_id=args.google_cloud_project, dataset=args.bigquery_dataset,
            oauth_client_id=args.oauth_client_id, oauth_client_secret=args.oauth_client_secret,
            oauth_refresh_token=args.oauth_refresh_token,
        )
        submissions = collect_submissions_for_day(
            state=state_store, game_day=args.date, sender=args.sender,
            fetch_messages=gmail_mailbox(args).fetch,
        )
        print(f"Collected {len(submissions)} Submissions for {args.date.isoformat()}")

    elif args.command == "score-responses":
        require_sender_options(args)
        require_google_options(args)
        state_store = build_bigquery_state_store(
            project_id=args.google_cloud_project,
            dataset=args.bigquery_dataset,
            oauth_client_id=args.oauth_client_id,
            oauth_client_secret=args.oauth_client_secret,
            oauth_refresh_token=args.oauth_refresh_token,
        )

        mailbox = gmail_mailbox(args)
        try:
            score_result = score_responses(
                ScoreResponsesConfig(
                    scoring_date=args.scoring_date,
                    game_date=args.game_date,
                    sender=args.sender,
                    organizer=args.organizer,
                    state_store=state_store,
                    answer_interpreter_factory=None
                    if args.disable_ai_answer_interpreter
                    else lambda question: LLMAnswerInterpreter(
                        llm_client=build_openai_llm_client(
                            api_key=args.openai_api_key,
                            model=args.openai_interpreter_model,
                            state=state_store,
                        ),
                        question=question,
                    ),
                    dry_run=args.dry_run,
                ),
                # A dry run reads no replies and sends nothing.
                fetch_messages=None if args.dry_run else mailbox.fetch,
                send_message=mailbox.send,
            )
        except MissingQuestionError:
            if not args.skip_if_missing_question:
                raise
            game_date = args.game_date or previous_game_day(args.scoring_date or current_game_date())
            print(f"QOTD scoring skipped for {game_date}: no stored question.")
            return
        print(
            f"Scored {score_result.reply_count} replies for {score_result.question.game_date}; "
            f"organizer update {score_result.organizer_message_id}"
        )
        if args.dry_run:
            print()
            print(score_result.organizer_update_body)

    elif args.command == "record-score-event":
        require_google_options(args)
        state_store = build_bigquery_state_store(
            project_id=args.google_cloud_project,
            dataset=args.bigquery_dataset,
            oauth_client_id=args.oauth_client_id,
            oauth_client_secret=args.oauth_client_secret,
            oauth_refresh_token=args.oauth_refresh_token,
        )

        score_event_result = record_manual_score_event(
            ManualScoreEventConfig(
                email=args.email,
                game_date=args.game_date,
                series=args.series,
                points_delta=args.points_delta,
                reason=args.reason,
                source_gmail_message_id=args.gmail_message_id,
                idempotency_key=args.idempotency_key,
                state_store=state_store,
                dry_run=args.dry_run,
            )
        )
        status = "Would record" if args.dry_run and score_event_result.applied else "Recorded"
        if not score_event_result.applied:
            status = "Skipped duplicate"
        print(
            f"{status} Manual Score Event {score_event_result.manual_score_event.idempotency_key}: "
            f"{score_event_result.player_score.email} has Score "
            f"{score_event_result.player_score.points} in Series {score_event_result.player_score.series}"
        )

    elif args.command == "process-score-events":
        require_sender_options(args)
        require_google_options(args)
        state_store = build_bigquery_state_store(
            project_id=args.google_cloud_project,
            dataset=args.bigquery_dataset,
            oauth_client_id=args.oauth_client_id,
            oauth_client_secret=args.oauth_client_secret,
            oauth_refresh_token=args.oauth_refresh_token,
        )
        organizers = tuple(args.organizer) or (args.sender,)
        mailbox = gmail_mailbox(args, max_results=args.max_results)
        processing_result = process_manual_score_event_emails(
            ProcessManualScoreEventEmailsConfig(
                sender=args.sender,
                organizer_emails=organizers,
                state_store=state_store,
                query=args.query,
                dry_run=args.dry_run,
            ),
            fetch_messages=mailbox.fetch,
            send_message=mailbox.send,
            mark_message_handled=mailbox.mark_read,
        )
        print(
            f"Processed {len(processing_result.processed)} manual Score Event instructions "
            f"for query: {processing_result.searched_query}"
        )
        for score_event_item in processing_result.processed:
            print(f"- {score_event_item.message_id}: {score_event_item.status} ({score_event_item.response_message_id})")

    elif args.command == "process-set-answers":
        require_sender_options(args)
        require_google_options(args)
        state_store = build_bigquery_state_store(
            project_id=args.google_cloud_project,
            dataset=args.bigquery_dataset,
            oauth_client_id=args.oauth_client_id,
            oauth_client_secret=args.oauth_client_secret,
            oauth_refresh_token=args.oauth_refresh_token,
        )
        organizers = tuple(args.organizer) or (args.sender,)
        mailbox = gmail_mailbox(args, max_results=args.max_results)
        set_answer_result = process_set_answer_emails(
            ProcessSetAnswerEmailsConfig(
                sender=args.sender,
                organizer_emails=organizers,
                state_store=state_store,
                query=args.query,
                dry_run=args.dry_run,
            ),
            fetch_messages=mailbox.fetch,
            send_message=mailbox.send,
            mark_message_handled=mailbox.mark_read,
        )
        print(
            f"Processed {len(set_answer_result.processed)} Organizer Answer instructions "
            f"for query: {set_answer_result.searched_query}"
        )
        for set_answer_item in set_answer_result.processed:
            print(
                f"- {set_answer_item.message_id}: "
                f"{set_answer_item.status} ({set_answer_item.response_message_id})"
            )
