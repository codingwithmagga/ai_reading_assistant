"""Relationships whose entities the block names only by another known name."""

import json
from typing import cast

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.entity_resolution import persist_block_extraction
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.extraction_schemas import (
    ChapterExtraction,
    ChapterParagraph,
    KnownEntity,
    validate_chapter_references,
)
from app.extraction_yield import DropReason, EvidenceMiss, ExtractionYield, KindYield
from app.models import (
    Book,
    Chapter,
    Entity,
    EntityAlias,
    EntityLink,
    ExtractionCheckpoint,
    Paragraph,
    Relationship,
    Series,
    SeriesVolume,
)
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from tests.summary_fakes import RecordingSummarizer
from tests.test_openai_extractor import FakeResponses

KNOWN = [
    KnownEntity(canonical_name="Jonas Kramer", entity_type="person", aliases=["Jonas", "Ron"]),
    KnownEntity(canonical_name="Ilse Brandt", entity_type="person", aliases=["die Fährfrau"]),
]


def _answer(
    entity_a: str = "Jonas Kramer",
    entity_b: str = "Ilse Brandt",
    aliases: list[tuple[str, str]] | None = None,
) -> ChapterExtraction:
    return ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [
                {"entity_name": owner, "alias": alias, "paragraph_ref": "p0"}
                for owner, alias in aliases or []
            ],
            "facts": [],
            "relationships": [
                {
                    "entity_a_name": entity_a,
                    "entity_b_name": entity_b,
                    "label": "Neffe",
                    "paragraph_ref": "p0",
                }
            ],
        }
    )


def _book(session: Session, texts: list[str], source_hash: str = "a") -> Book:
    book = Book(title="Am Fluss", source_hash=source_hash * 64, status="parsed")
    chapter = Chapter(
        book=book, index=0, start_position=0, end_position=len(texts) - 1, title="Eins"
    )
    for position, text in enumerate(texts):
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    session.add(book)
    session.commit()
    return book


def _entity(
    session: Session, book: Book, name: str, aliases: dict[str, int], first_position: int = 0
) -> Entity:
    entity = Entity(
        book_id=book.id, type="person", canonical_name=name, first_position=first_position
    )
    for alias, position in aliases.items():
        entity.aliases.append(EntityAlias(alias=alias, first_position=position))
    session.add(entity)
    session.commit()
    return entity


def _persist(
    session: Session,
    book: Book,
    answer: ChapterExtraction,
    *,
    start: int = 1,
    known_entities: list[KnownEntity] | None = None,
) -> KindYield:
    item_yield = ExtractionYield()
    persist_block_extraction(
        session,
        book=book,
        chapter=book.chapters[0],
        paragraphs=[p for p in book.paragraphs if p.position >= start],
        extraction=answer,
        known_entities=known_entities or [],
        item_yield=item_yield,
    )
    return item_yield.relationships


def _stored_positions(session: Session) -> list[int]:
    return list(session.scalars(select(Relationship.position)))


def _references(*texts: str) -> list[ChapterParagraph]:
    return [
        ChapterParagraph(reference=f"p{index}", text=text) for index, text in enumerate(texts)
    ]


@pytest.mark.parametrize(
    ("texts", "reference"),
    [
        (("Jonas winkte.", "Es regnete."), "p0"),
        (("Jonas winkte.", "Der Fährfrau war kalt.", "Es regnete."), "p1"),
        (("Rons Hut flog davon.", "Es regnete."), "p0"),
    ],
)
def test_reference_check_finds_known_aliases(texts: tuple[str, ...], reference: str) -> None:
    checked = validate_chapter_references(
        _answer(), _references(*texts), known_entities=KNOWN
    )

    assert [item.paragraph_ref for item in checked.relationships] == [reference]


def test_reference_check_finds_an_alias_of_the_same_answer() -> None:
    checked = validate_chapter_references(
        _answer(aliases=[("Jonas Kramer", "der Junge")]), _references("Der Junge winkte.")
    )

    assert len(checked.relationships) == 1


@pytest.mark.parametrize(
    ("text", "known"),
    [
        ("Es regnete.", KNOWN),
        # An alias is found as a whole word only.
        ("Die Elektronik streikte.", KNOWN),
        # A name two entities share is evidence for neither.
        (
            "Jonas winkte.",
            [*KNOWN, KnownEntity(canonical_name="Jonas Weber", entity_type="person",
                                 aliases=["Jonas"])],
        ),
    ],
)
def test_reference_check_drops_a_relationship_without_evidence(
    text: str, known: list[KnownEntity]
) -> None:
    item_yield = ExtractionYield()

    checked = validate_chapter_references(_answer(), _references(text), item_yield, known)

    assert checked.relationships == []
    assert item_yield.relationships.dropped == {DropReason.EVIDENCE_MISSING: 1}


def test_relationship_is_stored_at_the_last_mention_by_any_known_name(session: Session) -> None:
    book = _book(
        session,
        ["Anfang.", "Jonas winkte.", "Die Fährfrau rief.", "Jonas war ihr Neffe.", "Es regnete."],
    )
    _entity(session, book, "Jonas Kramer", {"Jonas": 0})
    _entity(session, book, "Ilse Brandt", {"die Fährfrau": 0})

    assert _persist(session, book, _answer()) == KindYield(kept=1)

    # The bond is only stated in the third paragraph; no earlier one may show it.
    assert _stored_positions(session) == [3]


def test_canonical_names_are_also_placed_at_their_last_mention(session: Session) -> None:
    book = _book(
        session,
        ["Anfang.", "Jonas Kramer sah Ilse Brandt.", "Jonas Kramer war ihr Neffe.", "Es regnete."],
    )
    _entity(session, book, "Jonas Kramer", {})
    _entity(session, book, "Ilse Brandt", {})

    _persist(session, book, _answer())

    assert _stored_positions(session) == [2]


def test_later_introduced_alias_is_no_evidence(session: Session) -> None:
    book = _book(session, ["Anfang.", "Der Fremde sah Ilse Brandt.", "Schluss.", "Ende."])
    _entity(session, book, "Jonas Kramer", {"der Fremde": 3})
    _entity(session, book, "Ilse Brandt", {})

    outcome = _persist(session, book, _answer())

    assert outcome.dropped == {DropReason.EVIDENCE_MISSING: 1}
    assert outcome.evidence_missing == {EvidenceMiss.NOT_IN_TEXT: 1}
    assert _stored_positions(session) == []


def test_shared_alias_is_no_evidence(session: Session) -> None:
    book = _book(session, ["Anfang.", "Der Junge sah Ilse Brandt."])
    _entity(session, book, "Jonas Kramer", {"der Junge": 0})
    _entity(session, book, "Emil Weber", {"der Junge": 0})
    _entity(session, book, "Ilse Brandt", {})

    assert _persist(session, book, _answer()).dropped == {DropReason.EVIDENCE_MISSING: 1}


def test_one_named_entity_is_not_enough(session: Session) -> None:
    book = _book(session, ["Anfang.", "Jonas winkte."])
    _entity(session, book, "Jonas Kramer", {"Jonas": 0})
    _entity(session, book, "Ilse Brandt", {})

    assert _persist(session, book, _answer()).dropped == {DropReason.EVIDENCE_MISSING: 1}


@pytest.mark.parametrize(("merged_from", "expected"), [(0, [1]), (2, [])])
def test_name_of_a_merged_entry_counts_from_the_merge_on(
    session: Session, merged_from: int, expected: list[int]
) -> None:
    book = _book(session, ["Anfang.", "Der Fremde sah Ilse Brandt.", "Schluss."])
    _entity(session, book, "Jonas Kramer", {})
    _entity(session, book, "der Fremde", {})
    _entity(session, book, "Ilse Brandt", {})
    session.add(
        EntityLink.between(
            kind="merge",
            entity_type="person",
            first=(book.id, "Jonas Kramer"),
            second=(book.id, "der Fremde"),
            position=merged_from,
        )
    )
    session.commit()

    _persist(session, book, _answer())

    assert _stored_positions(session) == expected


def test_alias_of_an_earlier_volume_is_evidence(session: Session) -> None:
    first = _book(session, ["Jonas Kramer, genannt Jonas, und Ilse Brandt."])
    _entity(session, first, "Jonas Kramer", {"Jonas": 0})
    _entity(session, first, "Ilse Brandt", {"die Fährfrau": 0})
    second = _book(session, ["Jonas sah die Fährfrau."], source_hash="b")
    series = Series(name="Fluss")
    session.add(series)
    session.flush()
    session.add_all(
        [
            SeriesVolume(series_id=series.id, book_id=book.id, volume=volume)
            for volume, book in ((1, first), (2, second))
        ]
    )
    session.commit()

    assert _persist(session, second, _answer(), start=0, known_entities=KNOWN).kept == 1
    assert _stored_positions(session) == [0]


def test_job_keeps_a_relationship_whose_names_are_only_known_from_earlier(
    session: Session,
) -> None:
    book = _book(session, ["Jonas Kramer, kurz Jonas, sah Ilse Brandt.", "Jonas half Ilse Brandt."])
    person = {"entity_type": "person", "first_mention_ref": "p0"}
    first = {
        "entities": [
            {**person, "canonical_name": "Jonas Kramer"},
            {**person, "canonical_name": "Ilse Brandt"},
        ],
        "aliases": [{"entity_name": "Jonas Kramer", "alias": "Jonas", "paragraph_ref": "p0"}],
        "facts": [],
        "relationships": [],
    }
    # Even the name as the text has it was lost: it is mapped to the canonical one.
    answers = [json.dumps(first), _answer(entity_a="Jonas").model_dump_json()]
    settings = Settings(
        _env_file=None,
        extraction_max_paragraphs_per_block=1,
        openai_max_attempts=1,
    )
    job = create_extraction_job(session, book.id)

    process_extraction_job(
        session,
        job.id,
        extractor=OpenAIChapterExtractor(
            settings, client=cast(ResponsesAPI, FakeResponses(answers))
        ),
        settings=settings,
        summarizer=RecordingSummarizer(),
    )

    assert _stored_positions(session) == [1]
    checkpoint = session.scalars(
        select(ExtractionCheckpoint).order_by(ExtractionCheckpoint.block_index.desc())
    ).first()
    assert checkpoint is not None and checkpoint.item_yield_json is not None
    item_yield = ExtractionYield.model_validate_json(checkpoint.item_yield_json)
    assert item_yield.relationships == KindYield(received=1, kept=1)
