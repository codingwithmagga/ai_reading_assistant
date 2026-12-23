"""A second request per block fills only paragraphs the first one left without a fact (#196)."""

import json
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.extraction_yield import DropReason, ExtractionYield, ItemKind
from app.extraction_yield_report import book_extraction_yield, format_book_yield
from app.models import Book, Chapter, ExtractionCheckpoint, Fact, Job, Paragraph
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from tests.summary_fakes import RecordingSummarizer
from tests.test_backup_api import restore, upload
from tests.test_extraction_yield import EMPTY_ANSWER
from tests.test_openai_extractor import FakeResponses

TEXTS = [
    "Frau Berger öffnete den Goldenen Hirsch wie jeden Morgen.",
    "Sie hatte das Gasthaus von ihrem Vater geerbt.",
]
FIRST_FACT = {
    "entity_name": "Frau Berger",
    "text": "Frau Berger öffnet den Goldenen Hirsch jeden Morgen.",
    "paragraph_ref": "p0",
    "source_excerpt": "Frau Berger öffnete den Goldenen Hirsch",
    "kind": "event",
}
MISSED_FACT = {
    "entity_name": "Frau Berger",
    "text": "Frau Berger hat den Goldenen Hirsch von ihrem Vater geerbt.",
    "paragraph_ref": "p1",
    "source_excerpt": "Sie hatte das Gasthaus von ihrem Vater geerbt.",
    "kind": "description",
}

REWORDED_FACT = {
    **FIRST_FACT,
    "text": "Frau Berger macht den Goldenen Hirsch wie jeden Morgen auf.",
}


def _answer(facts: list[dict], *, with_entity: bool) -> str:
    entities = (
        [{"canonical_name": "Frau Berger", "entity_type": "person", "first_mention_ref": "p0"}]
        if with_entity
        else []
    )
    return json.dumps(
        {
            "entities": entities,
            "aliases": [],
            "facts": facts,
            "relationships": [],
            "block_summary": "Frau Berger öffnet ihr Gasthaus.",
        }
    )


def _create_book(session: Session) -> Book:
    book = Book(title="Goldener Hirsch", source_hash="e" * 64, status="parsed")
    chapter = Chapter(
        book=book, index=0, start_position=0, end_position=len(TEXTS) - 1, title="Eins"
    )
    for position, text in enumerate(TEXTS):
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    session.add(book)
    session.commit()
    return book


def _run(session: Session, book: Book, outputs: list[str], *, second_pass: bool) -> FakeResponses:
    settings = Settings(
        _env_file=None,
        extraction_max_paragraphs_per_block=20,
        extraction_max_block_characters=1_000,
        extraction_second_pass=second_pass,
        openai_max_attempts=1,
    )
    responses = FakeResponses(outputs)
    job = create_extraction_job(session, book.id)
    process_extraction_job(
        session,
        job.id,
        extractor=OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses)),
        settings=settings,
        summarizer=RecordingSummarizer(),
    )
    return responses


def _user_payload(request: dict) -> dict:
    messages = cast(list[dict], request["input"])
    return json.loads(next(m["content"] for m in messages if m["role"] == "user"))


def _system_prompt(request: dict) -> str:
    messages = cast(list[dict], request["input"])
    return next(m["content"] for m in messages if m["role"] == "system")


def _fact_texts(session: Session, book: Book) -> list[str]:
    return list(
        session.scalars(select(Fact.text).where(Fact.book_id == book.id).order_by(Fact.position))
    )


def test_second_pass_is_on_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EXTRACTION_SECOND_PASS")

    assert Settings(_env_file=None).extraction_second_pass is True


def test_without_second_pass_each_block_is_requested_once(session: Session) -> None:
    book = _create_book(session)

    responses = _run(session, book, [_answer([FIRST_FACT], with_entity=True)], second_pass=False)

    assert len(responses.requests) == 1
    assert "already_extracted_facts" not in _user_payload(responses.requests[0])


def test_second_pass_adds_a_fact_to_a_paragraph_without_one(session: Session) -> None:
    book = _create_book(session)

    responses = _run(
        session,
        book,
        [_answer([FIRST_FACT], with_entity=True), _answer([MISSED_FACT], with_entity=False)],
        second_pass=True,
    )

    assert len(responses.requests) == 2
    assert _fact_texts(session, book) == [FIRST_FACT["text"], MISSED_FACT["text"]]


def test_second_pass_adds_no_fact_to_a_paragraph_that_has_one(session: Session) -> None:
    book = _create_book(session)

    _run(
        session,
        book,
        [
            _answer([FIRST_FACT], with_entity=True),
            _answer([REWORDED_FACT, MISSED_FACT], with_entity=False),
        ],
        second_pass=True,
    )

    assert _fact_texts(session, book) == [FIRST_FACT["text"], MISSED_FACT["text"]]
    checkpoint = session.scalars(select(ExtractionCheckpoint)).one()
    facts = ExtractionYield.model_validate_json(
        cast(str, checkpoint.second_pass_item_yield_json)
    ).facts
    assert (facts.received, facts.kept) == (2, 1)
    assert facts.dropped == {DropReason.ALREADY_COVERED: 1}
    # A repeat is the expected loss of a second pass, not a defect of the block.
    assert checkpoint.dropped_items == 0


def test_second_pass_may_add_several_facts_to_one_uncovered_paragraph(session: Session) -> None:
    book = _create_book(session)
    other_fact = {**MISSED_FACT, "text": "Der Vater von Frau Berger führte früher das Gasthaus."}

    _run(
        session,
        book,
        [
            _answer([FIRST_FACT], with_entity=True),
            _answer([MISSED_FACT, other_fact], with_entity=False),
        ],
        second_pass=True,
    )

    assert sorted(_fact_texts(session, book)) == sorted(
        [FIRST_FACT["text"], MISSED_FACT["text"], other_fact["text"]]
    )


def test_fully_covered_block_gets_no_second_request(session: Session) -> None:
    book = _create_book(session)

    responses = _run(
        session,
        book,
        [_answer([FIRST_FACT, MISSED_FACT], with_entity=True)],
        second_pass=True,
    )

    assert len(responses.requests) == 1
    book_yield = book_extraction_yield(session, book.id)
    assert (book_yield.second_pass_blocks, book_yield.second_pass_skipped_blocks) == (1, 0)


def test_second_pass_sees_the_same_block_and_the_stored_facts(session: Session) -> None:
    book = _create_book(session)

    responses = _run(
        session,
        book,
        [_answer([FIRST_FACT], with_entity=True), _answer([], with_entity=False)],
        second_pass=True,
    )

    first, second = (_user_payload(request) for request in responses.requests)
    assert first["paragraphs"] == [{"text": text} for text in TEXTS]
    assert second["paragraphs"] == [
        {"text": TEXTS[0]},
        {"text": TEXTS[1], "without_fact": True},
    ]
    assert second["already_extracted_facts"] == [
        {"entity_name": "Frau Berger", "text": FIRST_FACT["text"]}
    ]
    # The entity created by the first pass is offered, so the second pass reuses it.
    assert [entity["canonical_name"] for entity in second["known_entities"]] == ["Frau Berger"]
    assert "without_fact" in _system_prompt(responses.requests[1])
    assert "without_fact" not in _system_prompt(responses.requests[0])


def test_second_pass_counts_its_tokens_and_items_separately(session: Session) -> None:
    book = _create_book(session)

    _run(
        session,
        book,
        [_answer([FIRST_FACT], with_entity=True), _answer([MISSED_FACT], with_entity=False)],
        second_pass=True,
    )

    checkpoint = session.scalars(select(ExtractionCheckpoint)).one()
    # The fake client reports 12 input and 5 output tokens per request.
    assert (checkpoint.input_tokens, checkpoint.output_tokens) == (24, 10)
    first = ExtractionYield.model_validate_json(cast(str, checkpoint.item_yield_json))
    second = ExtractionYield.model_validate_json(
        cast(str, checkpoint.second_pass_item_yield_json)
    )
    assert first.kinds()[ItemKind.FACT].kept == 1
    assert second.kinds()[ItemKind.FACT].kept == 1
    report = format_book_yield(book_extraction_yield(session, book.id))
    assert "second pass:" in report
    assert report.count("facts: received 1, kept 1") == 2


def test_invalid_second_pass_keeps_the_first_pass(session: Session) -> None:
    book = _create_book(session)

    _run(session, book, [_answer([FIRST_FACT], with_entity=True), "{"], second_pass=True)

    checkpoint = session.scalars(select(ExtractionCheckpoint)).one()
    job = session.scalars(select(Job).where(Job.book_id == book.id)).one()
    assert job.status == "completed"
    assert _fact_texts(session, book) == [FIRST_FACT["text"]]
    assert not checkpoint.skipped
    assert checkpoint.second_pass_item_yield_json is None
    assert checkpoint.input_tokens == 24
    report = format_book_yield(book_extraction_yield(session, book.id))
    assert "second pass: 0 counted, 1 failed" in report


def test_skipped_first_pass_gets_no_second_pass(session: Session) -> None:
    book = _create_book(session)

    responses = _run(session, book, ["{"], second_pass=True)

    assert len(responses.requests) == 1
    assert _fact_texts(session, book) == []


def _extract_uploaded_book_twice(client: TestClient, book_id: str) -> None:
    with Session(client.app.state.test_engine) as session:
        settings = Settings(_env_file=None, openai_max_attempts=1, extraction_second_pass=True)
        responses = FakeResponses([json.dumps(EMPTY_ANSWER)] * 2)
        job = create_extraction_job(session, book_id)
        process_extraction_job(
            session,
            job.id,
            extractor=OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses)),
            settings=settings,
            summarizer=RecordingSummarizer(),
        )


def _second_pass_counts(client: TestClient, book_id: str) -> tuple[int, int]:
    with Session(client.app.state.test_engine) as session:
        book_yield = book_extraction_yield(session, book_id)
        return book_yield.second_pass_blocks, book_yield.second_pass_skipped_blocks


def test_backup_restores_second_pass_counts(client: TestClient) -> None:
    book_id = upload(client)
    _extract_uploaded_book_twice(client, book_id)
    assert _second_pass_counts(client, book_id) == (1, 0)
    backup = client.get("/backup").json()
    with Session(client.app.state.test_engine) as session:
        session.execute(delete(Job).where(Job.book_id == book_id))
        session.commit()

    assert restore(client, backup).status_code == 200

    assert _second_pass_counts(client, book_id) == (1, 0)


def test_backup_with_invalid_second_pass_counts_is_rejected(client: TestClient) -> None:
    book_id = upload(client)
    _extract_uploaded_book_twice(client, book_id)
    backup = client.get("/backup").json()
    job = next(job for job in backup["books"][0]["jobs"] if job["type"] == "extraction")
    job["extraction_checkpoints"][0]["second_pass_item_yield_json"] = "kein JSON"

    assert restore(client, backup).status_code in (409, 422)
