"""Chapter summaries: block narrations from extraction become each chapter's recap and the
context of its summarization call."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extraction_control import retry_skipped_blocks
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.extraction_reset import discard_extraction_range
from app.extraction_schemas import ChapterExtraction
from app.models import ChapterSummary, Job
from app.summarizer import InvalidSummaryOutputError
from tests.api_helpers import build_test_epub
from tests.summary_fakes import RecordingSummarizer, story_texts
from tests.test_extraction_jobs import _create_parsed_book, _settings
from tests.test_rolling_summaries import EMPTY, _answer, _fact, _invalid, _run, _summaries
from tests.test_workflow_integration import FakeExtractor as WorkflowExtractor


def _narrated(answer: ChapterExtraction, narration: str) -> ChapterExtraction:
    return answer.model_copy(update={"block_summary": narration})


def _narrated_book() -> list[ChapterExtraction | Exception]:
    """Blocks: chapter 0 = [p0, p1], [p2]; chapter 1 = [p3]."""
    return [
        _narrated(_answer(_fact("Marta", "Marta öffnet die Tür.")), "Ein Gast klopft."),
        _narrated(EMPTY, "Marta bittet ihn herein."),
        _narrated(_answer(_fact("Marta", "Marta schließt die Schenke.")), "Der Abend endet."),
    ]


def _chapter_summaries(session: Session, book_id: str) -> list[tuple[int, str]]:
    rows = session.execute(
        select(ChapterSummary.position, ChapterSummary.text)
        .where(ChapterSummary.book_id == book_id)
        .order_by(ChapterSummary.position)
    )
    return [tuple(row) for row in rows]


def test_block_narrations_become_context_and_the_chapter_summary(session: Session) -> None:
    book = _create_parsed_book(session)
    summarizer = RecordingSummarizer()
    job = create_extraction_job(session, book.id)

    completed = _run(session, job, _narrated_book(), summarizer)

    assert completed.status == "completed"
    first, second = summarizer.calls
    (context,) = first["chapters"]
    assert (context.chapter_index, context.chapter_title) == (0, "Erstes")
    assert context.narration == ["Ein Gast klopft.", "Marta bittet ihn herein."]
    # Narrations replace loose events as the story's material.
    assert context.events == []
    assert first["write_chapter_summary"] is True
    assert [c.narration for c in second["chapters"]] == [["Der Abend endet."]]
    # Chapter summaries sit at their chapter's end position.
    assert _chapter_summaries(session, book.id) == [
        (2, "Ein Gast klopft. Marta bittet ihn herein."),
        (3, "Der Abend endet."),
    ]
    assert _summaries(session, book.id)[1] == (
        None,
        2,
        "Ein Gast klopft.; Marta bittet ihn herein.",
    )


def test_chapter_with_narration_but_no_facts_still_gets_a_chapter_summary(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    summarizer = RecordingSummarizer()
    job = create_extraction_job(session, book.id, max_chapter_index=0)

    _run(session, job, [_narrated(EMPTY, "Regen fällt."), EMPTY], summarizer)

    (call,) = summarizer.calls
    assert call["entities"] == []
    assert call["story"] is not None
    assert _chapter_summaries(session, book.id) == [(2, "Regen fällt.")]


def test_chapter_without_narration_uses_its_events_and_gets_no_chapter_summary(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    summarizer = RecordingSummarizer()
    job = create_extraction_job(session, book.id, max_chapter_index=0)

    _run(session, job, [_answer(_fact("Marta", "Marta öffnet die Tür.")), EMPTY], summarizer)

    (call,) = summarizer.calls
    assert [event.text for event in call["chapters"][0].events] == ["Marta öffnet die Tür."]
    assert call["write_chapter_summary"] is False
    assert _chapter_summaries(session, book.id) == []


def test_only_the_first_call_of_a_split_chapter_writes_story_and_chapter_summary(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    summarizer = RecordingSummarizer()
    answer = _narrated(
        _answer(
            _fact("Marta", "Marta öffnet die Tür."),
            _fact("Gast", "Der Gast tritt ein.", ref="p1"),
            entities=("Marta", "Gast"),
        ),
        "Ein Gast kommt.",
    )
    job = create_extraction_job(session, book.id, max_chapter_index=0)
    _run(
        session,
        job,
        [answer, EMPTY],
        summarizer,
        settings=_settings().model_copy(update={"summary_entity_limit": 1}),
    )

    first, second = summarizer.calls
    assert (first["write_chapter_summary"], second["write_chapter_summary"]) == (True, False)
    # Every call gets the chapter context, so each entity can be placed correctly.
    assert first["chapters"] == second["chapters"]
    assert _chapter_summaries(session, book.id) == [(2, "Ein Gast kommt.")]


def test_skipped_step_leaves_no_chapter_summary_and_the_next_chapter_covers_it(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    summarizer = RecordingSummarizer({1: InvalidSummaryOutputError("invalid")})

    _run(session, job, _narrated_book(), summarizer)

    second = summarizer.calls[1]
    assert [c.chapter_index for c in second["chapters"]] == [0, 1]
    assert story_texts(second["chapters"]) == [
        "Ein Gast klopft.",
        "Marta bittet ihn herein.",
        "Der Abend endet.",
    ]
    assert _chapter_summaries(session, book.id) == [(3, "Der Abend endet.")]

    retry_skipped_blocks(session, job)
    _run(session, job, [], RecordingSummarizer())

    assert _chapter_summaries(session, book.id) == [
        (2, "Ein Gast klopft. Marta bittet ihn herein."),
        (3, "Der Abend endet."),
    ]


def test_narration_of_a_retried_block_reaches_the_rebuilt_chapter_summary(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    answers = _narrated_book()
    _run(session, job, [_invalid(), *answers[1:]], RecordingSummarizer())
    assert _chapter_summaries(session, book.id)[0] == (2, "Marta bittet ihn herein.")

    retry_skipped_blocks(session, job)
    _run(session, job, answers[:1], RecordingSummarizer())

    assert _chapter_summaries(session, book.id)[0] == (
        2,
        "Ein Gast klopft. Marta bittet ihn herein.",
    )


def test_re_extraction_discards_chapter_summaries_from_the_range_start(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    answers = _narrated_book()
    first = create_extraction_job(session, book.id, max_chapter_index=0)
    _run(session, first, answers[:2], RecordingSummarizer())
    second = create_extraction_job(session, book.id, min_chapter_index=1)
    _run(session, second, answers[2:], RecordingSummarizer())
    assert len(_chapter_summaries(session, book.id)) == 2

    discard_extraction_range(session, book.id, min_chapter_index=0, max_chapter_index=0)

    assert _chapter_summaries(session, book.id) == []
    summarizer = RecordingSummarizer()
    again = create_extraction_job(session, book.id, max_chapter_index=0)
    _run(
        session,
        again,
        [_narrated(EMPTY, "Neu erzählt."), EMPTY],
        summarizer,
    )

    # Chapter 1 keeps its stored narration and gets its chapter summary back.
    assert _chapter_summaries(session, book.id) == [(2, "Neu erzählt."), (3, "Der Abend endet.")]


def test_checkpoint_without_narration_from_an_older_version_still_resumes(
    session: Session,
) -> None:
    stored = json.loads(EMPTY.model_dump_json())
    del stored["block_summary"]

    assert ChapterExtraction.model_validate_json(json.dumps(stored)).block_summary is None


class NarratingExtractor(WorkflowExtractor):
    def extract_with_usage(self, **kwargs: object):  # type: ignore[no-untyped-def]
        response = super().extract_with_usage(**kwargs)
        extraction = response.extraction.model_copy(
            update={"block_summary": f"Erzählung {kwargs['chapter_title']}"}
        )
        return response.__class__(extraction, response.input_tokens, response.output_tokens)


def _run_api_job(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> str:
    book_id = client.post(
        "/books", files={"file": ("sample.epub", build_test_epub(), "application/epub+zip")}
    ).json()["id"]

    def run_job(job_id: str) -> None:
        with Session(client.app.state.test_engine) as session:
            process_extraction_job(
                session, job_id, extractor=NarratingExtractor(), summarizer=RecordingSummarizer()
            )

    monkeypatch.setattr("app.books.run_extraction_job_background", run_job)
    client.post(f"/books/{book_id}/extraction-jobs")
    return book_id


def _stored(client: TestClient) -> list[tuple[int, str]]:
    with Session(client.app.state.test_engine) as session:
        return [
            (row.position, row.text)
            for row in session.scalars(select(ChapterSummary).order_by(ChapterSummary.position))
        ]


def _restore(client: TestClient, backup: dict) -> object:
    return client.post(
        "/backup", files={"file": ("backup.json", json.dumps(backup), "application/json")}
    )


def test_backup_roundtrip_keeps_chapter_summaries_and_rejects_misplaced_ones(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run_api_job(client, monkeypatch)
    before = _stored(client)
    assert before
    backup = client.get("/backup").json()
    book = backup["books"][0]
    assert [item["text"] for item in book["chapter_summaries"]] == [text for _, text in before]

    restored = _restore(client, backup)

    assert restored.status_code == 200, restored.text
    assert _stored(client) == before

    # A chapter summary placed before its chapter end would show what is not read yet.
    book["chapter_summaries"][0]["position"] -= 1
    tampered = _restore(client, backup)
    assert tampered.status_code == 422
    assert tampered.json()["detail"]["code"] == "backup_notes_mismatch"


def test_backup_without_chapter_summaries_still_restores(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run_api_job(client, monkeypatch)
    backup = client.get("/backup").json()
    del backup["books"][0]["chapter_summaries"]

    restored = _restore(client, backup)

    assert restored.status_code == 200, restored.text
    assert _stored(client) == []


def test_deleting_a_book_removes_its_chapter_summaries(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book_id = _run_api_job(client, monkeypatch)
    assert _stored(client)

    assert client.delete(f"/books/{book_id}").status_code == 204

    assert _stored(client) == []
    with Session(client.app.state.test_engine) as session:
        assert session.scalars(select(Job)).all() == []
