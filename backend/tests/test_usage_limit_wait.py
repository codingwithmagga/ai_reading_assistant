"""A job that hits the provider's usage limit waits in the queue and continues by itself."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import main
from app.extraction_control import cancel_job, pause_job, resume_job
from app.extraction_jobs import create_extraction_job, next_pending_extraction_job_id
from app.models import Job
from app.provider_errors import UsageLimitError
from tests.summary_fakes import RecordingSummarizer
from tests.test_backup_api import upload
from tests.test_extraction_control import ControlledExtractor, _checkpoints
from tests.test_extraction_jobs import FakeExtractor, _create_parsed_book, _run
from tests.test_rolling_summaries import _book_answers
from tests.test_rolling_summaries import _run as run_with_summaries


def _limit(resets_at: datetime | None):
    def raise_limit() -> None:
        raise UsageLimitError("limit", resets_at=resets_at)

    return raise_limit


def _utc(value: datetime | None) -> datetime:
    assert value is not None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _next(session: Session) -> str | None:
    return next_pending_extraction_job_id(session, exclude=set())


def _limited_job(session: Session, resets_at: datetime | None) -> Job:
    """A job whose second block hits the limit."""
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)
    return _run(session, job, ControlledExtractor({2: _limit(resets_at)}))


def test_limited_job_waits_and_continues_with_the_unfinished_block(session: Session) -> None:
    resets_at = datetime.now(UTC) + timedelta(hours=3)

    job = _limited_job(session, resets_at)

    assert (job.status, job.paused, job.error_code) == ("pending", False, None)
    assert (job.lease_expires_at, job.worker_id) == (None, None)
    assert _utc(job.resume_at) == resets_at
    assert job.book.status == "parsed"
    assert _checkpoints(session, job.id) == 1
    assert _next(session) is None

    job.resume_at = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()
    assert _next(session) == job.id
    extractor = FakeExtractor()
    completed = _run(session, job, extractor)

    assert (completed.status, completed.resume_at) == ("completed", None)
    assert len(extractor.calls) == 2


@pytest.mark.parametrize(
    ("resets_in", "expected"),
    [(None, timedelta(minutes=30)), (timedelta(hours=-1), timedelta(minutes=1))],
)
def test_unknown_or_past_reset_still_waits_a_while(
    session: Session, resets_in: timedelta | None, expected: timedelta
) -> None:
    before = datetime.now(UTC)

    job = _limited_job(session, None if resets_in is None else before + resets_in)

    assert before + expected <= _utc(job.resume_at) <= datetime.now(UTC) + expected


def test_waiting_job_can_be_resumed_paused_or_cancelled(session: Session) -> None:
    job = _limited_job(session, datetime.now(UTC) + timedelta(hours=3))

    resume_job(session, job)
    assert (job.resume_at, _next(session)) == (None, job.id)

    job.resume_at = datetime.now(UTC) + timedelta(hours=3)
    pause_job(session, job)
    assert (job.paused, job.resume_at) == (True, None)

    cancel_job(session, job, keep_notes=True)
    assert (job.status, job.resume_at) == ("error", None)


def test_stop_request_wins_over_waiting(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)

    def pause_and_hit_limit() -> None:
        pause_job(session, session.get(Job, job.id))
        _limit(datetime.now(UTC) + timedelta(hours=3))()

    stopped = _run(session, job, ControlledExtractor({1: pause_and_hit_limit}))

    assert (stopped.paused, stopped.resume_at) == (True, None)


def test_limit_during_the_summary_repeats_only_the_summary(session: Session) -> None:
    book = _create_parsed_book(session)
    job = create_extraction_job(session, book.id)

    waiting = run_with_summaries(
        session,
        job,
        _book_answers(),
        RecordingSummarizer({1: UsageLimitError("limit")}),
    )

    assert waiting.status == "pending"
    assert waiting.resume_at is not None
    extracted = _checkpoints(session, job.id)
    assert extracted == 2

    completed = run_with_summaries(
        session, job, _book_answers()[extracted:], RecordingSummarizer()
    )
    assert completed.status == "completed"


def test_api_reports_when_a_waiting_job_continues(client: TestClient) -> None:
    book_id = upload(client)
    resume_at = datetime(2999, 1, 1, 12, tzinfo=UTC)
    with Session(client.app.state.test_engine) as session:
        job = create_extraction_job(session, book_id)
        job.resume_at = resume_at
        session.commit()

    jobs = client.get(f"/books/{book_id}/jobs").json()

    (extraction,) = [job for job in jobs if job["type"] == "extraction"]
    assert datetime.fromisoformat(extraction["resume_at"]) == resume_at


def test_queue_is_checked_regularly_even_after_a_database_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runs: list[object] = []

    def run_queue(bind: object) -> None:
        runs.append(bind)
        if len(runs) == 1:
            raise OperationalError("select", {}, Exception("locked"))

    monkeypatch.setattr(main, "run_extraction_queue_background", run_queue)
    monkeypatch.setattr(main, "_WAITING_JOBS_CHECK_SECONDS", 0.01)

    async def check_for_a_while() -> None:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(main._continue_waiting_jobs(None), timeout=0.5)

    asyncio.run(check_for_a_while())

    assert len(runs) > 1
