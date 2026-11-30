"""Ports: the contracts use cases depend on and adapters implement.

Use cases import only these contracts, never a concrete adapter. Adapters in
``qotd.external`` implement them, and ``qotd.cli`` wires the two together.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Protocol, TypeVar
from urllib.parse import urlparse

from pydantic import BaseModel

from qotd.domain.canonical import (
    AICall,
    Game,
    OrganizerInstruction,
    OutboundMessage,
    Player,
    ScoreEvent,
    ScoreboardEntry,
    Series,
    Submission,
)


# Canonical state ------------------------------------------------------------

class CanonicalState(ABC):
    """Persistent operations required by the canonical Game lifecycle."""

    @abstractmethod
    def create_or_find_player(self, *, email: str) -> Player: ...

    @abstractmethod
    def record_ai_call(self, ai_call: AICall) -> AICall: ...

    @abstractmethod
    def create_or_find_series(self, *, name: str, starts_on: date, ends_on: date) -> Series: ...

    @abstractmethod
    def record_organizer_instruction(self, instruction: OrganizerInstruction) -> OrganizerInstruction: ...

    @abstractmethod
    def record_answer_instruction(
        self,
        *,
        instruction: OrganizerInstruction,
        series: Series,
        game: Game,
        outbound_message: OutboundMessage | None = None,
    ) -> tuple[OrganizerInstruction, Game]: ...

    @abstractmethod
    def record_organizer_instruction_outcome(
        self, *, instruction: OrganizerInstruction, outbound_message: OutboundMessage
    ) -> OrganizerInstruction: ...

    @abstractmethod
    def find_organizer_instruction(self, *, source_message_key: str) -> OrganizerInstruction | None: ...

    @abstractmethod
    def record_submission(self, submission: Submission) -> Submission: ...

    @abstractmethod
    def find_game(self, *, day: date) -> Game | None: ...

    @abstractmethod
    def find_latest_answered_game_before(self, *, day: date) -> Game | None: ...

    @abstractmethod
    def find_latest_scored_game_before(self, *, day: date) -> Game | None: ...

    @abstractmethod
    def find_games_between(self, *, starts_on: date, ends_on: date) -> tuple[Game, ...]: ...

    @abstractmethod
    def publish_game(
        self, game: Game, *, series: Series | None = None, outbound_message: OutboundMessage | None = None
    ) -> Game: ...

    @abstractmethod
    def discard_pending_game(self, *, day: date) -> None: ...

    @abstractmethod
    def replace_pending_game(
        self, game: Game, *, series: Series | None = None, outbound_message: OutboundMessage | None = None
    ) -> Game: ...

    @abstractmethod
    def set_answer(self, game: Game) -> Game: ...

    @abstractmethod
    def score_game(
        self,
        game: Game,
        *,
        score_events: tuple[ScoreEvent, ...] = (),
        outbound_messages: tuple[OutboundMessage, ...] = (),
    ) -> Game: ...

    @abstractmethod
    def record_manual_score_event(self, event: ScoreEvent) -> ScoreEvent: ...

    @abstractmethod
    def record_instruction_score_event(
        self, *, player: Player, instruction: OrganizerInstruction, event: ScoreEvent
    ) -> ScoreEvent: ...

    @abstractmethod
    def record_manual_score_event_instruction(
        self,
        *,
        player: Player,
        instruction: OrganizerInstruction,
        event: ScoreEvent,
        outbound_message: OutboundMessage,
    ) -> tuple[ScoreEvent, bool]: ...

    @abstractmethod
    def record_outbound_message(self, message: OutboundMessage) -> OutboundMessage: ...

    @abstractmethod
    def find_outbound_message(self, *, idempotency_key: str) -> OutboundMessage | None: ...

    @abstractmethod
    def reconcile_outbound_message(
        self, *, idempotency_key: str, source_message_key: str, sent_at: datetime
    ) -> OutboundMessage: ...

    @abstractmethod
    def read_score_events_for_game(self, *, game_id: str) -> tuple[ScoreEvent, ...]: ...

    @abstractmethod
    def read_scoreboard(self, *, series_id: str) -> tuple[ScoreboardEntry, ...]: ...


# Email ----------------------------------------------------------------------

@dataclass(frozen=True)
class ParsedEmailMessage:
    """Normalized email message data."""

    message_id: str
    thread_id: str
    sender_email: str
    subject: str
    sent_at: datetime | None
    body_text: str


class EmailClient(ABC):
    """Client interface for sending and receiving email messages."""

    @abstractmethod
    def send_message(self, message: EmailMessage, *, user_id: str) -> str:
        """Send one email message and return the provider message id."""

    @abstractmethod
    def read_message(self, message: Any) -> ParsedEmailMessage:
        """Read one provider message into normalized email data."""

    @abstractmethod
    def search_messages(self, *, user_id: str, query: str, max_results: int = 100) -> list[ParsedEmailMessage]:
        """Search provider messages and return normalized email data."""


# Mailbox operations injected into use cases by the composition root.
MessageFetcher = Callable[[str], list[ParsedEmailMessage]]
MessageSender = Callable[[EmailMessage], str]
MessageMarker = Callable[[str], None]


# LLM ------------------------------------------------------------------------

TResponse = TypeVar("TResponse", bound=BaseModel)


class LLMClient(Protocol):
    """Provider-neutral structured-output LLM client."""

    def create_structured_response(
        self,
        *,
        prompt_path: Path,
        payload: dict[str, Any],
        response_model: type[TResponse],
        schema_name: str,
        max_output_tokens: int,
        tools: tuple[dict[str, Any], ...] = (),
        use_case: str,
        usecase_run_id: str,
    ) -> TResponse:
        """Return validated structured output from an LLM provider."""


# Web search -----------------------------------------------------------------

@dataclass(frozen=True)
class WebSearchResult:
    """One web-search result containing evidence usable for research."""

    title: str
    url: str
    snippet: str


def is_valid_web_search_result(result: WebSearchResult) -> bool:
    """Return whether a result contains usable HTTP(S) evidence."""

    parsed = urlparse(result.url)
    return bool(
        result.title.strip()
        and result.snippet.strip()
        and parsed.scheme in {"http", "https"}
        and parsed.netloc
    )


class WebSearchClient(Protocol):
    """Search provider used by researched question generation."""

    def search(self, query: str, *, limit: int = 5) -> tuple[WebSearchResult, ...]:
        """Return deterministic, provider-normalized search results."""
