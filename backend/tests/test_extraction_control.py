from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extraction_control import (
    ExtractionJobStateError,
    cancel_job,
    pause_job,
    resume_job,
)
from app.extraction_jobs import (
    CANCELLED_ERROR_CODE,
    ExtractionJobPausedError,
    create_extraction_job,
    next_pending_extraction_job_id,
    recover_interrupted_extraction_jobs,
)
from app.models import Book, Entity, ExtractionCheckpoint, Fact, Job
from tests.test_extraction_jobs import FakeExtractor, _create_parsed_book, _run


class ControlledExtractor(FakeExtractor):
    """Runs an action while the given block is being processed, like a user clicking."""

    def __init__(self, on_call: dict[int, Callable[[], None]]) -> None:
        super().__init__()
        self.on_call = on_call

    def extract_with_usage(self, **kwargs: object):
        response = super().extract_with_usage(**kwargs)
        action = self.on_call.get(len(self.calls))
        if action is not None:
            action()
        return response


def _checkpoints(session: Session, job_id: str) -> int:
    return len(
        session.scalars(
            select(ExtractionCheckpoint).where(ExtractionCheckpoint.job_id == job_id)
        ).all()
    )


def test_cancelling_a_queued_job_removes_it_from_the_queue(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    job_id = job.id

    cancel_job(session, job, keep_notes=True)

    assert session.get(Job, job_id) is None
    assert next_pending_extraction_job_id(session, exclude=set()) is None
    assert book.status == "parsed"


def test_a_paused_queued_job_is_skipped_and_cannot_be_processed(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)

    pause_job(session, job)

    assert (job.status, job.paused) == ("pending", True)
    assert next_pending_extraction_job_id(session, exclude=set()) is None
    with pytest.raises(ExtractionJobPausedError):
        _run(session, job, FakeExtractor())

    resume_job(session, job)
    assert next_pending_extraction_job_id(session, exclude=set()) == job.id


def test_pausing_a_running_job_stops_after_the_current_block_and_resumes_from_checkpoints(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    extractor = ControlledExtractor({1: lambda: pause_job(session, session.get(Job, job.id))})

    paused = _run(session, job, extractor)

    assert len(extractor.calls) == 1
    assert (paused.status, paused.paused, paused.stop_request) == ("pending", True, None)
    assert (paused.lease_expires_at, paused.worker_id) == (None, None)
    assert book.status == "parsed"
    assert _checkpoints(session, job.id) == 1
    assert next_pending_extraction_job_id(session, exclude=set()) is None

    resume_job(session, paused)
    resumed = FakeExtractor()
    completed = _run(session, paused, resumed)

    assert completed.status == "completed"
    assert len(resumed.calls) == 2
    assert _checkpoints(session, job.id) == 3
    assert len(session.scalars(select(Entity).where(Entity.book_id == book.id)).all()) == 1


def test_a_pause_request_can_be_withdrawn_while_the_block_runs(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)

    def pause_then_resume() -> None:
        running = session.get(Job, job.id)
        pause_job(session, running)
        resume_job(session, running)

    extractor = ControlledExtractor({1: pause_then_resume})

    assert _run(session, job, extractor).status == "completed"
    assert len(extractor.calls) == 3


def test_cancelling_a_running_job_can_keep_the_notes_and_continue_later(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    extractor = ControlledExtractor(
        {1: lambda: cancel_job(session, session.get(Job, job.id), keep_notes=True)}
    )

    cancelled = _run(session, job, extractor)

    assert len(extractor.calls) == 1
    assert (cancelled.status, cancelled.error_code) == ("error", CANCELLED_ERROR_CODE)
    assert (cancelled.lease_expires_at, cancelled.worker_id, cancelled.stop_request) == (
        None,
        None,
        None,
    )
    assert book.status == "parsed"
    assert len(session.scalars(select(Entity).where(Entity.book_id == book.id)).all()) == 1

    restarted = create_extraction_job(session, book.id)
    assert restarted.id == job.id
    resumed = FakeExtractor()
    assert _run(session, restarted, resumed).status == "completed"
    assert len(resumed.calls) == 2


def test_cancelling_a_running_job_can_discard_the_notes(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    job_id = job.id
    extractor = ControlledExtractor(
        {1: lambda: cancel_job(session, session.get(Job, job_id), keep_notes=False)}
    )

    _run(session, job, extractor)

    assert len(extractor.calls) == 1
    assert session.get(Job, job_id) is None
    assert _checkpoints(session, job_id) == 0
    assert session.scalars(select(Entity).where(Entity.book_id == book.id)).first() is None
    assert session.scalars(select(Fact).where(Fact.book_id == book.id)).first() is None
    assert book.status == "parsed"


def test_cancel_during_the_last_block_stops_before_the_summary_step(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    extractor = ControlledExtractor(
        {3: lambda: cancel_job(session, session.get(Job, job.id), keep_notes=True)}
    )

    cancelled = _run(session, job, extractor)

    # All blocks are stored, but the last chapter's summary step is still open.
    assert (cancelled.status, cancelled.error_code) == ("error", CANCELLED_ERROR_CODE)
    assert _checkpoints(session, job.id) == 3
    continued = _run(session, create_extraction_job(session, book.id), FakeExtractor())
    assert (continued.id, continued.status, continued.stop_request) == (
        job.id, "completed", None
    )


def test_actions_are_refused_for_finished_jobs(session: Session) -> None:
    book = _create_parsed_book(session)
    job = _run(session, create_extraction_job(session, book.id), FakeExtractor())
    assert job.status == "completed"

    for action in (
        lambda: pause_job(session, job),
        lambda: resume_job(session, job),
        lambda: cancel_job(session, job, keep_notes=True),
    ):
        with pytest.raises(ExtractionJobStateError):
            action()


def test_cancelling_after_a_pause_discards_the_partial_notes(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    job_id = job.id
    paused = _run(
        session, job, ControlledExtractor({1: lambda: pause_job(session, session.get(Job, job_id))})
    )

    cancel_job(session, paused, keep_notes=False)

    assert session.get(Job, job_id) is None
    assert session.scalars(select(Entity).where(Entity.book_id == book.id)).first() is None


def test_a_paused_job_survives_a_restart_as_paused(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    pause_job(session, job)

    assert recover_interrupted_extraction_jobs(session) == []
    session.refresh(job)

    assert (job.status, job.paused) == ("pending", True)


def test_restart_honors_a_pause_requested_when_the_worker_died(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    job.status = "running"
    job.worker_id = "crashed"
    job.stop_request = "pause"
    job.lease_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    book.status = "extracting"
    session.commit()

    assert recover_interrupted_extraction_jobs(session) == []

    session.refresh(job)
    assert (job.status, job.paused, job.stop_request) == ("pending", True, None)
    assert book.status == "parsed"


def test_starting_the_same_range_resumes_a_paused_job(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    pause_job(session, job)

    again = create_extraction_job(session, book.id)

    assert again.id == job.id
    assert again.paused is False
    assert isinstance(session.get(Book, book.id), Book)
