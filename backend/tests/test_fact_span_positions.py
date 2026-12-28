"""A fact that draws on several paragraphs is placed at the last one it quotes (#192)."""

import json
from typing import cast

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.extraction_prompt import extraction_system_prompt
from app.extraction_schemas import ChapterExtraction, ChapterParagraph, validate_chapter_references
from app.models import Book, Chapter, Fact, Paragraph
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from app.schemas import BookKind
from tests.summary_fakes import RecordingSummarizer
from tests.test_openai_extractor import FakeResponses

TEXTS = [
    "Frau Berger bat Paul, im Goldenen Hirsch niemandem davon zu erzählen.",
    "Paul nickte stumm.",
    "Sie sei früher Köchin im Goldenen Hirsch gewesen, bis man sie entlassen habe.",
    "Dann schwiegen beide.",
]
SPANNING_FACT = {
    "entity_name": "Frau Berger",
    "text": (
        "Frau Berger bittet Paul um Verschwiegenheit; sie war früher Köchin im "
        "Goldenen Hirsch und wurde entlassen."
    ),
    "paragraph_ref": "p0",
    "source_excerpt": "Frau Berger bat Paul … bis man sie entlassen habe",
    "kind": "event",
}


def _extraction(fact: dict) -> ChapterExtraction:
    return ChapterExtraction.model_validate(
        {"entities": [], "aliases": [], "facts": [fact], "relationships": []}
    )


def _paragraphs() -> list[ChapterParagraph]:
    return [ChapterParagraph(reference=f"p{index}", text=text) for index, text in enumerate(TEXTS)]


def test_fact_quoting_several_paragraphs_refers_to_the_last_one() -> None:
    repaired = validate_chapter_references(_extraction(SPANNING_FACT), _paragraphs())

    assert [fact.paragraph_ref for fact in repaired.facts] == ["p2"]


@pytest.mark.parametrize("ellipsis", ["…", " … ", "...", " ...", " […] "])
def test_an_ellipsis_right_after_a_full_stop_does_not_hide_the_last_quote(ellipsis: str) -> None:
    """ "stumm.…Sie" was split so that the last part began with a stray full stop; it matched no
    paragraph, and the fact was shown at an earlier one."""
    excerpt = f"Paul nickte stumm.{ellipsis}Sie sei früher Köchin im Goldenen Hirsch gewesen"

    repaired = validate_chapter_references(
        _extraction({**SPANNING_FACT, "source_excerpt": excerpt}), _paragraphs()
    )

    assert [fact.paragraph_ref for fact in repaired.facts] == ["p2"]


def test_a_last_quote_that_appears_again_still_places_the_fact() -> None:
    paragraphs = [*_paragraphs(), ChapterParagraph(reference="p4", text="Sie sei früher Köchin.")]
    fact = {**SPANNING_FACT, "source_excerpt": "Paul nickte stumm … Sie sei früher Köchin"}

    repaired = validate_chapter_references(_extraction(fact), paragraphs)

    assert [fact.paragraph_ref for fact in repaired.facts] == ["p2"]


def test_fact_quoting_one_paragraph_keeps_referring_to_it() -> None:
    fact = {**SPANNING_FACT, "source_excerpt": "Frau Berger bat Paul … niemandem davon"}

    repaired = validate_chapter_references(_extraction(fact), _paragraphs())

    assert [fact.paragraph_ref for fact in repaired.facts] == ["p0"]


def _create_book(session: Session) -> Book:
    book = Book(title="Goldener Hirsch", source_hash="f" * 64, status="parsed")
    chapter = Chapter(
        book=book, index=0, start_position=0, end_position=len(TEXTS) - 1, title="Eins"
    )
    for position, text in enumerate(TEXTS):
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    session.add(book)
    session.commit()
    return book


def test_spanning_fact_is_stored_at_its_last_paragraph(session: Session) -> None:
    book = _create_book(session)
    answer = {
        "entities": [
            {"canonical_name": "Frau Berger", "entity_type": "person", "first_mention_ref": "p0"}
        ],
        "aliases": [],
        "facts": [SPANNING_FACT],
        "relationships": [],
    }
    settings = Settings(
        _env_file=None,
        extraction_max_paragraphs_per_block=4,
        extraction_max_block_characters=1_000,
        openai_max_attempts=1,
    )
    job = create_extraction_job(session, book.id)
    process_extraction_job(
        session,
        job.id,
        extractor=OpenAIChapterExtractor(
            settings, client=cast(ResponsesAPI, FakeResponses([json.dumps(answer)]))
        ),
        settings=settings,
        summarizer=RecordingSummarizer(),
    )

    positions = list(session.scalars(select(Fact.position).where(Fact.book_id == book.id)))
    # A reader at position 0 or 1 must not learn what paragraph 2 reveals.
    assert positions == [2]


def test_system_prompt_asks_to_quote_every_paragraph_a_fact_uses() -> None:
    prompt = extraction_system_prompt(BookKind.FICTION, None)

    assert "quote every paragraph it uses" in prompt
    assert "the last quoted paragraph" in prompt
