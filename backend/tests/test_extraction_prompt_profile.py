import json
from pathlib import Path
from typing import cast

import pytest

from app.config import Settings
from app.extraction_prompt import (
    UnsupportedBookKindError,
    build_chapter_input,
    extraction_system_prompt,
)
from app.extraction_schemas import ChapterParagraph, EntityType, KnownEntity
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from app.schemas import BookKind, BookSubject
from tests.test_openai_extractor import VALID_OUTPUT, FakeResponses

FIXTURES = Path(__file__).parent / "fixtures"


def test_composed_fiction_prompt_equals_the_frozen_prompt() -> None:
    """Edit `fixtures/extraction_system_fiction.txt` together with the prompt parts, on
    purpose: the novel evaluation stays comparable only while the prompt is unchanged."""
    frozen = (FIXTURES / "extraction_system_fiction.txt").read_text(encoding="utf-8")

    assert extraction_system_prompt(BookKind.FICTION, None) == frozen.strip()


def test_chapter_input_of_a_novel_equals_the_frozen_input() -> None:
    frozen = (FIXTURES / "chapter_input_fiction.json").read_text(encoding="utf-8").strip()

    request = build_chapter_input(
        kind=BookKind.FICTION,
        chapter_title="Kapitel 1",
        paragraphs=[
            ChapterParagraph(reference="p0", text="Marta ging zum Markt."),
            ChapterParagraph(reference="p1", text="Sie traf Jonas."),
        ],
        known_entities=[
            KnownEntity(
                canonical_name="Marta", entity_type=EntityType.PERSON, aliases=["Tante Marta"]
            )
        ],
        output_language="de",
    )

    assert request == frozen


def test_nonfiction_has_no_prompt_yet() -> None:
    with pytest.raises(UnsupportedBookKindError):
        extraction_system_prompt(BookKind.NONFICTION, BookSubject.PROGRAMMING)
    with pytest.raises(UnsupportedBookKindError):
        build_chapter_input(
            kind=BookKind.NONFICTION, chapter_title=None, paragraphs=[], known_entities=[]
        )


def test_extractor_composes_the_prompt_of_the_given_kind() -> None:
    responses = FakeResponses([VALID_OUTPUT])
    extractor = OpenAIChapterExtractor(
        Settings(_env_file=None, openai_api_key="test"), client=cast(ResponsesAPI, responses)
    )

    extractor.extract(
        kind=BookKind.FICTION,
        subject=None,
        chapter_title=None,
        paragraphs=[ChapterParagraph(reference="p0", text="Marta kommt herein.")],
        known_entities=[],
    )

    system, user = responses.requests[0]["input"]
    assert system["content"] == extraction_system_prompt(BookKind.FICTION, None)
    assert "person|place|group|object|concept" in user["content"]
    assert json.loads(user["content"])["paragraphs"] == [{"text": "Marta kommt herein."}]


def test_extractor_refuses_a_kind_without_a_prompt() -> None:
    responses = FakeResponses([])
    extractor = OpenAIChapterExtractor(
        Settings(_env_file=None, openai_api_key="test"), client=cast(ResponsesAPI, responses)
    )

    with pytest.raises(UnsupportedBookKindError):
        extractor.extract(
            kind=BookKind.NONFICTION,
            subject=BookSubject.FINANCE,
            chapter_title=None,
            paragraphs=[ChapterParagraph(reference="p0", text="Text.")],
            known_entities=[],
        )
    assert responses.requests == []

