import json
import logging
import re

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.backup_schemas import (
    BackupBook,
    BackupChapter,
    BackupChapterSummary,
    BackupEntity,
    BackupEntityLink,
    BackupFact,
    BackupJob,
    BackupMergeProposal,
    BackupRelationship,
    BackupSeries,
    BackupSummary,
    BackupSummaryCheckpoint,
    LibraryBackup,
    RestoreResponse,
)
from app.config import get_settings
from app.database import get_session
from app.extraction_jobs import ExtractionBookNotReadyError, _make_blocks
from app.extraction_schemas import ChapterExtraction
from app.extraction_yield import ExtractionYield, excerpt_parts
from app.models import (
    Book,
    Chapter,
    ChapterSummary,
    Entity,
    EntityAlias,
    EntityLink,
    EntityMergeProposal,
    EntitySummary,
    ExtractionCheckpoint,
    Fact,
    Job,
    Paragraph,
    Relationship,
    Series,
    SeriesVolume,
    SummaryCheckpoint,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/backup", tags=["backup"])

_BOOK_ERROR_MESSAGES = {
    "backup_unrestorable_book": "The book has no fully processed text.",
    "backup_layout_mismatch": "The chapter layout of the book does not match the backup.",
    "backup_checkpoint_incompatible": "Extraction settings do not match the saved checkpoints.",
    "backup_notes_mismatch": "The notes of the book do not match its text.",
    "backup_progress_invalid": "The reading position lies outside the book text.",
    "backup_job_inconsistent": "The extraction jobs of the book are inconsistent.",
}
# Problems with the book itself are conflicts; invalid note data in an uploaded backup is
# an unprocessable entity.
_CONFLICT_BOOK_ERRORS = {
    "backup_unrestorable_book",
    "backup_layout_mismatch",
    "backup_checkpoint_incompatible",
}

# Leave room under the proxy's request-body limit for multipart framing.
MULTIPART_RESERVE_BYTES = 64 * 1024


def _backup_size_limit() -> int:
    return get_settings().epub_max_upload_bytes - MULTIPART_RESERVE_BYTES


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


class BackupBookError(ValueError):
    """A book whose data cannot be backed up or restored; carries a stable category code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _book_error(error: BackupBookError, book: Book, *, restoring: bool) -> HTTPException:
    # Only ids, titles, and category codes are reported or logged, never book text.
    logger.warning("Backup refused: book_id=%s category=%s", book.id, error.code)
    status = 422 if restoring and error.code not in _CONFLICT_BOOK_ERRORS else 409
    return HTTPException(
        status_code=status,
        detail={
            "code": error.code,
            "message": _BOOK_ERROR_MESSAGES[error.code],
            "book_id": book.id,
            "book_title": book.title,
        },
    )


def _lock_library(session: Session) -> None:
    # SQLite's write reservation makes the snapshot and replacement indivisible
    # with respect to other processes and extraction job creation.
    if session.get_bind().dialect.name != "sqlite":
        raise _error(503, "backup_unsupported_database", "Backup requires SQLite.")
    session.connection().exec_driver_sql("BEGIN IMMEDIATE")


def _check_quiescent(session: Session) -> None:
    active = session.scalar(select(Job.id).where(Job.status.in_(("pending", "running"))).limit(1))
    unstable = session.scalar(
        select(Book.id).where(Book.status.in_(("uploaded", "parsing", "extracting"))).limit(1)
    )
    if active is not None or unstable is not None:
        raise _error(409, "backup_jobs_active", "Wait for active jobs before using backup.")


def _chapters(session: Session, book: Book) -> list[BackupChapter]:
    chapters = session.scalars(
        select(Chapter).where(Chapter.book_id == book.id).order_by(Chapter.index)
    )
    return [
        BackupChapter(
            index=chapter.index,
            start_position=chapter.start_position,
            end_position=chapter.end_position,
            positions=list(
                session.scalars(
                    select(Paragraph.position)
                    .where(Paragraph.book_id == book.id, Paragraph.chapter_id == chapter.id)
                    .order_by(Paragraph.position)
                )
            ),
        )
        for chapter in chapters
    ]


def _export_book(session: Session, book: Book) -> BackupBook:
    entities = list(session.scalars(select(Entity).where(Entity.book_id == book.id)))
    facts = list(session.scalars(select(Fact).where(Fact.book_id == book.id)))
    relations = list(session.scalars(select(Relationship).where(Relationship.book_id == book.id)))
    jobs = list(session.scalars(select(Job).where(Job.book_id == book.id)))
    chapter_indexes = {
        chapter.id: chapter.index
        for chapter in session.scalars(select(Chapter).where(Chapter.book_id == book.id))
    }
    summaries = session.scalars(select(EntitySummary).where(EntitySummary.book_id == book.id))
    summary_checkpoints = session.scalars(
        select(SummaryCheckpoint).where(SummaryCheckpoint.book_id == book.id)
    )
    chapter_summaries = session.scalars(
        select(ChapterSummary).where(ChapterSummary.book_id == book.id)
    )
    return BackupBook(
        source_hash=book.source_hash,
        title=book.title,
        author=book.author,
        language=book.language,
        created_at=book.created_at,
        status=book.status,
        current_position=book.current_position,
        series_name=book.series_name,
        series_volume=book.series_volume,
        kind=book.kind,
        subject=book.subject,
        whole_book_lookup=book.whole_book_lookup,
        chapters=_chapters(session, book),
        entities=[BackupEntity.model_validate(entity) for entity in entities],
        facts=[
            BackupFact(
                entity_id=fact.entity_id,
                chapter_index=fact.chapter.index,
                text=fact.text,
                position=fact.position,
                source_excerpt=fact.source_excerpt,
                kind=fact.kind,
                image_position=fact.image_position,
            )
            for fact in facts
        ],
        relationships=[BackupRelationship.model_validate(relation) for relation in relations],
        summaries=[
            BackupSummary(
                entity_id=summary.entity_id,
                chapter_index=chapter_indexes[summary.chapter_id],
                position=summary.position,
                text=summary.text,
            )
            for summary in summaries
        ],
        summary_checkpoints=[
            BackupSummaryCheckpoint(
                chapter_index=chapter_indexes[checkpoint.chapter_id],
                skipped=checkpoint.skipped,
                input_tokens=checkpoint.input_tokens,
                output_tokens=checkpoint.output_tokens,
                created_at=checkpoint.created_at,
            )
            for checkpoint in summary_checkpoints
        ],
        chapter_summaries=[
            BackupChapterSummary(
                chapter_index=chapter_indexes[summary.chapter_id],
                position=summary.position,
                text=summary.text,
                key_points=summary.key_points,
            )
            for summary in chapter_summaries
        ],
        merge_proposals=[
            BackupMergeProposal(
                entity_type=proposal.entity_type,
                name_a=proposal.name_a,
                name_b=proposal.name_b,
                position=proposal.position,
            )
            for proposal in session.scalars(
                select(EntityMergeProposal)
                .where(EntityMergeProposal.book_id == book.id)
                .order_by(EntityMergeProposal.position, EntityMergeProposal.id)
            )
        ],
        jobs=[BackupJob.model_validate(job) for job in jobs],
    )


def _is_empty_parsing_failure(session: Session, data: BackupBook, book: Book) -> bool:
    return (
        data.status == "error"
        and not data.chapters
        and data.current_position is None
        and not data.entities
        and not data.facts
        and not data.relationships
        and not data.summaries
        and not data.summary_checkpoints
        and not data.chapter_summaries
        and not data.merge_proposals
        and bool(data.jobs)
        and all(
            job.type == "parsing"
            and job.status == "error"
            and not job.extraction_checkpoints
            and job.last_completed_chapter_index is None
            and job.last_completed_block_index is None
            and job.input_tokens == 0
            and job.output_tokens == 0
            for job in data.jobs
        )
        and session.scalar(select(Paragraph.id).where(Paragraph.book_id == book.id).limit(1))
        is None
    )


SKIPPED_BOOKS_HEADER = "X-Backup-Skipped-Books"
# Keeps the header well below common proxy limits; the count is always complete.
_MAX_REPORTED_SKIPPED_BOOKS = 20
_MAX_REPORTED_TITLE_LENGTH = 100


def _skipped_books_header(skipped: list[tuple[Book, BackupBookError]]) -> str:
    # ASCII-escaped JSON, because HTTP header values are not Unicode.
    return json.dumps(
        {
            "count": len(skipped),
            "books": [
                {
                    "book_id": book.id,
                    "book_title": book.title[:_MAX_REPORTED_TITLE_LENGTH],
                    "code": error.code,
                }
                for book, error in skipped[:_MAX_REPORTED_SKIPPED_BOOKS]
            ],
        },
        separators=(",", ":"),
    )


@router.get("", response_model=LibraryBackup)
def export_backup(session: Session = Depends(get_session)) -> Response:
    """Back up every book that can be restored; skipped books are named in a header."""
    _lock_library(session)
    _check_quiescent(session)
    try:
        books = []
        skipped: list[tuple[Book, BackupBookError]] = []
        for book in session.scalars(select(Book).order_by(Book.id)):
            data = _export_book(session, book)
            if _is_empty_parsing_failure(session, data, book):
                continue
            try:
                _validate_book(session, data, book)
            except BackupBookError as error:
                logger.warning("Backup skips book: book_id=%s category=%s", book.id, error.code)
                skipped.append((book, error))
                continue
            books.append(data)
        if skipped and not books:
            first_book, first_error = skipped[0]
            raise _book_error(first_error, first_book, restoring=False) from first_error
        series_names = sorted({book.series_name for book in books if book.series_name is not None})
        backup = LibraryBackup(
            version=1,
            series=[BackupSeries(name=name) for name in series_names],
            entity_links=_export_entity_links(session, books),
            books=books,
        )
    except ValueError as error:
        raise _error(
            409, "backup_inconsistent_data", "Stored library data cannot be restored safely."
        ) from error
    content = backup.model_dump_json()
    if len(content.encode("utf-8")) > _backup_size_limit():
        raise _error(413, "backup_too_large", "Backup exceeds the configured size limit.")
    headers = {
        "Content-Disposition": 'attachment; filename="reading-assistant-backup.json"',
        "Cache-Control": "no-store",
    }
    if skipped:
        headers[SKIPPED_BOOKS_HEADER] = _skipped_books_header(skipped)
    return Response(content=content, media_type="application/json", headers=headers)


def _export_entity_links(session: Session, books: list[BackupBook]) -> list[BackupEntityLink]:
    """The corrections whose two books are both in the backup."""
    hash_by_id = dict(
        session.execute(
            select(Book.id, Book.source_hash).where(
                Book.source_hash.in_([book.source_hash for book in books])
            )
        ).all()
    )
    links = session.scalars(
        select(EntityLink)
        .where(EntityLink.book_a_id.in_(hash_by_id), EntityLink.book_b_id.in_(hash_by_id))
        .order_by(EntityLink.created_at, EntityLink.id)
    )
    return [
        BackupEntityLink(
            kind=link.kind,
            entity_type=link.entity_type,
            book_a=hash_by_id[link.book_a_id],
            name_a=link.name_a,
            book_b=hash_by_id[link.book_b_id],
            name_b=link.name_b,
            position=link.position,
        )
        for link in links
    ]


def _validate_book(session: Session, data: BackupBook, book: Book) -> None:
    if not data.chapters or any(not chapter.positions for chapter in data.chapters):
        raise BackupBookError("backup_unrestorable_book")
    if data.chapters != _chapters(session, book):
        raise BackupBookError("backup_layout_mismatch")
    paragraphs = {
        paragraph.position: paragraph
        for paragraph in session.scalars(select(Paragraph).where(Paragraph.book_id == book.id))
    }
    chapters = {
        chapter.index: chapter
        for chapter in session.scalars(select(Chapter).where(Chapter.book_id == book.id))
    }
    entities = {entity.id: entity for entity in data.entities}
    if len(entities) != len(data.entities):
        raise BackupBookError("backup_notes_mismatch")
    if data.current_position is not None and data.current_position not in paragraphs:
        raise BackupBookError("backup_progress_invalid")
    for entity in data.entities:
        if entity.first_position not in paragraphs:
            raise BackupBookError("backup_notes_mismatch")
        for alias in entity.aliases:
            if (
                alias.first_position not in paragraphs
                or alias.first_position < entity.first_position
            ):
                raise BackupBookError("backup_notes_mismatch")
    for fact in data.facts:
        entity = entities.get(fact.entity_id)
        paragraph = paragraphs.get(fact.position)
        chapter = chapters.get(fact.chapter_index)
        evidence_in_position = paragraph is not None and _excerpt_supported(
            fact.source_excerpt, fact.position, paragraphs
        )
        if (
            entity is None
            or paragraph is None
            or chapter is None
            or paragraph.chapter_id != chapter.id
            or fact.position < entity.first_position
            or not evidence_in_position
            or (
                fact.image_position is not None
                and not chapter.start_position <= fact.image_position <= chapter.end_position
            )
        ):
            raise BackupBookError("backup_notes_mismatch")
    for relation in data.relationships:
        first = entities.get(relation.entity_a_id)
        second = entities.get(relation.entity_b_id)
        if (
            first is None
            or second is None
            or relation.position not in paragraphs
            or relation.position < max(first.first_position, second.first_position)
        ):
            raise BackupBookError("backup_notes_mismatch")
    proposal_keys = [(item.entity_type, item.name_a, item.name_b) for item in data.merge_proposals]
    if len(set(proposal_keys)) != len(proposal_keys) or any(
        item.position not in paragraphs for item in data.merge_proposals
    ):
        raise BackupBookError("backup_notes_mismatch")
    _validate_summaries(data, chapters, entities)
    for job in data.jobs:
        _validate_job(job, chapters, paragraphs)
        if job.type == "extraction" and job.status == "error":
            _validate_resume_settings(job, chapters, paragraphs)


def _validate_summaries(
    data: BackupBook, chapters: dict[int, Chapter], entities: dict[str, BackupEntity]
) -> None:
    """A summary sits at its chapter's end, belongs to a known entity (or the story or the
    chapter itself), and its chapter has a summary checkpoint, so nothing is shown before
    it was known."""
    checkpoint_chapters = [item.chapter_index for item in data.summary_checkpoints]
    if len(set(checkpoint_chapters)) != len(checkpoint_chapters) or any(
        index not in chapters for index in checkpoint_chapters
    ):
        raise BackupBookError("backup_notes_mismatch")
    keys = [(item.entity_id, item.chapter_index) for item in data.summaries]
    if len(set(keys)) != len(keys):
        raise BackupBookError("backup_notes_mismatch")
    for summary in data.summaries:
        chapter = chapters.get(summary.chapter_index)
        entity = entities.get(summary.entity_id) if summary.entity_id is not None else None
        if (
            chapter is None
            or summary.chapter_index not in checkpoint_chapters
            or summary.position != chapter.end_position
            or (summary.entity_id is not None and entity is None)
            or (entity is not None and entity.first_position > summary.position)
        ):
            raise BackupBookError("backup_notes_mismatch")
    chapter_keys = [item.chapter_index for item in data.chapter_summaries]
    if len(set(chapter_keys)) != len(chapter_keys):
        raise BackupBookError("backup_notes_mismatch")
    for item in data.chapter_summaries:
        chapter = chapters.get(item.chapter_index)
        if (
            chapter is None
            or item.chapter_index not in checkpoint_chapters
            or item.position != chapter.end_position
        ):
            raise BackupBookError("backup_notes_mismatch")


def _validate_resume_settings(
    job: BackupJob, chapters: dict[int, Chapter], paragraphs: dict[int, Paragraph]
) -> None:
    expected = {}
    try:
        for index, chapter in chapters.items():
            chapter_paragraphs = sorted(
                (
                    paragraph
                    for paragraph in paragraphs.values()
                    if paragraph.chapter_id == chapter.id
                ),
                key=lambda paragraph: paragraph.position,
            )
            for block_index, block in enumerate(_make_blocks(chapter_paragraphs, get_settings())):
                expected[index, block_index] = (block[0].position, len(block))
    except ExtractionBookNotReadyError as error:
        raise BackupBookError("backup_checkpoint_incompatible") from error
    for checkpoint in job.extraction_checkpoints:
        key = (checkpoint.chapter_index, checkpoint.block_index)
        if expected.get(key) != (checkpoint.first_paragraph_position, checkpoint.paragraph_count):
            raise BackupBookError("backup_checkpoint_incompatible")


def _normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def _excerpt_supported(excerpt: str, position: int, paragraphs: dict[int, Paragraph]) -> bool:
    """Whether the fact's paragraph carries the excerpt, as extraction accepts it.

    Extraction also stores "a … b" or "a ..." when the parts lie in the fact's
    paragraph or earlier; a part the model altered can match nothing. A non-fiction
    fact can follow its whole excerpt: it starts where its entry is first named. A
    part must never be found only later in the chapter, which would show the fact
    before its evidence. Later chapters do not count: the model never saw them.
    """
    paragraph = paragraphs[position]
    if _normalize(excerpt) in _normalize(paragraph.text):
        return True
    parts = [_normalize(part) for part in excerpt_parts(excerpt)]
    chapter_texts = {
        other.position: _normalize(other.text)
        for other in paragraphs.values()
        if other.chapter_id == paragraph.chapter_id
    }
    first_uses = [
        min((other for other, content in chapter_texts.items() if part in content), default=None)
        for part in parts
    ]
    located = [first_use for first_use in first_uses if first_use is not None]
    return bool(located) and max(located) <= position


def _validate_job(
    job: BackupJob, chapters: dict[int, Chapter], paragraphs: dict[int, Paragraph]
) -> None:
    checkpoints = job.extraction_checkpoints
    if job.type != "extraction" and checkpoints:
        raise BackupBookError("backup_job_inconsistent")
    if job.type == "extraction":
        if job.min_chapter_index not in chapters or (
            job.max_chapter_index is not None
            and (
                job.max_chapter_index not in chapters
                or job.max_chapter_index < job.min_chapter_index
            )
        ):
            raise BackupBookError("backup_job_inconsistent")
        ordered_chapters = sorted(
            index
            for index in chapters
            if index >= job.min_chapter_index
            and (job.max_chapter_index is None or index <= job.max_chapter_index)
        )
    else:
        ordered_chapters = sorted(chapters)
    chapter_offset = 0
    next_position = chapters[ordered_chapters[0]].start_position if ordered_chapters else 0
    next_block = 0
    for checkpoint in checkpoints:
        while chapter_offset < len(ordered_chapters):
            chapter = chapters[ordered_chapters[chapter_offset]]
            if next_position <= chapter.end_position:
                break
            chapter_offset += 1
            next_block = 0
            if chapter_offset < len(ordered_chapters):
                next_position = chapters[ordered_chapters[chapter_offset]].start_position
        if chapter_offset == len(ordered_chapters):
            raise BackupBookError("backup_job_inconsistent")
        chapter = chapters[ordered_chapters[chapter_offset]]
        end = next_position + checkpoint.paragraph_count
        if (
            checkpoint.chapter_index != chapter.index
            or checkpoint.block_index != next_block
            or checkpoint.first_paragraph_position != next_position
            or end - 1 > chapter.end_position
        ):
            raise BackupBookError("backup_job_inconsistent")
        block = [paragraphs.get(position) for position in range(next_position, end)]
        if any(paragraph is None or paragraph.chapter_id != chapter.id for paragraph in block):
            raise BackupBookError("backup_job_inconsistent")
        try:
            extraction = ChapterExtraction.model_validate_json(checkpoint.result_json)
        except ValidationError as error:
            raise BackupBookError("backup_job_inconsistent") from error
        if checkpoint.skipped and any(
            (extraction.entities, extraction.aliases, extraction.facts, extraction.relationships)
        ):
            raise BackupBookError("backup_job_inconsistent")
        if checkpoint.item_yield_json is not None:
            if checkpoint.skipped:
                raise BackupBookError("backup_job_inconsistent")
            try:
                ExtractionYield.model_validate_json(checkpoint.item_yield_json)
            except ValidationError as error:
                raise BackupBookError("backup_job_inconsistent") from error
        if checkpoint.second_pass_item_yield_json is not None:
            if checkpoint.skipped or checkpoint.second_pass_skipped:
                raise BackupBookError("backup_job_inconsistent")
            try:
                ExtractionYield.model_validate_json(checkpoint.second_pass_item_yield_json)
            except ValidationError as error:
                raise BackupBookError("backup_job_inconsistent") from error
        next_position = end
        next_block += 1
    last = checkpoints[-1] if checkpoints else None
    if (
        job.last_completed_chapter_index != (last.chapter_index if last else None)
        or job.last_completed_block_index != (last.block_index if last else None)
        or job.input_tokens < sum(item.input_tokens for item in checkpoints)
        or job.output_tokens < sum(item.output_tokens for item in checkpoints)
    ):
        raise BackupBookError("backup_job_inconsistent")
    if job.type == "extraction" and job.status == "completed":
        if not ordered_chapters or next_position <= chapters[ordered_chapters[-1]].end_position:
            raise BackupBookError("backup_job_inconsistent")


def _replace_book(session: Session, data: BackupBook, book: Book) -> None:
    chapter_ids = {
        chapter.index: chapter.id
        for chapter in session.scalars(select(Chapter).where(Chapter.book_id == book.id))
    }
    session.execute(delete(EntitySummary).where(EntitySummary.book_id == book.id))
    session.execute(delete(SummaryCheckpoint).where(SummaryCheckpoint.book_id == book.id))
    session.execute(delete(ChapterSummary).where(ChapterSummary.book_id == book.id))
    session.execute(delete(EntityMergeProposal).where(EntityMergeProposal.book_id == book.id))
    session.execute(delete(Entity).where(Entity.book_id == book.id))
    session.execute(delete(Job).where(Job.book_id == book.id))
    session.flush()
    book.title = data.title
    book.author = data.author
    book.language = data.language
    book.created_at = data.created_at
    book.status = data.status
    book.current_position = data.current_position
    book.kind = data.kind.value
    book.subject = data.subject.value if data.subject else None
    book.whole_book_lookup = data.whole_book_lookup
    entity_map = {}
    for item in data.entities:
        entity = Entity(
            book_id=book.id,
            type=item.type.value,
            canonical_name=item.canonical_name,
            first_position=item.first_position,
            aliases=[EntityAlias(**alias.model_dump()) for alias in item.aliases],
        )
        session.add(entity)
        entity_map[item.id] = entity
    session.flush()
    for item in data.facts:
        values = item.model_dump(exclude={"entity_id", "chapter_index"})
        session.add(
            Fact(
                book_id=book.id,
                entity_id=entity_map[item.entity_id].id,
                chapter_id=chapter_ids[item.chapter_index],
                **values,
            )
        )
    for item in data.relationships:
        session.add(
            Relationship(
                book_id=book.id,
                entity_a_id=entity_map[item.entity_a_id].id,
                entity_b_id=entity_map[item.entity_b_id].id,
                label=item.label,
                position=item.position,
            )
        )
    for item in data.summaries:
        session.add(
            EntitySummary(
                book_id=book.id,
                entity_id=None if item.entity_id is None else entity_map[item.entity_id].id,
                chapter_id=chapter_ids[item.chapter_index],
                position=item.position,
                text=item.text,
            )
        )
    for item in data.chapter_summaries:
        session.add(
            ChapterSummary(
                book_id=book.id,
                chapter_id=chapter_ids[item.chapter_index],
                position=item.position,
                text=item.text,
                key_points=item.key_points,
            )
        )
    for item in data.summary_checkpoints:
        session.add(
            SummaryCheckpoint(
                book_id=book.id,
                chapter_id=chapter_ids[item.chapter_index],
                **item.model_dump(exclude={"chapter_index"}),
            )
        )
    session.add_all(
        EntityMergeProposal(book_id=book.id, **item.model_dump(mode="json"))
        for item in data.merge_proposals
    )
    for item in data.jobs:
        values = item.model_dump(exclude={"extraction_checkpoints"})
        job = Job(book_id=book.id, **values)
        job.extraction_checkpoints = [
            ExtractionCheckpoint(**checkpoint.model_dump())
            for checkpoint in item.extraction_checkpoints
        ]
        session.add(job)


def _check_series_conflicts(
    session: Session, backup: LibraryBackup, targets: dict[str, Book]
) -> None:
    restored_ids = {targets[item.source_hash].id for item in backup.books}
    existing = {series.name.casefold(): series for series in session.scalars(select(Series))}
    for item in backup.books:
        series = existing.get(item.series_name.casefold()) if item.series_name else None
        if series is None:
            continue
        holder = session.scalar(
            select(SeriesVolume.book_id).where(
                SeriesVolume.series_id == series.id,
                SeriesVolume.volume == item.series_volume,
                SeriesVolume.book_id.not_in(restored_ids),
            )
        )
        if holder is not None:
            raise _error(
                409,
                "backup_series_conflict",
                "A volume number in the backup is already used by another book.",
            )
        mixed = session.scalar(
            select(SeriesVolume.book_id)
            .join(Book, Book.id == SeriesVolume.book_id)
            .where(
                SeriesVolume.series_id == series.id,
                SeriesVolume.book_id.not_in(restored_ids),
                Book.kind != item.kind.value,
            )
        )
        if mixed is not None:
            raise _error(
                409,
                "backup_series_kind_mismatch",
                "A series in the backup contains books of another kind.",
            )


def _restore_series(session: Session, backup: LibraryBackup, targets: dict[str, Book]) -> None:
    # Clearing first lets restored books exchange their volume numbers.
    for item in backup.books:
        membership = targets[item.source_hash].series_membership
        if membership is not None:
            session.delete(membership)
            targets[item.source_hash].series_membership = None
    session.flush()
    declared = {series.name.casefold(): series.name for series in backup.series}
    series_by_name = {series.name.casefold(): series for series in session.scalars(select(Series))}
    for item in backup.books:
        if item.series_name is None or item.series_volume is None:
            continue
        key = item.series_name.casefold()
        series = series_by_name.get(key)
        if series is None:
            series = Series(name=declared[key])
            session.add(series)
            series_by_name[key] = series
        targets[item.source_hash].series_membership = SeriesVolume(
            series=series, volume=item.series_volume
        )


def _restore_entity_links(
    session: Session, backup: LibraryBackup, targets: dict[str, Book]
) -> None:
    """Replace the corrections that involve a restored book with those of the backup."""
    restored_ids = [targets[item.source_hash].id for item in backup.books]
    session.execute(
        delete(EntityLink).where(
            EntityLink.book_a_id.in_(restored_ids) | EntityLink.book_b_id.in_(restored_ids)
        )
    )
    session.add_all(
        EntityLink.between(
            kind=item.kind,
            entity_type=item.entity_type.value,
            first=(targets[item.book_a].id, item.name_a),
            second=(targets[item.book_b].id, item.name_b),
            position=item.position,
        )
        for item in backup.entity_links
    )


@router.post("", response_model=RestoreResponse)
def import_backup(
    file: UploadFile = File(...), session: Session = Depends(get_session)
) -> RestoreResponse:
    content = file.file.read(_backup_size_limit() + 1)
    if len(content) > _backup_size_limit():
        raise _error(413, "backup_too_large", "Backup exceeds the upload limit.")
    try:
        backup = LibraryBackup.model_validate_json(content)
    except ValidationError as error:
        raise _error(422, "invalid_backup", "Invalid or unsupported backup.") from error
    _lock_library(session)
    _check_quiescent(session)
    try:
        hashes = [item.source_hash for item in backup.books]
        if len(set(hashes)) != len(hashes):
            raise ValueError("Duplicate book")
        targets = {book.source_hash: book for book in session.scalars(select(Book))}
        for item in backup.books:
            book = targets.get(item.source_hash)
            if book is None:
                raise _error(409, "backup_book_missing", "A matching EPUB must be uploaded first.")
            try:
                _validate_book(session, item, book)
            except BackupBookError as error:
                raise _book_error(error, book, restoring=True) from error
        _check_series_conflicts(session, backup, targets)
        for item in backup.books:
            _replace_book(session, item, targets[item.source_hash])
        _restore_series(session, backup, targets)
        _restore_entity_links(session, backup, targets)
        session.commit()
    except (ValueError, IntegrityError) as error:
        session.rollback()
        raise _error(
            422, "invalid_backup", "Backup contains invalid data or references."
        ) from error
    return RestoreResponse(restored=len(backup.books))
