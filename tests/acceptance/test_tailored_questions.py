"""Acceptance coverage for Questions tailored to Player Interests."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from qotd.domain.player_interests import PLAYER_INTERESTS, tailored_topic_for_day
from qotd.external.llm.openai import render_prompt
from qotd.usecases.discover_question_topic import LLMTopicDiscoverer
from qotd.usecases.generate_question import (
    GenerateResearchedQuestionConfig,
    LLMQuestionEvaluator,
    LLMQuestionGenerator,
    generate_researched_question,
)


TAILORED_DAY = date(2027, 1, 1)


class RenderingLLM:
    """Render each real prompt and return a scripted response."""

    def __init__(self, difficulty: str = "fair") -> None:
        self.difficulty = difficulty
        self.rendered: dict[str, str] = {}

    def create_structured_response(self, *, prompt_path, payload, response_model, **_: object):
        self.rendered[prompt_path.stem] = render_prompt(prompt_path, payload)
        responses = {
            "discover_question_topics": {"topics": [{"title": "Helena", "summary": "Last Chance Gulch"}]},
            "generate_question_for_topic": {
                "topic": "Helena",
                "prompt": "What were the Four Georgians after when they stopped in what is now Helena?",
                "options": {"A": "Gold", "B": "Copper", "C": "Furs", "D": "Sapphires"},
                "correct_option": "A",
                "source_note": "City history",
                "sources": [{"url": "https://example.com/helena", "evidence": "They found gold in the gulch."}],
            },
            "evaluate_generated_question": {
                "player_reasoning": "Locals know the gulch.",
                "difficulty": self.difficulty,
                "approved": self.difficulty == "fair",
                "rejection_reasons": [] if self.difficulty == "fair" else ["Nothing to reason from."],
            },
        }
        return response_model.model_validate(responses[prompt_path.stem])


def _generate(day: date, llm: RenderingLLM):
    return generate_researched_question(
        GenerateResearchedQuestionConfig(day, attempts=1, tailored_topic=tailored_topic_for_day(day)),
        search_client=LLMTopicDiscoverer(llm_client=llm),
        generate_question=LLMQuestionGenerator(llm_client=llm),
        evaluate_question=LLMQuestionEvaluator(llm_client=llm),
    )


@pytest.mark.behavior("tailored-questions")
def test_tailored_question_is_researched_and_judged_within_its_player_interest() -> None:
    llm = RenderingLLM()
    tailored = tailored_topic_for_day(TAILORED_DAY)
    assert tailored is not None

    result = _generate(TAILORED_DAY, llm)

    assert result.candidate.category == tailored.interest
    assert set(llm.rendered) == {
        "discover_question_topics", "generate_question_for_topic", "evaluate_generated_question"
    }
    for prompt in llm.rendered.values():
        assert tailored.focus in prompt
        assert tailored.depth in prompt


@pytest.mark.behavior("tailored-questions")
def test_consecutive_tailored_days_use_every_interest_and_then_change_focus() -> None:
    count = len(PLAYER_INTERESTS)
    chosen = [tailored_topic_for_day(TAILORED_DAY + timedelta(weeks=week)) for week in range(count * 2)]

    assert {tailored.interest for tailored in chosen[:count]} == {interest.name for interest in PLAYER_INTERESTS}
    assert [tailored.interest for tailored in chosen[:count]] == [tailored.interest for tailored in chosen[count:]]
    assert all(first.focus != second.focus for first, second in zip(chosen[:count], chosen[count:]))
    assert tailored_topic_for_day(TAILORED_DAY) == chosen[0]


@pytest.mark.behavior("tailored-questions")
@pytest.mark.parametrize("offset", range(1, 7))
def test_other_days_do_not_use_a_player_interest(offset: int) -> None:
    day = TAILORED_DAY + timedelta(days=offset)
    llm = RenderingLLM()

    _generate(day, llm)

    assert tailored_topic_for_day(day) is None
    assert "Player Interest:" not in llm.rendered["discover_question_topics"]
    assert "know this subject well" not in llm.rendered["evaluate_generated_question"]
    assert "know the subject well" not in llm.rendered["generate_question_for_topic"]


@pytest.mark.behavior("tailored-questions")
def test_tailored_blind_guess_is_rejected() -> None:
    with pytest.raises(RuntimeError, match="too obscure"):
        _generate(TAILORED_DAY, RenderingLLM("too_obscure"))
