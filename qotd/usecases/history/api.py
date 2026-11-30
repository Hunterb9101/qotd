"""Public contract for reading prior Questions and Player results.

Only the names in ``__all__`` may be used outside this feature.
"""

from __future__ import annotations

from qotd.usecases.history._question_history import (
    MissingQuestionError,
    find_latest_scored_question_before,
    load_question_for_game_date,
    stored_question_from_game,
)
from qotd.usecases.history._score_history import (
    PlayerResults,
    load_player_results,
)

__all__ = [
    "MissingQuestionError",
    "PlayerResults",
    "find_latest_scored_question_before",
    "load_player_results",
    "load_question_for_game_date",
    "stored_question_from_game",
]
