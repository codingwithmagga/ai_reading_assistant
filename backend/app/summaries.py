"""Rolling summaries: after a chapter, merge each entity's previous summary with its new facts.

The call also gets the block narrations of the chapter (and of chapters since the last
story recap) as context, and combines the current chapter's narrations into a chapter
summary. Every summary is stored at the end position of its chapter, and the input holds
only facts and narrations with `position <= chapter end`, so it never contains anything
the reader learns later.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Subquery

from app.config import Settings
from app.extraction_schemas import ChapterExtraction, EntityType, FactKind
from app.models import (
    Book,
    Chapter,
    ChapterSummary,
    Entity,
    EntityAlias,
    EntitySummary,
    ExtractionCheckpoint,
    Fact,
    Job,
    SummaryCheckpoint,
)
from app.schemas import BookKind
from app.summarizer import ChapterSummarizer, InvalidSummaryOutputError
from app.summary_schemas import (
    ChapterContext,
    EntitySummaryInput,
    StoryEvent,
    StorySummaryInput,
    SummaryFact,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChapterSummaryOutcome:
    skipped: bool
    input_tokens: int
    output_tokens: int


def pending_summary_chapters(
    session: Session,
    book_id: str,
    *,
    current_job_id: str,
    max_chapter_index: int | None,
) -> list[Chapter]:
    """Fully extracted chapters, in reading order, whose summary step has not run yet."""
    extracted = _fully_extracted_chapter_indexes(session, book_id, current_job_id)
    summarized = select(SummaryCheckpoint.chapter_id).where(SummaryCheckpoint.book_id == book_id)
    query = select(Chapter).where(
        Chapter.book_id == book_id,
        Chapter.index.in_(extracted),
        Chapter.id.not_in(summarized),
    )
    if max_chapter_index is not None:
        query = query.where(Chapter.index <= max_chapter_index)
    return list(session.scalars(query.order_by(Chapter.index)))


def summarize_chapter(
    session: Session,
    book: Book,
    chapter: Chapter,
    summarizer: ChapterSummarizer,
    settings: Settings,
) -> ChapterSummaryOutcome:
    """Add the chapter's summaries and its checkpoint to the session; the caller commits.

    An answer that stays invalid marks the chapter as skipped instead of failing: its
    facts are newer than every stored summary, so the next chapter's step picks them up.
    """
    book_id = book.id
    kind = BookKind(book.kind)
    session.execute(delete(EntitySummary).where(EntitySummary.chapter_id == chapter.id))
    session.execute(delete(ChapterSummary).where(ChapterSummary.chapter_id == chapter.id))
    entities, entity_ids = _entity_inputs(session, book_id, chapter)
    previous_story, chapters = _story_context(session, book_id, chapter)
    story = StorySummaryInput(previous_summary=previous_story) if chapters else None
    current = chapters[-1] if chapters and chapters[-1].chapter_index == chapter.index else None
    write_chapter_summary = current is not None and bool(current.narration)
    limit = settings.summary_entity_limit
    batches = [entities[start : start + limit] for start in range(0, len(entities), limit)]
    if not batches and (story is not None or write_chapter_summary):
        batches = [[]]

    skipped = False
    input_tokens = output_tokens = 0
    for batch_index, batch in enumerate(batches):
        first_batch = batch_index == 0
        try:
            response = summarizer.summarize_with_usage(
                kind=kind,
                chapter_title=chapter.title,
                chapters=chapters,
                entities=batch,
                story=story if first_batch else None,
                write_chapter_summary=write_chapter_summary and first_batch,
            )
        except InvalidSummaryOutputError as error:
            logger.warning("Summary skipped: chapter=%s batch=%s", chapter.index, batch_index)
            skipped = True
            input_tokens += error.input_tokens
            output_tokens += error.output_tokens
            continue
        input_tokens += response.input_tokens
        output_tokens += response.output_tokens
        for item in response.summaries.entities:
            session.add(
                EntitySummary(
                    book_id=book_id,
                    entity_id=entity_ids[item.entity_ref],
                    chapter_id=chapter.id,
                    position=chapter.end_position,
                    text=item.summary,
                )
            )
        if response.summaries.story_summary is not None:
            session.add(
                EntitySummary(
                    book_id=book_id,
                    entity_id=None,
                    chapter_id=chapter.id,
                    position=chapter.end_position,
                    text=response.summaries.story_summary,
                )
            )
        if response.summaries.chapter_summary is not None:
            session.add(
                ChapterSummary(
                    book_id=book_id,
                    chapter_id=chapter.id,
                    position=chapter.end_position,
                    text=response.summaries.chapter_summary,
                    key_points=response.key_points,
                )
            )

    session.add(
        SummaryCheckpoint(
            book_id=book_id,
            chapter_id=chapter.id,
            skipped=skipped,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
    )
    return ChapterSummaryOutcome(skipped, input_tokens, output_tokens)


def discard_summaries_from(session: Session, book_id: str, start_position: int) -> None:
    """Delete summaries from a position on. Later summaries build on earlier ones, so they
    go too and are rebuilt by the next extraction run."""
    session.execute(
        delete(EntitySummary).where(
            EntitySummary.book_id == book_id, EntitySummary.position >= start_position
        )
    )
    session.execute(
        delete(ChapterSummary).where(
            ChapterSummary.book_id == book_id, ChapterSummary.position >= start_position
        )
    )
    session.execute(
        delete(SummaryCheckpoint).where(
            SummaryCheckpoint.chapter_id.in_(
                select(Chapter.id).where(
                    Chapter.book_id == book_id, Chapter.start_position >= start_position
                )
            )
        )
    )


def discard_skipped_summaries(session: Session, book_id: str) -> None:
    """Forget skipped summary steps so that the next run tries them again."""
    skipped_chapters = select(SummaryCheckpoint.chapter_id).where(
        SummaryCheckpoint.book_id == book_id, SummaryCheckpoint.skipped.is_(True)
    )
    session.execute(delete(EntitySummary).where(EntitySummary.chapter_id.in_(skipped_chapters)))
    session.execute(
        delete(ChapterSummary).where(ChapterSummary.chapter_id.in_(skipped_chapters))
    )
    session.execute(
        delete(SummaryCheckpoint).where(
            SummaryCheckpoint.book_id == book_id, SummaryCheckpoint.skipped.is_(True)
        )
    )


def _fully_extracted_chapter_indexes(
    session: Session, book_id: str, current_job_id: str
) -> set[int]:
    """Chapters with checkpoints for all their blocks.

    The current job calls this only after finishing a chapter, and a completed job covers
    whole chapters; the last chapter of an unfinished job may still miss blocks.
    """
    indexes: set[int] = set()
    jobs = session.scalars(
        select(Job).where(Job.book_id == book_id, Job.type == "extraction")
    )
    for job in jobs:
        job_indexes = set(
            session.scalars(
                select(ExtractionCheckpoint.chapter_index)
                .where(ExtractionCheckpoint.job_id == job.id)
                .distinct()
            )
        )
        if job_indexes and job.status != "completed" and job.id != current_job_id:
            job_indexes.discard(max(job_indexes))
        indexes |= job_indexes
    return indexes


def _entity_inputs(
    session: Session, book_id: str, chapter: Chapter
) -> tuple[list[EntitySummaryInput], dict[str, str]]:
    """Entities with facts newer than their latest summary before this chapter.

    Usually these are the facts of this chapter; after a skipped step they also include
    the facts of the skipped chapters.
    """
    latest = (
        select(EntitySummary.entity_id, func.max(EntitySummary.position).label("position"))
        .where(
            EntitySummary.book_id == book_id,
            EntitySummary.entity_id.is_not(None),
            EntitySummary.position < chapter.start_position,
        )
        .group_by(EntitySummary.entity_id)
        .subquery()
    )
    rows = session.execute(
        select(Fact, Entity, Chapter.index)
        .join(Entity, Entity.id == Fact.entity_id)
        .join(Chapter, Chapter.id == Fact.chapter_id)
        .outerjoin(latest, latest.c.entity_id == Fact.entity_id)
        .where(
            Fact.book_id == book_id,
            Fact.position <= chapter.end_position,
            Entity.first_position <= chapter.end_position,
            Fact.position > func.coalesce(latest.c.position, -1),
        )
        .order_by(Fact.position, Fact.id)
    ).all()

    entities: dict[str, Entity] = {}
    facts: dict[str, list[SummaryFact]] = {}
    for fact, entity, chapter_index in rows:
        entities.setdefault(entity.id, entity)
        facts.setdefault(entity.id, []).append(
            SummaryFact(text=fact.text, kind=FactKind(fact.kind), chapter_index=chapter_index)
        )
    previous = _previous_summaries(session, latest, list(entities))
    aliases = _aliases(session, list(entities), chapter.end_position)

    inputs: list[EntitySummaryInput] = []
    entity_ids: dict[str, str] = {}
    for number, entity in enumerate(entities.values()):
        reference = f"e{number}"
        entity_ids[reference] = entity.id
        inputs.append(
            EntitySummaryInput(
                reference=reference,
                canonical_name=entity.canonical_name,
                entity_type=EntityType(entity.type),
                aliases=aliases.get(entity.id, []),
                previous_summary=previous.get(entity.id),
                new_facts=facts[entity.id],
            )
        )
    return inputs, entity_ids


def _previous_summaries(
    session: Session, latest: Subquery, entity_ids: Sequence[str]
) -> dict[str, str]:
    if not entity_ids:
        return {}
    rows = session.execute(
        select(EntitySummary.entity_id, EntitySummary.text).join(
            latest,
            (latest.c.entity_id == EntitySummary.entity_id)
            & (latest.c.position == EntitySummary.position),
        ).where(EntitySummary.entity_id.in_(entity_ids))
    )
    return {entity_id: text for entity_id, text in rows}


def _aliases(session: Session, entity_ids: Sequence[str], position: int) -> dict[str, list[str]]:
    if not entity_ids:
        return {}
    aliases: dict[str, list[str]] = {}
    rows = session.execute(
        select(EntityAlias.entity_id, EntityAlias.alias)
        .where(EntityAlias.entity_id.in_(entity_ids), EntityAlias.first_position <= position)
        .order_by(EntityAlias.first_position, EntityAlias.alias)
    )
    for entity_id, alias in rows:
        aliases.setdefault(entity_id, []).append(alias)
    return aliases


def _story_context(
    session: Session, book_id: str, chapter: Chapter
) -> tuple[str | None, list[ChapterContext]]:
    """The latest story recap before this chapter, and what happened since: usually this
    chapter only, after a skipped step also the skipped chapters. Chapters with neither
    narration nor events are left out."""
    previous = session.scalar(
        select(EntitySummary)
        .where(
            EntitySummary.book_id == book_id,
            EntitySummary.entity_id.is_(None),
            EntitySummary.position < chapter.start_position,
        )
        .order_by(EntitySummary.position.desc())
        .limit(1)
    )
    since = previous.position if previous is not None else -1
    chapters = list(
        session.scalars(
            select(Chapter)
            .where(
                Chapter.book_id == book_id,
                Chapter.start_position > since,
                Chapter.index <= chapter.index,
            )
            .order_by(Chapter.index)
        )
    )
    narrations = _block_narrations(session, book_id, [c.index for c in chapters])
    contexts = []
    for item in chapters:
        narration = narrations.get(item.index, [])
        events = [] if narration else _chapter_events(session, book_id, item)
        if narration or events:
            contexts.append(
                ChapterContext(
                    chapter_index=item.index,
                    chapter_title=item.title,
                    narration=narration,
                    events=events,
                )
            )
    return (previous.text if previous is not None else None), contexts


def _block_narrations(
    session: Session, book_id: str, chapter_indexes: Sequence[int]
) -> dict[int, list[str]]:
    """Narrations of the extracted blocks, per chapter in block order. A chapter's blocks
    belong to one job, because re-extraction discards every overlapping job."""
    rows = session.execute(
        select(ExtractionCheckpoint.chapter_index, ExtractionCheckpoint.result_json)
        .join(Job, Job.id == ExtractionCheckpoint.job_id)
        .where(
            Job.book_id == book_id,
            ExtractionCheckpoint.chapter_index.in_(chapter_indexes),
            ExtractionCheckpoint.skipped.is_(False),
        )
        .order_by(ExtractionCheckpoint.chapter_index, ExtractionCheckpoint.block_index)
    )
    narrations: dict[int, list[str]] = {}
    for chapter_index, result_json in rows:
        block_summary = ChapterExtraction.model_validate_json(result_json).block_summary
        if block_summary is not None:
            narrations.setdefault(chapter_index, []).append(block_summary)
    return narrations


def _chapter_events(session: Session, book_id: str, chapter: Chapter) -> list[StoryEvent]:
    rows = session.execute(
        select(Fact.text, Entity.canonical_name)
        .join(Entity, Entity.id == Fact.entity_id)
        .where(
            Fact.book_id == book_id,
            Fact.chapter_id == chapter.id,
            Fact.kind == FactKind.EVENT.value,
            Entity.first_position <= chapter.end_position,
        )
        .order_by(Fact.position, Fact.id)
    )
    return [
        StoryEvent(entity_name=name, text=text, chapter_index=chapter.index)
        for text, name in rows
    ]
