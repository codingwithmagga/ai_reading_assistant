from collections.abc import Mapping
from types import MappingProxyType

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_session
from app.entity_resolution import normalize_entity_name
from app.entry_importance import is_minor_entry
from app.extraction_schemas import EntityType
from app.lookup import (
    LookupPositionError,
    count_facts_by_entity,
    find_entities_by_name,
    get_entity_facts,
    get_entity_relationships,
    get_fact_images,
    get_facts_for_entities,
    get_image_segments,
    get_paragraphs_at,
    get_relationships_for_entities,
    latest_entity_summaries,
    latest_story_summary,
    list_chapter_overview_facts,
    list_chapter_summaries,
    list_recap_events,
    validate_reading_position,
)
from app.models import (
    Book,
    Chapter,
    ChapterSummary,
    Entity,
    EntitySummary,
    Fact,
    Relationship,
)
from app.note_images import keep_image_markers, marked_image_positions
from app.schemas import (
    ChapterOverviewChapterResponse,
    ChapterOverviewFactResponse,
    ChapterOverviewResponse,
    EntityAliasResponse,
    EntityListItemResponse,
    EntityLookupMatchResponse,
    EntityLookupResponse,
    LookupEntitySummaryResponse,
    LookupFactResponse,
    LookupRelationshipResponse,
    NoteImageResponse,
    NotesExportChapterResponse,
    NotesExportEntityResponse,
    NotesExportResponse,
    RecapEventResponse,
    RecapResponse,
    SummaryResponse,
)
from app.series_scope import (
    ScopedEntity,
    VolumeScope,
    link_entities,
    list_scoped_entities,
    scope_links,
    visible_scopes,
)

router = APIRouter(prefix="/books", tags=["books"])


@router.get(
    "/{book_id}/entities",
    response_model=list[EntityListItemResponse],
)
def list_book_entities(
    book_id: str,
    position: int = Query(),
    entity_type: EntityType | None = Query(default=None, alias="type"),
    session: Session = Depends(get_session),
) -> list[EntityListItemResponse]:
    book = require_book(session, book_id)
    validate_book_position(session, book_id, position)
    scopes = visible_scopes(session, book, position)
    items = list_scoped_entities(
        session,
        scopes,
        entity_type=entity_type.value if entity_type is not None else None,
    )
    summaries = _entity_summaries(session, scopes)
    groups = link_entities(items, scope_links(session, scopes))
    fact_counts: dict[str, int] = {}
    related_ids: set[str] = set()
    for scope in scopes:
        fact_counts |= count_facts_by_entity(
            session, book_id=scope.book_id, position=scope.max_position
        )
        for _, entity_a, entity_b in get_relationships_for_entities(
            session,
            book_id=scope.book_id,
            entity_ids=[item.entity.id for item in items if item.scope == scope],
            position=scope.max_position,
        ):
            related_ids |= {entity_a.id, entity_b.id}
    return [
        _linked_list_item(group, summaries, minor=_is_minor(group, fact_counts, related_ids))
        for group in groups
    ]


@router.get(
    "/{book_id}/lookup",
    response_model=EntityLookupResponse,
)
def lookup_book_entity(
    book_id: str,
    q: str = Query(min_length=1, max_length=500),
    position: int = Query(),
    session: Session = Depends(get_session),
) -> EntityLookupResponse:
    book = require_book(session, book_id)
    if not normalize_entity_name(q):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "empty_lookup_query",
                "message": "Der Suchbegriff darf nicht leer sein.",
            },
        )
    validate_book_position(session, book_id, position)

    scopes = visible_scopes(session, book, position)
    matched_ids = {
        entity.id
        for scope in scopes
        for entity in find_entities_by_name(
            session,
            book_id=scope.book_id,
            query=q,
            position=scope.max_position,
        )
    }
    items = list_scoped_entities(session, scopes)
    groups = [
        group
        for group in link_entities(items, scope_links(session, scopes))
        if any(member.entity.id in matched_ids for member in group)
    ]
    summaries = _entity_summaries(session, scopes)
    names = {item.entity.id: item.shown_name for item in items}
    images = _fact_images(session, scopes)
    matches = [_lookup_match(session, group, summaries, names, images) for group in groups]
    return EntityLookupResponse(query=q, position=position, matches=matches)


@router.get(
    "/{book_id}/chapter-overview",
    response_model=ChapterOverviewResponse,
)
def get_chapter_overview(
    book_id: str,
    position: int = Query(),
    session: Session = Depends(get_session),
) -> ChapterOverviewResponse:
    book = require_book(session, book_id)
    validate_book_position(session, book_id, position)

    scopes = visible_scopes(session, book, position)
    entities = list_scoped_entities(session, scopes)
    primaries = _primary_summaries(link_entities(entities, scope_links(session, scopes)))
    images = _fact_images(session, scopes)

    chapters: list[ChapterOverviewChapterResponse] = []
    for scope in scopes:
        label = _label(scope)
        chapters_by_id: dict[str, ChapterOverviewChapterResponse] = {}

        def overview_chapter_for(chapter: Chapter) -> ChapterOverviewChapterResponse:
            if chapter.id not in chapters_by_id:
                chapters_by_id[chapter.id] = ChapterOverviewChapterResponse(
                    id=chapter.id,
                    index=chapter.index,
                    title=chapter.title,
                    start_position=chapter.start_position,
                    end_position=chapter.end_position,
                    summary=None,
                    key_points=[],
                    facts=[],
                    relationships=[],
                    **label,
                )
            return chapters_by_id[chapter.id]

        for summary, chapter in list_chapter_summaries(
            session,
            book_id=scope.book_id,
            position=scope.max_position,
        ):
            overview_chapter = overview_chapter_for(chapter)
            overview_chapter.summary = summary.text
            overview_chapter.key_points = summary.key_points or []
        for fact, chapter, entity in list_chapter_overview_facts(
            session,
            book_id=scope.book_id,
            position=scope.max_position,
        ):
            overview_chapter_for(chapter).facts.append(
                ChapterOverviewFactResponse(
                    id=fact.id,
                    text=fact.text,
                    kind=fact.kind,
                    position=fact.position,
                    source_excerpt=fact.source_excerpt,
                    entity=primaries[entity.id],
                    image=images.get(fact.id),
                    **label,
                )
            )

        scope_entity_ids = [item.entity.id for item in entities if item.scope == scope]
        for relationship, entity_a, entity_b in get_relationships_for_entities(
            session,
            book_id=scope.book_id,
            entity_ids=scope_entity_ids,
            position=scope.max_position,
        ):
            chapter = next(
                (
                    item
                    for item in chapters_by_id.values()
                    if item.start_position <= relationship.position <= item.end_position
                ),
                None,
            )
            if chapter is None:
                continue
            chapter.relationships.append(
                _relationship_response(relationship, entity_a, entity_b, primaries, label)
            )
        chapters.extend(sorted(chapters_by_id.values(), key=lambda item: item.index))
    return ChapterOverviewResponse(position=position, chapters=chapters)


@router.get(
    "/{book_id}/recap",
    response_model=RecapResponse,
)
def get_book_recap(
    book_id: str,
    position: int = Query(),
    session: Session = Depends(get_session),
) -> RecapResponse:
    book = require_book(session, book_id)
    validate_book_position(session, book_id, position)

    scopes = visible_scopes(session, book, position)
    links = scope_links(session, scopes)
    persons = list_scoped_entities(session, scopes, entity_type=EntityType.PERSON.value)
    primaries = _primary_summaries(link_entities(list_scoped_entities(session, scopes), links))
    summaries = _entity_summaries(session, scopes)
    return RecapResponse(
        position=position,
        story_summaries=_story_summaries(session, scopes),
        chapter_summaries=[
            _summary_response(summary, chapter, scopes[-1])
            for summary, chapter in list_chapter_summaries(
                session, book_id=book_id, position=position
            )
        ],
        events=_recap_events(session, scopes, primaries),
        characters=[
            # Persons are never set aside.
            _linked_list_item(group, summaries, minor=False)
            for group in link_entities(persons, links)
        ],
    )


@router.get(
    "/{book_id}/export",
    response_model=NotesExportResponse,
)
def export_book_notes(
    book_id: str,
    position: int = Query(),
    session: Session = Depends(get_session),
) -> NotesExportResponse:
    book = require_book(session, book_id)
    validate_book_position(session, book_id, position)

    scopes = visible_scopes(session, book, position)
    entities = list_scoped_entities(session, scopes)
    groups = link_entities(entities, scope_links(session, scopes))
    primaries = _primary_summaries(groups)
    summaries = _entity_summaries(session, scopes)
    images = _fact_images(session, scopes)

    facts_by_entity: dict[str, list[LookupFactResponse]] = {}
    relationships: list[LookupRelationshipResponse] = []
    related_ids: set[str] = set()
    for scope in scopes:
        label = _label(scope)
        scope_entity_ids = [item.entity.id for item in entities if item.scope == scope]
        for entity_id, facts in get_facts_for_entities(
            session,
            book_id=scope.book_id,
            entity_ids=scope_entity_ids,
            position=scope.max_position,
        ).items():
            facts_by_entity[entity_id] = [
                _fact_response(fact, chapter, label, images) for fact, chapter in facts
            ]
        for relationship, entity_a, entity_b in get_relationships_for_entities(
            session,
            book_id=scope.book_id,
            entity_ids=scope_entity_ids,
            position=scope.max_position,
        ):
            related_ids |= {entity_a.id, entity_b.id}
            relationships.append(
                _relationship_response(relationship, entity_a, entity_b, primaries, label)
            )
    fact_counts = {entity_id: len(facts) for entity_id, facts in facts_by_entity.items()}

    return NotesExportResponse(
        book_id=book.id,
        title=book.title,
        author=book.author,
        language=book.language,
        position=position,
        story_summaries=_story_summaries(session, scopes),
        chapters=_export_chapters(session, scopes),
        entities=[
            NotesExportEntityResponse(
                **linked_summary(group[0]).model_dump(),
                aliases=_linked_aliases(group),
                summaries=_group_summaries(group, summaries),
                facts=[fact for member in group for fact in facts_by_entity[member.entity.id]],
                minor=_is_minor(group, fact_counts, related_ids),
            )
            for group in groups
        ],
        relationships=relationships,
        events=_recap_events(session, scopes, primaries),
    )


def validate_book_position(session: Session, book_id: str, position: int) -> None:
    try:
        validate_reading_position(session, book_id, position)
    except LookupPositionError as error:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_reading_position",
                "message": str(error),
            },
        ) from error


def require_book(session: Session, book_id: str) -> Book:
    book = session.get(Book, book_id)
    if book is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "book_not_found", "message": "Buch nicht gefunden."},
        )
    return book


def _entity_summary(entity: Entity, names: dict[str, str]) -> LookupEntitySummaryResponse:
    return LookupEntitySummaryResponse(
        id=entity.id,
        type=EntityType(entity.type),
        canonical_name=names[entity.id],
        first_position=entity.first_position,
    )


def _summary_response(
    summary: EntitySummary | ChapterSummary,
    chapter: Chapter,
    scope: VolumeScope,
    images: Mapping[int, NoteImageResponse] = MappingProxyType({}),
) -> SummaryResponse:
    """A summary with those of `images` it marks; its other markers are removed."""
    # A summary holds nothing the reader learns after its own position.
    shown = [
        images[position]
        for position in sorted(marked_image_positions(summary.text))
        if position in images and position <= summary.position
    ]
    return SummaryResponse(
        text=keep_image_markers(summary.text, [image.position for image in shown]),
        images=shown,
        position=summary.position,
        chapter_id=chapter.id,
        chapter_index=chapter.index,
        chapter_title=chapter.title,
        **_label(scope),
    )


def _entity_summaries(session: Session, scopes: list[VolumeScope]) -> dict[str, SummaryResponse]:
    """The latest summary at each scope's position limit, keyed by entity id."""
    responses = {}
    for scope in scopes:
        latest = latest_entity_summaries(
            session, book_id=scope.book_id, position=scope.max_position
        )
        marked = {
            position
            for summary, _ in latest.values()
            for position in marked_image_positions(summary.text)
        }
        images = {
            position: NoteImageResponse(position=position, segments=segments)
            for position, segments in get_image_segments(
                session,
                book_id=scope.book_id,
                paragraphs=get_paragraphs_at(
                    session, book_id=scope.book_id, positions=marked, position=scope.max_position
                ),
                position=scope.max_position,
            ).items()
        }
        for entity_id, (summary, chapter) in latest.items():
            responses[entity_id] = _summary_response(summary, chapter, scope, images)
    return responses


def _story_summaries(session: Session, scopes: list[VolumeScope]) -> list[SummaryResponse]:
    responses = []
    for scope in scopes:
        latest = latest_story_summary(session, book_id=scope.book_id, position=scope.max_position)
        if latest is not None:
            responses.append(_summary_response(*latest, scope))
    return responses


def _export_chapters(
    session: Session, scopes: list[VolumeScope]
) -> list[NotesExportChapterResponse]:
    return [
        NotesExportChapterResponse(
            id=chapter.id,
            index=chapter.index,
            title=chapter.title,
            summary=summary.text,
            key_points=summary.key_points or [],
            **_label(scope),
        )
        for scope in scopes
        for summary, chapter in list_chapter_summaries(
            session, book_id=scope.book_id, position=scope.max_position
        )
    ]


def _group_summaries(
    group: list[ScopedEntity], summaries: dict[str, SummaryResponse]
) -> list[SummaryResponse]:
    # Members keep the scope order, so earlier volumes come first.
    return [summaries[m.entity.id] for m in group if m.entity.id in summaries]


def _label(scope: VolumeScope) -> dict[str, object]:
    return {
        "book_id": scope.label_book_id,
        "book_title": scope.label_book_title,
        "series_volume": scope.label_volume,
    }


def _linked_aliases(group: list[ScopedEntity]) -> list[EntityAliasResponse]:
    """All names of the linked entries except the one the group is shown under."""
    seen = {normalize_entity_name(group[0].shown_name)}
    aliases = []
    for member in group:
        candidates = [
            (member.entity.canonical_name, member.entity.first_position),
            *((alias.alias, alias.first_position) for alias in member.aliases),
        ]
        for name, first_position in candidates:
            key = normalize_entity_name(name)
            if key in seen:
                continue
            seen.add(key)
            aliases.append(
                EntityAliasResponse(
                    alias=name,
                    first_position=first_position,
                    **_label(member.scope),
                )
            )
    return aliases


def linked_summary(member: ScopedEntity) -> LookupEntitySummaryResponse:
    return LookupEntitySummaryResponse(
        id=member.entity.id,
        type=EntityType(member.entity.type),
        canonical_name=member.shown_name,
        first_position=member.entity.first_position,
        **_label(member.scope),
    )


def _is_minor(
    group: list[ScopedEntity], fact_counts: Mapping[str, int], related_ids: set[str]
) -> bool:
    """Judges a linked entry by the visible notes of all its members."""
    ids = [member.entity.id for member in group]
    return is_minor_entry(
        group[0].entity.type,
        fact_count=sum(fact_counts.get(entity_id, 0) for entity_id in ids),
        has_relationship=not related_ids.isdisjoint(ids),
    )


def _linked_list_item(
    group: list[ScopedEntity], summaries: dict[str, SummaryResponse], *, minor: bool
) -> EntityListItemResponse:
    summary = linked_summary(group[0])
    return EntityListItemResponse(
        **summary.model_dump(),
        aliases=_linked_aliases(group),
        summaries=_group_summaries(group, summaries),
        members=[linked_summary(member) for member in group],
        minor=minor,
    )


def _lookup_match(
    session: Session,
    group: list[ScopedEntity],
    summaries: dict[str, SummaryResponse],
    names: dict[str, str],
    images: dict[str, NoteImageResponse],
) -> EntityLookupMatchResponse:
    facts = []
    relationships = []
    for member in group:
        label = _label(member.scope)
        for fact, chapter in get_entity_facts(
            session,
            book_id=member.scope.book_id,
            entity_id=member.entity.id,
            position=member.scope.max_position,
        ):
            facts.append(_fact_response(fact, chapter, label, images))
        for relationship, entity_a, entity_b in get_entity_relationships(
            session,
            book_id=member.scope.book_id,
            entity_id=member.entity.id,
            position=member.scope.max_position,
        ):
            relationships.append(
                LookupRelationshipResponse(
                    id=relationship.id,
                    entity_a=_entity_summary(entity_a, names),
                    entity_b=_entity_summary(entity_b, names),
                    label=relationship.label,
                    position=relationship.position,
                    **label,
                )
            )
    return EntityLookupMatchResponse(
        entity=linked_summary(group[0]),
        members=[linked_summary(member) for member in group],
        aliases=_linked_aliases(group),
        summaries=_group_summaries(group, summaries),
        facts=facts,
        relationships=relationships,
    )


def _primary_summaries(
    groups: list[list[ScopedEntity]],
) -> dict[str, LookupEntitySummaryResponse]:
    """Every entity id mapped to the summary of the entry it is linked into."""
    return {member.entity.id: linked_summary(group[0]) for group in groups for member in group}


def _fact_images(session: Session, scopes: list[VolumeScope]) -> dict[str, NoteImageResponse]:
    """The image of each fact that has one within its scope's position limit."""
    images = {}
    for scope in scopes:
        paragraphs = get_fact_images(session, book_id=scope.book_id, position=scope.max_position)
        segments = get_image_segments(
            session,
            book_id=scope.book_id,
            paragraphs=paragraphs.values(),
            position=scope.max_position,
        )
        for fact_id, paragraph in paragraphs.items():
            if paragraph.position in segments:
                images[fact_id] = NoteImageResponse(
                    position=paragraph.position, segments=segments[paragraph.position]
                )
    return images


def _fact_response(
    fact: Fact,
    chapter: Chapter,
    label: dict[str, object],
    images: dict[str, NoteImageResponse],
) -> LookupFactResponse:
    return LookupFactResponse(
        id=fact.id,
        text=fact.text,
        kind=fact.kind,
        position=fact.position,
        chapter_id=chapter.id,
        chapter_index=chapter.index,
        chapter_title=chapter.title,
        source_excerpt=fact.source_excerpt,
        image=images.get(fact.id),
        **label,
    )


def _relationship_response(
    relationship: Relationship,
    entity_a: Entity,
    entity_b: Entity,
    primaries: dict[str, LookupEntitySummaryResponse],
    label: dict[str, object],
) -> LookupRelationshipResponse:
    return LookupRelationshipResponse(
        id=relationship.id,
        entity_a=primaries[entity_a.id],
        entity_b=primaries[entity_b.id],
        label=relationship.label,
        position=relationship.position,
        **label,
    )


def _recap_events(
    session: Session,
    scopes: list[VolumeScope],
    primaries: dict[str, LookupEntitySummaryResponse],
) -> list[RecapEventResponse]:
    return [
        RecapEventResponse(
            id=fact.id,
            text=fact.text,
            position=fact.position,
            chapter_id=chapter.id,
            chapter_index=chapter.index,
            chapter_title=chapter.title,
            source_excerpt=fact.source_excerpt,
            entity=primaries[entity.id],
            **_label(scope),
        )
        for scope in scopes
        for fact, chapter, entity in list_recap_events(
            session,
            book_id=scope.book_id,
            position=scope.max_position,
        )
    ]
