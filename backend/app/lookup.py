from collections.abc import Collection, Iterable, Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.extraction_schemas import normalize_entity_name
from app.models import (
    Chapter,
    ChapterSummary,
    Entity,
    EntityAlias,
    EntitySummary,
    Fact,
    Paragraph,
    Relationship,
)
from app.note_images import image_segments, with_caption_below


class LookupPositionError(ValueError):
    pass


def shown_name(entity: Entity, aliases: Sequence[EntityAlias]) -> str:
    """The name an entry is shown under, given its aliases visible at the position.

    An entry stored under a description gets its proper name from the reveal on. The first
    revealed name stays; `canonical_name` itself never changes, because ids, links, and
    backups refer to it.
    """
    revealed = [alias for alias in aliases if alias.reveals_name]
    if not revealed:
        return entity.canonical_name
    return min(revealed, key=lambda alias: (alias.first_position, alias.alias)).alias


def other_names(entity: Entity, aliases: Sequence[EntityAlias]) -> list[str]:
    """All visible names of an entry except the one it is shown under."""
    shown = normalize_entity_name(shown_name(entity, aliases))
    return [
        name
        for name in (entity.canonical_name, *(alias.alias for alias in aliases))
        if normalize_entity_name(name) != shown
    ]


def validate_reading_position(session: Session, book_id: str, position: int) -> int:
    bounds = session.execute(
        select(func.min(Paragraph.position), func.max(Paragraph.position)).where(
            Paragraph.book_id == book_id
        )
    ).one()
    first_position, last_position = bounds
    if first_position is None or last_position is None:
        raise LookupPositionError("Das Buch enthält keine lesbaren Absätze.")
    if position < first_position or position > last_position:
        raise LookupPositionError(
            f"Die Leseposition muss zwischen {first_position} und {last_position} liegen."
        )
    return position


def find_entities_by_name(
    session: Session,
    *,
    book_id: str,
    query: str,
    position: int,
) -> list[Entity]:
    normalized_query = normalize_entity_name(query)
    if not normalized_query:
        return []

    entities = list(
        session.scalars(
            select(Entity)
            .where(Entity.book_id == book_id, Entity.first_position <= position)
            .order_by(Entity.first_position, Entity.canonical_name, Entity.id)
        )
    )
    matches = {
        entity.id
        for entity in entities
        if normalize_entity_name(entity.canonical_name) == normalized_query
    }

    aliases = session.execute(
        select(EntityAlias, Entity)
        .join(Entity, Entity.id == EntityAlias.entity_id)
        .where(
            Entity.book_id == book_id,
            Entity.first_position <= position,
            EntityAlias.first_position <= position,
        )
        .order_by(Entity.first_position, Entity.canonical_name, Entity.id)
    )
    matches.update(
        entity.id
        for alias, entity in aliases
        if normalize_entity_name(alias.alias) == normalized_query
    )
    return [entity for entity in entities if entity.id in matches]


def list_entities_at_position(
    session: Session,
    *,
    book_id: str,
    position: int,
    entity_type: str | None = None,
) -> list[tuple[Entity, list[EntityAlias]]]:
    entity_statement = (
        select(Entity)
        .where(Entity.book_id == book_id, Entity.first_position <= position)
        .order_by(Entity.first_position, Entity.canonical_name, Entity.id)
    )
    if entity_type is not None:
        entity_statement = entity_statement.where(Entity.type == entity_type)
    entities = list(session.scalars(entity_statement))
    if not entities:
        return []

    aliases_by_entity: dict[str, list[EntityAlias]] = {entity.id: [] for entity in entities}
    aliases = session.scalars(
        select(EntityAlias)
        .join(Entity, Entity.id == EntityAlias.entity_id)
        .where(
            Entity.book_id == book_id,
            Entity.id.in_(aliases_by_entity),
            Entity.first_position <= position,
            EntityAlias.first_position <= position,
        )
        .order_by(EntityAlias.first_position, EntityAlias.alias, EntityAlias.id)
    )
    for alias in aliases:
        aliases_by_entity[alias.entity_id].append(alias)

    return [(entity, aliases_by_entity[entity.id]) for entity in entities]


def get_entity_aliases(
    session: Session,
    *,
    entity_id: str,
    position: int,
) -> list[EntityAlias]:
    return list(
        session.scalars(
            select(EntityAlias)
            .where(
                EntityAlias.entity_id == entity_id,
                EntityAlias.first_position <= position,
            )
            .order_by(EntityAlias.first_position, EntityAlias.alias, EntityAlias.id)
        )
    )


def get_entity_facts(
    session: Session,
    *,
    book_id: str,
    entity_id: str,
    position: int,
) -> list[tuple[Fact, Chapter]]:
    return list(
        session.execute(
            select(Fact, Chapter)
            .join(Chapter, Chapter.id == Fact.chapter_id)
            .where(
                Fact.book_id == book_id,
                Fact.entity_id == entity_id,
                Fact.position <= position,
            )
            .order_by(Fact.position, Fact.kind, Fact.id)
        )
    )


def get_facts_for_entities(
    session: Session,
    *,
    book_id: str,
    entity_ids: list[str],
    position: int,
) -> dict[str, list[tuple[Fact, Chapter]]]:
    facts_by_entity = {entity_id: [] for entity_id in entity_ids}
    if not entity_ids:
        return facts_by_entity

    facts = session.execute(
        select(Fact, Chapter)
        .join(Chapter, Chapter.id == Fact.chapter_id)
        .where(
            Fact.book_id == book_id,
            Fact.entity_id.in_(entity_ids),
            Fact.position <= position,
        )
        .order_by(Fact.position, Fact.kind, Fact.id)
    )
    for fact, chapter in facts:
        facts_by_entity[fact.entity_id].append((fact, chapter))
    return facts_by_entity


def get_fact_images(session: Session, *, book_id: str, position: int) -> dict[str, Paragraph]:
    """The paragraph whose image illustrates a fact, keyed by fact id.

    Fact and image are both filtered: an image can come after the fact it illustrates.
    """
    rows = session.execute(
        select(Fact.id, Paragraph)
        .join(
            Paragraph,
            (Paragraph.book_id == Fact.book_id) & (Paragraph.position == Fact.image_position),
        )
        .where(
            Fact.book_id == book_id,
            Fact.position <= position,
            Paragraph.position <= position,
        )
    )
    return {fact_id: paragraph for fact_id, paragraph in rows}


def get_paragraphs_at(
    session: Session, *, book_id: str, positions: Collection[int], position: int
) -> list[Paragraph]:
    """The paragraphs at `positions` that lie within the position limit."""
    if not positions:
        return []
    return list(
        session.scalars(
            select(Paragraph).where(
                Paragraph.book_id == book_id,
                Paragraph.position.in_(positions),
                Paragraph.position <= position,
            )
        )
    )


def get_image_segments(
    session: Session, *, book_id: str, paragraphs: Iterable[Paragraph], position: int
) -> dict[int, list[dict[str, object]]]:
    """The images of these paragraphs with their caption, keyed by paragraph position.

    A caption in a paragraph of its own is filtered by its own position.
    """
    shown = {
        paragraph.position: (paragraph.chapter_id, segments)
        for paragraph in paragraphs
        if (segments := image_segments(paragraph.rich_text))
    }
    below = {
        (paragraph.chapter_id, paragraph.position): paragraph
        for paragraph in get_paragraphs_at(
            session,
            book_id=book_id,
            positions={image_position + 1 for image_position in shown},
            position=position,
        )
    }
    return {
        image_position: with_caption_below(segments, below.get((chapter_id, image_position + 1)))
        for image_position, (chapter_id, segments) in shown.items()
    }


def count_facts_by_entity(session: Session, *, book_id: str, position: int) -> dict[str, int]:
    rows = session.execute(
        select(Fact.entity_id, func.count())
        .where(Fact.book_id == book_id, Fact.position <= position)
        .group_by(Fact.entity_id)
    )
    return {entity_id: count for entity_id, count in rows}


def get_entity_relationships(
    session: Session,
    *,
    book_id: str,
    entity_id: str,
    position: int,
) -> list[tuple[Relationship, Entity, Entity]]:
    entity_a = aliased(Entity)
    entity_b = aliased(Entity)
    return list(
        session.execute(
            select(Relationship, entity_a, entity_b)
            .join(entity_a, entity_a.id == Relationship.entity_a_id)
            .join(entity_b, entity_b.id == Relationship.entity_b_id)
            .where(
                Relationship.book_id == book_id,
                Relationship.position <= position,
                or_(
                    Relationship.entity_a_id == entity_id,
                    Relationship.entity_b_id == entity_id,
                ),
                entity_a.first_position <= position,
                entity_b.first_position <= position,
            )
            .order_by(Relationship.position, Relationship.label, Relationship.id)
        )
    )


def get_relationships_for_entities(
    session: Session,
    *,
    book_id: str,
    entity_ids: list[str],
    position: int,
) -> list[tuple[Relationship, Entity, Entity]]:
    if not entity_ids:
        return []

    entity_a = aliased(Entity)
    entity_b = aliased(Entity)
    return list(
        session.execute(
            select(Relationship, entity_a, entity_b)
            .join(entity_a, entity_a.id == Relationship.entity_a_id)
            .join(entity_b, entity_b.id == Relationship.entity_b_id)
            .where(
                Relationship.book_id == book_id,
                Relationship.position <= position,
                or_(
                    Relationship.entity_a_id.in_(entity_ids),
                    Relationship.entity_b_id.in_(entity_ids),
                ),
                entity_a.first_position <= position,
                entity_b.first_position <= position,
            )
            .order_by(Relationship.position, Relationship.label, Relationship.id)
        )
    )


def list_recap_events(
    session: Session,
    *,
    book_id: str,
    position: int,
) -> list[tuple[Fact, Chapter, Entity]]:
    return list(
        session.execute(
            select(Fact, Chapter, Entity)
            .join(Chapter, Chapter.id == Fact.chapter_id)
            .join(Entity, Entity.id == Fact.entity_id)
            .where(
                Fact.book_id == book_id,
                Fact.kind == "event",
                Fact.position <= position,
                Entity.first_position <= position,
            )
            .order_by(Fact.position, Entity.canonical_name, Entity.id, Fact.id)
        )
    )


def list_chapter_overview_facts(
    session: Session,
    *,
    book_id: str,
    position: int,
) -> list[tuple[Fact, Chapter, Entity]]:
    return list(
        session.execute(
            select(Fact, Chapter, Entity)
            .join(Chapter, Chapter.id == Fact.chapter_id)
            .join(Entity, Entity.id == Fact.entity_id)
            .where(
                Fact.book_id == book_id,
                Fact.position <= position,
                Entity.first_position <= position,
            )
            .order_by(
                Chapter.index,
                Fact.position,
                Entity.canonical_name,
                Fact.kind,
                Fact.id,
            )
        )
    )


def latest_entity_summaries(
    session: Session,
    *,
    book_id: str,
    position: int,
) -> dict[str, tuple[EntitySummary, Chapter]]:
    """Each entity's latest summary with `position <= position`, keyed by entity id."""
    latest = (
        select(EntitySummary.entity_id, func.max(EntitySummary.position).label("position"))
        .where(
            EntitySummary.book_id == book_id,
            EntitySummary.entity_id.is_not(None),
            EntitySummary.position <= position,
        )
        .group_by(EntitySummary.entity_id)
        .subquery()
    )
    rows = session.execute(
        select(EntitySummary, Chapter)
        .join(Chapter, Chapter.id == EntitySummary.chapter_id)
        .join(
            latest,
            (latest.c.entity_id == EntitySummary.entity_id)
            & (latest.c.position == EntitySummary.position),
        )
    )
    return {summary.entity_id: (summary, chapter) for summary, chapter in rows}


def list_chapter_summaries(
    session: Session,
    *,
    book_id: str,
    position: int,
) -> list[tuple[ChapterSummary, Chapter]]:
    rows = session.execute(
        select(ChapterSummary, Chapter)
        .join(Chapter, Chapter.id == ChapterSummary.chapter_id)
        .where(ChapterSummary.book_id == book_id, ChapterSummary.position <= position)
        .order_by(Chapter.index)
    )
    return [(summary, chapter) for summary, chapter in rows]


def latest_story_summary(
    session: Session,
    *,
    book_id: str,
    position: int,
) -> tuple[EntitySummary, Chapter] | None:
    row = session.execute(
        select(EntitySummary, Chapter)
        .join(Chapter, Chapter.id == EntitySummary.chapter_id)
        .where(
            EntitySummary.book_id == book_id,
            EntitySummary.entity_id.is_(None),
            EntitySummary.position <= position,
        )
        .order_by(EntitySummary.position.desc())
        .limit(1)
    ).first()
    return None if row is None else (row[0], row[1])
