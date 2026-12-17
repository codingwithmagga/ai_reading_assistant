"""Two entries of one book that the book later shows to be the same, merged from there on."""

import json
from typing import cast

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backup_schemas import BackupEntityLink, BackupMergeProposal
from app.config import Settings
from app.entity_resolution import known_entities_at_position
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.extraction_reset import discard_extraction_range
from app.extraction_yield import DropReason, ExtractionYield, KindYield
from app.models import (
    Book,
    Chapter,
    Entity,
    EntityLink,
    EntityMergeProposal,
    ExtractionCheckpoint,
    Paragraph,
)
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from app.series_scope import link_entities, list_scoped_entities, scope_links, visible_scopes
from tests.summary_fakes import RecordingSummarizer
from tests.test_openai_extractor import FakeResponses

EMPTY = {"entities": [], "aliases": [], "facts": [], "relationships": []}
TEXTS = [
    "Mr Dursley leitete eine Firma für Bohrmaschinen.",
    "Mr Dursley mochte keine Überraschungen.",
    "Onkel Vernon schimpfte beim Frühstück.",
    "Onkel Vernon las die Zeitung.",
    "Onkel Vernon brummte vor sich hin.",
    "Dann ging er zur Arbeit.",
    "Onkel Vernon gähnte.",
    "Onkel Vernon schlief ein.",
]


def _person(name: str, entity_type: str = "person") -> dict:
    return {"canonical_name": name, "entity_type": entity_type, "first_mention_ref": "p0"}


FIRST = {**EMPTY, "entities": [_person("Mr Dursley")]}
SECOND = {**EMPTY, "entities": [_person("Onkel Vernon")]}
# The model recognises the uncle as Mr Dursley, both already stored apart.
LINKING = {
    **EMPTY,
    "aliases": [{"entity_name": "Mr Dursley", "alias": "Onkel Vernon", "paragraph_ref": "p0"}],
}
# Blocks of two paragraphs: the third and the fourth block each link the two entries.
CONFIRMED = [FIRST, SECOND, LINKING, LINKING]


def _create_book(session: Session) -> Book:
    book = Book(title="Ligusterweg", source_hash="e" * 64, status="parsed")
    chapter = Chapter(
        book=book, index=0, start_position=0, end_position=len(TEXTS) - 1, title="Eins"
    )
    for position, text in enumerate(TEXTS):
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    session.add(book)
    session.commit()
    return book


def _run(session: Session, book: Book, answers: list[dict]) -> None:
    settings = Settings(
        _env_file=None,
        extraction_max_paragraphs_per_block=2,
        extraction_max_block_characters=1_000,
        openai_max_attempts=1,
    )
    job = create_extraction_job(session, book.id)
    process_extraction_job(
        session,
        job.id,
        extractor=OpenAIChapterExtractor(
            settings,
            client=cast(ResponsesAPI, FakeResponses([json.dumps(answer) for answer in answers])),
        ),
        settings=settings,
        summarizer=RecordingSummarizer(),
    )


def _groups(session: Session, book: Book, position: int) -> list[set[str]]:
    scopes = visible_scopes(session, book, position)
    groups = link_entities(list_scoped_entities(session, scopes), scope_links(session, scopes))
    return [{member.entity.canonical_name for member in group} for group in groups]


def _last_block_yield(session: Session) -> ExtractionYield:
    checkpoint = session.scalars(
        select(ExtractionCheckpoint).order_by(ExtractionCheckpoint.block_index.desc())
    ).first()
    assert checkpoint is not None and checkpoint.item_yield_json is not None
    return ExtractionYield.model_validate_json(checkpoint.item_yield_json)


def test_one_linking_block_only_proposes_the_merge(session: Session) -> None:
    book = _create_book(session)

    _run(session, book, [FIRST, SECOND, LINKING, EMPTY])

    assert session.scalars(select(EntityLink)).all() == []
    proposal = session.scalars(select(EntityMergeProposal)).one()
    assert (proposal.book_id, proposal.position) == (book.id, 4)
    assert {proposal.name_a, proposal.name_b} == {"Mr Dursley", "Onkel Vernon"}
    # One model answer may be a slip: the reader still sees two people.
    assert sorted(_groups(session, book, 7), key=len) == [{"Mr Dursley"}, {"Onkel Vernon"}]


def test_second_linking_block_merges_from_its_position(session: Session) -> None:
    book = _create_book(session)

    _run(session, book, CONFIRMED)

    link = session.scalars(select(EntityLink)).one()
    assert (link.kind, link.book_a_id, link.book_b_id) == ("merge", book.id, book.id)
    assert {link.name_a, link.name_b} == {"Mr Dursley", "Onkel Vernon"}
    assert link.position == 6
    assert _last_block_yield(session).aliases == KindYield(received=1, kept=1)
    # Before the confirming block, the reader sees two people.
    assert sorted(_groups(session, book, 5), key=len) == [{"Mr Dursley"}, {"Onkel Vernon"}]
    assert _groups(session, book, 6) == [{"Mr Dursley", "Onkel Vernon"}]


def test_a_block_cannot_confirm_its_own_proposal(session: Session) -> None:
    book = _create_book(session)
    twice = {
        **LINKING,
        "aliases": [
            *LINKING["aliases"],
            {"entity_name": "Mr Dursley", "alias": "Onkel Vernon", "paragraph_ref": "p1"},
        ],
    }

    _run(session, book, [FIRST, SECOND, twice, EMPTY])

    assert session.scalars(select(EntityLink)).all() == []
    assert len(session.scalars(select(EntityMergeProposal)).all()) == 1


def test_extraction_context_offers_merged_entries_as_one(session: Session) -> None:
    book = _create_book(session)
    _run(session, book, CONFIRMED)

    before = known_entities_at_position(session, book.id, 5)
    after = known_entities_at_position(session, book.id, 6)

    assert sorted(entity.canonical_name for entity in before) == ["Mr Dursley", "Onkel Vernon"]
    assert [(entity.canonical_name, entity.aliases) for entity in after] == [
        ("Mr Dursley", ["Onkel Vernon"])
    ]


def test_repeated_link_adds_nothing(session: Session) -> None:
    book = _create_book(session)
    session.add(
        Paragraph(
            book_id=book.id,
            chapter_id=book.chapters[0].id,
            position=len(TEXTS),
            text="Onkel Vernon gähnte.",
        )
    )
    book.chapters[0].end_position = len(TEXTS)
    session.commit()

    _run(session, book, [*CONFIRMED, LINKING])

    assert len(session.scalars(select(EntityLink)).all()) == 1
    assert _last_block_yield(session).aliases == KindYield(
        received=1, dropped={DropReason.DUPLICATE: 1}
    )


@pytest.mark.parametrize("case", ["other type", "kept apart by the reader"])
def test_alias_of_another_entry_stays_a_conflict(session: Session, case: str) -> None:
    book = _create_book(session)
    second = SECOND
    if case == "other type":
        second = {**EMPTY, "entities": [_person("Onkel Vernon", "group")]}
    else:
        session.add(
            EntityLink.between(
                kind="split",
                entity_type="person",
                first=(book.id, "Mr Dursley"),
                second=(book.id, "Onkel Vernon"),
            )
        )
        session.commit()

    _run(session, book, [FIRST, second, LINKING, LINKING])

    assert [link.kind for link in session.scalars(select(EntityLink))] == (
        [] if case == "other type" else ["split"]
    )
    assert session.scalars(select(EntityMergeProposal)).all() == []
    assert _last_block_yield(session).aliases == KindYield(
        received=1, dropped={DropReason.ALIAS_CONFLICT: 1}
    )


def test_discarding_the_linking_block_removes_its_merge(session: Session) -> None:
    book = _create_book(session)
    _run(session, book, CONFIRMED)

    discard_extraction_range(session, book.id, min_chapter_index=0, max_chapter_index=0)

    assert session.scalars(select(EntityLink)).all() == []
    assert session.scalars(select(EntityMergeProposal)).all() == []


def test_merge_within_a_book_needs_its_position_in_a_backup() -> None:
    fields = {
        "kind": "merge",
        "entity_type": "person",
        "book_a": "a" * 64,
        "name_a": "Mr Dursley",
        "book_b": "a" * 64,
        "name_b": "Onkel Vernon",
    }

    with pytest.raises(ValidationError):
        BackupEntityLink.model_validate(fields)
    assert BackupEntityLink.model_validate({**fields, "position": 4}).position == 4


def test_merge_proposal_in_a_backup_names_its_entries_in_order() -> None:
    fields = {"entity_type": "person", "position": 4}

    with pytest.raises(ValidationError):
        BackupMergeProposal.model_validate(
            {**fields, "name_a": "Onkel Vernon", "name_b": "Mr Dursley"}
        )
    assert BackupMergeProposal.model_validate(
        {**fields, "name_a": "Mr Dursley", "name_b": "Onkel Vernon"}
    ).position == 4


def _api_book(client: TestClient) -> Book:
    with Session(client.app.state.test_engine, expire_on_commit=False) as session:
        book = _create_book(session)
        _run(session, book, CONFIRMED)
        return book


def test_api_lists_the_merge_only_from_its_position_and_can_split_it(
    client: TestClient,
) -> None:
    book = _api_book(client)

    assert client.get(f"/books/{book.id}/entity-links", params={"position": 5}).json() == []
    links = client.get(f"/books/{book.id}/entity-links", params={"position": 6}).json()
    assert [(link["kind"], link["position"]) for link in links] == [("merge", 6)]

    with Session(client.app.state.test_engine) as session:
        uncle = session.scalars(
            select(Entity).where(Entity.canonical_name == "Onkel Vernon")
        ).one()
        uncle_id = uncle.id
    response = client.post(
        f"/books/{book.id}/entity-links",
        json={"kind": "split", "entity_id": uncle_id, "position": 6},
    )

    assert response.status_code == 201
    with Session(client.app.state.test_engine) as session:
        stored = session.get(Book, book.id)
        assert stored is not None
        assert sorted(_groups(session, stored, 7), key=len) == [{"Mr Dursley"}, {"Onkel Vernon"}]


def test_backup_restores_a_merge_within_a_book_and_its_proposal(client: TestClient) -> None:
    from tests.test_backup_api import restore

    book = _api_book(client)
    backup = client.get("/backup").json()
    assert [(link["kind"], link["position"]) for link in backup["entity_links"]] == [
        ("merge", 6)
    ]
    assert [
        (item["name_a"], item["name_b"], item["position"])
        for item in backup["books"][0]["merge_proposals"]
    ] == [("Mr Dursley", "Onkel Vernon", 4)]
    with Session(client.app.state.test_engine) as session:
        session.execute(EntityLink.__table__.delete())
        session.execute(EntityMergeProposal.__table__.delete())
        session.commit()

    assert restore(client, backup).status_code == 200

    with Session(client.app.state.test_engine) as session:
        link = session.scalars(select(EntityLink)).one()
        assert (link.book_a_id, link.position) == (book.id, 6)
        proposal = session.scalars(select(EntityMergeProposal)).one()
        assert (proposal.book_id, proposal.position) == (book.id, 4)
