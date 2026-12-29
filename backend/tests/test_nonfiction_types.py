import json
from typing import cast

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.entity_resolution import persist_block_extraction
from app.extraction_schemas import (
    ChapterExtraction,
    ChapterParagraph,
    EntityType,
    FactKind,
    KnownEntity,
    allowed_entity_types,
    allowed_fact_kinds,
    chapter_extraction_json_schema,
)
from app.models import Book, Chapter, Entity, Fact, Paragraph
from app.openai_extractor import InvalidExtractionOutputError, OpenAIChapterExtractor, ResponsesAPI
from app.schemas import BookKind
from tests.api_helpers import build_test_epub
from tests.test_openai_extractor import FakeResponses

NOVEL_ENTITY_TYPES = ["person", "place", "group", "object", "concept"]
NOVEL_FACT_KINDS = ["description", "relationship", "event", "motivation"]
NONFICTION_ENTITY_TYPES = ["person", "group", "place", "term", "tool", "work"]
NONFICTION_FACT_KINDS = ["definition", "description", "example", "claim", "relationship", "event"]
TERM_TEXT = "Ein Hebel ist ein Werkzeug."


def _answer(entity_type: str, fact_kind: str) -> dict[str, object]:
    return {
        "entities": [
            {"canonical_name": "Hebel", "entity_type": entity_type, "first_mention_ref": "p0"}
        ],
        "aliases": [],
        "facts": [
            {
                "entity_name": "Hebel",
                "text": "Ein Hebel ist ein Werkzeug.",
                "paragraph_ref": "p0",
                "source_excerpt": TERM_TEXT,
                "kind": fact_kind,
            }
        ],
        "relationships": [],
    }


@pytest.mark.parametrize(
    ("kind", "entity_types", "fact_kinds"),
    [
        (BookKind.FICTION, NOVEL_ENTITY_TYPES, NOVEL_FACT_KINDS),
        (BookKind.NONFICTION, NONFICTION_ENTITY_TYPES, NONFICTION_FACT_KINDS),
        ("nonfiction", NONFICTION_ENTITY_TYPES, NONFICTION_FACT_KINDS),
    ],
)
def test_each_book_kind_allows_its_own_types_and_kinds(
    kind: BookKind | str, entity_types: list[str], fact_kinds: list[str]
) -> None:
    assert {item.value for item in allowed_entity_types(kind)} == set(entity_types)
    assert {item.value for item in allowed_fact_kinds(kind)} == set(fact_kinds)


def test_an_unknown_book_kind_has_no_allowed_types() -> None:
    with pytest.raises(ValueError, match="poetry"):
        allowed_entity_types("poetry")


def test_the_new_values_exist_as_members() -> None:
    assert {EntityType.TERM, EntityType.TOOL, EntityType.WORK} <= set(EntityType)
    assert {FactKind.DEFINITION, FactKind.EXAMPLE, FactKind.CLAIM} <= set(FactKind)


@pytest.mark.parametrize(
    ("kind", "entity_type", "fact_kind", "valid"),
    [
        ("fiction", "person", "motivation", True),
        ("fiction", "term", "description", False),
        ("fiction", "concept", "claim", False),
        ("fiction", "tool", "definition", False),
        ("nonfiction", "term", "definition", True),
        ("nonfiction", "work", "claim", True),
        ("nonfiction", "object", "description", False),
        ("nonfiction", "concept", "description", False),
        ("nonfiction", "person", "motivation", False),
    ],
)
def test_parsing_an_answer_accepts_only_what_its_book_kind_allows(
    kind: str, entity_type: str, fact_kind: str, valid: bool
) -> None:
    payload = json.dumps(_answer(entity_type, fact_kind))

    if valid:
        result = ChapterExtraction.model_validate_json(payload, context={"book_kind": kind})
        assert result.entities[0].entity_type.value == entity_type
    else:
        with pytest.raises(ValidationError):
            ChapterExtraction.model_validate_json(payload, context={"book_kind": kind})


def test_an_unknown_type_never_parses() -> None:
    with pytest.raises(ValidationError):
        ChapterExtraction.model_validate(_answer("animal", "description"))


def test_the_output_schema_of_a_novel_is_what_it_was_before_non_fiction() -> None:
    schema = chapter_extraction_json_schema("fiction")

    assert schema["$defs"]["EntityType"]["enum"] == NOVEL_ENTITY_TYPES
    assert schema["$defs"]["FactKind"]["enum"] == NOVEL_FACT_KINDS


def test_the_output_schema_of_non_fiction_lists_its_values() -> None:
    schema = chapter_extraction_json_schema("nonfiction")

    assert set(schema["$defs"]["EntityType"]["enum"]) == set(NONFICTION_ENTITY_TYPES)
    assert set(schema["$defs"]["FactKind"]["enum"]) == set(NONFICTION_FACT_KINDS)


def test_the_output_schema_does_not_change_the_model_schema() -> None:
    chapter_extraction_json_schema("fiction")

    assert "term" in ChapterExtraction.model_json_schema()["$defs"]["EntityType"]["enum"]


def test_a_novel_extraction_with_a_non_fiction_type_is_retried_then_refused() -> None:
    answer = json.dumps({**_answer("term", "definition"), "block_summary": None})
    responses = FakeResponses([answer, answer])
    extractor = OpenAIChapterExtractor(
        Settings(_env_file=None, openai_max_attempts=2), client=cast(ResponsesAPI, responses)
    )

    with pytest.raises(InvalidExtractionOutputError):
        extractor.extract(
            kind=BookKind.FICTION,
            subject=None,
            chapter_title=None,
            paragraphs=[ChapterParagraph(reference="p0", text=TERM_TEXT)],
            known_entities=[KnownEntity(canonical_name="Hebel", entity_type="person")],
        )

    assert len(responses.requests) == 2


def _book(session: Session, kind: str) -> Book:
    book = Book(
        title="Buch",
        source_hash="e" * 64,
        status="ready",
        kind=kind,
        subject=None if kind == "fiction" else "programming",
    )
    chapter = Chapter(book=book, index=0, title="Eins", start_position=0, end_position=0)
    book.paragraphs.append(Paragraph(chapter=chapter, position=0, text=TERM_TEXT))
    session.add(book)
    session.commit()
    return book


def _persist(session: Session, book: Book, entity_type: str, fact_kind: str) -> None:
    persist_block_extraction(
        session,
        book=book,
        chapter=book.chapters[0],
        paragraphs=list(book.paragraphs),
        extraction=ChapterExtraction.model_validate(_answer(entity_type, fact_kind)),
    )


def test_persistence_stores_the_types_of_a_non_fiction_book(session: Session) -> None:
    book = _book(session, "nonfiction")

    _persist(session, book, "term", "definition")

    entity = session.scalars(select(Entity)).one()
    assert entity.type == "term"
    assert session.scalars(select(Fact)).one().kind == "definition"


@pytest.mark.parametrize(
    ("kind", "entity_type", "fact_kind"),
    [
        ("fiction", "term", "description"),
        ("fiction", "person", "claim"),
        ("nonfiction", "object", "description"),
        ("nonfiction", "person", "motivation"),
    ],
)
def test_persistence_refuses_what_the_book_kind_does_not_allow(
    session: Session, kind: str, entity_type: str, fact_kind: str
) -> None:
    book = _book(session, kind)

    with pytest.raises(ValueError, match=kind):
        _persist(session, book, entity_type, fact_kind)

    assert session.scalars(select(Entity)).all() == []
    assert session.scalars(select(Fact)).all() == []


def nonfiction_book_with_term(client: TestClient) -> str:
    response = client.post(
        "/books",
        files={"file": ("term.epub", build_test_epub("term"), "application/epub+zip")},
        data={"kind": "nonfiction", "subject": "programming"},
    )
    assert response.status_code == 201, response.text
    book_id = response.json()["id"]
    with Session(client.app.state.test_engine) as session:
        book = session.get(Book, book_id)
        assert book is not None
        chapter = session.scalar(select(Chapter).where(Chapter.book_id == book_id))
        assert chapter is not None
        excerpt = "Marta betritt den Raum."
        term = Entity(book=book, type="term", canonical_name="Marta", first_position=1)
        session.add_all(
            [
                term,
                Fact(
                    book=book,
                    entity=term,
                    chapter=chapter,
                    position=1,
                    kind="definition",
                    text="Marta ist ein Begriff.",
                    source_excerpt=excerpt,
                ),
            ]
        )
        session.commit()
    return book_id


def test_the_api_returns_and_filters_by_the_new_types_and_kinds(client: TestClient) -> None:
    book_id = nonfiction_book_with_term(client)

    terms = client.get(f"/books/{book_id}/entities", params={"position": 2, "type": "term"})
    people = client.get(f"/books/{book_id}/entities", params={"position": 2, "type": "person"})
    lookup = client.get(f"/books/{book_id}/lookup", params={"q": "Marta", "position": 2})
    overview = client.get(f"/books/{book_id}/chapter-overview", params={"position": 2})
    export = client.get(f"/books/{book_id}/export", params={"position": 2})

    assert [item["type"] for item in terms.json()] == ["term"]
    assert people.json() == []
    [match] = lookup.json()["matches"]
    assert match["entity"]["type"] == "term"
    assert match["facts"][0]["kind"] == "definition"
    assert overview.status_code == export.status_code == 200
    assert "definition" in export.text


def test_a_backup_with_the_new_types_round_trips(client: TestClient) -> None:
    nonfiction_book_with_term(client)
    backup = client.get("/backup").json()
    [book] = backup["books"]
    assert [entity["type"] for entity in book["entities"]] == ["term"]
    assert [fact["kind"] for fact in book["facts"]] == ["definition"]

    result = client.post(
        "/backup", files={"file": ("backup.json", json.dumps(backup), "application/json")}
    )

    assert result.status_code == 200, result.text


@pytest.mark.parametrize(
    ("book_kind", "entity_type", "fact_kind"),
    [
        ("fiction", "term", "description"),
        ("fiction", "person", "claim"),
        ("nonfiction", "object", "definition"),
        ("nonfiction", "term", "motivation"),
    ],
)
def test_a_backup_with_types_the_book_kind_forbids_is_rejected(
    client: TestClient, book_kind: str, entity_type: str, fact_kind: str
) -> None:
    nonfiction_book_with_term(client)
    backup = client.get("/backup").json()
    [book] = backup["books"]
    book["entities"][0]["type"] = entity_type
    book["facts"][0]["kind"] = fact_kind
    if book_kind == "fiction":
        book["kind"], book["subject"] = "fiction", None

    result = client.post(
        "/backup", files={"file": ("backup.json", json.dumps(backup), "application/json")}
    )

    assert result.status_code == 422
    assert result.json()["detail"]["code"] == "invalid_backup"


def test_a_backup_merge_proposal_needs_a_type_of_its_book_kind(client: TestClient) -> None:
    nonfiction_book_with_term(client)
    backup = client.get("/backup").json()
    backup["books"][0]["merge_proposals"] = [
        {"entity_type": "concept", "name_a": "A", "name_b": "B", "position": 0}
    ]

    result = client.post(
        "/backup", files={"file": ("backup.json", json.dumps(backup), "application/json")}
    )

    assert result.status_code == 422
    assert result.json()["detail"]["code"] == "invalid_backup"
