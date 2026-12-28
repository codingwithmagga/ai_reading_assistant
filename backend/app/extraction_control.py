"""Pause, resume, and cancel extraction jobs.

A running job is stopped cooperatively: the request is stored on the job and its worker
acts on it before the next block, so checkpoints and notes always stay consistent. Jobs
that no worker holds are changed directly. A job that hits the provider's usage limit goes
back to the queue and waits there until the limit resets.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.extraction_jobs import (
    CANCELLED_ERROR_CODE,
    ExtractionJobAlreadyActiveError,
    ExtractionJobBusyError,
    ExtractionJobNotFoundError,
)
from app.extraction_prompt import require_extraction_supported
from app.extraction_reset import discard_extraction_range
from app.models import Book, Job
from app.summaries import discard_summaries_from

# Without a reset time from the provider, a limited job tries again after this time.
_UNKNOWN_LIMIT_WAIT = timedelta(minutes=30)
# Keeps a reset time that is just over, or a wrong clock, from repeating requests at once.
_MINIMUM_LIMIT_WAIT = timedelta(minutes=1)

STOP_PAUSE = "pause"
STOP_CANCEL_KEEP = "cancel_keep"
STOP_CANCEL_DISCARD = "cancel_discard"


class ExtractionJobStateError(RuntimeError):
    """The requested action does not fit the job's state; carries a stable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def get_extraction_job(session: Session, book_id: str, job_id: str) -> Job:
    job = session.get(Job, job_id)
    if job is None or job.type != "extraction" or job.book_id != book_id:
        raise ExtractionJobNotFoundError("Extraktionsjob nicht gefunden.")
    return job


def _held_by_worker(job: Job) -> bool:
    lease = job.lease_expires_at
    if lease is not None and lease.tzinfo is None:
        lease = lease.replace(tzinfo=UTC)
    return job.status == "running" and lease is not None and lease > datetime.now(UTC)


def _request_stop(session: Session, job: Job, action: str) -> Job:
    claim = session.execute(
        update(Job)
        .where(Job.id == job.id, Job.status == "running")
        .values(stop_request=action)
        .execution_options(synchronize_session=False)
    )
    session.commit()
    if claim.rowcount != 1:
        raise ExtractionJobBusyError("Der Extraktionsjob hat sich inzwischen geändert.")
    session.refresh(job)
    return job


def _release(job: Job) -> None:
    job.lease_expires_at = None
    job.worker_id = None
    job.stop_request = None
    job.resume_at = None


def _park_book(session: Session, job: Job) -> None:
    book = session.get(Book, job.book_id)
    if book is not None and book.status == "extracting":
        book.status = "parsed"


def _require_book_extractable(session: Session, job: Job) -> None:
    book = session.get(Book, job.book_id)
    if book is not None:
        require_extraction_supported(book.kind, book.subject)


def pause_job(session: Session, job: Job) -> Job:
    if job.status == "pending" or (job.status == "running" and not _held_by_worker(job)):
        _release(job)
        job.status = "pending"
        job.paused = True
        _park_book(session, job)
        session.commit()
        session.refresh(job)
        return job
    if _held_by_worker(job):
        if job.stop_request == STOP_PAUSE:
            return job
        if job.stop_request is not None:
            raise ExtractionJobStateError(
                "extraction_job_cancelling", "Der Extraktionsjob wird gerade abgebrochen."
            )
        return _request_stop(session, job, STOP_PAUSE)
    raise ExtractionJobStateError(
        "extraction_job_not_pausable",
        "Nur wartende oder laufende Extraktionen lassen sich pausieren.",
    )


def resume_job(session: Session, job: Job) -> Job:
    """Make a paused or waiting job eligible for the queue again, or withdraw a pending pause."""
    _require_book_extractable(session, job)
    if job.status == "pending" and (job.paused or job.resume_at is not None):
        job.paused = False
        job.resume_at = None
        session.commit()
        session.refresh(job)
        return job
    if _held_by_worker(job) and job.stop_request == STOP_PAUSE:
        claim = session.execute(
            update(Job)
            .where(Job.id == job.id, Job.status == "running", Job.stop_request == STOP_PAUSE)
            .values(stop_request=None)
            .execution_options(synchronize_session=False)
        )
        session.commit()
        if claim.rowcount != 1:
            raise ExtractionJobBusyError("Der Extraktionsjob hat sich inzwischen geändert.")
        session.refresh(job)
        return job
    raise ExtractionJobStateError(
        "extraction_job_not_paused", "Die Extraktion ist nicht pausiert."
    )


def retry_skipped_blocks(session: Session, job: Job) -> Job:
    """Queue a finished job again so that it re-extracts only its skipped blocks and
    long blocks without facts, and repeats the book's skipped summary steps.

    The blocks are processed in reading order with the entities known before each block,
    and the job keeps its other checkpoints and notes. Summaries from the first retried
    block's chapter on are rebuilt, because they must include its new facts.
    """
    _require_book_extractable(session, job)
    if job.status != "completed":
        raise ExtractionJobStateError(
            "extraction_job_not_retryable",
            "Übersprungene Abschnitte lassen sich erst nach Abschluss der Extraktion wiederholen.",
        )
    if job.skipped_blocks + job.blocks_without_facts + job.skipped_summaries == 0:
        raise ExtractionJobStateError(
            "extraction_job_no_skipped_blocks",
            "Die Extraktion hat keine übersprungenen Abschnitte oder Zusammenfassungen.",
        )
    _require_no_active_job(session, job)
    _queue_again(session, job, retry_skipped=True)
    return job


def rewrite_summaries(session: Session, job: Job) -> Job:
    """Queue a finished job again so that it writes all summaries of the book anew.

    Notes and checkpoints stay, so no block is extracted again: the worker finds every
    chapter without a summary and repeats only that step.
    """
    _require_book_extractable(session, job)
    if job.status != "completed":
        raise ExtractionJobStateError(
            "extraction_job_not_finished",
            "Zusammenfassungen lassen sich erst nach Abschluss der Extraktion neu schreiben.",
        )
    _require_no_active_job(session, job)
    discard_summaries_from(session, job.book_id, 0)
    _queue_again(session, job, retry_skipped=False)
    return job


def _require_no_active_job(session: Session, job: Job) -> None:
    active_job = session.scalar(
        select(Job.id).where(
            Job.book_id == job.book_id,
            Job.type == "extraction",
            Job.status.in_(("pending", "running")),
        )
    )
    if active_job is not None:
        raise ExtractionJobAlreadyActiveError("Für dieses Buch läuft bereits ein Extraktionsjob.")


def _queue_again(session: Session, job: Job, *, retry_skipped: bool) -> None:
    job.status = "pending"
    job.retry_skipped = retry_skipped
    book = session.get(Book, job.book_id)
    if book is not None:
        book.status = "parsed"
    session.commit()
    session.refresh(job)


def cancel_job(session: Session, job: Job, *, keep_notes: bool) -> None:
    """Cancel a job; a running one ends after its current block."""
    if _held_by_worker(job):
        _request_stop(session, job, STOP_CANCEL_KEEP if keep_notes else STOP_CANCEL_DISCARD)
        return
    if job.status in {"pending", "running"}:
        _release(job)
        _end_cancelled(session, job, keep_notes=keep_notes)
        return
    raise ExtractionJobStateError(
        "extraction_job_not_cancellable",
        "Nur wartende, pausierte oder laufende Extraktionen lassen sich abbrechen.",
    )


def finish_stopped_job(session: Session, job_id: str, worker_id: str, action: str) -> Job | None:
    """Called by the worker that noticed a stop request. Returns None if the job was removed."""
    job = _require_held_job(session, job_id, worker_id)
    _release(job)
    if action == STOP_PAUSE:
        job.status = "pending"
        job.paused = True
        _park_book(session, job)
        session.commit()
        session.refresh(job)
        return job
    return _end_cancelled(session, job, keep_notes=action == STOP_CANCEL_KEEP)


def wait_for_usage_limit(
    session: Session, job_id: str, worker_id: str, resets_at: datetime | None
) -> Job | None:
    """Called by the worker whose request hit the provider's usage limit.

    The unfinished block is extracted again after the limit reset. A stop request that
    arrived meanwhile wins. Returns None if that removed the job.
    """
    job = _require_held_job(session, job_id, worker_id)
    if job.stop_request is not None:
        return finish_stopped_job(session, job_id, worker_id, job.stop_request)
    now = datetime.now(UTC)
    _release(job)
    job.status = "pending"
    job.resume_at = max(resets_at or now + _UNKNOWN_LIMIT_WAIT, now + _MINIMUM_LIMIT_WAIT)
    _park_book(session, job)
    session.commit()
    session.refresh(job)
    return job


def _require_held_job(session: Session, job_id: str, worker_id: str) -> Job:
    job = session.get(Job, job_id)
    if job is None or job.status != "running" or job.worker_id != worker_id:
        session.rollback()
        raise ExtractionJobBusyError("Ein anderer Worker besitzt die Lease dieses Extraktionsjobs.")
    return job


def _end_cancelled(session: Session, job: Job, *, keep_notes: bool) -> Job | None:
    """End a job that no worker holds. Returns None if the job was removed."""
    has_progress = job.last_completed_chapter_index is not None
    job.paused = False
    job.retry_skipped = False
    if not has_progress:
        # Nothing was extracted, so there is nothing to keep or discard.
        _park_book(session, job)
        session.delete(job)
        session.commit()
        return None

    job.status = "error"
    job.error_code = CANCELLED_ERROR_CODE
    job.error = "Extraktion abgebrochen."
    _park_book(session, job)
    session.commit()
    if keep_notes:
        session.refresh(job)
        return job

    discard_extraction_range(
        session,
        job.book_id,
        min_chapter_index=job.min_chapter_index,
        max_chapter_index=job.last_completed_chapter_index,
    )
    return None
