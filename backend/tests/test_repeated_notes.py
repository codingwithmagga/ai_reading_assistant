"""A book states connections, and non-fiction also definitions, again; the notes should not."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.entity_resolution import known_entities_at_position, persist_block_extraction
from app.extraction_schemas import ChapterExtraction
from app.models import Book, Chapter, Paragraph, Relationship
from tests.test_preceding_text import EMPTY_ANSWER, _create_book, _run

TEXTS = [
    "Risikoschutz ist ein Teil der Vorsorge.",
    "Risikoschutz wehrt Verluste ab.",
    "Zur Erinnerung: Risikoschutz gehört zur Vorsorge.",
    "Risikoschutz braucht Zeit.",
]
DEFINITION = "Risikoschutz wehrt Verluste ab."


def _relationship(entity_a: str, entity_b: str, label: str) -> dict:
    return {
        "entity_a_name": entity_a,
        "entity_b_name": entity_b,
        "label": label,
    }


def _answers(entity_type: str, fact_kind: str, later: list[dict]) -> list[dict]:
    first = {
        **EMPTY_ANSWER,
        "entities": [
            {"canonical_name": name, "entity_type": entity_type}
            for name in ("Risikoschutz", "Vorsorge")
        ],
        "facts": [
            {
                "entity_name": "Risikoschutz",
                "text": DEFINITION,
                "source_excerpt": TEXTS[1],
                "kind": fact_kind,
            }
        ],
        "relationships": [_relationship("Risikoschutz", "Vorsorge", "Teil von")],
    }
    return [first, {**EMPTY_ANSWER, "relationships": later}]


def _nonfiction_book(session: Session) -> Book:
    book = _create_book(session, [TEXTS])
    book.kind, book.subject = "nonfiction", "finance"
    session.commit()
    return book


def _stored(session: Session, book: Book) -> list[tuple[str, int]]:
    return [
        (relationship.label, relationship.position)
        for relationship in session.scalars(
            select(Relationship)
            .where(Relationship.book_id == book.id)
            .order_by(Relationship.position, Relationship.label)
        )
    ]


def test_later_blocks_get_the_definitions_stored_so_far(session: Session) -> None:
    book = _nonfiction_book(session)

    first, second = _run(session, book, _answers("term", "definition", []))

    assert first["known_entities"] == []
    known = {entry["canonical_name"]: entry for entry in second["known_entities"]}
    assert known["Risikoschutz"]["definitions"] == [DEFINITION]
    assert "definitions" not in known["Vorsorge"]


def test_definitions_after_the_position_are_not_given(session: Session) -> None:
    book = _nonfiction_book(session)
    _run(session, book, _answers("term", "definition", []))

    known = known_entities_at_position(session, book.id, 0)

    assert known
    assert all(entity.definitions == [] for entity in known)


def test_a_repeated_relationship_of_nonfiction_is_stored_once(session: Session) -> None:
    book = _nonfiction_book(session)
    later = [
        _relationship("Risikoschutz", "Vorsorge", "Teil von"),
        _relationship("Risikoschutz", "Vorsorge", "ergänzt"),
        _relationship("Vorsorge", "Risikoschutz", "Teil von"),
    ]

    _run(session, book, _answers("term", "definition", later))

    stored = _stored(session, book)
    assert len(stored) == 3
    assert [label for label, _position in stored].count("Teil von") == 2  # both directions
    assert ("Teil von", 1) in stored
    assert ("ergänzt", 3) in stored


def test_a_repeated_relationship_of_a_novel_is_stored_once(session: Session) -> None:
    book = _create_book(session, [TEXTS])
    later = [
        _relationship("Risikoschutz", "Vorsorge", "teil von"),
        _relationship("Risikoschutz", "Vorsorge", "Gegner von"),
        _relationship("Vorsorge", "Risikoschutz", "Teil von"),
    ]

    _first, second = _run(session, book, _answers("group", "description", later))

    assert _stored(session, book) == [("Teil von", 1), ("Gegner von", 3), ("Teil von", 3)]
    assert all("definitions" not in entry for entry in second["known_entities"])


def test_a_relationship_found_earlier_than_the_stored_one_is_kept(session: Session) -> None:
    book = _create_book(session, [TEXTS])
    _run(session, book, _answers("group", "description", []))
    stored = session.scalars(select(Relationship)).one()
    stored.position = 3
    session.commit()
    chapter = session.scalars(select(Chapter)).one()
    paragraphs = list(session.scalars(select(Paragraph).order_by(Paragraph.position)))[:1]
    answer = {
        **EMPTY_ANSWER,
        "relationships": [_relationship("Risikoschutz", "Vorsorge", "Teil von")],
    }

    persist_block_extraction(
        session,
        book=book,
        chapter=chapter,
        paragraphs=paragraphs,
        extraction=ChapterExtraction.model_validate(answer),
    )

    assert _stored(session, book) == [("Teil von", 0), ("Teil von", 3)]
