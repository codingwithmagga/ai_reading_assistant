import json
from typing import cast

import pytest

from app.config import Settings
from app.extraction_schemas import EntityType, FactKind
from app.openai_client import ResponsesAPI
from app.summarizer import (
    InvalidSummaryOutputError,
    OpenAIChapterSummarizer,
    load_summary_system_prompt,
)
from app.summary_schemas import (
    EntitySummaryInput,
    StoryEvent,
    StorySummaryInput,
    SummaryFact,
)
from tests.test_openai_extractor import FakeResponses

ENTITY = EntitySummaryInput(
    reference="e0",
    canonical_name="Marta",
    entity_type=EntityType.PERSON,
    aliases=["die Wirtin"],
    previous_summary="Marta führt die Schenke.",
    new_facts=[SummaryFact(text="Marta reicht Tee.", kind=FactKind.EVENT, chapter_index=1)],
)
STORY = StorySummaryInput(
    previous_summary=None,
    new_events=[StoryEvent(entity_name="Marta", text="Marta reicht Tee.", chapter_index=1)],
)
VALID = json.dumps(
    {
        "entities": [{"entity_ref": "e0", "summary": "Marta führt die Schenke und reicht Tee."}],
        "story_summary": "Marta reicht Tee.",
    }
)


def _summarizer(
    responses: FakeResponses, *, max_attempts: int = 2, summary_model: str | None = None
) -> OpenAIChapterSummarizer:
    settings = Settings(
        _env_file=None,
        openai_model="gpt-test",
        openai_summary_model=summary_model,
        openai_max_attempts=max_attempts,
        app_output_language="en",
        summary_max_words=120,
    )
    return OpenAIChapterSummarizer(settings, client=cast(ResponsesAPI, responses))


def _summarize(summarizer: OpenAIChapterSummarizer, story: StorySummaryInput | None = STORY):
    return summarizer.summarize_with_usage(chapter_title="Zwei", entities=[ENTITY], story=story)


def test_request_carries_previous_summary_facts_language_and_word_limit() -> None:
    responses = FakeResponses([VALID])

    result = _summarize(_summarizer(responses))

    assert result.summaries.entities[0].summary == "Marta führt die Schenke und reicht Tee."
    assert result.summaries.story_summary == "Marta reicht Tee."
    assert (result.input_tokens, result.output_tokens) == (12, 5)
    request = responses.requests[0]
    assert request["model"] == "gpt-test"
    assert request["store"] is False
    assert request["text"]["name"] == "chapter_summaries"
    payload = json.loads(request["input"][1]["content"])
    assert payload["output_language"] == "en"
    assert payload["max_words"] == 120
    assert payload["entities"][0]["previous_summary"] == "Marta führt die Schenke."
    assert payload["entities"][0]["new_facts"][0]["text"] == "Marta reicht Tee."
    assert payload["story"]["new_events"][0]["entity_name"] == "Marta"


def test_request_uses_the_summary_model_when_configured() -> None:
    responses = FakeResponses([VALID])

    _summarize(_summarizer(responses, summary_model="gpt-strong"))

    assert responses.requests[0]["model"] == "gpt-strong"


def test_system_prompt_asks_for_flowing_narration_without_speculation() -> None:
    prompt = load_summary_system_prompt()

    assert "flowing" in prompt
    assert "plain, neutral prose" not in prompt
    assert "Never add anything that is not" in prompt


def test_system_prompt_preserves_previous_summary_instead_of_recompressing_it() -> None:
    prompt = load_summary_system_prompt()

    assert "already condensed" in prompt
    assert "Shorten older parts only when" in prompt
    assert "compress older" not in prompt


@pytest.mark.parametrize(
    "invalid",
    [
        {"entities": [], "story_summary": "x"},
        {"entities": [{"entity_ref": "e7", "summary": "x"}], "story_summary": "x"},
        {
            "entities": [
                {"entity_ref": "e0", "summary": "x"},
                {"entity_ref": "e0", "summary": "y"},
            ],
            "story_summary": "x",
        },
        {"entities": [{"entity_ref": "e0", "summary": "x"}], "story_summary": None},
        {"entities": [{"entity_ref": "e0", "summary": "  "}], "story_summary": "x"},
    ],
)
def test_invalid_answer_is_retried_with_feedback(invalid: dict[str, object]) -> None:
    responses = FakeResponses([json.dumps(invalid), VALID])

    result = _summarize(_summarizer(responses))

    assert result.summaries.story_summary == "Marta reicht Tee."
    assert len(responses.requests) == 2
    assert "previous output was invalid" in responses.requests[1]["input"][-1]["content"]
    assert (result.input_tokens, result.output_tokens) == (24, 10)


def test_story_summary_must_be_null_without_story() -> None:
    responses = FakeResponses([VALID])

    with pytest.raises(InvalidSummaryOutputError) as raised:
        _summarize(_summarizer(responses, max_attempts=1), story=None)

    assert (raised.value.input_tokens, raised.value.output_tokens) == (12, 5)
