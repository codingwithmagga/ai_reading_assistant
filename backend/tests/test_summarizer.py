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
    ChapterContext,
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
STORY = StorySummaryInput(previous_summary=None)
CHAPTERS = [
    ChapterContext(
        chapter_index=0,
        chapter_title="Eins",
        narration=[],
        events=[StoryEvent(entity_name="Marta", text="Marta öffnet.", chapter_index=0)],
    ),
    ChapterContext(
        chapter_index=1,
        chapter_title="Zwei",
        narration=["Ein Gast kommt in die Schenke.", "Marta reicht ihm Tee."],
        events=[],
    ),
]
VALID = json.dumps(
    {
        "entities": [{"entity_ref": "e0", "summary": "Marta führt die Schenke und reicht Tee."}],
        "story_summary": "Marta reicht Tee.",
        "chapter_summary": None,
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


def _summarize(
    summarizer: OpenAIChapterSummarizer,
    story: StorySummaryInput | None = STORY,
    *,
    write_chapter_summary: bool = False,
):
    return summarizer.summarize_with_usage(
        chapter_title="Zwei",
        chapters=CHAPTERS,
        entities=[ENTITY],
        story=story,
        write_chapter_summary=write_chapter_summary,
    )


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
    assert payload["story"] == {"previous_summary": None}
    assert payload["chapters"][0]["events"][0]["entity_name"] == "Marta"
    assert payload["chapters"][1]["narration"] == [
        "Ein Gast kommt in die Schenke.", "Marta reicht ihm Tee."
    ]
    assert payload["write_chapter_summary"] is False


def test_chapter_summary_is_returned_when_requested() -> None:
    answer = json.loads(VALID) | {"chapter_summary": "Ein Gast bekommt Tee."}
    responses = FakeResponses([json.dumps(answer)])

    result = _summarize(_summarizer(responses), write_chapter_summary=True)

    assert result.summaries.chapter_summary == "Ein Gast bekommt Tee."
    assert json.loads(responses.requests[0]["input"][1]["content"])["write_chapter_summary"]


@pytest.mark.parametrize(
    ("chapter_summary", "write_chapter_summary"), [(None, True), ("Ungefragt.", False)]
)
def test_chapter_summary_must_match_the_request(
    chapter_summary: str | None, write_chapter_summary: bool
) -> None:
    answer = json.loads(VALID) | {"chapter_summary": chapter_summary}
    responses = FakeResponses([json.dumps(answer)])

    with pytest.raises(InvalidSummaryOutputError):
        _summarize(
            _summarizer(responses, max_attempts=1), write_chapter_summary=write_chapter_summary
        )


def test_system_prompt_uses_chapter_context_and_requires_self_contained_summaries() -> None:
    prompt = load_summary_system_prompt()

    assert "chapters describes what happened" in prompt
    assert "understandable on its own" in prompt
    assert '"the incident"' in prompt
    assert "write_chapter_summary" in prompt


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
        {"entities": [], "story_summary": "x", "chapter_summary": None},
        {
            "entities": [{"entity_ref": "e7", "summary": "x"}],
            "story_summary": "x",
            "chapter_summary": None,
        },
        {
            "entities": [
                {"entity_ref": "e0", "summary": "x"},
                {"entity_ref": "e0", "summary": "y"},
            ],
            "story_summary": "x",
            "chapter_summary": None,
        },
        {
            "entities": [{"entity_ref": "e0", "summary": "x"}],
            "story_summary": None,
            "chapter_summary": None,
        },
        {
            "entities": [{"entity_ref": "e0", "summary": "  "}],
            "story_summary": "x",
            "chapter_summary": None,
        },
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


def test_system_prompt_explains_aliases_and_keeps_statements_with_their_speaker() -> None:
    prompt = load_summary_system_prompt()

    assert "aliases are further names of the same entity" in prompt
    assert "never a maiden name" in prompt
    assert "Attribute every statement and action" in prompt
