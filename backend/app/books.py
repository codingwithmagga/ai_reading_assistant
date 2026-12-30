import logging
import threading
import traceback
from hashlib import sha256
from pathlib import Path, PurePath
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
)
from sqlalchemy import select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.backup import _lock_library
from app.book_kind import (
    has_active_extraction_job,
    has_extraction_results,
    invalid_book_kind,
    kind_not_supported,
    parse_kind_and_subject,
    require_kind_fits_series,
    require_valid_kind_and_subject,
    set_kind_and_subject,
)
from app.config import get_settings
from app.database import SessionLocal, get_session
from app.epub_parser import EpubParsingError, parse_epub
from app.extraction_control import (
    ExtractionJobStateError,
    cancel_job,
    get_extraction_job,
    pause_job,
    resume_job,
    retry_skipped_blocks,
    rewrite_summaries,
)
from app.extraction_coverage import extraction_coverage
from app.extraction_jobs import (
    ChaptersAlreadyExtractedError,
    ExtractionJobAlreadyActiveError,
    ExtractionJobBusyError,
    ExtractionJobNotFoundError,
    create_extraction_job,
    next_pending_extraction_job_id,
    process_extraction_job,
)
from app.extraction_prompt import UnsupportedBookKindError, require_extraction_supported
from app.extraction_reset import discard_extraction_range
from app.models import Book, BookImage, Chapter, Job, Paragraph
from app.schemas import (
    BookKind,
    BookKindUpdate,
    BookResponse,
    BookSubject,
    ChapterContentResponse,
    ChapterResponse,
    ExtractionCoverageChapterResponse,
    ExtractionJobCancelRequest,
    ExtractionJobStartRequest,
    JobResponse,
    ReadingProgressResponse,
    ReadingProgressUpdate,
    ReExtractionRequest,
    UploadResponse,
    WholeBookLookupUpdate,
)

logger = logging.getLogger(__name__)
_extraction_queue_lock = threading.Lock()
router = APIRouter(prefix="/books", tags=["books"])

_IMAGE_HEADERS = {
    # An image never changes under its id.
    "Cache-Control": "private, max-age=31536000, immutable",
    # An SVG of a book opened by its address must not run scripts or load anything.
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    "X-Content-Type-Options": "nosniff",
}


@router.get("", response_model=list[BookResponse])
def list_books(session: Session = Depends(get_session)) -> list[Book]:
    return list(session.scalars(select(Book).order_by(Book.created_at.desc(), Book.id)))


@router.delete("/{book_id}", status_code=204)
def delete_book(book_id: str, session: Session = Depends(get_session)) -> Response:
    book = _require_book(session, book_id)
    session.delete(book)
    session.commit()
    return Response(status_code=204)


@router.post("", response_model=UploadResponse, status_code=201)
def upload_book(
    response: Response,
    file: UploadFile = File(...),
    retry_failed: bool = Form(False),
    kind: str | None = Form(None),
    subject: str | None = Form(None),
    session: Session = Depends(get_session),
) -> UploadResponse:
    book_kind, book_subject = parse_kind_and_subject(kind, subject)
    settings = get_settings()
    max_upload_bytes = settings.epub_max_upload_bytes
    content = file.file.read(max_upload_bytes + 1)
    if len(content) > max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail={
                "code": "upload_too_large",
                "message": (
                    "Die EPUB-Datei überschreitet die erlaubte Upload-Größe von "
                    f"{settings.epub_max_upload_mb} MB."
                ),
            },
        )

    source_hash = sha256(content).hexdigest()
    existing_book = session.scalar(select(Book).where(Book.source_hash == source_hash))
    retry_job: Job | None = None
    if existing_book is not None and retry_failed:
        claimed = session.execute(
            update(Book)
            .where(
                Book.id == existing_book.id,
                Book.status == "error",
                Book.current_position.is_(None),
                ~Book.chapters.any(),
                ~Book.paragraphs.any(),
                ~Book.entities.any(),
                ~Book.facts.any(),
                ~Book.relationships.any(),
                Book.jobs.any((Job.type == "parsing") & (Job.status == "error")),
                ~Book.jobs.any((Job.type != "parsing") | (Job.status != "error")),
            )
            .values(status="parsing")
            .execution_options(synchronize_session=False)
        )
        session.refresh(existing_book)
        if claimed.rowcount:
            retry_job = session.scalar(
                select(Job)
                .where(Job.book_id == existing_book.id, Job.type == "parsing")
                .order_by(Job.created_at.desc(), Job.id.desc())
            )

    if existing_book is not None and retry_job is None:
        response.status_code = 200
        return _upload_response(existing_book, session, reused=True)

    filename = PurePath((file.filename or "").replace("\\", "/")).name
    fallback_title = PurePath(filename).stem[:500] or "Unbekannter Titel"
    try:
        parsed = parse_epub(
            content,
            max_upload_bytes=max_upload_bytes,
            max_uncompressed_bytes=settings.epub_max_uncompressed_bytes,
            max_archive_entries=settings.epub_max_archive_entries,
        )
    except EpubParsingError as error:
        if retry_job is not None and existing_book is not None:
            failed_book = existing_book
            failed_book.status = "error"
            retry_job.error = str(error)
        else:
            failed_book = Book(
                title=fallback_title,
                source_hash=source_hash,
                status="error",
                kind=book_kind.value,
                subject=book_subject.value if book_subject else None,
            )
            session.add(failed_book)
            session.add(
                Job(
                    book=failed_book,
                    type="parsing",
                    status="error",
                    error=str(error),
                )
            )
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            existing_book = session.scalar(select(Book).where(Book.source_hash == source_hash))
            if existing_book is None:
                raise
            response.status_code = 200
            return _upload_response(existing_book, session, reused=True)
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_epub",
                "message": str(error),
                "book_id": failed_book.id,
            },
        ) from error

    if retry_job is not None and existing_book is not None:
        book = existing_book
        book.title = parsed.title or fallback_title
        book.author = parsed.author
        book.language = parsed.language
        retry_job.status = "completed"
        retry_job.progress = 100
        retry_job.error = None
        response.status_code = 200
    else:
        book = Book(
            title=parsed.title or fallback_title,
            author=parsed.author,
            language=parsed.language,
            source_hash=source_hash,
            status="parsing",
            kind=book_kind.value,
            subject=book_subject.value if book_subject else None,
        )
    image_ids = {image.path: str(uuid4()) for image in parsed.images}
    book.images.extend(
        BookImage(
            id=image_ids[image.path],
            path=image.path,
            media_type=image.media_type,
            content=image.content,
        )
        for image in parsed.images
    )
    for parsed_chapter in parsed.chapters:
        chapter = Chapter(
            book=book,
            index=parsed_chapter.index,
            title=parsed_chapter.title,
            start_position=parsed_chapter.start_position,
            end_position=parsed_chapter.end_position,
        )
        for offset, text in enumerate(parsed_chapter.paragraphs):
            book.paragraphs.append(
                Paragraph(
                    chapter=chapter,
                    position=parsed_chapter.start_position + offset,
                    text=text,
                    rich_text=_with_image_ids(parsed_chapter.rich_text[offset], image_ids)
                    if parsed_chapter.rich_text is not None
                    else None,
                )
            )

    book.status = "parsed"
    if retry_job is None:
        session.add(
            Job(
                book=book,
                type="parsing",
                status="completed",
                progress=100,
            )
        )
    session.add(book)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing_book = session.scalar(select(Book).where(Book.source_hash == source_hash))
        if existing_book is None:
            raise
        response.status_code = 200
        return _upload_response(existing_book, session, reused=True)

    return _upload_response(book, session, reused=False)


def _with_image_ids(
    segments: list[dict[str, object]] | None, image_ids: dict[str, str]
) -> list[dict[str, object]] | None:
    """Refer to the stored images by id instead of by their path within the EPUB."""
    if segments is None:
        return None
    return [
        {
            **{key: value for key, value in segment.items() if key != "image"},
            "image_id": image_ids[str(segment["image"])],
        }
        if "image" in segment
        else segment
        for segment in segments
    ]


@router.get("/{book_id}", response_model=BookResponse)
def get_book(book_id: str, session: Session = Depends(get_session)) -> Book:
    book = session.get(Book, book_id)
    if book is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "book_not_found", "message": "Buch nicht gefunden."},
        )
    return book


@router.patch("/{book_id}", response_model=BookResponse)
def update_book_kind(
    book_id: str,
    payload: BookKindUpdate,
    session: Session = Depends(get_session),
) -> Book:
    """Change kind and subject of a book that has no notes yet.

    A book with notes changes its kind only through re-extraction, because the notes and the
    checkpoints were made for the old kind.
    """
    if session.get_bind().dialect.name == "sqlite":
        _lock_library(session)
    book = _require_book(session, book_id)
    require_valid_kind_and_subject(payload.kind, payload.subject)
    if has_active_extraction_job(session, book_id):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "extraction_job_active",
                "message": "Für dieses Buch läuft bereits ein Extraktionsjob.",
            },
        )
    if has_extraction_results(session, book_id):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "book_has_notes",
                "message": (
                    "Das Buch hat bereits Notizen. Die Buchart ändert sich nur mit einer "
                    "neuen Extraktion."
                ),
            },
        )
    require_kind_fits_series(session, book, payload.kind)
    set_kind_and_subject(book, payload.kind, payload.subject)
    session.commit()
    return book


@router.put("/{book_id}/whole-book-lookup", response_model=BookResponse)
def update_whole_book_lookup(
    book_id: str,
    payload: WholeBookLookupUpdate,
    session: Session = Depends(get_session),
) -> Book:
    """Choose whether the notes cover the whole book; refused for novels, which would spoil."""
    book = _require_book(session, book_id)
    if payload.enabled and book.kind != BookKind.NONFICTION:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "whole_book_lookup_not_allowed",
                "message": "Nur Sachbücher lassen sich im ganzen Buch nachschlagen.",
            },
        )
    book.whole_book_lookup = payload.enabled
    session.commit()
    return book


@router.get("/{book_id}/chapters", response_model=list[ChapterResponse])
def list_chapters(book_id: str, session: Session = Depends(get_session)) -> list[Chapter]:
    _require_book(session, book_id)
    statement = (
        select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.index, Chapter.id)
    )
    return list(session.scalars(statement))


@router.get(
    "/{book_id}/extraction-coverage",
    response_model=list[ExtractionCoverageChapterResponse],
)
def get_extraction_coverage(
    book_id: str, session: Session = Depends(get_session)
) -> list[ExtractionCoverageChapterResponse]:
    _require_book(session, book_id)
    return extraction_coverage(session, book_id)


@router.get(
    "/{book_id}/content/{chapter_id}",
    response_model=ChapterContentResponse,
)
def get_chapter_content(
    book_id: str,
    chapter_id: str,
    session: Session = Depends(get_session),
) -> ChapterContentResponse:
    _require_book(session, book_id)
    chapter = session.scalar(
        select(Chapter).where(Chapter.id == chapter_id, Chapter.book_id == book_id)
    )
    if chapter is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "chapter_not_found", "message": "Kapitel nicht gefunden."},
        )

    paragraphs = session.scalars(
        select(Paragraph)
        .where(Paragraph.book_id == book_id, Paragraph.chapter_id == chapter_id)
        .order_by(Paragraph.position, Paragraph.id)
    )
    return ChapterContentResponse(
        id=chapter.id,
        book_id=chapter.book_id,
        index=chapter.index,
        title=chapter.title,
        start_position=chapter.start_position,
        end_position=chapter.end_position,
        paragraphs=list(paragraphs),
    )


@router.get("/{book_id}/images/{image_id}", response_class=Response)
def get_book_image(
    book_id: str,
    image_id: str,
    session: Session = Depends(get_session),
) -> Response:
    _require_book(session, book_id)
    image = session.scalar(
        select(BookImage).where(BookImage.id == image_id, BookImage.book_id == book_id)
    )
    if image is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "image_not_found", "message": "Bild nicht gefunden."},
        )
    return Response(content=image.content, media_type=image.media_type, headers=_IMAGE_HEADERS)


@router.get("/{book_id}/progress", response_model=ReadingProgressResponse)
def get_reading_progress(
    book_id: str,
    session: Session = Depends(get_session),
) -> ReadingProgressResponse:
    book = _require_book(session, book_id)
    return ReadingProgressResponse(
        book_id=book.id,
        current_position=book.current_position,
    )


@router.put("/{book_id}/progress", response_model=ReadingProgressResponse)
def update_reading_progress(
    book_id: str,
    progress: ReadingProgressUpdate,
    session: Session = Depends(get_session),
) -> ReadingProgressResponse:
    book = _require_book(session, book_id)
    paragraph_exists = session.scalar(
        select(Paragraph.id).where(
            Paragraph.book_id == book_id,
            Paragraph.position == progress.position,
        )
    )
    if paragraph_exists is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_reading_position",
                "message": "Die Leseposition liegt außerhalb des Buchinhalts.",
            },
        )

    book.current_position = progress.position
    session.commit()
    session.refresh(book)
    return ReadingProgressResponse(
        book_id=book.id,
        current_position=book.current_position,
    )


@router.post(
    "/{book_id}/extraction-jobs",
    response_model=JobResponse,
    status_code=202,
)
def start_extraction_job(
    book_id: str,
    background_tasks: BackgroundTasks,
    request: ExtractionJobStartRequest | None = None,
    session: Session = Depends(get_session),
) -> Job:
    if session.get_bind().dialect.name == "sqlite":
        _lock_library(session)
    _require_book(session, book_id)
    try:
        job = create_extraction_job(
            session,
            book_id,
            min_chapter_index=request.min_chapter_index if request else 0,
            max_chapter_index=request.max_chapter_index if request else None,
        )
    except UnsupportedBookKindError as error:
        raise kind_not_supported(error) from error
    except ExtractionJobAlreadyActiveError as error:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "extraction_job_active",
                "message": str(error),
            },
        ) from error
    except ChaptersAlreadyExtractedError as error:
        raise HTTPException(
            status_code=409,
            detail={"code": "chapters_already_extracted", "message": str(error)},
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "book_not_ready_for_extraction",
                "message": str(error),
            },
        ) from error

    if job.status == "pending":
        background_tasks.add_task(run_extraction_queue_background, session.get_bind())
    return job


@router.post(
    "/{book_id}/re-extraction",
    response_model=JobResponse,
    status_code=202,
)
def re_extract_book(
    book_id: str,
    background_tasks: BackgroundTasks,
    request: ReExtractionRequest | None = None,
    session: Session = Depends(get_session),
) -> Job:
    """Discard the notes of a chapter range and start a new extraction for it.

    With a kind (and subject), the whole book is extracted again for that kind.
    """
    if session.get_bind().dialect.name == "sqlite":
        _lock_library(session)
    book = _require_book(session, book_id)
    if request is not None and (request.kind is not None or request.subject is not None):
        _apply_kind_change(session, book, request)
    else:
        _require_extraction_supported(book.kind, book.subject)
    try:
        discarded = discard_extraction_range(
            session,
            book_id,
            min_chapter_index=request.min_chapter_index if request else 0,
            max_chapter_index=request.max_chapter_index if request else None,
        )
        job = create_extraction_job(
            session,
            book_id,
            min_chapter_index=discarded.min_chapter_index,
            max_chapter_index=discarded.max_chapter_index,
        )
    except UnsupportedBookKindError as error:
        raise kind_not_supported(error) from error
    except ExtractionJobAlreadyActiveError as error:
        raise HTTPException(
            status_code=409,
            detail={"code": "extraction_job_active", "message": str(error)},
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=409,
            detail={"code": "book_not_ready_for_extraction", "message": str(error)},
        ) from error

    background_tasks.add_task(run_extraction_queue_background, session.get_bind())
    return job


def _apply_kind_change(session: Session, book: Book, request: ReExtractionRequest) -> None:
    """Set the new kind on the book, uncommitted: the discard commits it with its deletions."""
    if request.kind is None:
        raise invalid_book_kind("Ein Fachgebiet braucht die Angabe der Buchart.")
    require_valid_kind_and_subject(request.kind, request.subject)
    if request.min_chapter_index != 0 or request.max_chapter_index is not None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "kind_change_needs_whole_book",
                "message": "Die Buchart ändert sich nur bei einer Extraktion des ganzen Buchs.",
            },
        )
    require_kind_fits_series(session, book, request.kind)
    # Before the discard: a refused extraction must leave the notes and the kind as they are.
    _require_extraction_supported(request.kind, request.subject)
    set_kind_and_subject(book, request.kind, request.subject)


def _require_extraction_supported(kind: BookKind | str, subject: BookSubject | str | None) -> None:
    try:
        require_extraction_supported(kind, subject)
    except UnsupportedBookKindError as error:
        raise kind_not_supported(error) from error


def _job_action_error(error: Exception) -> HTTPException:
    if isinstance(error, ExtractionJobNotFoundError):
        return HTTPException(
            status_code=404,
            detail={"code": "job_not_found", "message": "Extraktionsjob nicht gefunden."},
        )
    code = error.code if isinstance(error, ExtractionJobStateError) else "extraction_job_busy"
    return HTTPException(status_code=409, detail={"code": code, "message": str(error)})


@router.post("/{book_id}/extraction-jobs/{job_id}/pause", response_model=JobResponse)
def pause_extraction_job(book_id: str, job_id: str, session: Session = Depends(get_session)) -> Job:
    """Pause a queued job at once, or a running one after its current block."""
    if session.get_bind().dialect.name == "sqlite":
        _lock_library(session)
    _require_book(session, book_id)
    try:
        return pause_job(session, get_extraction_job(session, book_id, job_id))
    except (ExtractionJobNotFoundError, ExtractionJobStateError, ExtractionJobBusyError) as error:
        raise _job_action_error(error) from error


@router.post("/{book_id}/extraction-jobs/{job_id}/resume", response_model=JobResponse)
def resume_extraction_job(
    book_id: str,
    job_id: str,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
) -> Job:
    if session.get_bind().dialect.name == "sqlite":
        _lock_library(session)
    _require_book(session, book_id)
    try:
        job = resume_job(session, get_extraction_job(session, book_id, job_id))
    except UnsupportedBookKindError as error:
        raise kind_not_supported(error) from error
    except (ExtractionJobNotFoundError, ExtractionJobStateError, ExtractionJobBusyError) as error:
        raise _job_action_error(error) from error
    background_tasks.add_task(run_extraction_queue_background, session.get_bind())
    return job


@router.post(
    "/{book_id}/extraction-jobs/{job_id}/retry-skipped",
    response_model=JobResponse,
    status_code=202,
)
def retry_skipped_extraction_blocks(
    book_id: str,
    job_id: str,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
) -> Job:
    """Queue the job again to re-extract only the blocks it skipped and to repeat skipped
    summary steps."""
    if session.get_bind().dialect.name == "sqlite":
        _lock_library(session)
    _require_book(session, book_id)
    try:
        job = retry_skipped_blocks(session, get_extraction_job(session, book_id, job_id))
    except ExtractionJobAlreadyActiveError as error:
        raise HTTPException(
            status_code=409,
            detail={"code": "extraction_job_active", "message": str(error)},
        ) from error
    except UnsupportedBookKindError as error:
        raise kind_not_supported(error) from error
    except (ExtractionJobNotFoundError, ExtractionJobStateError, ExtractionJobBusyError) as error:
        raise _job_action_error(error) from error
    background_tasks.add_task(run_extraction_queue_background, session.get_bind())
    return job


@router.post(
    "/{book_id}/extraction-jobs/{job_id}/rewrite-summaries",
    response_model=JobResponse,
    status_code=202,
)
def rewrite_book_summaries(
    book_id: str,
    job_id: str,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
) -> Job:
    """Queue the job again to write all summaries of the book anew from the stored notes."""
    if session.get_bind().dialect.name == "sqlite":
        _lock_library(session)
    _require_book(session, book_id)
    try:
        job = rewrite_summaries(session, get_extraction_job(session, book_id, job_id))
    except ExtractionJobAlreadyActiveError as error:
        raise HTTPException(
            status_code=409,
            detail={"code": "extraction_job_active", "message": str(error)},
        ) from error
    except UnsupportedBookKindError as error:
        raise kind_not_supported(error) from error
    except (ExtractionJobNotFoundError, ExtractionJobStateError, ExtractionJobBusyError) as error:
        raise _job_action_error(error) from error
    background_tasks.add_task(run_extraction_queue_background, session.get_bind())
    return job


@router.post("/{book_id}/extraction-jobs/{job_id}/cancel", status_code=204)
def cancel_extraction_job(
    book_id: str,
    job_id: str,
    request: ExtractionJobCancelRequest,
    session: Session = Depends(get_session),
) -> Response:
    """Cancel a queued, paused, or running job; a running one ends after its current block."""
    if session.get_bind().dialect.name == "sqlite":
        _lock_library(session)
    _require_book(session, book_id)
    try:
        cancel_job(
            session,
            get_extraction_job(session, book_id, job_id),
            keep_notes=request.keep_notes,
        )
    except (ExtractionJobNotFoundError, ExtractionJobStateError, ExtractionJobBusyError) as error:
        raise _job_action_error(error) from error
    return Response(status_code=204)


@router.get("/{book_id}/jobs", response_model=list[JobResponse])
def list_book_jobs(book_id: str, session: Session = Depends(get_session)) -> list[Job]:
    _require_book(session, book_id)
    return list(
        session.scalars(
            select(Job).where(Job.book_id == book_id).order_by(Job.created_at.desc(), Job.id.desc())
        )
    )


def run_extraction_queue_background(bind: Engine | None = None) -> None:
    """Run pending extraction jobs one at a time, oldest first.

    Jobs share the provider's rate limit, so only one queue runner may be active.
    A trigger that finds the runner busy returns; the active runner re-checks for
    new jobs after releasing the lock, so no pending job is left behind.
    """
    session_factory = sessionmaker(bind=bind) if bind is not None else SessionLocal
    while _extraction_queue_lock.acquire(blocking=False):
        try:
            attempted: set[str] = set()
            while True:
                with session_factory() as session:
                    job_id = next_pending_extraction_job_id(session, exclude=attempted)
                if job_id is None:
                    break
                attempted.add(job_id)
                run_extraction_job_background(job_id)
        finally:
            _extraction_queue_lock.release()
        with session_factory() as session:
            if next_pending_extraction_job_id(session, exclude=attempted) is None:
                return


def run_extraction_job_background(job_id: str) -> None:
    try:
        with SessionLocal() as session:
            process_extraction_job(session, job_id)
    except Exception as error:
        location = " -> ".join(
            f"{Path(frame.f_code.co_filename).name}:{line}:{frame.f_code.co_name}"
            for frame, line in traceback.walk_tb(error.__traceback__)
        )
        logger.error(
            "Extraction background job failed: job_id=%s error_type=%s frames=%s",
            job_id,
            type(error).__name__,
            location or "unavailable",
        )


def _require_book(session: Session, book_id: str) -> Book:
    book = session.get(Book, book_id)
    if book is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "book_not_found", "message": "Buch nicht gefunden."},
        )
    return book


def _upload_response(book: Book, session: Session, *, reused: bool) -> UploadResponse:
    parsing_job = session.scalar(
        select(Job)
        .where(Job.book_id == book.id, Job.type == "parsing")
        .order_by(Job.created_at.desc())
    )
    return UploadResponse(
        id=book.id,
        title=book.title,
        author=book.author,
        language=book.language,
        created_at=book.created_at,
        status=book.status,
        series_id=book.series_id,
        series_name=book.series_name,
        series_volume=book.series_volume,
        kind=book.kind,
        subject=book.subject,
        whole_book_lookup=book.whole_book_lookup,
        source_hash=book.source_hash,
        reused=reused,
        error=parsing_job.error if parsing_job is not None else None,
    )


@router.get("/{book_id}/events", response_model=list[dict])
def get_book_events(
    book_id: str,
    position: int | None = None,
    limit: int = 50,
    offset: int = 0,
    session: Session = Depends(get_session),
) -> list[dict]:
    """Get chronological events for a book, filtered by reading position.

    Args:
        book_id: ID of the book
        position: Maximum position to include. If None, returns all events.
        limit: Maximum number of events to return
        offset: Number of events to skip for pagination

    Returns:
        List of events filtered by position
    """
    from app.models import Event

    book = session.scalar(select(Book).where(Book.id == book_id))
    if book is None:
        raise HTTPException(status_code=404, detail="Book not found")

    query = select(Event).where(Event.book_id == book_id).order_by(Event.position)

    if position is not None:
        query = query.where(Event.position <= position)

    events = session.scalars(query.limit(limit).offset(offset)).all()

    return [
        {
            "id": event.id,
            "book_id": event.book_id,
            "position": event.position,
            "chapter_id": event.chapter_id,
            "paragraph_id": event.paragraph_id,
            "title": event.title,
            "description": event.description,
            "event_type": event.event_type,
            "entities": event.entities,
            "created_at": event.created_at.isoformat(),
        }
        for event in events
    ]
