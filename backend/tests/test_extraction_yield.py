"""How many items of each model answer reach the notes, and why the others were dropped."""

import json
from typing import cast

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.entity_resolution import persist_block_extraction
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.extraction_schemas import ChapterExtraction
from app.extraction_yield import (
    DropReason,
    EvidenceMiss,
    ExtractionYield,
    KindYield,
    evidence_miss_reason,
)
from app.extraction_yield_report import (
    book_extraction_yield,
    format_book_yield,
    format_books,
)
from app.models import (
    Book,
    Chapter,
    Entity,
    EntityAlias,
    ExtractionCheckpoint,
    Job,
    Paragraph,
)
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from tests.summary_fakes import RecordingSummarizer
from tests.test_backup_api import restore, upload
from tests.test_openai_extractor import FakeResponses

EMPTY_ANSWER = {"entities": [], "aliases": [], "facts": [], "relationships": []}


def _create_book(session: Session) -> Book:
    book = Book(title="Fährbuch", source_hash="y" * 64, status="parsed")
    first = Chapter(book=book, index=0, start_position=0, end_position=2, title="Die Fähre")
    second = Chapter(book=book, index=1, start_position=3, end_position=3, title="Der Steg")
    for chapter, position, text in (
        (first, 0, "Die Fähre legt im Morgennebel an."),
        (first, 1, "Jonas trägt die Kiste an Land."),
        (first, 2, "Jonas grüßt Ilse am Steg."),
        (second, 3, "Ilse, die Fährfrau, bindet das Seil fest."),
    ):
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    session.add(book)
    session.commit()
    return book


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        extraction_max_paragraphs_per_block=3,
        extraction_max_block_characters=500,
        openai_max_attempts=1,
    )


def _run(session: Session, book: Book, answers: list[dict | str]) -> Job:
    job = create_extraction_job(session, book.id)
    responses = FakeResponses(
        [answer if isinstance(answer, str) else json.dumps(answer) for answer in answers]
    )
    settings = _settings()
    return process_extraction_job(
        session,
        job.id,
        extractor=OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses)),
        settings=settings,
        summarizer=RecordingSummarizer(),
    )


def _entity(name: str, ref: str) -> dict:
    return {"canonical_name": name, "entity_type": "person", "first_mention_ref": ref}


def _fact(name: str, excerpt: str, ref: str = "p0", text: str = "Ein Fakt.") -> dict:
    return {
        "entity_name": name,
        "text": text,
        "paragraph_ref": ref,
        "source_excerpt": excerpt,
        "kind": "event",
    }


FIRST_BLOCK = {
    "entities": [
        _entity("Ilse", "p2"),
        # Named in two paragraphs of the block: it starts at the first of them.
        _entity("Jonas", "p2"),
        _entity("Kapitän", "p0"),
    ],
    "aliases": [],
    "facts": [
        _fact("Ilse", "Jonas grüßt Ilse am Steg.", "p2"),
        _fact("Ilse", "Jonas grüßt Ilse am Steg.", "p2"),
        _fact("Ilse", "Ilse winkt."),
        _fact("Ilse", "Jonas"),
        _fact("Jonas", "Jonas trägt die Kiste an Land.", "p1"),
        _fact("Bert", "Die Fähre legt im Morgennebel an."),
    ],
    "relationships": [
        {"entity_a_name": "Ilse", "entity_b_name": "Jonas", "label": "Nachbarn"},
    ],
}

SECOND_BLOCK = {
    "entities": [_entity("Ilse", "p0")],
    "aliases": [
        {"entity_name": "Ilse", "alias": "die Fährfrau", "paragraph_ref": "p0"},
        {"entity_name": "Ilse", "alias": "Ilse", "paragraph_ref": "p0"},
        {"entity_name": "Bert", "alias": "der Fremde", "paragraph_ref": "p0"},
    ],
    "facts": [_fact("Ilse", "bindet das Seil fest")],
    "relationships": [],
}


def _checkpoint_yields(session: Session, job: Job) -> list[ExtractionYield | None]:
    checkpoints = session.scalars(
        select(ExtractionCheckpoint)
        .where(ExtractionCheckpoint.job_id == job.id)
        .order_by(ExtractionCheckpoint.chapter_index, ExtractionCheckpoint.block_index)
    )
    return [
        None
        if checkpoint.item_yield_json is None
        else ExtractionYield.model_validate_json(checkpoint.item_yield_json)
        for checkpoint in checkpoints
    ]


def test_checkpoint_counts_kept_and_dropped_items_by_reason(session: Session) -> None:
    book = _create_book(session)

    job = _run(session, book, [FIRST_BLOCK, SECOND_BLOCK])

    assert job.status == "completed"
    first, second = _checkpoint_yields(session, job)
    assert first == ExtractionYield(
        entities=KindYield(
            received=3,
            kept=2,
            dropped={DropReason.EVIDENCE_MISSING: 1},
            evidence_missing={EvidenceMiss.NOT_IN_TEXT: 1},
        ),
        facts=KindYield(
            received=6,
            kept=2,
            dropped={
                DropReason.DUPLICATE: 1,
                DropReason.EVIDENCE_MISSING: 1,
                DropReason.EVIDENCE_AMBIGUOUS: 1,
                DropReason.UNKNOWN_ENTITY: 1,
            },
            evidence_missing={EvidenceMiss.NOT_IN_TEXT: 1},
        ),
        relationships=KindYield(received=1, kept=1),
    )
    # A known entity and its new alias are kept; an alias equal to the name adds nothing.
    assert second == ExtractionYield(
        entities=KindYield(received=1, kept=1),
        aliases=KindYield(
            received=3,
            kept=1,
            dropped={DropReason.DUPLICATE: 1, DropReason.UNKNOWN_ENTITY: 1},
        ),
        facts=KindYield(received=1, kept=1),
    )


def test_every_received_item_is_kept_or_dropped(session: Session) -> None:
    book = _create_book(session)

    job = _run(session, book, [FIRST_BLOCK, SECOND_BLOCK])

    for item_yield in _checkpoint_yields(session, job):
        assert item_yield is not None
        for kind in item_yield.kinds().values():
            assert kind.received == kind.kept + sum(kind.dropped.values())


def test_ambiguous_name_is_counted_apart_from_unknown_name(session: Session) -> None:
    book = _create_book(session)
    for name in ("Ilse", "Greta"):
        entity = Entity(book_id=book.id, type="person", canonical_name=name, first_position=0)
        entity.aliases.append(EntityAlias(alias="die Fährfrau", first_position=0))
        session.add(entity)
    session.commit()
    second_block = {
        **EMPTY_ANSWER,
        "facts": [
            _fact("die Fährfrau", "bindet das Seil fest"),
            _fact("Ilse", "bindet das Seil fest"),
            _fact("Bert", "bindet das Seil fest"),
        ],
    }

    job = _run(session, book, [EMPTY_ANSWER, second_block])

    _, second = _checkpoint_yields(session, job)
    assert second is not None
    assert second.facts == KindYield(
        received=3,
        kept=1,
        dropped={DropReason.AMBIGUOUS_ENTITY: 1, DropReason.UNKNOWN_ENTITY: 1},
    )


def test_missing_evidence_is_counted_by_how_close_it_comes_to_the_text(
    session: Session,
) -> None:
    book = _create_book(session)
    answer = {
        **EMPTY_ANSWER,
        "entities": [_entity("Jonas", "p1")],
        "facts": [
            _fact("Jonas", "Jonas trägt … an Land."),
            # The parts are in different paragraphs.
            _fact("Jonas", "Jonas trägt die Kiste … Jonas grüßt Ilse"),
            _fact("Jonas", "Jonas trägt die schwere Kiste an Land."),
            _fact("Jonas", "Jonas schleppt Gepäck."),
        ],
    }

    job = _run(session, book, [answer, EMPTY_ANSWER])

    first, _ = _checkpoint_yields(session, job)
    assert first is not None
    assert first.facts == KindYield(
        received=4,
        kept=1,
        dropped={DropReason.EVIDENCE_MISSING: 3},
        evidence_missing={
            EvidenceMiss.ABRIDGED: 1,
            EvidenceMiss.NEAR_MATCH: 1,
            EvidenceMiss.NOT_IN_TEXT: 1,
        },
    )


PARAGRAPHS = [
    "Er rief: „Komm her!“ und lachte – laut.",
    "Jonas trägt die schwere Kiste über den Steg an Land.",
    "Ilse bindet das Seil an den Poller und winkt dem Fährmann zum Abschied zu.",
]


@pytest.mark.parametrize(
    ("evidence", "expected"),
    [
        (['Er rief: "Komm her!" und lachte - laut.'], EvidenceMiss.TYPOGRAPHY),
        (["Jonas trägt die schwere Kiste … an Land."], EvidenceMiss.ABRIDGED),
        # The parts are in the text, but in different paragraphs.
        (["Jonas trägt die schwere Kiste ... Ilse bindet das Seil"], EvidenceMiss.ABRIDGED),
        (["Jonas trägt die schwere Kiste … an Bord."], EvidenceMiss.NOT_IN_TEXT),
        (
            ["Ilse bindet das Seil an den Poller und winkt dem Fährmann zu."],
            EvidenceMiss.NEAR_MATCH,
        ),
        # Only a few words in a row are the book's.
        (["Ilse knotet das Tau fest und winkt dem Fährmann."], EvidenceMiss.NOT_IN_TEXT),
        (["Jonas hilft beim Ausladen."], EvidenceMiss.NOT_IN_TEXT),
        # The closest of several pieces of evidence counts.
        (["Jonas hilft beim Ausladen.", "Er rief: »Komm her!«"], EvidenceMiss.TYPOGRAPHY),
    ],
)
def test_missing_evidence_reason(evidence: list[str], expected: EvidenceMiss) -> None:
    assert evidence_miss_reason(evidence, PARAGRAPHS) is expected


def test_classified_misses_cannot_exceed_missing_evidence_drops() -> None:
    with pytest.raises(ValidationError):
        KindYield(received=1, kept=1, evidence_missing={EvidenceMiss.NOT_IN_TEXT: 1})


def test_counts_of_two_blocks_add_up_their_classified_misses() -> None:
    first = KindYield(
        received=1,
        dropped={DropReason.EVIDENCE_MISSING: 1},
        evidence_missing={EvidenceMiss.ABRIDGED: 1},
    )
    second = KindYield(
        received=2,
        dropped={DropReason.EVIDENCE_MISSING: 2},
        evidence_missing={EvidenceMiss.ABRIDGED: 1, EvidenceMiss.NEAR_MATCH: 1},
    )

    assert (first + second).evidence_missing == {
        EvidenceMiss.ABRIDGED: 2,
        EvidenceMiss.NEAR_MATCH: 1,
    }


def test_persistence_stores_no_alias_the_block_does_not_name(session: Session) -> None:
    book = _create_book(session)
    chapter = book.chapters[0]
    paragraphs = [paragraph for paragraph in book.paragraphs if paragraph.chapter_id == chapter.id]
    extraction = ChapterExtraction.model_validate(
        {
            **EMPTY_ANSWER,
            "entities": [_entity("Ilse", "p2")],
            "aliases": [{"entity_name": "Ilse", "alias": "die Kapitänin", "paragraph_ref": "p2"}],
        }
    )
    item_yield = ExtractionYield()

    persist_block_extraction(
        session,
        book=book,
        chapter=chapter,
        paragraphs=paragraphs,
        extraction=extraction,
        item_yield=item_yield,
    )

    assert session.scalars(select(EntityAlias)).all() == []
    assert item_yield.aliases.dropped == {DropReason.EVIDENCE_MISSING: 1}


def test_skipped_block_records_no_counts(session: Session) -> None:
    book = _create_book(session)

    job = _run(session, book, ["kein JSON", EMPTY_ANSWER])

    assert job.skipped_blocks == 1
    assert _checkpoint_yields(session, job) == [None, ExtractionYield()]


def test_book_yield_sums_checkpoints_and_reports_blocks_without_counts(
    session: Session,
) -> None:
    book = _create_book(session)
    job = _run(session, book, [FIRST_BLOCK, SECOND_BLOCK])
    # A checkpoint stored before counting existed.
    legacy = session.scalars(
        select(ExtractionCheckpoint)
        .where(ExtractionCheckpoint.job_id == job.id)
        .order_by(ExtractionCheckpoint.chapter_index)
    ).first()
    assert legacy is not None
    legacy.item_yield_json = None
    session.commit()

    book_yield = book_extraction_yield(session, book.id)

    assert book_yield.counted_blocks == 1
    assert book_yield.uncounted_blocks == 1
    assert book_yield.skipped_blocks == 0
    assert book_yield.item_yield.facts == KindYield(received=1, kept=1)


def test_book_yield_report_lists_each_kind_and_reason(session: Session) -> None:
    book = _create_book(session)
    _run(session, book, [FIRST_BLOCK, SECOND_BLOCK])

    report = format_book_yield(book_extraction_yield(session, book.id))

    assert "facts: received 7, kept 3 (43 %), dropped 4" in report
    assert "  unknown_entity: 1" in report
    assert "  evidence_ambiguous: 1" in report
    assert "  evidence_missing: 1\n    not_in_text: 1\n" in report
    assert "blocks: 2 counted, 0 without counts, 0 skipped" in report
    # Counts only: no book text in the report.
    assert "Ilse" not in report


def test_book_yield_report_names_misses_from_before_their_classification(
    session: Session,
) -> None:
    book = _create_book(session)
    job = _run(session, book, [FIRST_BLOCK, SECOND_BLOCK])
    legacy = session.scalars(
        select(ExtractionCheckpoint)
        .where(ExtractionCheckpoint.job_id == job.id)
        .order_by(ExtractionCheckpoint.chapter_index)
    ).first()
    assert legacy is not None
    # Stored before misses were classified.
    counts = json.loads(legacy.item_yield_json or "{}")
    for kind in counts.values():
        kind.pop("evidence_missing", None)
    legacy.item_yield_json = json.dumps(counts)
    session.commit()

    report = format_book_yield(book_extraction_yield(session, book.id))

    assert "  evidence_missing: 1\n    unclassified: 1\n" in report


def test_book_list_names_ids_and_titles(session: Session) -> None:
    book = _create_book(session)

    assert format_books(session) == f"{book.id}  Fährbuch"


def test_unknown_book_has_no_yield(session: Session) -> None:
    with pytest.raises(LookupError):
        book_extraction_yield(session, "missing")


def _extract_uploaded_book(client: TestClient, book_id: str) -> None:
    answer = {
        **EMPTY_ANSWER,
        "entities": [_entity("Gast", "p0"), _entity("Kapitän", "p0")],
    }
    with Session(client.app.state.test_engine) as session:
        job = create_extraction_job(session, book_id)
        settings = Settings(_env_file=None, openai_max_attempts=1)
        responses = FakeResponses([json.dumps(answer)])
        process_extraction_job(
            session,
            job.id,
            extractor=OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses)),
            settings=settings,
            summarizer=RecordingSummarizer(),
        )


def _uploaded_book_yield(client: TestClient, book_id: str) -> ExtractionYield:
    with Session(client.app.state.test_engine) as session:
        return book_extraction_yield(session, book_id).item_yield


def test_backup_restores_checkpoint_counts(client: TestClient) -> None:
    book_id = upload(client)
    _extract_uploaded_book(client, book_id)
    counted = _uploaded_book_yield(client, book_id)
    assert counted.entities == KindYield(
        received=2,
        kept=1,
        dropped={DropReason.EVIDENCE_MISSING: 1},
        evidence_missing={EvidenceMiss.NOT_IN_TEXT: 1},
    )
    backup = client.get("/backup").json()
    with Session(client.app.state.test_engine) as session:
        session.execute(delete(Job).where(Job.book_id == book_id))
        session.commit()

    assert restore(client, backup).status_code == 200

    assert _uploaded_book_yield(client, book_id) == counted


def test_backup_without_checkpoint_counts_still_restores(client: TestClient) -> None:
    book_id = upload(client)
    _extract_uploaded_book(client, book_id)
    backup = client.get("/backup").json()
    for job in backup["books"][0]["jobs"]:
        for checkpoint in job["extraction_checkpoints"]:
            checkpoint.pop("item_yield_json")

    assert restore(client, backup).status_code == 200

    with Session(client.app.state.test_engine) as session:
        assert book_extraction_yield(session, book_id).uncounted_blocks == 1


@pytest.mark.parametrize(
    "item_yield_json",
    [
        "kein JSON",
        json.dumps({"facts": {"received": -1}}),
        json.dumps({"unknown": {}}),
        # More classified misses than items dropped for missing evidence.
        json.dumps({"facts": {"received": 1, "evidence_missing": {"not_in_text": 1}}}),
    ],
)
def test_backup_with_invalid_checkpoint_counts_is_rejected(
    client: TestClient, item_yield_json: str
) -> None:
    book_id = upload(client)
    _extract_uploaded_book(client, book_id)
    backup = client.get("/backup").json()
    job = next(job for job in backup["books"][0]["jobs"] if job["type"] == "extraction")
    job["extraction_checkpoints"][0]["item_yield_json"] = item_yield_json

    assert restore(client, backup).status_code in (409, 422)
