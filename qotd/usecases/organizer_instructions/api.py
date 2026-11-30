"""Public contract for processing Organizer Instructions.

Only the names in ``__all__`` may be used outside this feature.
"""

from __future__ import annotations

from qotd.usecases.organizer_instructions._adjust_score import (
    ManualScoreEventConfig,
    ProcessManualScoreEventEmailsConfig,
    process_manual_score_event_emails,
    record_manual_score_event,
)
from qotd.usecases.organizer_instructions._set_answer import (
    ANSWER_INSTRUCTION_QUERY,
    ProcessSetAnswerEmailsConfig,
    process_set_answer_emails,
)

__all__ = [
    "ANSWER_INSTRUCTION_QUERY",
    "ManualScoreEventConfig",
    "ProcessManualScoreEventEmailsConfig",
    "ProcessSetAnswerEmailsConfig",
    "process_manual_score_event_emails",
    "process_set_answer_emails",
    "record_manual_score_event",
]
