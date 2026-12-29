"""Rolling summaries: after a chapter, merge each entity's previous summary with its new facts.

An entry of a non-fiction book is written afresh from all facts up to the chapter's end
instead: a chapter usually adds one detail of a broad term, and merging it into the previous
text over and over narrows the entry to the latest chapters (#175).

The call also gets the block narrations of the chapter (and of chapters since the last
story recap) as context, and combines the current chapter's narrations into a chapter
summary. Every summary is stored at the end position of its chapter, and the input holds
only facts and narrations with `position <= chapter end`, so it never contains anything
the reader learns later.
"""

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Subquery

from app.config import Settings
from app.extraction_schemas import ChapterExtraction, EntityType, FactKind
from app.lookup import (
    get_fact_images,
    get_image_segments,
    list_entities_at_position,
    other_names,
    shown_name,
)
from app.models import (
    Book,
    Chapter,
    ChapterSummary,
    Entity,
    EntitySummary,
    ExtractionCheckpoint,
    Fact,
    Job,
    SummaryCheckpoint,
)
from app.note_images import (
    marked_image_positions,
    number_images,
    replace_image_markers,
)
from app.schemas import BookKind
from app.summarizer import ChapterSummarizer, InvalidSummaryOutputError
from app.summary_schemas import (
    ChapterContext,
    EntitySummaryInput,
    StoryEvent,
    StorySummaryInput,
    SummaryFact,
    SummaryImage,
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
    extracted = fully_extracted_chapter_indexes(session, book_id, current_job_id)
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
    images = _ChapterImages(session, book_id, chapter)
    entities, entity_ids = _entity_inputs(session, book_id, chapter, kind, images)
    own_images = {
        entity.reference: images.positions(item.image_ref for item in entity.images)
        for entity in entities
    }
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
                author=book.author,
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
                    text=replace_image_markers(item.summary, own_images[item.entity_ref]),
                )
            )
        if response.summaries.story_summary is not None:
            session.add(
                EntitySummary(
                    book_id=book_id,
                    entity_id=None,
                    chapter_id=chapter.id,
                    position=chapter.end_position,
                    text=replace_image_markers(response.summaries.story_summary, {}),
                )
            )
        if response.summaries.chapter_summary is not None:
            session.add(
                ChapterSummary(
                    book_id=book_id,
                    chapter_id=chapter.id,
                    position=chapter.end_position,
                    text=replace_image_markers(response.summaries.chapter_summary, {}),
                    key_points=(
                        None
                        if response.key_points is None
                        else [replace_image_markers(point, {}) for point in response.key_points]
                    ),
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


def fully_extracted_chapter_indexes(
    session: Session, book_id: str, current_job_id: str | None
) -> set[int]:
    """Chapters with checkpoints for all their blocks.

    The current job (`None` for no job) calls this only after finishing a chapter, and a
    completed job covers whole chapters; the last chapter of an unfinished job may still
    miss blocks.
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
    session: Session, book_id: str, chapter: Chapter, kind: BookKind, images: "_ChapterImages"
) -> tuple[list[EntitySummaryInput], dict[str, str]]:
    """Entities with facts newer than their latest summary before this chapter.

    A novel's entity comes with its previous summary and these newer facts: usually those of
    this chapter, after a skipped step also those of the skipped chapters. A non-fiction
    entity comes with all its facts up to the end of this chapter and no previous summary.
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
            _summary_fact(fact, chapter_index, images)
        )
    if kind is BookKind.NONFICTION:
        facts = _facts_up_to(session, chapter, list(entities), images)
        previous: dict[str, str] = {}
    else:
        previous = _previous_summaries(session, latest, list(entities))
    visible_aliases = {
        entity.id: aliases
        for entity, aliases in list_entities_at_position(
            session, book_id=book_id, position=chapter.end_position
        )
    }

    inputs: list[EntitySummaryInput] = []
    entity_ids: dict[str, str] = {}
    for number, entity in enumerate(entities.values()):
        reference = f"e{number}"
        entity_ids[reference] = entity.id
        previous_summary = previous.get(entity.id)
        inputs.append(
            EntitySummaryInput(
                reference=reference,
                canonical_name=shown_name(entity, visible_aliases[entity.id]),
                entity_type=EntityType(entity.type),
                aliases=other_names(entity, visible_aliases[entity.id]),
                previous_summary=(
                    None
                    if previous_summary is None
                    else replace_image_markers(previous_summary, images.refs_by_position)
                ),
                new_facts=facts[entity.id],
                images=images.inputs(
                    [fact.image_ref for fact in facts[entity.id]], previous_summary
                ),
            )
        )
    return inputs, entity_ids


class _ChapterImages:
    """The images facts point to up to a chapter's end, under short references for one call."""

    def __init__(self, session: Session, book_id: str, chapter: Chapter) -> None:
        paragraphs = get_fact_images(session, book_id=book_id, position=chapter.end_position)
        descriptions = {
            position: "\n".join(
                filter(None, ("".join(_texts(segments, False)), "".join(_texts(segments, True))))
            )
            for position, segments in get_image_segments(
                session,
                book_id=book_id,
                paragraphs=paragraphs.values(),
                position=chapter.end_position,
            ).items()
        }
        self._position_by_ref = number_images(sorted(descriptions))
        self._descriptions = descriptions
        self.refs_by_position = {
            str(position): ref for ref, position in self._position_by_ref.items()
        }

    def ref_of(self, fact: Fact) -> str | None:
        return self.refs_by_position.get(str(fact.image_position))

    def inputs(
        self, fact_refs: Iterable[str | None], previous_summary: str | None
    ) -> list[SummaryImage]:
        refs = set(fact_refs) | {
            self.refs_by_position.get(str(position))
            for position in marked_image_positions(previous_summary or "")
        }
        return [
            SummaryImage(image_ref=ref, description=self._descriptions[position])
            for ref, position in self._position_by_ref.items()
            if ref in refs
        ]

    def positions(self, refs: Iterable[str]) -> dict[str, str]:
        """What the markers with these references are stored as."""
        return {ref: str(self._position_by_ref[ref]) for ref in refs}


def _texts(segments: Sequence[Mapping[str, object]], caption: bool) -> list[str]:
    return [str(item["text"]) for item in segments if bool(item.get("caption")) is caption]


def _summary_fact(fact: Fact, chapter_index: int, images: _ChapterImages) -> SummaryFact:
    return SummaryFact(
        text=fact.text,
        kind=FactKind(fact.kind),
        chapter_index=chapter_index,
        image_ref=images.ref_of(fact),
    )


def _facts_up_to(
    session: Session, chapter: Chapter, entity_ids: Sequence[str], images: "_ChapterImages"
) -> dict[str, list[SummaryFact]]:
    """All facts of the entities up to the chapter's end, in reading order."""
    rows = session.execute(
        select(Fact, Chapter.index)
        .join(Chapter, Chapter.id == Fact.chapter_id)
        .where(Fact.entity_id.in_(entity_ids), Fact.position <= chapter.end_position)
        .order_by(Fact.position, Fact.id)
    )
    facts: dict[str, list[SummaryFact]] = {}
    for fact, chapter_index in rows:
        facts.setdefault(fact.entity_id, []).append(
            _summary_fact(fact, chapter_index, images)
        )
    return facts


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
        select(Fact.text, Entity)
        .join(Entity, Entity.id == Fact.entity_id)
        .where(
            Fact.book_id == book_id,
            Fact.chapter_id == chapter.id,
            Fact.kind == FactKind.EVENT.value,
            Entity.first_position <= chapter.end_position,
        )
        .order_by(Fact.position, Fact.id)
    )
    names = {
        entity.id: shown_name(entity, aliases)
        for entity, aliases in list_entities_at_position(
            session, book_id=book_id, position=chapter.end_position
        )
    }
    return [
        StoryEvent(entity_name=names[entity.id], text=text, chapter_index=chapter.index)
        for text, entity in rows
    ]
