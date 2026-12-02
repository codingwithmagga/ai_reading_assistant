from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_session
from app.entity_resolution import normalize_entity_name
from app.extraction_schemas import EntityType
from app.lookup import (
    LookupPositionError,
    find_entities_by_name,
    get_entity_facts,
    get_entity_relationships,
    get_facts_for_entities,
    get_relationships_for_entities,
    list_chapter_overview_facts,
    list_entities_at_position,
    list_recap_events,
    validate_reading_position,
)
from app.models import Book, Entity, EntityAlias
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
    NotesExportEntityResponse,
    NotesExportResponse,
    RecapEventResponse,
    RecapResponse,
)
from app.series_scope import (
    ScopedEntity,
    VolumeScope,
    link_entities,
    list_scoped_entities,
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
    book = _require_book(session, book_id)
    _validate_reading_position(session, book_id, position)
    items = list_scoped_entities(
        session,
        visible_scopes(session, book, position),
        entity_type=entity_type.value if entity_type is not None else None,
    )
    return [_linked_list_item(group) for group in link_entities(items)]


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
    book = _require_book(session, book_id)
    if not normalize_entity_name(q):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "empty_lookup_query",
                "message": "Der Suchbegriff darf nicht leer sein.",
            },
        )
    _validate_reading_position(session, book_id, position)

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
    groups = [
        group
        for group in link_entities(list_scoped_entities(session, scopes))
        if any(member.entity.id in matched_ids for member in group)
    ]
    matches = [_lookup_match(session, group) for group in groups]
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
    _require_book(session, book_id)
    _validate_reading_position(session, book_id, position)

    chapters_by_id: dict[str, ChapterOverviewChapterResponse] = {}
    for fact, chapter, entity in list_chapter_overview_facts(
        session,
        book_id=book_id,
        position=position,
    ):
        overview_chapter = chapters_by_id.get(chapter.id)
        if overview_chapter is None:
            overview_chapter = ChapterOverviewChapterResponse(
                id=chapter.id,
                index=chapter.index,
                title=chapter.title,
                start_position=chapter.start_position,
                end_position=chapter.end_position,
                facts=[],
                relationships=[],
            )
            chapters_by_id[chapter.id] = overview_chapter
        overview_chapter.facts.append(
            ChapterOverviewFactResponse(
                id=fact.id,
                text=fact.text,
                kind=fact.kind,
                position=fact.position,
                source_excerpt=fact.source_excerpt,
                entity=_entity_summary(entity),
            )
        )

    entities = list_entities_at_position(
        session,
        book_id=book_id,
        position=position,
    )
    relationships = get_relationships_for_entities(
        session,
        book_id=book_id,
        entity_ids=[entity.id for entity, _ in entities],
        position=position,
    )
    for relationship, entity_a, entity_b in relationships:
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
            LookupRelationshipResponse(
                id=relationship.id,
                entity_a=_entity_summary(entity_a),
                entity_b=_entity_summary(entity_b),
                label=relationship.label,
                position=relationship.position,
            )
        )

    chapters = sorted(chapters_by_id.values(), key=lambda item: item.index)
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
    _require_book(session, book_id)
    _validate_reading_position(session, book_id, position)

    events = [
        RecapEventResponse(
            id=fact.id,
            text=fact.text,
            position=fact.position,
            chapter_id=chapter.id,
            chapter_index=chapter.index,
            chapter_title=chapter.title,
            source_excerpt=fact.source_excerpt,
            entity=_entity_summary(entity),
        )
        for fact, chapter, entity in list_recap_events(
            session,
            book_id=book_id,
            position=position,
        )
    ]
    characters = [
        _entity_list_item(entity, aliases)
        for entity, aliases in list_entities_at_position(
            session,
            book_id=book_id,
            position=position,
            entity_type=EntityType.PERSON.value,
        )
    ]
    return RecapResponse(position=position, events=events, characters=characters)


@router.get(
    "/{book_id}/export",
    response_model=NotesExportResponse,
)
def export_book_notes(
    book_id: str,
    position: int = Query(),
    session: Session = Depends(get_session),
) -> NotesExportResponse:
    book = _require_book(session, book_id)
    _validate_reading_position(session, book_id, position)

    entities = list_entities_at_position(
        session,
        book_id=book_id,
        position=position,
    )
    entity_ids = [entity.id for entity, _ in entities]
    facts_by_entity = get_facts_for_entities(
        session,
        book_id=book_id,
        entity_ids=entity_ids,
        position=position,
    )
    relationships = [
        LookupRelationshipResponse(
            id=relationship.id,
            entity_a=_entity_summary(entity_a),
            entity_b=_entity_summary(entity_b),
            label=relationship.label,
            position=relationship.position,
        )
        for relationship, entity_a, entity_b in get_relationships_for_entities(
            session,
            book_id=book_id,
            entity_ids=entity_ids,
            position=position,
        )
    ]

    export_entities: list[NotesExportEntityResponse] = []
    for entity, aliases in entities:
        export_entities.append(
            NotesExportEntityResponse(
                **_entity_summary(entity).model_dump(),
                aliases=[
                    EntityAliasResponse(
                        alias=alias.alias,
                        first_position=alias.first_position,
                    )
                    for alias in aliases
                ],
                facts=[
                    LookupFactResponse(
                        id=fact.id,
                        text=fact.text,
                        kind=fact.kind,
                        position=fact.position,
                        chapter_id=chapter.id,
                        chapter_index=chapter.index,
                        chapter_title=chapter.title,
                        source_excerpt=fact.source_excerpt,
                    )
                    for fact, chapter in facts_by_entity[entity.id]
                ],
            )
        )

    events = [
        RecapEventResponse(
            id=fact.id,
            text=fact.text,
            position=fact.position,
            chapter_id=chapter.id,
            chapter_index=chapter.index,
            chapter_title=chapter.title,
            source_excerpt=fact.source_excerpt,
            entity=_entity_summary(entity),
        )
        for fact, chapter, entity in list_recap_events(
            session,
            book_id=book_id,
            position=position,
        )
    ]

    return NotesExportResponse(
        book_id=book.id,
        title=book.title,
        author=book.author,
        language=book.language,
        position=position,
        entities=export_entities,
        relationships=sorted(
            relationships,
            key=lambda relationship: (
                relationship.position,
                relationship.label,
                relationship.id,
            ),
        ),
        events=events,
    )


def _validate_reading_position(session: Session, book_id: str, position: int) -> None:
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


def _require_book(session: Session, book_id: str) -> Book:
    book = session.get(Book, book_id)
    if book is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "book_not_found", "message": "Buch nicht gefunden."},
        )
    return book


def _entity_summary(entity: Entity) -> LookupEntitySummaryResponse:
    return LookupEntitySummaryResponse(
        id=entity.id,
        type=EntityType(entity.type),
        canonical_name=entity.canonical_name,
        first_position=entity.first_position,
    )


def _entity_list_item(
    entity: Entity,
    aliases: list[EntityAlias],
) -> EntityListItemResponse:
    return EntityListItemResponse(
        id=entity.id,
        type=EntityType(entity.type),
        canonical_name=entity.canonical_name,
        first_position=entity.first_position,
        aliases=[
            EntityAliasResponse(alias=alias.alias, first_position=alias.first_position)
            for alias in aliases
        ],
    )


def _label(scope: VolumeScope) -> dict[str, object]:
    return {
        "book_id": scope.label_book_id,
        "book_title": scope.label_book_title,
        "series_volume": scope.label_volume,
    }


def _linked_aliases(group: list[ScopedEntity]) -> list[EntityAliasResponse]:
    """Aliases of all linked entries; other entries' canonical names count as aliases."""
    primary_name = normalize_entity_name(group[0].entity.canonical_name)
    seen = {primary_name}
    aliases = []
    for member in group:
        candidates = [
            (alias.alias, alias.first_position) for alias in member.aliases
        ]
        if member is not group[0]:
            candidates.insert(0, (member.entity.canonical_name, member.entity.first_position))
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


def _linked_summary(member: ScopedEntity) -> LookupEntitySummaryResponse:
    return LookupEntitySummaryResponse(
        id=member.entity.id,
        type=EntityType(member.entity.type),
        canonical_name=member.entity.canonical_name,
        first_position=member.entity.first_position,
        **_label(member.scope),
    )


def _linked_list_item(group: list[ScopedEntity]) -> EntityListItemResponse:
    summary = _linked_summary(group[0])
    return EntityListItemResponse(
        **summary.model_dump(),
        aliases=_linked_aliases(group),
    )


def _lookup_match(session: Session, group: list[ScopedEntity]) -> EntityLookupMatchResponse:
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
            facts.append(
                LookupFactResponse(
                    id=fact.id,
                    text=fact.text,
                    kind=fact.kind,
                    position=fact.position,
                    chapter_id=chapter.id,
                    chapter_index=chapter.index,
                    chapter_title=chapter.title,
                    source_excerpt=fact.source_excerpt,
                    **label,
                )
            )
        for relationship, entity_a, entity_b in get_entity_relationships(
            session,
            book_id=member.scope.book_id,
            entity_id=member.entity.id,
            position=member.scope.max_position,
        ):
            relationships.append(
                LookupRelationshipResponse(
                    id=relationship.id,
                    entity_a=_entity_summary(entity_a),
                    entity_b=_entity_summary(entity_b),
                    label=relationship.label,
                    position=relationship.position,
                    **label,
                )
            )
    return EntityLookupMatchResponse(
        entity=_linked_summary(group[0]),
        aliases=_linked_aliases(group),
        facts=facts,
        relationships=relationships,
    )
