from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, exists, or_, select
from sqlalchemy.orm import Session

from app.extraction_jobs import ExtractionBookNotReadyError, ExtractionJobAlreadyActiveError
from app.models import (
    Book,
    Chapter,
    Entity,
    EntityAlias,
    EntityLink,
    EntityMergeProposal,
    Event,
    ExtractionCheckpoint,
    Fact,
    Job,
    Relationship,
)
from app.summaries import discard_summaries_from


@dataclass(frozen=True)
class DiscardedRange:
    """Chapter range whose notes were discarded; None as maximum means up to the last chapter."""

    min_chapter_index: int
    max_chapter_index: int | None


def discard_extraction_range(
    session: Session,
    book_id: str,
    *,
    min_chapter_index: int,
    max_chapter_index: int | None,
) -> DiscardedRange:
    """Delete extracted notes, jobs, and checkpoints of a chapter range.

    The range grows to cover every extraction job that overlaps it, because a job's
    checkpoints must stay contiguous and cannot be trimmed. Summaries are discarded from
    the range start to the end of the book, because later ones build on earlier ones; the
    next extraction run rebuilds them. Book text and the reading position are never
    touched.
    """
    book = session.get(Book, book_id)
    if book is None:
        raise ExtractionBookNotReadyError("Buch nicht gefunden.")
    chapters = list(
        session.scalars(
            select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.index, Chapter.id)
        )
    )
    indexes = {chapter.index for chapter in chapters}
    if (
        min_chapter_index not in indexes
        or (max_chapter_index is not None and max_chapter_index not in indexes)
        or (max_chapter_index is not None and min_chapter_index > max_chapter_index)
    ):
        raise ExtractionBookNotReadyError("Der ausgewählte Kapitelbereich ist ungültig.")

    jobs = list(
        session.scalars(select(Job).where(Job.book_id == book_id, Job.type == "extraction"))
    )
    now = datetime.now(UTC)
    for job in jobs:
        lease = job.lease_expires_at
        if lease is not None and lease.tzinfo is None:
            lease = lease.replace(tzinfo=UTC)
        if job.status == "pending" or (
            job.status == "running" and lease is not None and lease > now
        ):
            raise ExtractionJobAlreadyActiveError(
                "Für dieses Buch läuft bereits ein Extraktionsjob."
            )

    discarded = _expand_to_overlapping_jobs(jobs, min_chapter_index, max_chapter_index)
    last_index = chapters[-1].index
    end_index = last_index if discarded.max_chapter_index is None else discarded.max_chapter_index
    start_position = next(
        c.start_position for c in chapters if c.index == discarded.min_chapter_index
    )
    end_position = next(c.end_position for c in chapters if c.index == end_index)

    session.execute(
        delete(ExtractionCheckpoint).where(
            ExtractionCheckpoint.job_id.in_(
                [job.id for job in jobs if _overlaps(job, discarded)]
            )
        )
    )
    for job in jobs:
        if _overlaps(job, discarded):
            session.delete(job)

    discard_summaries_from(session, book_id, start_position)
    in_range = (Fact.position >= start_position, Fact.position <= end_position)
    session.execute(delete(Fact).where(Fact.book_id == book_id, *in_range))
    session.execute(
        delete(Relationship).where(
            Relationship.book_id == book_id,
            Relationship.position >= start_position,
            Relationship.position <= end_position,
        )
    )
    session.execute(
        delete(Event).where(
            Event.book_id == book_id,
            Event.position >= start_position,
            Event.position <= end_position,
        )
    )
    session.execute(
        delete(EntityAlias).where(
            EntityAlias.first_position >= start_position,
            EntityAlias.first_position <= end_position,
            EntityAlias.entity_id.in_(select(Entity.id).where(Entity.book_id == book_id)),
        )
    )
    session.execute(
        delete(EntityLink).where(
            EntityLink.book_a_id == book_id,
            EntityLink.book_b_id == book_id,
            EntityLink.position >= start_position,
            EntityLink.position <= end_position,
        )
    )
    session.execute(
        delete(EntityMergeProposal).where(
            EntityMergeProposal.book_id == book_id,
            EntityMergeProposal.position >= start_position,
            EntityMergeProposal.position <= end_position,
        )
    )
    # An entity first seen in the range stays while notes outside the range still refer to it.
    session.execute(
        delete(Entity).where(
            Entity.book_id == book_id,
            Entity.first_position >= start_position,
            Entity.first_position <= end_position,
            ~exists().where(Fact.entity_id == Entity.id),
            ~exists().where(
                or_(
                    Relationship.entity_a_id == Entity.id,
                    Relationship.entity_b_id == Entity.id,
                )
            ),
            ~exists().where(EntityAlias.entity_id == Entity.id),
        )
    )
    book.status = "parsed"
    session.commit()
    return discarded


def _job_upper_bound(job: Job) -> float:
    return float("inf") if job.max_chapter_index is None else job.max_chapter_index


def _overlaps(job: Job, discarded: DiscardedRange) -> bool:
    upper = float("inf") if discarded.max_chapter_index is None else discarded.max_chapter_index
    return job.min_chapter_index <= upper and discarded.min_chapter_index <= _job_upper_bound(job)


def _expand_to_overlapping_jobs(
    jobs: list[Job], min_chapter_index: int, max_chapter_index: int | None
) -> DiscardedRange:
    current = DiscardedRange(min_chapter_index, max_chapter_index)
    changed = True
    while changed:
        changed = False
        for job in jobs:
            if not _overlaps(job, current):
                continue
            new_min = min(current.min_chapter_index, job.min_chapter_index)
            new_max = (
                None
                if current.max_chapter_index is None or job.max_chapter_index is None
                else max(current.max_chapter_index, job.max_chapter_index)
            )
            expanded = DiscardedRange(new_min, new_max)
            if expanded != current:
                current = expanded
                changed = True
    return current
