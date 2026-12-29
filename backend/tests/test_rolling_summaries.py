"""Rolling summaries: one summarization step after the last block of each chapter."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.extraction_control import (
    ExtractionJobStateError,
    retry_skipped_blocks,
    rewrite_summaries,
)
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
)
from app.models import Entity, EntitySummary, Fact, Job, SummaryCheckpoint
from app.openai_extractor import ExtractionResponse, InvalidExtractionOutputError
from app.summarizer import InvalidSummaryOutputError
from tests.api_helpers import build_test_epub
from tests.summary_fakes import RecordingSummarizer, story_texts
from tests.test_extraction_jobs import _create_parsed_book, _settings
from tests.test_workflow_integration import FakeExtractor as WorkflowExtractor

EMPTY = ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[])


class LoggingExtractor:
    def __init__(self, answers: list[ChapterExtraction | Exception], log: list[str]) -> None:
        self.answers = iter(answers)
        self.log = log
        self.calls = 0

    def extract_with_usage(self, **kwargs: object) -> ExtractionResponse:
        self.calls += 1
        self.log.append(f"extract:{kwargs['chapter_title']}")
        answer = next(self.answers)
        if isinstance(answer, Exception):
            raise answer
        return ExtractionResponse(answer, input_tokens=8, output_tokens=4)


def _person(name: str) -> EntityExtraction:
    return EntityExtraction(canonical_name=name, entity_type=EntityType.PERSON)


def _fact(
    name: str, text: str, kind: str = "event", ref: str = "p0", excerpt: str | None = None
) -> FactExtraction:
    return FactExtraction(
        entity_name=name, text=text, paragraph_ref=ref, source_excerpt=excerpt or text, kind=kind
    )


def _answer(*facts: FactExtraction, entities: tuple[str, ...] = ("Marta",)) -> ChapterExtraction:
    return ChapterExtraction(
        entities=[_person(name) for name in entities],
        aliases=[],
        facts=list(facts),
        relationships=[],
    )


def _book_answers() -> list[ChapterExtraction | Exception]:
    """Blocks: chapter 0 = [p0, p1], [p2]; chapter 1 = [p3]."""
    return [
        _answer(_fact("Marta", "Marta öffnet die Tür.")),
        _answer(_fact("Marta", "Marta reicht Tee.", kind="description")),
        _answer(_fact("Marta", "Marta schließt die Schenke.")),
    ]


def _run(
    session: Session,
    job: Job,
    answers: list[ChapterExtraction | Exception],
    summarizer: RecordingSummarizer,
    *,
    settings: Settings | None = None,
    log: list[str] | None = None,
) -> Job:
    return process_extraction_job(
        session,
        job.id,
        extractor=LoggingExtractor(answers, log if log is not None else []),
        summarizer=summarizer,
        settings=settings or _settings(),
    )


def _summaries(session: Session, book_id: str) -> list[tuple[str | None, int, str]]:
    rows = session.execute(
        select(Entity.canonical_name, EntitySummary.position, EntitySummary.text)
        .outerjoin(Entity, Entity.id == EntitySummary.entity_id)
        .where(EntitySummary.book_id == book_id)
        .order_by(EntitySummary.position, EntitySummary.entity_id.is_(None))
    )
    return [tuple(row) for row in rows]


def _facts(call: dict[str, object]) -> list[str]:
    return [fact.text for entity in call["entities"] for fact in entity.new_facts]


def test_each_chapter_is_summarized_after_its_last_block_in_reading_order(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    log: list[str] = []
    summarizer = RecordingSummarizer(log=log)
    job = create_extraction_job(session, book.id)

    completed = _run(session, job, _book_answers(), summarizer, log=log)

    assert completed.status == "completed"
    assert log == [
        "extract:Erstes",
        "extract:Erstes",
        "summary:Erstes",
        "extract:Zweites",
        "summary:Zweites",
    ]
    first, second = summarizer.calls
    # The chapter's call holds only facts up to the end of that chapter.
    assert _facts(first) == ["Marta öffnet die Tür.", "Marta reicht Tee."]
    assert first["entities"][0].previous_summary is None
    assert story_texts(first["chapters"]) == ["Marta öffnet die Tür."]
    assert _facts(second) == ["Marta schließt die Schenke."]
    assert second["entities"][0].previous_summary == "Marta öffnet die Tür.; Marta reicht Tee."
    assert second["story"].previous_summary == "Marta öffnet die Tür."
    # Summaries sit at the end position of their chapter.
    assert _summaries(session, book.id) == [
        ("Marta", 2, "Marta öffnet die Tür.; Marta reicht Tee."),
        (None, 2, "Marta öffnet die Tür."),
        ("Marta", 3, "Marta öffnet die Tür.; Marta reicht Tee. | Marta schließt die Schenke."),
        (None, 3, "Marta öffnet die Tür. | Marta schließt die Schenke."),
    ]
    assert completed.input_tokens == 3 * 8 + 2 * 7
    assert completed.output_tokens == 3 * 4 + 2 * 3
    assert completed.skipped_summaries == 0


def test_nonfiction_entries_are_written_from_all_facts_so_far(session: Session) -> None:
    book = _create_parsed_book(session)
    book.kind, book.subject = "nonfiction", "programming"
    session.commit()
    summarizer = RecordingSummarizer()
    answers = [
        _answer(
            _fact("Marta", "Marta öffnet die Tür.", kind="description"),
            _fact("Gast", "Der Gast tritt ein.", kind="description", ref="p1"),
            entities=("Marta", "Gast"),
        ),
        _answer(_fact("Marta", "Marta reicht Tee.", kind="description")),
        _answer(_fact("Marta", "Marta schließt die Schenke.", kind="description")),
    ]

    _run(session, create_extraction_job(session, book.id), answers, summarizer)

    first, second = summarizer.calls
    # Facts of the next chapter never reach the entry of the chapter before it.
    assert "Marta schließt die Schenke." not in _facts(first)
    # Only the entity with a new fact is written again, from its facts of both chapters.
    (marta,) = second["entities"]
    assert marta.canonical_name == "Marta"
    assert marta.previous_summary is None
    assert [(fact.text, fact.chapter_index) for fact in marta.new_facts] == [
        ("Marta öffnet die Tür.", 0),
        ("Marta reicht Tee.", 0),
        ("Marta schließt die Schenke.", 1),
    ]


def test_summary_input_carries_names_and_aliases_but_no_book_text(session: Session) -> None:
    book = _create_parsed_book(session)
    summarizer = RecordingSummarizer()
    answer = _answer(_fact("Marta", "Marta öffnet die Tür."))
    answer.aliases.append(
        AliasExtraction(entity_name="Marta", alias="die Wirtin", paragraph_ref="p1")
    )
    job = create_extraction_job(session, book.id, max_chapter_index=0)

    _run(session, job, [answer, EMPTY], summarizer)

    (entity,) = summarizer.calls[0]["entities"]
    assert entity.canonical_name == "Marta"
    assert entity.entity_type == EntityType.PERSON
    assert entity.aliases == ["die Wirtin"]
    assert summarizer.calls[0]["chapter_title"] == "Erstes"


def test_chapter_without_new_facts_needs_no_call(session: Session) -> None:
    book = _create_parsed_book(session)
    summarizer = RecordingSummarizer()
    job = create_extraction_job(session, book.id)

    completed = _run(session, job, [EMPTY, EMPTY, EMPTY], summarizer)

    assert completed.status == "completed"
    assert summarizer.calls == []
    assert len(session.scalars(select(SummaryCheckpoint)).all()) == 2
    assert _summaries(session, book.id) == []


def test_invalid_summary_is_skipped_and_the_next_chapter_catches_up(session: Session) -> None:
    book = _create_parsed_book(session)
    summarizer = RecordingSummarizer(
        {1: InvalidSummaryOutputError("invalid", input_tokens=11, output_tokens=2)}
    )
    job = create_extraction_job(session, book.id)

    completed = _run(session, job, _book_answers(), summarizer)

    assert completed.status == "completed"
    assert completed.skipped_summaries == 1
    second = summarizer.calls[1]
    assert second["entities"][0].previous_summary is None
    assert _facts(second) == [
        "Marta öffnet die Tür.",
        "Marta reicht Tee.",
        "Marta schließt die Schenke.",
    ]
    assert story_texts(second["chapters"]) == [
        "Marta öffnet die Tür.",
        "Marta schließt die Schenke.",
    ]
    assert [row[:2] for row in _summaries(session, book.id)] == [("Marta", 3), (None, 3)]
    assert completed.input_tokens == 3 * 8 + 11 + 7


def test_infrastructure_error_in_summary_fails_the_job_and_resume_continues(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    with pytest.raises(RuntimeError):
        _run(session, job, _book_answers(), RecordingSummarizer({1: RuntimeError("down")}))
    session.refresh(job)
    assert job.status == "error"
    assert _summaries(session, book.id) == []

    summarizer = RecordingSummarizer()
    log: list[str] = []
    resumed = _run(
        session, create_extraction_job(session, book.id), _book_answers()[2:], summarizer, log=log
    )

    assert resumed.status == "completed"
    assert log == ["extract:Zweites"]
    assert [call["chapter_title"] for call in summarizer.calls] == ["Erstes", "Zweites"]


def test_stop_request_is_honored_before_a_summary(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)

    class PausingExtractor(LoggingExtractor):
        def extract_with_usage(self, **kwargs: object) -> ExtractionResponse:
            response = super().extract_with_usage(**kwargs)
            if self.calls == 2:
                session.get(Job, job.id).stop_request = "pause"
            return response

    summarizer = RecordingSummarizer()
    paused = process_extraction_job(
        session,
        job.id,
        extractor=PausingExtractor(_book_answers(), []),
        summarizer=summarizer,
        settings=_settings(),
    )

    assert paused.paused is True
    assert summarizer.calls == []


def test_entity_limit_splits_a_chapter_into_several_calls(session: Session) -> None:
    book = _create_parsed_book(session)
    summarizer = RecordingSummarizer()
    answer = _answer(
        _fact("Marta", "Marta öffnet die Tür."),
        _fact("Gast", "Der Gast tritt ein.", ref="p1"),
        entities=("Marta", "Gast"),
    )
    settings = _settings().model_copy(update={"summary_entity_limit": 1})
    job = create_extraction_job(session, book.id, max_chapter_index=0)

    _run(session, job, [answer, EMPTY], summarizer, settings=settings)

    assert [len(call["entities"]) for call in summarizer.calls] == [1, 1]
    assert summarizer.calls[0]["story"] is not None
    assert summarizer.calls[1]["story"] is None
    assert len(_summaries(session, book.id)) == 3


def test_retry_rebuilds_a_skipped_summary_without_extracting(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    _run(
        session,
        job,
        _book_answers(),
        RecordingSummarizer({1: InvalidSummaryOutputError("invalid")}),
    )
    later_summary_ids = set(session.scalars(select(EntitySummary.id)))

    retry_skipped_blocks(session, job)
    log: list[str] = []
    summarizer = RecordingSummarizer(log=log)
    retried = _run(session, job, [], summarizer, log=log)

    assert retried.status == "completed"
    assert retried.skipped_summaries == 0
    assert log == ["summary:Erstes"]
    assert _facts(summarizer.calls[0]) == ["Marta öffnet die Tür.", "Marta reicht Tee."]
    assert later_summary_ids <= set(session.scalars(select(EntitySummary.id)))
    assert [row[1] for row in _summaries(session, book.id)] == [2, 2, 3, 3]


def test_retried_block_rebuilds_summaries_from_its_chapter_on(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    answers = _book_answers()
    _run(session, job, [_invalid(), *answers[1:]], RecordingSummarizer())

    retry_skipped_blocks(session, job)
    summarizer = RecordingSummarizer()
    _run(session, job, answers[:1], summarizer)

    assert [call["chapter_title"] for call in summarizer.calls] == ["Erstes", "Zweites"]
    assert _facts(summarizer.calls[0]) == ["Marta öffnet die Tür.", "Marta reicht Tee."]
    assert _summaries(session, book.id)[2][2] == (
        "Marta öffnet die Tür.; Marta reicht Tee. | Marta schließt die Schenke."
    )


def test_rewriting_summaries_keeps_the_notes_and_extracts_nothing(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    _run(session, job, _book_answers(), RecordingSummarizer())
    before = _summaries(session, book.id)
    old_ids = set(session.scalars(select(EntitySummary.id)))
    fact_ids = set(session.scalars(select(Fact.id)))

    queued = rewrite_summaries(session, job)
    assert queued.status == "pending"
    log: list[str] = []
    rewritten = _run(session, job, [], RecordingSummarizer(log=log), log=log)

    assert rewritten.status == "completed"
    assert log == ["summary:Erstes", "summary:Zweites"]
    assert _summaries(session, book.id) == before
    assert old_ids.isdisjoint(session.scalars(select(EntitySummary.id)))
    assert set(session.scalars(select(Fact.id))) == fact_ids


def test_summaries_are_rewritten_only_without_an_unfinished_extraction(session: Session) -> None:
    book = _create_parsed_book(session)
    first = create_extraction_job(session, book.id, max_chapter_index=0)
    _run(session, first, _book_answers()[:2], RecordingSummarizer())
    stored = _summaries(session, book.id)
    second = create_extraction_job(session, book.id, min_chapter_index=1)

    with pytest.raises(ExtractionJobStateError) as unfinished:
        rewrite_summaries(session, second)
    assert unfinished.value.code == "extraction_job_not_finished"
    with pytest.raises(ExtractionJobAlreadyActiveError):
        rewrite_summaries(session, first)
    assert _summaries(session, book.id) == stored


def test_re_extraction_rebuilds_summaries_of_later_chapters(session: Session) -> None:
    book = _create_parsed_book(session)
    answers = _book_answers()
    first = create_extraction_job(session, book.id, max_chapter_index=0)
    _run(session, first, answers[:2], RecordingSummarizer())
    second = create_extraction_job(session, book.id, min_chapter_index=1)
    _run(session, second, answers[2:], RecordingSummarizer())
    assert len(_summaries(session, book.id)) == 4

    discard_extraction_range(session, book.id, min_chapter_index=0, max_chapter_index=0)

    # Later summaries build on the discarded ones and go too; facts of chapter 1 stay.
    assert _summaries(session, book.id) == []
    assert session.scalars(select(SummaryCheckpoint)).all() == []
    summarizer = RecordingSummarizer()
    again = create_extraction_job(session, book.id, max_chapter_index=0)
    _run(
        session,
        again,
        [_answer(_fact("Marta", "Marta lacht.", excerpt="Marta öffnet die Tür.")), EMPTY],
        summarizer,
    )

    assert [call["chapter_title"] for call in summarizer.calls] == ["Erstes", "Zweites"]
    assert summarizer.calls[1]["entities"][0].previous_summary == "Marta lacht."
    assert _summaries(session, book.id)[2][2] == "Marta lacht. | Marta schließt die Schenke."


def _invalid() -> Exception:
    return InvalidExtractionOutputError("invalid")


def _run_api_job(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, summarizer: RecordingSummarizer
) -> tuple[str, str]:
    book_id = client.post(
        "/books", files={"file": ("sample.epub", build_test_epub(), "application/epub+zip")}
    ).json()["id"]

    def run_job(job_id: str) -> None:
        with Session(client.app.state.test_engine) as session:
            process_extraction_job(
                session, job_id, extractor=WorkflowExtractor(), summarizer=summarizer
            )

    monkeypatch.setattr("app.books.run_extraction_job_background", run_job)
    job_id = client.post(f"/books/{book_id}/extraction-jobs").json()["id"]
    return book_id, job_id


def _extraction_job(client: TestClient, book_id: str) -> dict:
    jobs = client.get(f"/books/{book_id}/jobs").json()
    return next(job for job in jobs if job["type"] == "extraction")


def _stored_summaries(client: TestClient) -> list[tuple[str | None, int, str]]:
    with Session(client.app.state.test_engine) as session:
        return [
            (summary.entity_id is not None, summary.position, summary.text)
            for summary in session.scalars(
                select(EntitySummary).order_by(EntitySummary.entity_id.is_(None))
            )
        ]


def test_api_reports_skipped_summaries_and_retries_them(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    summarizer = RecordingSummarizer({1: InvalidSummaryOutputError("invalid")})
    book_id, job_id = _run_api_job(client, monkeypatch, summarizer)

    job = _extraction_job(client, book_id)
    assert (job["status"], job["skipped_blocks"], job["skipped_summaries"]) == ("completed", 0, 1)

    retry = client.post(f"/books/{book_id}/extraction-jobs/{job_id}/retry-skipped")

    assert retry.status_code == 202
    assert _extraction_job(client, book_id)["skipped_summaries"] == 0
    assert len(summarizer.calls) == 2
    assert [row[:2] for row in _stored_summaries(client)] == [(True, 2), (False, 2)]


def test_api_rewrites_the_summaries_of_a_finished_extraction(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    summarizer = RecordingSummarizer()
    book_id, job_id = _run_api_job(client, monkeypatch, summarizer)
    calls = len(summarizer.calls)
    stored = _stored_summaries(client)
    assert stored

    response = client.post(f"/books/{book_id}/extraction-jobs/{job_id}/rewrite-summaries")

    assert response.status_code == 202
    assert response.json()["id"] == job_id
    assert len(summarizer.calls) == 2 * calls
    assert _stored_summaries(client) == stored
    missing = client.post(f"/books/{book_id}/extraction-jobs/unknown/rewrite-summaries")
    assert missing.status_code == 404


def test_backup_roundtrip_keeps_summaries_and_rejects_misplaced_ones(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run_api_job(client, monkeypatch, RecordingSummarizer())
    before = _stored_summaries(client)
    backup = client.get("/backup").json()
    book = backup["books"][0]
    assert [item["chapter_index"] for item in book["summary_checkpoints"]] == [0]
    assert len(book["summaries"]) == 2

    restored = client.post(
        "/backup", files={"file": ("backup.json", json.dumps(backup), "application/json")}
    )

    assert restored.status_code == 200, restored.text
    assert _stored_summaries(client) == before

    # A summary placed before its chapter end would show what the reader does not know yet.
    book["summaries"][0]["position"] -= 1
    tampered = client.post(
        "/backup", files={"file": ("backup.json", json.dumps(backup), "application/json")}
    )
    assert tampered.status_code == 422
    assert tampered.json()["detail"]["code"] == "backup_notes_mismatch"


def test_backup_without_summaries_still_restores(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run_api_job(client, monkeypatch, RecordingSummarizer())
    backup = client.get("/backup").json()
    del backup["books"][0]["summaries"]
    del backup["books"][0]["summary_checkpoints"]

    restored = client.post(
        "/backup", files={"file": ("backup.json", json.dumps(backup), "application/json")}
    )

    assert restored.status_code == 200, restored.text
    assert _stored_summaries(client) == []


def test_deleting_a_book_removes_its_summaries(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book_id, _ = _run_api_job(client, monkeypatch, RecordingSummarizer())
    assert _stored_summaries(client)

    assert client.delete(f"/books/{book_id}").status_code == 204

    assert _stored_summaries(client) == []
    with Session(client.app.state.test_engine) as session:
        assert session.scalars(select(SummaryCheckpoint)).all() == []
