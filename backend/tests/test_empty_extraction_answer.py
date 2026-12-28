"""A valid answer without facts for a long block is asked for once more."""

import json
import logging
from typing import cast

import pytest

from app.config import Settings
from app.extraction_prompt import SecondPassContext
from app.extraction_schemas import ChapterParagraph
from app.openai_extractor import EMPTY_ANSWER_KEPT, OpenAIChapterExtractor, ResponsesAPI
from app.schemas import BookKind
from tests.test_openai_extractor import FakeResponses

LONG_TEXT = "Marta kommt herein. " * 30
EMPTY = {"entities": [], "aliases": [], "facts": [], "relationships": []}
WITH_FACT = {
    **EMPTY,
    "entities": [
        {"canonical_name": "Marta", "entity_type": "person", "first_mention_ref": "p0"}
    ],
    "facts": [
        {
            "entity_name": "Marta",
            "text": "Marta kommt herein.",
            "kind": "event",
            "source_excerpt": "Marta kommt herein.",
            "paragraph_ref": "p0",
        }
    ],
}


@pytest.fixture(autouse=True)
def enabled_logger(monkeypatch: pytest.MonkeyPatch) -> None:
    # Migrations run by other tests configure logging and disable the existing loggers.
    monkeypatch.setattr(logging.getLogger("app.openai_extractor"), "disabled", False)


def _extract(
    outputs: list[dict | str], *, text: str = LONG_TEXT, second_pass: bool = False
):
    responses = FakeResponses(
        [output if isinstance(output, str) else json.dumps(output) for output in outputs]
    )
    extractor = OpenAIChapterExtractor(
        Settings(_env_file=None, openai_max_attempts=3), client=cast(ResponsesAPI, responses)
    )
    response = extractor.extract_with_usage(
        kind=BookKind.FICTION,
        subject=None,
        chapter_title=None,
        paragraphs=[ChapterParagraph(reference="p0", text=text)],
        known_entities=[],
        second_pass=(
            SecondPassContext(
                already_extracted_facts=[], uncovered_references=frozenset({"p0"})
            )
            if second_pass
            else None
        ),
    )
    return response, responses.requests


def test_long_block_without_facts_is_asked_for_again() -> None:
    response, requests = _extract([EMPTY, WITH_FACT])

    assert [fact.text for fact in response.extraction.facts] == ["Marta kommt herein."]
    assert "The answer has no facts" in requests[1]["input"][-1]["content"]
    assert (response.input_tokens, response.output_tokens) == (24, 10)


def test_second_empty_answer_is_kept_with_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    response, requests = _extract([EMPTY, EMPTY])

    assert response.extraction.facts == []
    assert len(requests) == 2
    assert caplog.messages == [EMPTY_ANSWER_KEPT]


def test_empty_answer_is_kept_when_the_retries_stay_invalid(
    caplog: pytest.LogCaptureFixture,
) -> None:
    response, requests = _extract([EMPTY, "no json", "no json"])

    assert response.extraction.facts == []
    assert len(requests) == 3
    assert caplog.messages == [EMPTY_ANSWER_KEPT]


def test_short_block_may_have_no_facts() -> None:
    _, requests = _extract([EMPTY], text="Für Marta.")

    assert len(requests) == 1


def test_second_pass_may_add_nothing() -> None:
    _, requests = _extract([EMPTY], second_pass=True)

    assert len(requests) == 1
