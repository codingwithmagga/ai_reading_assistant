from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chapter, ExtractionCheckpoint, Job
from app.schemas import ExtractionCoverageChapterResponse


def extraction_coverage(session: Session, book_id: str) -> list[ExtractionCoverageChapterResponse]:
    """How much of each chapter all extraction jobs of the book have processed.

    A skipped block left no notes, so its paragraphs count as not extracted.
    """
    extracted_positions: defaultdict[int, set[int]] = defaultdict(set)
    blocks = session.execute(
        select(
            ExtractionCheckpoint.chapter_index,
            ExtractionCheckpoint.first_paragraph_position,
            ExtractionCheckpoint.paragraph_count,
        )
        .join(Job, Job.id == ExtractionCheckpoint.job_id)
        .where(
            Job.book_id == book_id,
            Job.type == "extraction",
            ExtractionCheckpoint.skipped.is_(False),
        )
    )
    for chapter_index, first_position, paragraph_count in blocks:
        extracted_positions[chapter_index].update(
            range(first_position, first_position + paragraph_count)
        )
    chapters = session.scalars(
        select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.index, Chapter.id)
    )
    return [
        ExtractionCoverageChapterResponse(
            chapter_index=chapter.index,
            chapter_title=chapter.title,
            paragraph_count=chapter.end_position - chapter.start_position + 1,
            extracted_paragraph_count=len(extracted_positions[chapter.index]),
        )
        for chapter in chapters
    ]
