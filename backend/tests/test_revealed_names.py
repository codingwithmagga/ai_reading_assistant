"""An entry known by a description is shown under its proper name once the text reveals it."""

import json
from collections.abc import Generator
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.entity_resolution import known_entities_at_position
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.models import (
    Book,
    Chapter,
    Entity,
    EntityAlias,
    Fact,
    Job,
    Paragraph,
    Series,
    SeriesVolume,
)
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from tests.summary_fakes import RecordingSummarizer
from tests.test_openai_extractor import FakeResponses

EMPTY = {"entities": [], "aliases": [], "facts": [], "relationships": []}
TEXTS = [
    "Die Landstreicherin beobachtete das Gasthaus.",
    "Marta sah die Landstreicherin am Tor.",
    "Die Landstreicherin nahm den Hut ab: Es war Frau Berger.",
    "Frau Berger kannte den Wirt.",
    "Frau Berger schwieg lange.",
    "Tante Olga, rief Marta, und Frau Berger lachte.",
]
REVEAL = 2


@pytest.fixture
def session(client: TestClient) -> Generator[Session, None, None]:
    """The database the API reads from."""
    with Session(client.app.state.test_engine) as database_session:
        yield database_session


def _alias(name: str, *, reveals_name: bool, owner: str = "Landstreicherin") -> dict:
    return {
        "entity_name": owner,
        "alias": name,
        "paragraph_ref": "p0",
        "reveals_name": reveals_name,
    }


def _fact(owner: str, text: str, reference: str) -> dict:
    return {
        "entity_name": owner,
        "text": text,
        "paragraph_ref": reference,
        "source_excerpt": text,
        "kind": "event",
    }


# Blocks of two paragraphs.
ANSWERS = [
    {
        **EMPTY,
        "entities": [
            {"canonical_name": "Landstreicherin", "entity_type": "person"},
            {"canonical_name": "Marta", "entity_type": "person"},
        ],
        "facts": [_fact("Landstreicherin", TEXTS[0], "p0")],
        "relationships": [
            {
                "entity_a_name": "Marta",
                "entity_b_name": "Landstreicherin",
                "label": "Beobachterin von",
                "paragraph_ref": "p1",
            }
        ],
    },
    {
        **EMPTY,
        "aliases": [_alias("Frau Berger", reveals_name=True)],
        "facts": [_fact("Landstreicherin", TEXTS[3], "p1")],
    },
    {
        **EMPTY,
        "aliases": [_alias("Tante Olga", reveals_name=False, owner="Frau Berger")],
        "facts": [_fact("Frau Berger", TEXTS[4], "p0")],
    },
]


def _create_book(session: Session, title: str = "Das Gasthaus", digit: str = "a") -> Book:
    book = Book(title=title, source_hash=digit * 64, status="parsed")
    chapter = Chapter(
        book=book, index=0, start_position=0, end_position=len(TEXTS) - 1, title="Eins"
    )
    for position, text in enumerate(TEXTS):
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    session.add(book)
    session.commit()
    return book


def _extract(
    session: Session, book: Book, *, second_pass: bool = False, answers: list[dict] | None = None
) -> tuple[FakeResponses, RecordingSummarizer]:
    settings = Settings(
        _env_file=None,
        extraction_max_paragraphs_per_block=2,
        extraction_max_block_characters=1_000,
        extraction_second_pass=second_pass,
        openai_max_attempts=1,
    )
    responses = FakeResponses([json.dumps(answer) for answer in answers or ANSWERS])
    summarizer = RecordingSummarizer()
    process_extraction_job(
        session,
        create_extraction_job(session, book.id).id,
        extractor=OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses)),
        settings=settings,
        summarizer=summarizer,
    )
    return responses, summarizer


def _entry(client: TestClient, book: Book, position: int) -> dict:
    entries = client.get(f"/books/{book.id}/entities", params={"position": position}).json()
    return next(entry for entry in entries if entry["canonical_name"] != "Marta")


@pytest.mark.parametrize(
    ("position", "name", "aliases"),
    [
        (REVEAL - 1, "Landstreicherin", []),
        (REVEAL, "Frau Berger", ["Landstreicherin"]),
        (5, "Frau Berger", ["Landstreicherin", "Tante Olga"]),
    ],
)
def test_entry_is_shown_under_the_revealed_name_from_the_reveal_on(
    client: TestClient, session: Session, position: int, name: str, aliases: list[str]
) -> None:
    book = _create_book(session)
    _extract(session, book)

    entry = _entry(client, book, position)

    assert entry["canonical_name"] == name
    assert [alias["alias"] for alias in entry["aliases"]] == aliases


def test_no_response_shows_the_name_before_the_reveal(client: TestClient, session: Session) -> None:
    book = _create_book(session)
    _extract(session, book)

    for path in ("entities", "recap", "chapter-overview", "export"):
        response = client.get(f"/books/{book.id}/{path}", params={"position": REVEAL - 1})
        assert response.status_code == 200
        assert "Berger" not in response.text
    lookup = client.get(
        f"/books/{book.id}/lookup", params={"position": REVEAL - 1, "q": "Frau Berger"}
    )
    assert lookup.json()["matches"] == []


@pytest.mark.parametrize("query", ["Landstreicherin", "Frau Berger"])
def test_lookup_finds_both_names_and_shows_the_revealed_one(
    client: TestClient, session: Session, query: str
) -> None:
    book = _create_book(session)
    _extract(session, book)

    response = client.get(f"/books/{book.id}/lookup", params={"position": 5, "q": query})

    (match,) = response.json()["matches"]
    assert match["entity"]["canonical_name"] == "Frau Berger"
    assert match["relationships"][0]["entity_b"]["canonical_name"] == "Frau Berger"
    assert len(match["facts"]) == 3


def test_later_blocks_know_the_entry_by_its_revealed_name(session: Session) -> None:
    book = _create_book(session)
    responses, _ = _extract(session, book)

    known = [
        json.loads(call["input"][1]["content"])["known_entities"] for call in responses.requests
    ]
    assert "Landstreicherin" in [entity["canonical_name"] for entity in known[1]]
    assert {
        "canonical_name": "Frau Berger",
        "entity_type": "person",
        "aliases": ["Landstreicherin"],
    } in known[2]
    # Still one entry under its first stored name, which links and backups refer to.
    assert sorted(session.scalars(select(Entity.canonical_name))) == ["Landstreicherin", "Marta"]


def test_second_pass_of_the_revealing_block_keeps_the_entry_in_one_piece(
    session: Session,
) -> None:
    book = _create_book(session)
    added = {**EMPTY, "facts": [_fact("Landstreicherin", TEXTS[2], "p0")]}
    responses, _ = _extract(
        session,
        book,
        second_pass=True,
        answers=[ANSWERS[0], EMPTY, ANSWERS[1], added, ANSWERS[2], EMPTY],
    )

    second_pass = json.loads(responses.requests[3]["input"][1]["content"])
    assert "Landstreicherin" in [
        entity["canonical_name"] for entity in second_pass["known_entities"]
    ]
    assert session.scalars(select(Fact.position).order_by(Fact.position)).all() == [0, 2, 3, 4]
    assert len(session.scalars(select(Entity)).all()) == 2
    # In a later block, stored facts carry the name the model knows the entry by.
    last = json.loads(responses.requests[5]["input"][1]["content"])
    assert [fact["entity_name"] for fact in last["already_extracted_facts"]] == ["Frau Berger"]


def test_summaries_use_the_name_known_at_the_end_of_the_chapter(session: Session) -> None:
    book = _create_book(session)
    _, summarizer = _extract(session, book)

    entity = next(
        item for item in summarizer.calls[0]["entities"] if item.canonical_name != "Marta"
    )
    assert entity.canonical_name == "Frau Berger"
    assert entity.aliases == ["Landstreicherin", "Tante Olga"]


def test_the_first_revealed_name_stays(client: TestClient, session: Session) -> None:
    book = _create_book(session)
    later = {**ANSWERS[2], "aliases": [_alias("Tante Olga", reveals_name=True)]}
    _extract(session, book, answers=[*ANSWERS[:2], later])

    assert _entry(client, book, 5)["canonical_name"] == "Frau Berger"


def test_a_later_block_can_mark_a_stored_alias_as_the_revealed_name(
    client: TestClient, session: Session
) -> None:
    book = _create_book(session)
    unmarked = {**ANSWERS[1], "aliases": [_alias("Frau Berger", reveals_name=False)]}
    marking = {**ANSWERS[2], "aliases": [_alias("Frau Berger", reveals_name=True)]}
    _extract(session, book, answers=[ANSWERS[0], unmarked, marking])

    assert _entry(client, book, 5)["canonical_name"] == "Frau Berger"


def test_a_later_volume_starts_with_the_revealed_name(session: Session) -> None:
    first = _create_book(session)
    _extract(session, first)
    second = _create_book(session, "Das Gasthaus 2", "b")
    series = Series(name="Gasthaus")
    session.add(series)
    session.flush()
    session.add_all(
        [
            SeriesVolume(book_id=first.id, series_id=series.id, volume=1),
            SeriesVolume(book_id=second.id, series_id=series.id, volume=2),
        ]
    )
    session.commit()

    names = [entity.canonical_name for entity in known_entities_at_position(session, second.id, 0)]

    assert "Frau Berger" in names
    assert "Landstreicherin" not in names


@pytest.mark.parametrize("written_before_the_field", [False, True])
def test_backup_keeps_which_alias_is_the_revealed_name(
    client: TestClient, session: Session, written_before_the_field: bool
) -> None:
    book = _create_book(session)
    _extract(session, book)
    backup = client.get("/backup")
    assert backup.status_code == 200
    data = backup.json()
    aliases = [
        alias
        for item in data["books"]
        for entity in item["entities"]
        for alias in entity["aliases"]
    ]
    assert {alias["alias"]: alias["reveals_name"] for alias in aliases} == {
        "Frau Berger": True,
        "Tante Olga": False,
    }
    if written_before_the_field:
        for alias in aliases:
            del alias["reveals_name"]
    session.execute(delete(Entity))
    session.execute(delete(Job))
    session.commit()

    restored = client.post(
        "/backup", files={"file": ("backup.json", json.dumps(data), "application/json")}
    )

    assert restored.status_code in (200, 201), restored.text
    assert session.scalars(
        select(EntityAlias.alias).where(EntityAlias.reveals_name)
    ).all() == ([] if written_before_the_field else ["Frau Berger"])
