"""Public contract for collecting Submissions and scoring a Game.

Only the names in ``__all__`` may be used outside this feature.
"""

from __future__ import annotations

from qotd.usecases.scoring._score_submissions import (
    LLMAnswerInterpreter,
    ScoreResponsesConfig,
    collect_submissions_for_day,
    score_responses,
)

__all__ = [
    "LLMAnswerInterpreter",
    "ScoreResponsesConfig",
    "collect_submissions_for_day",
    "score_responses",
]
