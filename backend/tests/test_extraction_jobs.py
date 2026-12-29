import json
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import NAMESPACE_URL, uuid5

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.entity_resolution import known_entities_at_position
from app.extraction_jobs import (
    ChaptersAlreadyExtractedError,
    ExtractionJobAlreadyActiveError,
    ExtractionJobBusyError,
    create_extraction_job,
    process_extraction_job,
    recover_interrupted_extraction_jobs,
)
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
    Chapter,
    Entity,
    EntityAlias,
    ExtractionCheckpoint,
    Fact,
    Job,
    Paragraph,
    Relationship,
)
from app.openai_extractor import (
    ExtractionResponse,
    OpenAIChapterExtractor,
    ResponsesAPI,
)
from tests.summary_fakes import RecordingSummarizer
from tests.test_openai_extractor import FakeResponses


class FakeExtractor:
    def __init__(self, *, fail_on_call: int | None = None) -> None:
        self.calls: list[dict[str, object]] = []
        self.fail_on_call = fail_on_call

    def extract_with_usage(self, **kwargs: object) -> ExtractionResponse:
        self.calls.append(kwargs)
        if len(self.calls) == self.fail_on_call:
            raise RuntimeError("private source text must not leak")

        extraction = ChapterExtraction(
            entities=[
                EntityExtraction(
                    canonical_name="Marta",
                    entity_type=EntityType.PERSON,
                    first_mention_ref="p0",
                )
            ],
            aliases=[
                AliasExtraction(
                    entity_name="Marta",
                    alias="die Wirtin",
                    paragraph_ref="p0",
                )
            ],
            facts=[],
            relationships=[],
        )
        return ExtractionResponse(extraction, input_tokens=10, output_tokens=3)


class QueuedExtractor:
    def __init__(self, extractions: list[ChapterExtraction]) -> None:
        self.extractions = iter(extractions)
        self.calls: list[dict[str, object]] = []

    def extract_with_usage(self, **kwargs: object) -> ExtractionResponse:
        self.calls.append(kwargs)
        return ExtractionResponse(next(self.extractions), input_tokens=8, output_tokens=4)


def test_extraction_range_skips_front_and_back_matter(session: Session) -> None:
    book = _create_parsed_book(session)
    worker = FakeExtractor()
    job = create_extraction_job(session, book.id, min_chapter_index=1, max_chapter_index=1)

    completed = _run(session, job, worker)

    assert completed.status == "completed"
    assert len(worker.calls) == 1
    assert completed.last_completed_chapter_index == 1
    assert [(p.chapter_index, p.block_index) for p in completed.extraction_checkpoints] == [(1, 0)]


def test_changed_start_creates_new_job_without_deleting_old_data(session: Session) -> None:
    book = _create_parsed_book(session)
    original = create_extraction_job(session, book.id)
    with pytest.raises(RuntimeError):
        _run(session, original, FakeExtractor(fail_on_call=2))
    session.refresh(original)
    assert original.status == "error"
    old_checkpoint = session.scalar(
        select(ExtractionCheckpoint.id).where(ExtractionCheckpoint.job_id == original.id)
    )
    old_entity = session.scalar(select(Entity.id).where(Entity.book_id == book.id))

    replacement = create_extraction_job(session, book.id, min_chapter_index=1, max_chapter_index=1)
    completed = _run(session, replacement, FakeExtractor())

    assert completed.id != original.id
    assert session.get(ExtractionCheckpoint, old_checkpoint) is not None
    assert session.get(Entity, old_entity) is not None
    assert session.get(Job, original.id).status == "error"
    assert completed.status == "completed"


def test_failed_full_range_can_be_restarted_with_earlier_end(session: Session) -> None:
    book = _create_parsed_book(session)
    original = create_extraction_job(session, book.id)
    with pytest.raises(RuntimeError):
        _run(session, original, FakeExtractor(fail_on_call=2))

    replacement = create_extraction_job(session, book.id, max_chapter_index=0)

    assert replacement.id != original.id
    assert _run(session, replacement, FakeExtractor()).status == "completed"
    assert session.get(Job, original.id).status == "error"


def test_failed_job_is_continued_when_the_same_range_is_started_again(session: Session) -> None:
    book = _create_parsed_book(session)
    original = create_extraction_job(session, book.id)
    with pytest.raises(RuntimeError):
        _run(session, original, FakeExtractor(fail_on_call=2))
    # A failed run leaves the book parsed so that it stays readable.
    assert book.status == "parsed"

    again = create_extraction_job(session, book.id)

    assert again.id == original.id
    assert again.status == "pending"
    resume_worker = FakeExtractor()
    assert _run(session, again, resume_worker).status == "completed"
    assert len(resume_worker.calls) == 2


def test_completed_chapters_are_not_extracted_a_second_time(session: Session) -> None:
    book = _create_parsed_book(session)
    _run(session, create_extraction_job(session, book.id), FakeExtractor())

    with pytest.raises(ChaptersAlreadyExtractedError, match="Zweites"):
        create_extraction_job(session, book.id, min_chapter_index=1)

    assert book.status == "ready"
    assert len(session.scalars(select(Job)).all()) == 1


def test_extending_a_job_into_chapters_of_another_job_is_refused(session: Session) -> None:
    book = _create_parsed_book(session)
    later = create_extraction_job(session, book.id, min_chapter_index=1)
    _run(session, later, FakeExtractor())
    earlier = create_extraction_job(session, book.id, max_chapter_index=0)
    _run(session, earlier, FakeExtractor())

    with pytest.raises(ChaptersAlreadyExtractedError):
        create_extraction_job(session, book.id)

    assert (earlier.status, earlier.max_chapter_index) == ("completed", 0)


def test_chapters_after_the_extracted_ones_can_follow_in_a_new_job(session: Session) -> None:
    book = _create_parsed_book(session)
    first = create_extraction_job(session, book.id, max_chapter_index=0)
    _run(session, first, FakeExtractor())

    second = create_extraction_job(session, book.id, min_chapter_index=1)

    assert second.id != first.id
    assert _run(session, second, FakeExtractor()).status == "completed"


@pytest.mark.parametrize("start,end", [(2, None), (1, 0), (0, 3)])
def test_extraction_rejects_invalid_range(session: Session, start: int, end: int | None) -> None:
    book = _create_parsed_book(session)
    with pytest.raises(ValueError):
        create_extraction_job(session, book.id, min_chapter_index=start, max_chapter_index=end)


def _create_parsed_book(session: Session) -> Book:
    book = Book(title="Testbuch", source_hash="c" * 64, status="parsed")
    first = Chapter(book=book, index=0, start_position=0, end_position=2, title="Erstes")
    second = Chapter(book=book, index=1, start_position=3, end_position=3, title="Zweites")
    for chapter, position, text in (
        (first, 0, "Marta öffnet die Tür."),
        (first, 1, "Marta, die Wirtin, begrüßt den Gast im Dorf."),
        (first, 2, "Marta reicht Tee."),
        (second, 3, "Marta schließt die Schenke."),
    ):
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    session.add(book)
    session.commit()
    return book


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        extraction_max_paragraphs_per_block=2,
        extraction_max_block_characters=500,
        openai_timeout_seconds=1,
        openai_max_attempts=1,
    )


def _run(
    session: Session, job: Job, extractor: FakeExtractor, settings: Settings | None = None
) -> Job:
    return process_extraction_job(
        session,
        job.id,
        extractor=extractor,
        settings=settings or _settings(),
        summarizer=RecordingSummarizer(),
    )


def test_job_drops_unresolved_entity_facts_without_retry(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id, max_chapter_index=0)
    extraction = {
        "entities": [],
        "aliases": [],
        "relationships": [],
        "facts": [
            {
                "entity_name": "Marta",
                "text": "Marta öffnet die Tür.",
                "paragraph_ref": "p0",
                "source_excerpt": "Marta öffnet die Tür.",
                "kind": "event",
            }
        ],
    }
    responses = FakeResponses([json.dumps(extraction)])
    settings = Settings(
        _env_file=None,
        extraction_max_paragraphs_per_block=10,
        extraction_max_block_characters=500,
        openai_max_attempts=2,
    )
    worker = OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses))
    completed = process_extraction_job(
        session,
        job.id,
        extractor=worker,
        settings=settings,
        summarizer=RecordingSummarizer(),
    )

    assert completed.status == "completed"
    assert session.scalar(select(Fact.id).where(Fact.book_id == book.id)) is None
    assert len(responses.requests) == 1


def test_job_processes_chapters_and_blocks_in_order_with_prior_context(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    extractor = FakeExtractor()

    completed = _run(session, job, extractor)

    assert completed.status == "completed"
    assert completed.progress == 100
    assert completed.last_completed_chapter_index == 1
    assert completed.last_completed_block_index == 0
    assert completed.input_tokens == 30
    assert completed.output_tokens == 9
    assert book.status == "ready"
    assert [[paragraph.text for paragraph in call["paragraphs"]] for call in extractor.calls] == [
        ["Marta öffnet die Tür.", "Marta, die Wirtin, begrüßt den Gast im Dorf."],
        ["Marta reicht Tee."],
        ["Marta schließt die Schenke."],
    ]
    assert extractor.calls[0]["known_entities"] == []
    assert extractor.calls[1]["known_entities"][0].aliases == ["die Wirtin"]
    assert extractor.calls[2]["known_entities"][0].canonical_name == "Marta"
    checkpoints = list(
        session.scalars(
            select(ExtractionCheckpoint)
            .where(ExtractionCheckpoint.job_id == job.id)
            .order_by(ExtractionCheckpoint.chapter_index, ExtractionCheckpoint.block_index)
        )
    )
    assert [(item.chapter_index, item.block_index) for item in checkpoints] == [
        (0, 0),
        (0, 1),
        (1, 0),
    ]
    assert [(item.first_paragraph_position, item.paragraph_count) for item in checkpoints] == [
        (0, 2),
        (2, 1),
        (3, 1),
    ]
    entities = list(session.scalars(select(Entity).where(Entity.book_id == book.id)))
    assert len(entities) == 1
    assert entities[0].first_position == 0
    aliases = list(
        session.scalars(select(EntityAlias).where(EntityAlias.entity_id == entities[0].id))
    )
    assert len(aliases) == 1
    assert aliases[0].first_position == 1


def test_job_can_stop_at_a_chapter_and_continue_without_reprocessing(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id, max_chapter_index=0)
    first_worker = FakeExtractor()

    partial = _run(session, job, first_worker)

    assert partial.status == "completed"
    assert partial.progress == 100
    assert partial.max_chapter_index == 0
    assert partial.last_completed_chapter_index == 0
    assert book.status == "parsed"
    assert len(first_worker.calls) == 2

    continued = create_extraction_job(session, book.id, max_chapter_index=1)
    assert continued.id == job.id
    assert continued.status == "pending"
    second_worker = FakeExtractor()

    completed = _run(session, continued, second_worker)

    assert completed.status == "completed"
    assert completed.max_chapter_index == 1
    assert completed.last_completed_chapter_index == 1
    assert book.status == "ready"
    assert len(second_worker.calls) == 1


def test_failed_job_resumes_after_last_atomic_checkpoint_without_duplication(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    first_worker = FakeExtractor(fail_on_call=2)

    with pytest.raises(RuntimeError, match="private source"):
        _run(session, job, first_worker)

    session.refresh(job)
    assert job.status == "error"
    assert job.progress == 33
    assert job.error_code == "RuntimeError"
    assert "private source text" not in job.error
    assert book.status == "parsed"
    assert session.scalar(
        select(ExtractionCheckpoint.id).where(ExtractionCheckpoint.job_id == job.id)
    )

    resume_worker = FakeExtractor()
    completed = _run(session, job, resume_worker)

    assert completed.status == "completed"
    assert completed.progress == 100
    assert completed.input_tokens == 30
    assert completed.output_tokens == 9
    assert len(resume_worker.calls) == 2
    assert resume_worker.calls[0]["known_entities"][0].canonical_name == "Marta"
    assert (
        len(
            list(
                session.scalars(
                    select(ExtractionCheckpoint).where(ExtractionCheckpoint.job_id == job.id)
                )
            )
        )
        == 3
    )
    assert len(list(session.scalars(select(Entity).where(Entity.book_id == book.id)))) == 1
    assert (
        len(
            list(session.scalars(select(EntityAlias).join(Entity).where(Entity.book_id == book.id)))
        )
        == 1
    )


def test_pending_extraction_job_is_reused_and_running_job_is_rejected(session: Session) -> None:
    book = _create_parsed_book(session)
    original_job = create_extraction_job(session, book.id)
    assert create_extraction_job(session, book.id).id == original_job.id
    original_job.status = "running"
    original_job.lease_expires_at = datetime.now(UTC) + timedelta(minutes=5)
    session.commit()

    with pytest.raises(ExtractionJobAlreadyActiveError):
        create_extraction_job(session, book.id)


def test_running_job_with_live_lease_is_not_started_twice(session: Session) -> None:
    book = _create_parsed_book(session)
    job = Job(
        book_id=book.id,
        type="extraction",
        status="running",
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    session.add(job)
    session.commit()

    with pytest.raises(ExtractionJobBusyError):
        _run(session, job, FakeExtractor())


def test_recover_interrupted_extraction_jobs_requeues_stale_earlier_process_and_pending(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    stale = create_extraction_job(session, book.id)
    stale.status = "running"
    stale.progress = 33
    stale.last_completed_chapter_index = 0
    stale.last_completed_block_index = 0
    stale.lease_expires_at = datetime.now(UTC) - timedelta(minutes=5)
    stale.worker_id = "old-worker"
    book.status = "extracting"

    # A restart interrupted this worker: its lease is still valid, but the worker
    # belonged to an earlier process and nothing processes the job anymore.
    restarted_book = Book(title="Restarted", source_hash="d" * 64, status="extracting")
    restarted = Chapter(
        book=restarted_book,
        index=0,
        start_position=0,
        end_position=0,
        title="Restarted",
    )
    restarted_book.paragraphs.append(
        Paragraph(chapter=restarted, position=0, text="Restarted text.")
    )
    restarted_job = Job(
        book_id=restarted_book.id,
        type="extraction",
        status="running",
        progress=10,
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
        worker_id="earlier-process-worker",
    )
    restarted_book.jobs.append(restarted_job)
    session.add(restarted_book)

    pending_book = Book(title="Pending", source_hash="e" * 64, status="parsed")
    pending = Chapter(
        book=pending_book,
        index=0,
        start_position=0,
        end_position=0,
        title="Pending",
    )
    pending_book.paragraphs.append(Paragraph(chapter=pending, position=0, text="Pending text."))
    pending_job = Job(
        book_id=pending_book.id,
        type="extraction",
        status="pending",
        progress=0,
    )
    pending_book.jobs.append(pending_job)
    session.add(pending_book)
    session.commit()

    recovered = recover_interrupted_extraction_jobs(session)

    assert {job.id for job in recovered} == {stale.id, restarted_job.id, pending_job.id}
    session.refresh(stale)
    session.refresh(book)
    session.refresh(restarted_job)
    session.refresh(restarted_book)
    assert stale.status == "pending"
    assert stale.lease_expires_at is None
    assert stale.worker_id is None
    assert stale.progress == 33
    assert stale.last_completed_chapter_index == 0
    assert stale.last_completed_block_index == 0
    assert book.status == "parsed"
    assert restarted_job.status == "pending"
    assert restarted_job.lease_expires_at is None
    assert restarted_job.worker_id is None
    assert restarted_job.progress == 10
    assert restarted_book.status == "parsed"


def test_recover_keeps_a_job_held_by_a_live_worker_of_this_process(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    job_id = job.id
    recovered_while_running: list[list[str]] = []

    class RecoveringExtractor(FakeExtractor):
        def extract_with_usage(self, **kwargs: object) -> ExtractionResponse:
            with Session(session.get_bind()) as other_session:
                recovered = recover_interrupted_extraction_jobs(other_session)
                recovered_while_running.append([recovered_job.id for recovered_job in recovered])
                running = other_session.get(Job, job_id)
                assert running is not None
                assert running.status == "running"
                assert running.worker_id is not None
            return super().extract_with_usage(**kwargs)

    completed = _run(session, job, RecoveringExtractor())

    assert recovered_while_running
    assert all(job_id not in ids for ids in recovered_while_running)
    assert completed.status == "completed"


def test_long_chapter_is_split_into_bounded_contiguous_text_blocks(session: Session) -> None:
    book = _create_parsed_book(session)
    paragraphs = list(
        session.scalars(
            select(Paragraph).where(Paragraph.book_id == book.id).order_by(Paragraph.position)
        )
    )
    paragraphs[0].text = "a" * 300
    paragraphs[1].text = "b" * 300
    session.commit()
    job = create_extraction_job(session, book.id)
    extractor = FakeExtractor()

    completed = _run(session, job, extractor)

    assert completed.status == "completed"
    first_chapter_calls = [call for call in extractor.calls if call["chapter_title"] == "Erstes"]
    assert [
        [len(paragraph.text) for paragraph in call["paragraphs"]] for call in first_chapter_calls
    ] == [
        [300],
        [300, len("Marta reicht Tee.")],
    ]


def test_paragraph_larger_than_block_limit_fails_the_job(session: Session) -> None:
    book = _create_parsed_book(session)
    paragraph = session.scalar(select(Paragraph).where(Paragraph.book_id == book.id))
    paragraph.text = "x" * 501
    session.commit()
    job = create_extraction_job(session, book.id)

    with pytest.raises(ValueError, match="maximale Textgröße"):
        _run(session, job, FakeExtractor())

    session.refresh(job)
    assert job.status == "error"
    assert job.error_code == "ExtractionBookNotReadyError"
    assert "501" not in job.error


def test_extraction_results_are_resolved_and_saved_at_server_positions(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    first_block = ChapterExtraction(
        entities=[
            EntityExtraction(
                canonical_name="Marta",
                entity_type=EntityType.PERSON,
                first_mention_ref="p0",
            ),
            EntityExtraction(
                canonical_name="Dorf",
                entity_type=EntityType.PLACE,
                first_mention_ref="p1",
            ),
        ],
        aliases=[
            AliasExtraction(
                entity_name="marta",
                alias="die Wirtin",
                paragraph_ref="p1",
            )
        ],
        facts=[
            FactExtraction(
                entity_name="MARTA",
                text="Marta öffnet die Tür.",
                paragraph_ref="p0",
                source_excerpt="Marta öffnet die Tür.",
                kind="event",
            )
        ],
        relationships=[
            RelationshipExtraction(
                entity_a_name="die Wirtin",
                entity_b_name="Dorf",
                label="lebt in",
                paragraph_ref="p1",
            )
        ],
    )
    empty_extraction = ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[])
    extractor = QueuedExtractor([first_block, empty_extraction, empty_extraction])

    completed = _run(session, job, extractor)

    assert completed.status == "completed"
    entities = {
        entity.canonical_name: entity
        for entity in session.scalars(select(Entity).where(Entity.book_id == book.id))
    }
    assert set(entities) == {"Marta", "Dorf"}
    assert entities["Marta"].id == str(
        uuid5(
            NAMESPACE_URL,
            f"ai-reading-assistant:{book.id}:entity:person:marta",
        )
    )
    assert entities["Marta"].first_position == 0
    assert entities["Dorf"].first_position == 1
    stored_alias = session.scalar(
        select(EntityAlias).where(EntityAlias.entity_id == entities["Marta"].id)
    )
    assert stored_alias is not None
    assert stored_alias.alias == "die Wirtin"
    assert stored_alias.first_position == 1
    stored_fact = session.scalar(select(Fact).where(Fact.book_id == book.id))
    assert stored_fact is not None
    assert stored_fact.entity_id == entities["Marta"].id
    assert stored_fact.chapter_id == book.chapters[0].id
    assert stored_fact.position == 0
    stored_relationship = session.scalar(
        select(Relationship).where(Relationship.book_id == book.id)
    )
    assert stored_relationship is not None
    assert stored_relationship.entity_a_id == entities["Marta"].id
    assert stored_relationship.entity_b_id == entities["Dorf"].id
    assert stored_relationship.position == 1
    second_block_entities = extractor.calls[1]["known_entities"]
    assert {entity.canonical_name for entity in second_block_entities} == {"Marta", "Dorf"}
    assert next(
        entity for entity in second_block_entities if entity.canonical_name == "Marta"
    ).aliases == ["die Wirtin"]


@pytest.mark.parametrize("first_target", ["Dorf", "Unbekannt"])
def test_every_relationship_of_a_block_is_processed(session: Session, first_target: str) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    block = ChapterExtraction(
        entities=[
            EntityExtraction(
                canonical_name=name,
                entity_type=entity_type,
                first_mention_ref=reference,
            )
            for name, entity_type, reference in (
                ("Marta", EntityType.PERSON, "p0"),
                ("Dorf", EntityType.PLACE, "p1"),
                ("Gast", EntityType.PERSON, "p1"),
            )
        ],
        aliases=[],
        facts=[],
        relationships=[
            RelationshipExtraction(
                entity_a_name="Marta",
                entity_b_name=target,
                label=label,
                paragraph_ref="p1",
            )
            for target, label in ((first_target, "a lebt in"), ("Gast", "b begrüßt"))
        ],
    )
    empty = ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[])

    completed = _run(session, job, QueuedExtractor([block, empty, empty]))

    assert completed.status == "completed"
    stored = {
        (relation.label, relation.position)
        for relation in session.scalars(select(Relationship).where(Relationship.book_id == book.id))
    }
    expected = {("b begrüßt", 1)}
    if first_target == "Dorf":
        expected.add(("a lebt in", 1))
    assert stored == expected


def test_late_block_items_use_their_own_paragraph_positions(session: Session) -> None:
    book = Book(title="Late facts", source_hash="d" * 64, status="parsed")
    chapter = Chapter(book=book, index=0, start_position=0, end_position=24, title="Late")
    for position in range(25):
        text = "Allgemeiner Absatz."
        if position == 23:
            text = "Nora wird die Anführerin."
        if position == 24:
            text = "Nora verbindet sich mit dem Hafen."
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    session.add(book)
    session.commit()
    job = create_extraction_job(session, book.id)
    extraction = ChapterExtraction(
        entities=[
            EntityExtraction(
                canonical_name="Nora",
                entity_type=EntityType.PERSON,
                first_mention_ref="p23",
            )
        ],
        aliases=[
            AliasExtraction(
                entity_name="Nora",
                alias="die Anführerin",
                paragraph_ref="p23",
            )
        ],
        facts=[
            FactExtraction(
                entity_name="Nora",
                text="Nora hat eine Verbindung zum Hafen.",
                paragraph_ref="p24",
                source_excerpt="Nora verbindet sich mit dem Hafen.",
                kind="event",
            )
        ],
        relationships=[],
    )
    extractor = QueuedExtractor(
        [
            extraction,
            ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[]),
        ]
    )

    completed = _run(
        session,
        job,
        extractor,
        settings=Settings(
            _env_file=None,
            extraction_max_paragraphs_per_block=25,
            extraction_max_block_characters=20_000,
            openai_max_attempts=1,
        ),
    )

    assert completed.status == "completed"
    entity = session.scalar(select(Entity).where(Entity.book_id == book.id))
    alias = session.scalar(select(EntityAlias).where(EntityAlias.entity_id == entity.id))
    fact = session.scalar(select(Fact).where(Fact.book_id == book.id))
    assert entity is not None
    assert entity.first_position == 23
    assert alias is not None
    assert alias.first_position == 23
    assert fact is not None
    assert fact.position == 24


def test_fact_and_entity_share_block_position(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    extraction = ChapterExtraction(
        entities=[
            EntityExtraction(
                canonical_name="Marta",
                entity_type=EntityType.PERSON,
                first_mention_ref="p1",
            )
        ],
        aliases=[],
        facts=[
            FactExtraction(
                entity_name="Marta",
                text="Marta geht.",
                paragraph_ref="p0",
                source_excerpt="Marta öffnet die Tür.",
                kind="event",
            )
        ],
        relationships=[],
    )
    extractor = QueuedExtractor(
        [
            extraction,
            ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[]),
            ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[]),
        ]
    )

    completed = _run(session, job, extractor)

    assert completed.status == "completed"
    entity = session.scalar(select(Entity).where(Entity.book_id == book.id))
    fact = session.scalar(select(Fact).where(Fact.book_id == book.id))
    assert entity is not None
    assert fact is not None
    assert entity.first_position == fact.position == 0


def test_ambiguous_prior_alias_is_not_auto_merged(session: Session) -> None:
    book = _create_parsed_book(session)
    first_entity = Entity(
        book_id=book.id,
        type="person",
        canonical_name="Marta",
        first_position=0,
    )
    second_entity = Entity(
        book_id=book.id,
        type="person",
        canonical_name="Maria",
        first_position=0,
    )
    first_entity.aliases.append(EntityAlias(alias="die Fremde", first_position=0))
    second_entity.aliases.append(EntityAlias(alias="die Fremde", first_position=0))
    session.add_all([first_entity, second_entity])
    session.commit()
    job = create_extraction_job(session, book.id)
    empty_extraction = ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[])
    fact_extraction = ChapterExtraction(
        entities=[],
        aliases=[],
        facts=[
            FactExtraction(
                entity_name="die Fremde",
                text="Sie kommt herein.",
                paragraph_ref="p0",
                source_excerpt="Marta reicht Tee.",
                kind="event",
            )
        ],
        relationships=[],
    )
    extractor = QueuedExtractor([empty_extraction, fact_extraction, empty_extraction])

    completed = _run(session, job, extractor)

    assert completed.status == "completed"
    assert completed.dropped_items == 1
    assert session.scalar(select(Fact.id).where(Fact.book_id == book.id)) is None
    assert len(extractor.calls[1]["known_entities"]) == 2


def test_alias_shadowing_another_entities_canonical_name_is_dropped(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    extraction = ChapterExtraction(
        entities=[
            EntityExtraction(
                canonical_name="Marta",
                entity_type=EntityType.PERSON,
                first_mention_ref="p0",
            ),
            EntityExtraction(
                canonical_name="Dorf",
                entity_type=EntityType.PLACE,
                first_mention_ref="p1",
            ),
        ],
        aliases=[
            AliasExtraction(
                entity_name="Dorf",
                alias="Marta",
                paragraph_ref="p1",
            )
        ],
        facts=[],
        relationships=[],
    )
    extractor = QueuedExtractor(
        [
            extraction,
            ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[]),
            ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[]),
        ]
    )

    completed = _run(session, job, extractor)

    assert completed.status == "completed"
    canonical_names = {
        entity.canonical_name
        for entity in session.scalars(select(Entity).where(Entity.book_id == book.id))
    }
    assert canonical_names == {"Marta", "Dorf"}
    assert session.scalar(select(EntityAlias.id).where(EntityAlias.alias == "Marta")) is None


def test_known_entity_context_excludes_entities_and_aliases_from_later_positions(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    earlier = Entity(
        book_id=book.id,
        type="person",
        canonical_name="Marta",
        first_position=0,
    )
    later = Entity(
        book_id=book.id,
        type="place",
        canonical_name="Dorf",
        first_position=2,
    )
    earlier.aliases.extend(
        [
            EntityAlias(alias="die Wirtin", first_position=1),
            EntityAlias(alias="späterer Name", first_position=3),
        ]
    )
    session.add_all([earlier, later])
    session.commit()

    context = known_entities_at_position(session, book.id, 1)

    assert len(context) == 1
    assert context[0].canonical_name == "Marta"
    assert context[0].aliases == ["die Wirtin"]


def test_known_entity_context_limits_irrelevant_entities_but_keeps_alias_and_main_hits(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    marta = Entity(
        book_id=book.id,
        type="person",
        canonical_name="Marta",
        first_position=0,
    )
    marta.aliases.append(EntityAlias(alias="die Wirtin", first_position=1))
    dorf = Entity(book_id=book.id, type="place", canonical_name="Dorf", first_position=1)
    main = Entity(book_id=book.id, type="person", canonical_name="Nora", first_position=1)
    irrelevant = Entity(
        book_id=book.id,
        type="person",
        canonical_name="Felix",
        first_position=1,
    )
    session.add_all([marta, dorf, main, irrelevant])
    session.flush()
    session.add_all(
        [
            Fact(
                book_id=book.id,
                entity_id=main.id,
                text="Nora ist bekannt.",
                position=1,
                chapter_id=book.chapters[0].id,
                source_excerpt="Nora",
                kind="event",
            ),
            Fact(
                book_id=book.id,
                entity_id=main.id,
                text="Nora ist wichtig.",
                position=1,
                chapter_id=book.chapters[0].id,
                source_excerpt="Nora",
                kind="description",
            ),
        ]
    )
    session.commit()

    context = known_entities_at_position(
        session,
        book.id,
        1,
        block_text="Die Wirtin betritt das Dorf.",
        entity_limit=3,
        main_entity_limit=1,
    )

    names = {entity.canonical_name for entity in context}
    assert names == {"Marta", "Dorf", "Nora"}
    assert len(context) == 3
    assert len([marta, dorf, main, irrelevant]) == 4
    assert len(context) / 4 == 0.75
    marta_context = next(entity for entity in context if entity.canonical_name == "Marta")
    assert marta_context.aliases == ["die Wirtin"]


def test_alias_with_trailing_punctuation_is_stored_once_without_it(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    first_block = ChapterExtraction(
        entities=[
            EntityExtraction(
                canonical_name="Marta.",
                entity_type=EntityType.PERSON,
                first_mention_ref="p0",
            )
        ],
        aliases=[
            AliasExtraction(entity_name="Marta", alias="die Wirtin,", paragraph_ref="p1"),
            AliasExtraction(entity_name="Marta.", alias="die Wirtin", paragraph_ref="p1"),
        ],
        facts=[],
        relationships=[],
    )
    second_block = ChapterExtraction(
        entities=[],
        aliases=[AliasExtraction(entity_name="Marta", alias="die Wirtin.", paragraph_ref="p0")],
        facts=[],
        relationships=[],
    )
    empty = ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[])
    extractor = QueuedExtractor([first_block, second_block, empty])

    completed = _run(session, job, extractor)

    assert completed.status == "completed"
    entities = session.scalars(select(Entity).where(Entity.book_id == book.id)).all()
    assert [entity.canonical_name for entity in entities] == ["Marta"]
    assert [alias.alias for alias in entities[0].aliases] == ["die Wirtin"]
