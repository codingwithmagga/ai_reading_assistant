import logging
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import floor
from typing import Protocol
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.entity_resolution import known_entities_at_position, persist_block_extraction
from app.extraction_prompt import (
    ExtractedFact,
    SecondPassContext,
    UnsupportedBookKindError,
    require_extraction_supported,
)
from app.extraction_schemas import (
    ChapterExtraction,
    ChapterParagraph,
    KnownEntity,
)
from app.extraction_yield import ExtractionYield
from app.lookup import list_entities_at_position, shown_name
from app.models import (
    BLOCK_WITHOUT_FACTS,
    Book,
    Chapter,
    Entity,
    ExtractionCheckpoint,
    Fact,
    Job,
    Paragraph,
)
from app.note_images import image_references
from app.openai_extractor import (
    ExtractionConfigurationError,
    ExtractionResponse,
    InvalidExtractionOutputError,
    OpenAIChapterExtractor,
    received_items,
)
from app.provider_errors import UsageLimitError
from app.schemas import BookKind, BookSubject
from app.summaries import (
    discard_skipped_summaries,
    discard_summaries_from,
    fully_extracted_chapter_indexes,
    pending_summary_chapters,
    summarize_chapter,
)
from app.summarizer import ChapterSummarizer, OpenAIChapterSummarizer

logger = logging.getLogger(__name__)

# Stored for a skipped block: it carries no notes.
_EMPTY_EXTRACTION = ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[])


class ExtractionJobAlreadyActiveError(RuntimeError):
    pass


class ExtractionJobBusyError(RuntimeError):
    pass


class ExtractionJobNotFoundError(LookupError):
    pass


class ExtractionBookNotReadyError(ValueError):
    pass


class ChaptersAlreadyExtractedError(ValueError):
    """The chosen range holds chapters that another job has extracted completely."""


class ExtractionJobPausedError(RuntimeError):
    pass


class ExtractionStopped(Exception):
    """Raised between blocks when a pause or cancel was requested for the running job."""

    def __init__(self, action: str) -> None:
        super().__init__(action)
        self.action = action


# Error code of a job that was cancelled with its notes kept; the UI shows it as cancelled.
CANCELLED_ERROR_CODE = "ExtractionCancelled"

# Keeps the text before a block small next to the block when its paragraphs are long.
_MAX_PRECEDING_CHARACTERS = 2_000


class ChapterExtractor(Protocol):
    def extract_with_usage(
        self,
        *,
        kind: BookKind,
        subject: BookSubject | None,
        chapter_title: str | None,
        paragraphs: list[ChapterParagraph],
        known_entities: list[KnownEntity],
        second_pass: SecondPassContext | None = None,
        preceding_paragraphs: Sequence[str] = (),
        author: str | None = None,
    ) -> ExtractionResponse: ...


# Worker ids of the extraction workers that are running in this process. The backend
# runs as a single process, so a running job whose worker is not listed here was left
# behind by an earlier process (for example a recreated container), even while its
# lease has not expired yet.
_live_worker_ids: set[str] = set()
_live_worker_ids_lock = threading.Lock()


@contextmanager
def _live_worker(worker_id: str) -> Iterator[None]:
    with _live_worker_ids_lock:
        _live_worker_ids.add(worker_id)
    try:
        yield
    finally:
        with _live_worker_ids_lock:
            _live_worker_ids.discard(worker_id)


def _is_held_by_live_worker(job: Job, now: datetime) -> bool:
    lease_expires_at = _as_utc(job.lease_expires_at)
    if lease_expires_at is None or lease_expires_at <= now:
        return False
    with _live_worker_ids_lock:
        return job.worker_id in _live_worker_ids


def recover_interrupted_extraction_jobs(session: Session) -> list[Job]:
    """Requeue running jobs whose worker is gone and return the runnable queue.

    A worker is gone when its lease expired or when it does not run in this
    process; a job held by a live worker of this process stays protected.
    """
    now = datetime.now(UTC)
    running_jobs = session.scalars(
        select(Job).where(Job.type == "extraction", Job.status == "running")
    )
    stale_jobs = [job for job in running_jobs if not _is_held_by_live_worker(job, now)]
    for job in stale_jobs:
        job.status = "pending"
        job.lease_expires_at = None
        job.worker_id = None
        job.error = None
        job.error_code = None
        # A stop that was requested when the worker died is honored as a pause; a
        # cancel request is not guessed at, the user can cancel again.
        job.paused = job.stop_request is not None
        job.stop_request = None
        book = session.get(Book, job.book_id)
        if book is not None:
            book.status = "parsed"

    session.commit()
    return list(
        session.scalars(
            select(Job)
            .where(Job.type == "extraction", Job.status == "pending", Job.paused.is_(False))
            .order_by(Job.created_at, Job.id)
        )
    )


def next_pending_extraction_job_id(session: Session, *, exclude: set[str]) -> str | None:
    """Return the oldest pending extraction job, or None while another job holds a live lease."""
    live_job = session.scalar(
        select(Job.id).where(
            Job.type == "extraction",
            Job.status == "running",
            Job.lease_expires_at > datetime.now(UTC),
        )
    )
    if live_job is not None:
        return None
    return session.scalar(
        select(Job.id)
        .where(
            Job.type == "extraction",
            Job.status == "pending",
            Job.paused.is_(False),
            or_(Job.resume_at.is_(None), Job.resume_at <= datetime.now(UTC)),
            Job.id.not_in(exclude),
        )
        .order_by(Job.created_at, Job.id)
        .limit(1)
    )


def create_extraction_job(
    session: Session,
    book_id: str,
    *,
    min_chapter_index: int = 0,
    max_chapter_index: int | None = None,
) -> Job:
    book = session.get(Book, book_id)
    if book is None:
        raise ExtractionBookNotReadyError("Buch nicht gefunden.")
    require_extraction_supported(book.kind, book.subject)
    chapters = list(
        session.scalars(
            select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.index, Chapter.id)
        )
    )
    if not chapters:
        raise ExtractionBookNotReadyError("Das Buch enthält keine verarbeiteten Kapitel.")
    if min_chapter_index not in {chapter.index for chapter in chapters} or (
        max_chapter_index is not None and min_chapter_index > max_chapter_index
    ):
        raise ExtractionBookNotReadyError("Der ausgewählte Kapitelbereich ist ungültig.")
    if max_chapter_index is not None and max_chapter_index not in {
        chapter.index for chapter in chapters
    }:
        raise ExtractionBookNotReadyError("Das ausgewählte Kapitel gehört nicht zu diesem Buch.")

    active_job = session.scalar(
        select(Job).where(
            Job.book_id == book_id,
            Job.type == "extraction",
            Job.status.in_(("pending", "running")),
        )
    )
    if active_job is not None:
        if active_job.status == "pending":
            if (
                active_job.min_chapter_index != min_chapter_index
                or active_job.max_chapter_index != max_chapter_index
            ):
                raise ExtractionJobAlreadyActiveError(
                    "Für dieses Buch ist bereits ein anderer Extraktionsjob vorgemerkt."
                )
            if active_job.paused:
                active_job.paused = False
                session.commit()
                session.refresh(active_job)
            return active_job
        if active_job.status == "running":
            if active_job.min_chapter_index != min_chapter_index:
                raise ExtractionJobAlreadyActiveError(
                    "Der Start eines laufenden Extraktionsjobs kann nicht geändert werden."
                )
            lease_expires_at = _as_utc(active_job.lease_expires_at)
            if lease_expires_at is not None and lease_expires_at > datetime.now(UTC):
                raise ExtractionJobAlreadyActiveError(
                    "Für dieses Buch läuft bereits ein Extraktionsjob."
                )
            if not _is_expanded_limit(active_job.max_chapter_index, max_chapter_index):
                raise ExtractionBookNotReadyError(
                    "Der Extraktionsumfang kann bei einer Wiederaufnahme nicht verkleinert werden."
                )
            _refuse_extracted_chapters(
                session, chapters, min_chapter_index, max_chapter_index, continued_job=active_job
            )
            active_job.max_chapter_index = max_chapter_index
            active_job.status = "pending"
            active_job.lease_expires_at = None
            active_job.worker_id = None
            active_job.error = None
            active_job.error_code = None
            book.status = "parsed"
            session.commit()
            session.refresh(active_job)
            return active_job

    if book.status not in {"parsed", "error", "ready"}:
        raise ExtractionBookNotReadyError("Das Buch ist nicht für eine Extraktion bereit.")

    latest_job = session.scalar(
        select(Job)
        .where(Job.book_id == book_id, Job.type == "extraction")
        .order_by(Job.created_at.desc(), Job.id.desc())
    )
    if (
        latest_job is not None
        and latest_job.status == "error"
        and latest_job.error_code == CANCELLED_ERROR_CODE
        and latest_job.min_chapter_index == min_chapter_index
        and _is_expanded_limit(latest_job.max_chapter_index, max_chapter_index)
    ):
        # A cancelled job whose notes were kept continues from its checkpoints.
        _refuse_extracted_chapters(
            session, chapters, min_chapter_index, max_chapter_index, continued_job=latest_job
        )
        latest_job.max_chapter_index = max_chapter_index
        latest_job.status = "pending"
        latest_job.error = None
        latest_job.error_code = None
        book.status = "parsed"
        session.commit()
        session.refresh(latest_job)
        return latest_job

    failed_job = latest_job if latest_job is not None and latest_job.status == "error" else None
    if book.status == "error" and failed_job is None:
        raise ExtractionBookNotReadyError("Das Buch ist nicht für eine Extraktion bereit.")
    # A failed run leaves the book "parsed", so the failed job itself decides on a restart.
    if (
        failed_job is not None
        and failed_job.min_chapter_index == min_chapter_index
        and _is_expanded_limit(failed_job.max_chapter_index, max_chapter_index)
    ):
        _refuse_extracted_chapters(
            session, chapters, min_chapter_index, max_chapter_index, continued_job=failed_job
        )
        failed_job.max_chapter_index = max_chapter_index
        failed_job.status = "pending"
        failed_job.error = None
        failed_job.error_code = None
        book.status = "parsed"
        session.commit()
        session.refresh(failed_job)
        return failed_job
    if book.status == "error":
        book.status = "parsed"

    if (
        latest_job is not None and latest_job.status == "completed"
        and latest_job.min_chapter_index == min_chapter_index
        and _is_expanded_limit(latest_job.max_chapter_index, max_chapter_index)
    ):
        _refuse_extracted_chapters(
            session, chapters, min_chapter_index, max_chapter_index, continued_job=latest_job
        )
        latest_job.max_chapter_index = max_chapter_index
        latest_job.status = "pending"
        latest_job.progress = 0
        latest_job.error = None
        latest_job.error_code = None
        session.commit()
        session.refresh(latest_job)
        return latest_job

    _refuse_extracted_chapters(session, chapters, min_chapter_index, max_chapter_index)
    if book.status == "ready":
        book.status = "parsed"
    job = Job(
        book_id=book_id,
        type="extraction",
        status="pending",
        progress=0,
        min_chapter_index=min_chapter_index,
        max_chapter_index=max_chapter_index,
    )
    session.add(job)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        active_job = session.scalar(
            select(Job.id).where(
                Job.book_id == book_id,
                Job.type == "extraction",
                Job.status.in_(("pending", "running")),
            )
        )
        if active_job is None:
            raise
        raise ExtractionJobAlreadyActiveError(
            "Für dieses Buch läuft bereits ein Extraktionsjob."
        ) from error
    session.refresh(job)
    return job


def _refuse_extracted_chapters(
    session: Session,
    chapters: Sequence[Chapter],
    min_chapter_index: int,
    max_chapter_index: int | None,
    *,
    continued_job: Job | None = None,
) -> None:
    """Refuse a range that would extract a chapter again and store its notes twice.

    The chapters a continued job extracted itself are fine: it skips them by checkpoint.
    """
    extracted = fully_extracted_chapter_indexes(session, chapters[0].book_id, None)
    if continued_job is not None:
        extracted -= set(
            session.scalars(
                select(ExtractionCheckpoint.chapter_index).where(
                    ExtractionCheckpoint.job_id == continued_job.id
                )
            )
        )
    repeated = [
        chapter.title or f"Kapitel {chapter.index + 1}"
        for chapter in chapters
        if chapter.index in extracted
        and chapter.index >= min_chapter_index
        and (max_chapter_index is None or chapter.index <= max_chapter_index)
    ]
    if repeated:
        raise ChaptersAlreadyExtractedError(
            f"Diese Kapitel haben schon Notizen: {', '.join(repeated)}."
        )


def process_extraction_job(
    session: Session,
    job_id: str,
    *,
    extractor: ChapterExtractor | None = None,
    summarizer: ChapterSummarizer | None = None,
    settings: Settings | None = None,
) -> Job:
    job = session.get(Job, job_id)
    if job is None or job.type != "extraction":
        raise ExtractionJobNotFoundError("Extraktionsjob nicht gefunden.")
    if job.status == "completed":
        return job
    if job.paused:
        raise ExtractionJobPausedError("Der Extraktionsjob ist pausiert.")

    now = datetime.now(UTC)
    lease_expires_at = _as_utc(job.lease_expires_at)
    if job.status == "running" and lease_expires_at is not None and lease_expires_at > now:
        raise ExtractionJobBusyError("Der Extraktionsjob wird bereits verarbeitet.")
    if job.status not in {"pending", "error", "running"}:
        raise ValueError(f"Ungültiger Jobstatus für die Wiederaufnahme: {job.status}.")

    book = session.get(Book, job.book_id)
    if book is None:
        raise ExtractionBookNotReadyError("Das Buch dieses Jobs existiert nicht mehr.")

    effective_settings = settings or get_settings()
    worker = extractor or OpenAIChapterExtractor(effective_settings)
    summary_worker = summarizer or OpenAIChapterSummarizer(effective_settings)
    chapters = list(
        session.scalars(
            select(Chapter).where(Chapter.book_id == book.id).order_by(Chapter.index, Chapter.id)
        )
    )
    if not chapters:
        raise ExtractionBookNotReadyError("Das Buch enthält keine verarbeiteten Kapitel.")
    last_chapter_index = chapters[-1].index
    chapters = [chapter for chapter in chapters if chapter.index >= job.min_chapter_index]
    if not chapters or chapters[0].index != job.min_chapter_index:
        raise ExtractionBookNotReadyError("Das ausgewählte Startkapitel gehört nicht zum Buch.")
    if job.max_chapter_index is not None:
        chapters = [chapter for chapter in chapters if chapter.index <= job.max_chapter_index]
        if not chapters or chapters[-1].index != job.max_chapter_index:
            raise ExtractionBookNotReadyError(
                "Das ausgewählte Kapitel gehört nicht zu diesem Buch."
            )

    lease_expires_at = now + timedelta(seconds=_lease_seconds(effective_settings))
    worker_id = str(uuid4())
    # Registered before the claim, so recovery never mistakes this worker for a dead one.
    with _live_worker(worker_id):
        claim = session.execute(
            update(Job)
            .where(
                Job.id == job.id,
                Job.status.in_(("pending", "error", "running")),
                Job.paused.is_(False),
                or_(
                    Job.status != "running",
                    Job.lease_expires_at.is_(None),
                    Job.lease_expires_at <= now,
                ),
            )
            .values(
                status="running",
                error=None,
                error_code=None,
                stop_request=None,
                resume_at=None,
                lease_expires_at=lease_expires_at,
                worker_id=worker_id,
            )
            .execution_options(synchronize_session=False)
        )
        if claim.rowcount != 1:
            session.rollback()
            raise ExtractionJobBusyError("Der Extraktionsjob wird bereits verarbeitet.")
        session.refresh(job)
        book.status = "extracting"
        session.commit()

        try:
            _process_chapters(
                session,
                job,
                book,
                chapters,
                worker,
                summary_worker,
                effective_settings,
                worker_id,
            )
            completed_claim = session.execute(
                update(Job)
                .where(
                    Job.id == job.id,
                    Job.status == "running",
                    Job.worker_id == worker_id,
                    or_(
                        Job.lease_expires_at.is_(None),
                        Job.lease_expires_at > datetime.now(UTC),
                    ),
                )
                .values(
                    status="completed",
                    progress=100,
                    stop_request=None,
                    retry_skipped=False,
                    lease_expires_at=None,
                    worker_id=None,
                )
                .execution_options(synchronize_session=False)
            )
            if completed_claim.rowcount != 1:
                session.rollback()
                raise ExtractionJobBusyError(
                    "Ein anderer Worker besitzt die Lease dieses Extraktionsjobs."
                )
            job.status = "completed"
            job.progress = 100
            job.retry_skipped = False
            job.lease_expires_at = None
            job.worker_id = None
            book.status = (
                "ready"
                if job.min_chapter_index == 0 and (
                    job.max_chapter_index is None or job.max_chapter_index >= last_chapter_index
                )
                else "parsed"
            )
            session.commit()
        except ExtractionStopped as stop:
            # Imported here because the control module builds on this one.
            from app.extraction_control import finish_stopped_job

            session.rollback()
            return finish_stopped_job(session, job_id, worker_id, stop.action)
        except UsageLimitError as limit:
            from app.extraction_control import wait_for_usage_limit

            session.rollback()
            logger.warning("Extraction waits for the provider's usage limit: job_id=%s", job_id)
            return wait_for_usage_limit(session, job_id, worker_id, limit.resets_at)
        except Exception as error:
            if isinstance(error, ExtractionJobBusyError):
                session.rollback()
                raise
            session.rollback()
            job = session.get(Job, job_id)
            book = session.get(Book, job.book_id) if job is not None else None
            if job is not None:
                if isinstance(error, InvalidExtractionOutputError):
                    job.input_tokens += error.input_tokens
                    job.output_tokens += error.output_tokens
                error_claim = session.execute(
                    update(Job)
                    .where(
                        Job.id == job.id,
                        Job.status == "running",
                        Job.worker_id == worker_id,
                    )
                    .values(
                        status="error",
                        error_code=type(error).__name__[:100],
                        error=_safe_error_message(error),
                        lease_expires_at=None,
                        worker_id=None,
                        input_tokens=job.input_tokens,
                        output_tokens=job.output_tokens,
                    )
                    .execution_options(synchronize_session=False)
                )
                if error_claim.rowcount != 1:
                    session.rollback()
                    raise ExtractionJobBusyError(
                        "Ein anderer Worker besitzt die Lease dieses Extraktionsjobs."
                    ) from error
                job.status = "error"
                job.error_code = type(error).__name__[:100]
                job.error = _safe_error_message(error)
                job.lease_expires_at = None
                job.worker_id = None
                if book is not None:
                    book.status = "parsed"
                session.commit()
            raise

        session.refresh(job)
        return job


def _process_chapters(
    session: Session,
    job: Job,
    book: Book,
    chapters: Sequence[Chapter],
    extractor: ChapterExtractor,
    summarizer: ChapterSummarizer,
    settings: Settings,
    worker_id: str,
) -> None:
    # A book of this kind can only reach the worker through a restored backup.
    require_extraction_supported(book.kind, book.subject)
    paragraph_map = {
        chapter.id: list(
            session.scalars(
                select(Paragraph)
                .where(Paragraph.book_id == book.id, Paragraph.chapter_id == chapter.id)
                .order_by(Paragraph.position, Paragraph.id)
            )
        )
        for chapter in chapters
    }
    if any(not paragraphs for paragraphs in paragraph_map.values()):
        raise ExtractionBookNotReadyError("Jedes Kapitel muss mindestens einen Absatz enthalten.")

    chapter_blocks = {
        chapter.id: _make_blocks(paragraph_map[chapter.id], settings) for chapter in chapters
    }
    total_blocks = sum(len(blocks) for blocks in chapter_blocks.values())
    existing_checkpoints = list(
        session.scalars(
            select(ExtractionCheckpoint)
            .where(ExtractionCheckpoint.job_id == job.id)
            .order_by(
                ExtractionCheckpoint.chapter_index,
                ExtractionCheckpoint.block_index,
            )
        )
    )
    checkpoint_map = {
        (checkpoint.chapter_index, checkpoint.block_index): checkpoint
        for checkpoint in existing_checkpoints
    }
    if len(checkpoint_map) != len(existing_checkpoints):
        raise ValueError("Der Job enthält doppelte Checkpoint-Referenzen.")
    expected_checkpoint_keys = {
        (chapter.index, block_index)
        for chapter in chapters
        for block_index in range(len(chapter_blocks[chapter.id]))
    }
    if not set(checkpoint_map) <= expected_checkpoint_keys:
        raise ValueError("Der Job enthält Checkpoints außerhalb der Kapitelblöcke.")

    retried_checkpoints: list[ExtractionCheckpoint] = []
    if job.retry_skipped:
        retried_checkpoints = _checkpoints_to_retry(session, job, existing_checkpoints)
        _prepare_summary_retry(session, book, chapters, retried_checkpoints)
        _renew_lease(session, job, worker_id, settings)
        session.commit()

    completed_blocks = 0
    for chapter in chapters:
        for block_index, block in enumerate(chapter_blocks[chapter.id]):
            checkpoint_key = (chapter.index, block_index)
            checkpoint = checkpoint_map.get(checkpoint_key)

            if checkpoint is not None and (
                checkpoint.first_paragraph_position != block[0].position
                or checkpoint.paragraph_count != len(block)
            ):
                raise ValueError("Ein Checkpoint passt nicht mehr zu den Buchabsätzen.")
            retrying = checkpoint in retried_checkpoints
            if checkpoint is not None and not retrying:
                completed_blocks += 1
                ChapterExtraction.model_validate_json(checkpoint.result_json)
                continue

            stop_request = session.scalar(select(Job.stop_request).where(Job.id == job.id))
            if stop_request is not None:
                raise ExtractionStopped(stop_request)
            if checkpoint is None and any(key > checkpoint_key for key in checkpoint_map):
                raise ValueError("Ein späterer Checkpoint liegt vor einem fehlenden Kapitelblock.")

            _renew_lease(session, job, worker_id, settings)
            session.commit()
            known_entities = known_entities_at_position(
                session,
                book.id,
                block[0].position - 1,
                block_text=" ".join(paragraph.text for paragraph in block),
                entity_limit=settings.extraction_context_entity_limit,
                main_entity_limit=settings.extraction_context_main_entity_limit,
            )
            preceding_paragraphs = _preceding_paragraphs(
                paragraph_map[chapter.id], block, settings
            )
            model_paragraphs = _model_paragraphs(block)
            try:
                response = (
                    extractor.extract_with_usage(
                        kind=BookKind(book.kind),
                        subject=BookSubject(book.subject) if book.subject else None,
                        author=book.author,
                        chapter_title=chapter.title,
                        paragraphs=model_paragraphs,
                        known_entities=known_entities,
                        preceding_paragraphs=preceding_paragraphs,
                    )
                    if any(paragraph.text for paragraph in model_paragraphs)
                    else ExtractionResponse(_EMPTY_EXTRACTION, input_tokens=0, output_tokens=0)
                )
            except InvalidExtractionOutputError as error:
                # The answer stays unusable; the block yields no notes and the job goes on.
                # Chapter and block numbers are safe to log, the book text is not.
                logger.warning(
                    "Extraction block skipped: chapter=%s block=%s",
                    chapter.index,
                    block_index,
                )
                skipped = True
                extraction = _EMPTY_EXTRACTION
                dropped_items = 0
                item_yield: ExtractionYield | None = None
                input_tokens, output_tokens = error.input_tokens, error.output_tokens
                second_yield: ExtractionYield | None = None
                second_skipped = False
            else:
                skipped = False
                extraction = response.extraction
                item_yield = response.item_yield or received_items(extraction)
                dropped_items = persist_block_extraction(
                    session,
                    book=book,
                    chapter=chapter,
                    paragraphs=block,
                    extraction=extraction,
                    known_entities=known_entities,
                    item_yield=item_yield,
                )
                input_tokens, output_tokens = response.input_tokens, response.output_tokens
                second_yield = None
                second_skipped = False
                if settings.extraction_second_pass:
                    _renew_lease(session, job, worker_id, settings)
                    second = _extract_second_pass(
                        session,
                        extractor,
                        book,
                        chapter,
                        block,
                        settings,
                        preceding_paragraphs,
                    )
                    second_yield, second_skipped = second.item_yield, second.skipped
                    dropped_items += second.dropped_items
                    input_tokens += second.input_tokens
                    output_tokens += second.output_tokens
                    if second_skipped:
                        logger.warning(
                            "Second extraction pass skipped: chapter=%s block=%s",
                            chapter.index,
                            block_index,
                        )

            if checkpoint is None:
                checkpoint = ExtractionCheckpoint(
                    job_id=job.id,
                    chapter_index=chapter.index,
                    block_index=block_index,
                    first_paragraph_position=block[0].position,
                    paragraph_count=len(block),
                    result_json=extraction.model_dump_json(),
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    skipped=skipped,
                    dropped_items=dropped_items,
                    item_yield_json=_item_yield_json(item_yield),
                    second_pass_item_yield_json=_item_yield_json(second_yield),
                    second_pass_skipped=second_skipped,
                )
                session.add(checkpoint)
                job.last_completed_chapter_index = chapter.index
                job.last_completed_block_index = block_index
                completed_blocks += 1
                job.progress = floor(completed_blocks * 100 / total_blocks)
            else:
                checkpoint.result_json = extraction.model_dump_json()
                checkpoint.input_tokens += input_tokens
                checkpoint.output_tokens += output_tokens
                checkpoint.skipped = skipped
                checkpoint.dropped_items = dropped_items
                checkpoint.item_yield_json = _item_yield_json(item_yield)
                checkpoint.second_pass_item_yield_json = _item_yield_json(second_yield)
                checkpoint.second_pass_skipped = second_skipped
            job.input_tokens += input_tokens
            job.output_tokens += output_tokens
            checkpoint_claim = session.execute(
                update(Job)
                .where(*_lease_held(job, worker_id))
                .values(
                    progress=job.progress,
                    last_completed_chapter_index=job.last_completed_chapter_index,
                    last_completed_block_index=job.last_completed_block_index,
                    input_tokens=job.input_tokens,
                    output_tokens=job.output_tokens,
                    lease_expires_at=datetime.now(UTC)
                    + timedelta(seconds=_lease_seconds(settings)),
                )
                .execution_options(synchronize_session=False)
            )
            if checkpoint_claim.rowcount != 1:
                session.rollback()
                raise ExtractionJobBusyError(
                    "Ein anderer Worker besitzt die Lease dieses Extraktionsjobs."
                )
            session.commit()
        _summarize_pending_chapters(session, job, book, summarizer, settings, worker_id, chapter)
    # Chapters after this job's range were extracted earlier, but their summaries may have
    # been discarded because they build on chapters this job extracted again.
    _summarize_pending_chapters(session, job, book, summarizer, settings, worker_id, None)


@dataclass(frozen=True)
class _SecondPass:
    item_yield: ExtractionYield | None
    skipped: bool
    dropped_items: int
    input_tokens: int
    output_tokens: int


def _extract_second_pass(
    session: Session,
    extractor: ChapterExtractor,
    book: Book,
    chapter: Chapter,
    block: list[Paragraph],
    settings: Settings,
    preceding_paragraphs: Sequence[str],
) -> _SecondPass:
    """Ask for the important facts of the paragraphs the first pass left without one (#196).

    Only facts of these paragraphs are stored: asked for anything missing, the model mostly
    rewords facts it was told are stored. A block without such a paragraph needs no request.

    It runs in the first pass's transaction, so a block is stored with both passes or,
    after an interruption, extracted again from the start.
    """
    session.flush()
    stored_rows = session.execute(
        select(Fact.entity_id, Entity.canonical_name, Fact.text, Fact.position)
        .join(Entity, Entity.id == Fact.entity_id)
        .where(
            Fact.chapter_id == chapter.id,
            Fact.position.between(block[0].position, block[-1].position),
        )
        .order_by(Fact.position, Fact.id)
    ).all()
    covered_positions = {row.position for row in stored_rows}
    uncovered_positions = {
        paragraph.position
        for paragraph in block
        if paragraph.text and paragraph.position not in covered_positions
    }
    if not uncovered_positions:
        return _SecondPass(ExtractionYield(), False, 0, 0, 0)

    block_text = " ".join(paragraph.text for paragraph in block)
    # The first pass's entities count as known; the block is the model's input anyway.
    known_entities = known_entities_at_position(
        session,
        book.id,
        block[-1].position,
        block_text=block_text,
        entity_limit=settings.extraction_context_entity_limit,
        main_entity_limit=settings.extraction_context_main_entity_limit,
        names_from=block[0].position - 1,
    )
    names = {
        entity.id: shown_name(entity, aliases)
        for entity, aliases in list_entities_at_position(
            session, book_id=book.id, position=block[0].position - 1
        )
    }
    paragraphs = _model_paragraphs(block)
    second_pass = SecondPassContext(
        already_extracted_facts=[
            ExtractedFact(
                entity_name=names.get(row.entity_id, row.canonical_name), text=row.text
            )
            for row in stored_rows
        ],
        uncovered_references=frozenset(
            _reference(index)
            for index, paragraph in enumerate(block)
            if paragraph.position in uncovered_positions
        ),
    )
    try:
        response = extractor.extract_with_usage(
            kind=BookKind(book.kind),
            subject=BookSubject(book.subject) if book.subject else None,
            author=book.author,
            chapter_title=chapter.title,
            paragraphs=paragraphs,
            known_entities=known_entities,
            second_pass=second_pass,
            preceding_paragraphs=preceding_paragraphs,
        )
    except InvalidExtractionOutputError as error:
        # The first pass stays stored; only the additions of this answer are lost.
        return _SecondPass(None, True, 0, error.input_tokens, error.output_tokens)
    item_yield = response.item_yield or received_items(response.extraction)
    dropped_items = persist_block_extraction(
        session,
        book=book,
        chapter=chapter,
        paragraphs=block,
        extraction=response.extraction,
        known_entities=known_entities,
        item_yield=item_yield,
        fact_positions=uncovered_positions,
    )
    return _SecondPass(
        item_yield, False, dropped_items, response.input_tokens, response.output_tokens
    )


def _checkpoints_to_retry(
    session: Session, job: Job, checkpoints: Sequence[ExtractionCheckpoint]
) -> list[ExtractionCheckpoint]:
    """Skipped blocks and long blocks without facts, in reading order."""
    without_facts = set(
        session.scalars(
            select(ExtractionCheckpoint.id)
            .join(Job, Job.id == ExtractionCheckpoint.job_id)
            .where(Job.id == job.id, BLOCK_WITHOUT_FACTS)
        )
    )
    return [c for c in checkpoints if c.skipped or c.id in without_facts]


def _prepare_summary_retry(
    session: Session,
    book: Book,
    chapters: Sequence[Chapter],
    retried_checkpoints: Sequence[ExtractionCheckpoint],
) -> None:
    """A retry run tries skipped summaries again, and a re-extracted block adds facts that
    every summary from its chapter on must include."""
    discard_skipped_summaries(session, book.id)
    if retried_checkpoints:
        first = next(c for c in chapters if c.index == retried_checkpoints[0].chapter_index)
        discard_summaries_from(session, book.id, first.start_position)


def _summarize_pending_chapters(
    session: Session,
    job: Job,
    book: Book,
    summarizer: ChapterSummarizer,
    settings: Settings,
    worker_id: str,
    up_to: Chapter | None,
) -> None:
    pending = pending_summary_chapters(
        session,
        book.id,
        current_job_id=job.id,
        max_chapter_index=None if up_to is None else up_to.index,
    )
    for chapter in pending:
        stop_request = session.scalar(select(Job.stop_request).where(Job.id == job.id))
        if stop_request is not None:
            raise ExtractionStopped(stop_request)
        _renew_lease(session, job, worker_id, settings)
        session.commit()
        outcome = summarize_chapter(session, book, chapter, summarizer, settings)
        job.input_tokens += outcome.input_tokens
        job.output_tokens += outcome.output_tokens
        claim = session.execute(
            update(Job)
            .where(*_lease_held(job, worker_id))
            .values(
                input_tokens=job.input_tokens,
                output_tokens=job.output_tokens,
                lease_expires_at=datetime.now(UTC) + timedelta(seconds=_lease_seconds(settings)),
            )
            .execution_options(synchronize_session=False)
        )
        if claim.rowcount != 1:
            session.rollback()
            raise ExtractionJobBusyError(
                "Ein anderer Worker besitzt die Lease dieses Extraktionsjobs."
            )
        session.commit()


def _lease_held(job: Job, worker_id: str) -> tuple:
    return (
        Job.id == job.id,
        Job.status == "running",
        Job.worker_id == worker_id,
        or_(Job.lease_expires_at.is_(None), Job.lease_expires_at > datetime.now(UTC)),
    )


def _renew_lease(session: Session, job: Job, worker_id: str, settings: Settings) -> None:
    renewal = session.execute(
        update(Job)
        .where(*_lease_held(job, worker_id))
        .values(lease_expires_at=datetime.now(UTC) + timedelta(seconds=_lease_seconds(settings)))
        .execution_options(synchronize_session=False)
    )
    if renewal.rowcount != 1:
        session.rollback()
        raise ExtractionJobBusyError("Ein anderer Worker besitzt die Lease dieses Extraktionsjobs.")


def _make_blocks(paragraphs: Sequence[Paragraph], settings: Settings) -> list[list[Paragraph]]:
    blocks: list[list[Paragraph]] = []
    current: list[Paragraph] = []
    current_characters = 0
    for paragraph in paragraphs:
        paragraph_characters = len(paragraph.text)
        if paragraph_characters > settings.extraction_max_block_characters:
            raise ExtractionBookNotReadyError(
                "Ein Absatz überschreitet die maximale Textgröße eines Extraktionsblocks."
            )
        if current and (
            len(current) >= settings.extraction_max_paragraphs_per_block
            or current_characters + paragraph_characters > settings.extraction_max_block_characters
        ):
            blocks.append(current)
            current = []
            current_characters = 0
        current.append(paragraph)
        current_characters += paragraph_characters
    if current:
        blocks.append(current)
    return blocks


def _reference(block_index: int) -> str:
    return f"p{block_index}"


def _model_paragraphs(block: Sequence[Paragraph]) -> list[ChapterParagraph]:
    """The block for the model. References count every paragraph of the block, because stored
    positions are derived from them."""
    image_refs = {position: ref for ref, position in image_references(block).items()}
    return [
        ChapterParagraph(
            reference=_reference(index),
            text=paragraph.text,
            image_ref=image_refs.get(paragraph.position),
        )
        for index, paragraph in enumerate(block)
        if paragraph.text or paragraph.position in image_refs
    ]


def _preceding_paragraphs(
    chapter_paragraphs: Sequence[Paragraph], block: Sequence[Paragraph], settings: Settings
) -> list[str]:
    """The last texts of the chapter before the block, in reading order (#221).

    A paragraph that does not fit the character limit ends the selection, so the texts
    always reach up to the block without a gap.
    """
    before = [
        paragraph.text
        for paragraph in chapter_paragraphs
        if paragraph.position < block[0].position and paragraph.text
    ]
    texts: list[str] = []
    characters = 0
    for text in reversed(before):
        characters += len(text)
        if (
            len(texts) == settings.extraction_preceding_paragraphs
            or characters > _MAX_PRECEDING_CHARACTERS
        ):
            break
        texts.append(text)
    return texts[::-1]


def _item_yield_json(item_yield: ExtractionYield | None) -> str | None:
    return None if item_yield is None else item_yield.model_dump_json()


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _lease_seconds(settings: Settings) -> int:
    return max(
        120,
        int(
            settings.request_timeout_seconds
            * settings.openai_max_attempts
            * settings.openai_connection_attempts
            + sum(settings.rate_limit_waits())
            + sum(settings.connection_waits()) * settings.openai_max_attempts
            + 60
        ),
    )


def _safe_error_message(error: Exception) -> str:
    if isinstance(error, ExtractionConfigurationError):
        return str(error)
    if isinstance(error, InvalidExtractionOutputError | UnsupportedBookKindError):
        return str(error)
    return f"Extraktionsjob fehlgeschlagen ({type(error).__name__})."


def _is_expanded_limit(previous: int | None, requested: int | None) -> bool:
    return (previous is None and requested is None) or (
        previous is not None and (requested is None or requested >= previous)
    )
