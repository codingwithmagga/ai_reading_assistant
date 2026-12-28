"""One invalid item or answer must not end an extraction job."""

import json
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.extraction_control import ExtractionJobStateError, retry_skipped_blocks
from app.extraction_jobs import (
    ExtractionJobAlreadyActiveError,
    create_extraction_job,
    process_extraction_job,
)
from app.extraction_reset import discard_extraction_range
from app.extraction_schemas import (
    AliasExtraction,
    ChapterExtraction,
    EntityExtraction,
    EntityType,
    FactExtraction,
    RelationshipExtraction,
)
from app.models import (
    Book,
    Entity,
    EntityAlias,
    ExtractionCheckpoint,
    Fact,
    Job,
    Relationship,
)
from app.openai_extractor import (
    ExtractionResponse,
    InvalidExtractionOutputError,
    OpenAIChapterExtractor,
    ResponsesAPI,
)
from tests.api_helpers import build_test_epub
from tests.summary_fakes import RecordingSummarizer
from tests.test_extraction_jobs import _create_parsed_book, _run
from tests.test_openai_extractor import FakeResponses

EMPTY = ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[])


class ScriptedExtractor:
    """Answers each call with the next item; an exception instance is raised instead."""

    def __init__(self, answers: list[ChapterExtraction | Exception]) -> None:
        self.answers = iter(answers)
        self.calls: list[dict[str, object]] = []

    def extract_with_usage(self, **kwargs: object) -> ExtractionResponse:
        self.calls.append(kwargs)
        answer = next(self.answers)
        if isinstance(answer, Exception):
            raise answer
        return ExtractionResponse(answer, input_tokens=8, output_tokens=4)


def _invalid_output() -> InvalidExtractionOutputError:
    return InvalidExtractionOutputError("invalid", input_tokens=20, output_tokens=6)


def _person(name: str, ref: str = "p0") -> EntityExtraction:
    return EntityExtraction(
        canonical_name=name, entity_type=EntityType.PERSON, first_mention_ref=ref
    )


def _fact(name: str, excerpt: str, ref: str = "p0") -> FactExtraction:
    return FactExtraction(
        entity_name=name, text="Ein Fakt.", paragraph_ref=ref, source_excerpt=excerpt, kind="event"
    )


def _extraction(**items: list) -> ChapterExtraction:
    return ChapterExtraction(
        entities=items.get("entities", []),
        aliases=items.get("aliases", []),
        facts=items.get("facts", []),
        relationships=items.get("relationships", []),
    )


def _ambiguous_entities(session: Session, book: Book) -> None:
    for name in ("Marta", "Maria"):
        entity = Entity(book_id=book.id, type="person", canonical_name=name, first_position=0)
        entity.aliases.append(EntityAlias(alias="die Wirtin", first_position=0))
        session.add(entity)
    session.commit()


def test_ambiguous_name_drops_only_that_item(session: Session) -> None:
    book = _create_parsed_book(session)
    _ambiguous_entities(session, book)
    job = create_extraction_job(session, book.id, max_chapter_index=0)
    answer = _extraction(
        facts=[
            _fact("die Wirtin", "Marta öffnet die Tür."),
            _fact("Marta", "Marta öffnet die Tür."),
        ]
    )

    completed = _run(session, job, ScriptedExtractor([answer, EMPTY]))

    assert completed.status == "completed"
    assert completed.dropped_items == 1
    assert completed.skipped_blocks == 0
    facts = session.scalars(select(Fact).where(Fact.book_id == book.id)).all()
    assert [fact.entity_id for fact in facts] == [
        session.scalar(select(Entity.id).where(Entity.canonical_name == "Marta"))
    ]


@pytest.mark.parametrize("ambiguous_field", ["entity_name", "alias"])
def test_ambiguous_alias_item_is_dropped(session: Session, ambiguous_field: str) -> None:
    book = _create_parsed_book(session)
    _ambiguous_entities(session, book)
    job = create_extraction_job(session, book.id, max_chapter_index=0)
    alias = (
        AliasExtraction(entity_name="die Wirtin", alias="Gast", paragraph_ref="p1")
        if ambiguous_field == "entity_name"
        else AliasExtraction(entity_name="Marta", alias="die Wirtin", paragraph_ref="p1")
    )
    answer = _extraction(aliases=[alias], facts=[_fact("Marta", "Marta öffnet die Tür.")])

    completed = _run(session, job, ScriptedExtractor([answer, EMPTY]))

    assert completed.status == "completed"
    assert completed.dropped_items == 1
    assert session.scalar(select(EntityAlias.id).where(EntityAlias.alias == "Gast")) is None
    assert len(session.scalars(select(Fact).where(Fact.book_id == book.id)).all()) == 1


def test_alias_owned_by_another_entity_is_dropped_and_counted(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    answer = _extraction(
        entities=[_person("Marta"), _person("Dorf", "p1")],
        aliases=[AliasExtraction(entity_name="Dorf", alias="Marta", paragraph_ref="p1")],
    )

    completed = _run(session, job, ScriptedExtractor([answer, EMPTY, EMPTY]))

    assert completed.status == "completed"
    assert completed.dropped_items == 1
    assert session.scalar(select(EntityAlias.id).where(EntityAlias.alias == "Marta")) is None


def test_unknown_entity_drops_fact_and_relationship_only(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id, max_chapter_index=0)
    answer = _extraction(
        entities=[_person("Marta")],
        facts=[_fact("Niemand", "Marta öffnet die Tür."), _fact("Marta", "Marta öffnet die Tür.")],
        relationships=[
            RelationshipExtraction(
                entity_a_name="Marta", entity_b_name="Tür", label="kennt", paragraph_ref="p0"
            )
        ],
    )

    completed = _run(session, job, ScriptedExtractor([answer, EMPTY]))

    assert completed.status == "completed"
    assert completed.dropped_items == 2
    assert len(session.scalars(select(Fact).where(Fact.book_id == book.id)).all()) == 1
    assert session.scalar(select(Relationship.id)) is None


def test_invalid_model_answer_skips_the_block_and_the_job_continues(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    good = _extraction(
        entities=[_person("Marta")], facts=[_fact("Marta", "Marta schließt die Schenke.")]
    )
    extractor = ScriptedExtractor([_invalid_output(), EMPTY, good])

    completed = _run(session, job, extractor)

    assert completed.status == "completed"
    assert completed.progress == 100
    assert completed.skipped_blocks == 1
    assert len(extractor.calls) == 3
    assert completed.last_completed_chapter_index == 1
    checkpoints = completed.extraction_checkpoints
    assert [(c.chapter_index, c.block_index, c.skipped) for c in checkpoints] == [
        (0, 0, True),
        (0, 1, False),
        (1, 0, False),
    ]
    assert ChapterExtraction.model_validate_json(checkpoints[0].result_json) == EMPTY
    # Plus one summary call for the chapter with the fact.
    assert completed.input_tokens == 20 + 8 + 8 + 7
    assert completed.output_tokens == 6 + 4 + 4 + 3
    assert len(session.scalars(select(Fact).where(Fact.book_id == book.id)).all()) == 1


def test_answer_that_stays_invalid_after_all_attempts_is_skipped(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id, max_chapter_index=0)
    settings = Settings(
        _env_file=None,
        extraction_max_paragraphs_per_block=10,
        extraction_max_block_characters=500,
        openai_max_attempts=2,
    )
    responses = FakeResponses(["{}", "{}"])
    worker = OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses))

    completed = process_extraction_job(
        session,
        job.id,
        extractor=worker,
        settings=settings,
        summarizer=RecordingSummarizer(),
    )

    assert completed.status == "completed"
    assert completed.skipped_blocks == 1
    assert len(responses.requests) == 2
    assert completed.input_tokens == 24


def test_other_errors_still_end_the_job(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)

    with pytest.raises(RuntimeError):
        _run(session, job, ScriptedExtractor([RuntimeError("down")]))

    session.refresh(job)
    assert job.status == "error"
    assert job.skipped_blocks == 0


def test_resume_does_not_retry_a_skipped_block(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    with pytest.raises(RuntimeError):
        _run(session, job, ScriptedExtractor([_invalid_output(), RuntimeError("down")]))

    resumed = create_extraction_job(session, book.id)
    extractor = ScriptedExtractor([EMPTY, EMPTY])
    completed = _run(session, resumed, extractor)

    assert completed.id == job.id
    assert completed.status == "completed"
    assert len(extractor.calls) == 2
    assert completed.skipped_blocks == 1


def test_retry_skipped_blocks_extracts_only_those_with_earlier_context(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    first = _extraction(entities=[_person("Marta")])
    completed = _run(
        session, job, ScriptedExtractor([first, _invalid_output(), _invalid_output()])
    )
    assert completed.skipped_blocks == 2
    tokens_before = completed.input_tokens

    retried = retry_skipped_blocks(session, completed)
    assert retried.status == "pending"
    assert book.status == "parsed"
    recovered = _extraction(facts=[_fact("Marta", "Marta öffnet die Tür.")])
    extractor = ScriptedExtractor([recovered, _invalid_output()])
    finished = _run(session, retried, extractor)

    assert finished.id == job.id
    assert finished.status == "completed"
    assert len(extractor.calls) == 2
    assert [call["known_entities"][0].canonical_name for call in extractor.calls] == [
        "Marta",
        "Marta",
    ]
    assert finished.skipped_blocks == 1
    assert finished.input_tokens == tokens_before + 8 + 20 + 7
    assert [c.skipped for c in finished.extraction_checkpoints] == [False, False, True]
    assert len(session.scalars(select(Fact).where(Fact.book_id == book.id)).all()) == 1
    assert finished.last_completed_chapter_index == 1
    assert book.status == "ready"


def test_retry_skipped_blocks_requires_a_finished_job_with_skipped_blocks(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    with pytest.raises(ExtractionJobStateError) as pending:
        retry_skipped_blocks(session, job)
    assert pending.value.code == "extraction_job_not_retryable"

    completed = _run(session, job, ScriptedExtractor([EMPTY, EMPTY, EMPTY]))
    with pytest.raises(ExtractionJobStateError) as none_skipped:
        retry_skipped_blocks(session, completed)
    assert none_skipped.value.code == "extraction_job_no_skipped_blocks"


LONG_TEXT = "Marta öffnet die Tür. " + "Draußen regnet es ohne Ende. " * 14


def _book_with_a_long_block_without_facts(session: Session) -> tuple[Book, Job]:
    """Blocks: chapter 0 = [p0, p1], [p2]; chapter 1 = [p3]. Only the first block is long."""
    book = _create_parsed_book(session)
    book.paragraphs[0].text = LONG_TEXT
    session.commit()
    job = create_extraction_job(session, book.id)
    tea = _extraction(facts=[_fact("Marta", "Marta reicht Tee.")])
    return book, _run(
        session, job, ScriptedExtractor([_extraction(entities=[_person("Marta")]), tea, EMPTY])
    )


def test_long_block_without_facts_is_reported_and_can_be_retried(session: Session) -> None:
    book, completed = _book_with_a_long_block_without_facts(session)
    # The last block has no facts either, but it is too short to expect any.
    assert (completed.skipped_blocks, completed.blocks_without_facts) == (0, 1)

    recovered = _extraction(facts=[_fact("Marta", "Marta öffnet die Tür.")])
    recovered.entities.append(_person("Marta"))
    extractor = ScriptedExtractor([recovered])
    finished = _run(session, retry_skipped_blocks(session, completed), extractor)

    assert finished.status == "completed"
    assert len(extractor.calls) == 1
    assert finished.blocks_without_facts == 0
    facts = session.scalars(select(Fact).where(Fact.book_id == book.id).order_by(Fact.position))
    assert [fact.position for fact in facts] == [0, 2]
    assert len(session.scalars(select(Entity).where(Entity.book_id == book.id)).all()) == 1


def test_block_that_stays_without_facts_is_reported_again(session: Session) -> None:
    _, completed = _book_with_a_long_block_without_facts(session)

    finished = _run(
        session, retry_skipped_blocks(session, completed), ScriptedExtractor([EMPTY])
    )

    assert finished.status == "completed"
    assert finished.blocks_without_facts == 1


def test_retry_skipped_blocks_is_refused_while_another_job_is_active(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id, max_chapter_index=0)
    completed = _run(session, job, ScriptedExtractor([_invalid_output(), EMPTY]))
    create_extraction_job(session, book.id, min_chapter_index=1)

    with pytest.raises(ExtractionJobAlreadyActiveError):
        retry_skipped_blocks(session, completed)


def test_duplicate_canonical_names_in_one_answer_do_not_abort_the_job(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id, max_chapter_index=0)
    settings = Settings(
        _env_file=None,
        extraction_max_paragraphs_per_block=10,
        extraction_max_block_characters=500,
        openai_max_attempts=1,
    )
    answer = json.dumps(
        {
            "entities": [
                {"canonical_name": "Marta", "entity_type": "person", "first_mention_ref": "p2"},
                {"canonical_name": "marta", "entity_type": "group", "first_mention_ref": "p0"},
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )
    responses = FakeResponses([answer])
    worker = OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses))

    completed = process_extraction_job(
        session,
        job.id,
        extractor=worker,
        settings=settings,
        summarizer=RecordingSummarizer(),
    )

    assert completed.status == "completed"
    assert completed.skipped_blocks == 0
    assert len(responses.requests) == 1
    entities = session.scalars(select(Entity).where(Entity.book_id == book.id)).all()
    assert [(e.canonical_name, e.type, e.first_position) for e in entities] == [
        ("marta", "group", 0)
    ]


def test_re_extraction_discards_skipped_checkpoints(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    _run(session, job, ScriptedExtractor([_invalid_output(), EMPTY, EMPTY]))

    discard_extraction_range(session, book.id, min_chapter_index=0, max_chapter_index=None)

    assert session.scalar(select(ExtractionCheckpoint.id)) is None


def _run_api_job(client: TestClient, monkeypatch: pytest.MonkeyPatch, extractor) -> tuple[str, str]:
    book_id = client.post(
        "/books",
        files={"file": ("sample.epub", build_test_epub(), "application/epub+zip")},
    ).json()["id"]
    queued: list[str] = []

    def run_job(job_id: str) -> None:
        queued.append(job_id)
        with Session(client.app.state.test_engine) as session:
            process_extraction_job(
                session,
                job_id,
                extractor=extractor,
                summarizer=RecordingSummarizer(),
            )

    monkeypatch.setattr("app.books.run_extraction_job_background", run_job)
    job_id = client.post(f"/books/{book_id}/extraction-jobs").json()["id"]
    return book_id, job_id


def _extraction_job(client: TestClient, book_id: str) -> dict:
    jobs = client.get(f"/books/{book_id}/jobs").json()
    return next(job for job in jobs if job["type"] == "extraction")


def test_api_reports_skipped_blocks_and_retries_them(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    extractor = ScriptedExtractor([_invalid_output(), EMPTY])
    book_id, job_id = _run_api_job(client, monkeypatch, extractor)

    job = _extraction_job(client, book_id)
    assert (job["status"], job["skipped_blocks"], job["dropped_items"]) == ("completed", 1, 0)

    retry = client.post(f"/books/{book_id}/extraction-jobs/{job_id}/retry-skipped")
    assert retry.status_code == 202
    assert retry.json()["id"] == job_id

    job = _extraction_job(client, book_id)
    assert (job["status"], job["skipped_blocks"]) == ("completed", 0)
    again = client.post(f"/books/{book_id}/extraction-jobs/{job_id}/retry-skipped")
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "extraction_job_no_skipped_blocks"
    missing = client.post(f"/books/{book_id}/extraction-jobs/unknown/retry-skipped")
    assert missing.status_code == 404


def test_backup_roundtrip_keeps_skipped_blocks_and_rejects_notes_in_them(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book_id, _ = _run_api_job(client, monkeypatch, ScriptedExtractor([_invalid_output()]))
    backup = client.get("/backup").json()
    checkpoint = next(
        item for item in backup["books"][0]["jobs"] if item["type"] == "extraction"
    )["extraction_checkpoints"][0]
    assert checkpoint["skipped"] is True

    restored = client.post(
        "/backup", files={"file": ("backup.json", json.dumps(backup), "application/json")}
    )
    assert restored.status_code == 200, restored.text
    assert _extraction_job(client, book_id)["skipped_blocks"] == 1

    checkpoint["result_json"] = json.dumps(
        {
            "entities": [{"canonical_name": "Marta", "entity_type": "person"}],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )
    tampered = client.post(
        "/backup", files={"file": ("backup.json", json.dumps(backup), "application/json")}
    )
    assert tampered.status_code == 422
