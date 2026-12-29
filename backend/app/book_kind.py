"""Rules for the kind and subject of a book, shared by upload, update, re-extraction, and backup."""

from fastapi import HTTPException
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.extraction_prompt import UnsupportedBookKindError
from app.models import Book, Entity, ExtractionCheckpoint, Fact, Job, SeriesVolume
from app.schemas import BookKind, BookSubject


def kind_and_subject_problem(kind: BookKind, subject: BookSubject | None) -> str | None:
    """Describe why the combination is invalid, or return None: non-fiction needs a subject,
    fiction has none."""
    if kind is BookKind.NONFICTION and subject is None:
        return "Ein Sachbuch braucht ein Fachgebiet."
    if kind is BookKind.FICTION and subject is not None:
        return "Ein Roman hat kein Fachgebiet."
    return None


def invalid_book_kind(message: str) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": "invalid_book_kind", "message": message})


def kind_not_supported(error: UnsupportedBookKindError) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": error.code, "message": str(error)})


def require_valid_kind_and_subject(kind: BookKind, subject: BookSubject | None) -> None:
    problem = kind_and_subject_problem(kind, subject)
    if problem is not None:
        raise invalid_book_kind(problem)


def set_kind_and_subject(book: Book, kind: BookKind, subject: BookSubject | None) -> None:
    """Store a validated combination; a novel never keeps the whole-book lookup."""
    book.kind = kind.value
    book.subject = subject.value if subject else None
    if kind is BookKind.FICTION:
        book.whole_book_lookup = False


def parse_kind_and_subject(
    kind: str | None, subject: str | None
) -> tuple[BookKind, BookSubject | None]:
    """Read the raw form fields of an upload; a missing kind means fiction."""
    try:
        parsed_kind = BookKind.FICTION if kind is None else BookKind(kind)
        parsed_subject = None if subject is None else BookSubject(subject)
    except ValueError as error:
        raise invalid_book_kind("Unbekannte Buchart oder unbekanntes Fachgebiet.") from error
    require_valid_kind_and_subject(parsed_kind, parsed_subject)
    return parsed_kind, parsed_subject


def has_active_extraction_job(session: Session, book_id: str) -> bool:
    """A pending (also paused) or running extraction job, as `create_extraction_job` sees it."""
    return (
        session.scalar(
            select(
                exists().where(
                    Job.book_id == book_id,
                    Job.type == "extraction",
                    Job.status.in_(("pending", "running")),
                )
            )
        )
        is True
    )


def has_extraction_results(session: Session, book_id: str) -> bool:
    """Whether the book holds entities, facts, or extraction checkpoints."""
    return any(
        session.scalar(select(exists().where(condition))) is True
        for condition in (
            Entity.book_id == book_id,
            Fact.book_id == book_id,
            ExtractionCheckpoint.job_id.in_(select(Job.id).where(Job.book_id == book_id)),
        )
    )


def require_kind_fits_series(
    session: Session, book: Book, kind: BookKind, *, series_id: str | None = None
) -> None:
    """A series never mixes kinds: check `kind` against the other volumes of the series.

    Without `series_id`, the series the book is already in is used.
    """
    series_id = series_id or book.series_id
    if series_id is None:
        return
    mismatch = session.scalar(
        select(
            exists().where(
                SeriesVolume.series_id == series_id,
                SeriesVolume.book_id != book.id,
                SeriesVolume.book_id.in_(select(Book.id).where(Book.kind != kind.value)),
            )
        )
    )
    if mismatch:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "series_kind_mismatch",
                "message": "Eine Reihe darf keine Romane und Sachbücher mischen.",
            },
        )
