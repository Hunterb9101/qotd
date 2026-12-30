"""Acceptance coverage for reviewing generated Question difficulty and clarity."""

from __future__ import annotations

from datetime import date

import pytest

from qotd.external.web_search.core import WebSearchResult
from qotd.usecases.generate_question import (
    GenerateResearchedQuestionConfig,
    LLMQuestionEvaluator,
    LLMQuestionGenerator,
    generate_researched_question,
)


OPTIONS = {"A": "Venus", "B": "Jupiter", "C": "Mars", "D": "Mercury"}


class ScriptedLLM:
    """Return scripted reviews and record which prompts were requested."""

    def __init__(self, reviews: list[tuple[str, bool]]) -> None:
        self.reviews = iter(reviews)
        self.prompts: list[str] = []
        self.payloads: list[dict[str, object]] = []

    def create_structured_response(self, *, prompt_path, payload, response_model, **_: object):
        self.prompts.append(prompt_path.stem)
        self.payloads.append(payload)
        if prompt_path.stem == "evaluate_generated_question":
            difficulty, approved = next(self.reviews)
            return response_model.model_validate({
                "player_reasoning": "How a Player would approach it.",
                "difficulty": difficulty,
                "approved": approved,
                "rejection_reasons": [] if approved else ["Name the planet's nickname."],
            })
        return response_model.model_validate({
            "prompt": "Which planet is known as the Red Planet?",
            "options": OPTIONS,
            "correct_option": "C",
            "source_note": "NASA facts",
            "topic": "Mars",
            "sources": [{"url": "https://example.com/mars", "evidence": "Mars is the Red Planet."}],
        })


class Topics:
    def __init__(self) -> None:
        self.searches = 0

    def search(self, query: str, *, limit: int = 5) -> tuple[WebSearchResult, ...]:
        self.searches += 1
        return (WebSearchResult(title="Space", url="", snippet="Planet facts"),)


def _generate(llm: ScriptedLLM, topics: Topics, *, attempts: int = 2):
    return generate_researched_question(
        GenerateResearchedQuestionConfig(date(2026, 7, 10), categories=("Science",), attempts=attempts),
        search_client=topics,
        generate_question=LLMQuestionGenerator(llm_client=llm),
        evaluate_question=LLMQuestionEvaluator(llm_client=llm),
    )


@pytest.mark.behavior("question-difficulty")
@pytest.mark.parametrize("difficulty", ["too_obvious", "too_obscure"])
@pytest.mark.parametrize("approved", [False, True])
def test_unsuitable_fact_is_replaced(difficulty: str, approved: bool) -> None:
    llm, topics = ScriptedLLM([(difficulty, approved), ("fair", True)]), Topics()

    result = _generate(llm, topics)

    assert result.attempts_used == 2
    assert topics.searches == 2
    retry = [p for name, p in zip(llm.prompts, llm.payloads) if name == "generate_question_for_topic"][1]
    reason = retry["prior_rejection_reasons"][0]
    assert difficulty.replace("_", " ") in reason
    assert "use a different fact" in reason


@pytest.mark.behavior("question-difficulty")
def test_unclear_question_is_rejected_with_what_must_be_identified() -> None:
    llm, topics = ScriptedLLM([("fair", False), ("fair", True)]), Topics()

    result = _generate(llm, topics)

    assert result.attempts_used == 2
    assert "Name the planet's nickname." in result.rejection_reasons[0]


@pytest.mark.behavior("question-difficulty")
def test_generation_fails_closed_when_every_fact_is_unsuitable() -> None:
    llm, topics = ScriptedLLM([("too_obvious", False), ("too_obscure", False)]), Topics()

    with pytest.raises(RuntimeError, match="too obvious.*too obscure"):
        _generate(llm, topics)
