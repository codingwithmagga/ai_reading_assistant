"""Manual merge and split of entries across the volumes of a series.

Every request works inside the visible scope of the book at the given position, so a
correction can neither name nor reveal an entity of a later volume or position.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.book_queries import linked_summary, require_book, validate_book_position
from app.database import get_session
from app.models import EntityLink
from app.schemas import EntityLinkCreate, EntityLinkResponse
from app.series_scope import (
    ScopedEntity,
    link_entities,
    list_scoped_entities,
    resolve_links,
    scope_links,
    visible_scopes,
)

router = APIRouter(prefix="/books", tags=["entity-links"])


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


class _ScopeState:
    """The visible entities of a book at a position, grouped with the stored corrections."""

    def __init__(self, session: Session, book_id: str, position: int) -> None:
        book = require_book(session, book_id)
        validate_book_position(session, book_id, position)
        scopes = visible_scopes(session, book, position)
        self.items = list_scoped_entities(session, scopes)
        self.links = scope_links(session, scopes)
        self.groups = link_entities(self.items, self.links)
        self._group_of = {
            member.entity.id: group for group in self.groups for member in group
        }

    def member(self, entity_id: str) -> tuple[ScopedEntity, list[ScopedEntity]]:
        group = self._group_of.get(entity_id)
        if group is None:
            # Also for entities of later volumes or positions: their existence stays hidden.
            raise _error(
                404, "entity_link_entity_not_found", "Eintrag an dieser Position nicht gefunden."
            )
        return next(item for item in group if item.entity.id == entity_id), group

    def visible_links(self) -> list[tuple[EntityLink, ScopedEntity, ScopedEntity]]:
        return resolve_links(self.items, self.links)


def _response(link: EntityLink, item_a: ScopedEntity, item_b: ScopedEntity) -> EntityLinkResponse:
    return EntityLinkResponse(
        id=link.id,
        kind=link.kind,
        entity_a=linked_summary(item_a),
        entity_b=linked_summary(item_b),
        position=link.position,
    )


def _store(session: Session, kind: str, first: ScopedEntity, second: ScopedEntity) -> EntityLink:
    """Create the correction of a pair or replace the one it already has."""
    candidate = EntityLink.between(
        kind=kind,
        entity_type=first.entity.type,
        first=(first.scope.book_id, first.entity.canonical_name),
        second=(second.scope.book_id, second.entity.canonical_name),
    )
    existing = session.scalar(
        select(EntityLink).where(
            EntityLink.entity_type == candidate.entity_type,
            EntityLink.book_a_id == candidate.book_a_id,
            EntityLink.name_a == candidate.name_a,
            EntityLink.book_b_id == candidate.book_b_id,
            EntityLink.name_b == candidate.name_b,
        )
    )
    if existing is None:
        session.add(candidate)
        return candidate
    existing.kind = kind
    # A split replaces a merge the extraction found and then applies everywhere.
    existing.position = None
    return existing


def _merge(
    session: Session, state: _ScopeState, entity_id: str, other_entity_id: str
) -> list[tuple[EntityLink, ScopedEntity, ScopedEntity]]:
    member, group = state.member(entity_id)
    other, other_group = state.member(other_entity_id)
    if member.entity.type != other.entity.type:
        raise _error(
            409,
            "entity_link_type_mismatch",
            "Nur Einträge derselben Art können zusammengeführt werden.",
        )
    if group is other_group:
        raise _error(409, "entity_link_same_entry", "Die Einträge sind bereits zusammengeführt.")
    if {item.scope.book_id for item in group} & {item.scope.book_id for item in other_group}:
        raise _error(
            409,
            "entity_link_same_book",
            "Einträge desselben Bandes können nicht zusammengeführt werden.",
        )

    # Splits between the two entries would keep the merge from taking effect.
    ends = {item.link_end for item in group}
    other_ends = {item.link_end for item in other_group}
    for link, item_a, item_b in state.visible_links():
        if link.kind == "split" and (
            (item_a.link_end in ends and item_b.link_end in other_ends)
            or (item_a.link_end in other_ends and item_b.link_end in ends)
        ):
            session.delete(link)
    session.flush()
    return [(_store(session, "merge", member, other), member, other)]


def _split(
    session: Session, state: _ScopeState, entity_id: str
) -> list[tuple[EntityLink, ScopedEntity, ScopedEntity]]:
    member, group = state.member(entity_id)
    others = [item for item in group if item is not member]
    if not others:
        raise _error(409, "entity_link_not_linked", "Der Eintrag ist mit keinem anderen verknüpft.")
    return [(_store(session, "split", member, other), member, other) for other in others]


@router.get("/{book_id}/entity-links", response_model=list[EntityLinkResponse])
def list_entity_links(
    book_id: str,
    position: int = Query(),
    session: Session = Depends(get_session),
) -> list[EntityLinkResponse]:
    state = _ScopeState(session, book_id, position)
    return [_response(*item) for item in state.visible_links()]


@router.post(
    "/{book_id}/entity-links", response_model=list[EntityLinkResponse], status_code=201
)
def create_entity_link(
    book_id: str,
    payload: EntityLinkCreate,
    session: Session = Depends(get_session),
) -> list[EntityLinkResponse]:
    """Merge two entries or detach an entity from its entry; returns the stored pairs."""
    if (payload.kind == "merge") != (payload.other_entity_id is not None):
        raise _error(
            422,
            "invalid_entity_link",
            "Zusammenführen braucht zwei Einträge, Trennen genau einen.",
        )
    state = _ScopeState(session, book_id, payload.position)
    if payload.other_entity_id is not None:
        stored = _merge(session, state, payload.entity_id, payload.other_entity_id)
    else:
        stored = _split(session, state, payload.entity_id)
    session.commit()
    return [_response(*item) for item in stored]


@router.delete("/{book_id}/entity-links/{link_id}", status_code=204)
def delete_entity_link(
    book_id: str,
    link_id: str,
    position: int = Query(),
    session: Session = Depends(get_session),
) -> Response:
    state = _ScopeState(session, book_id, position)
    link = next((link for link, _, _ in state.visible_links() if link.id == link_id), None)
    if link is None:
        raise _error(404, "entity_link_not_found", "Korrektur nicht gefunden.")
    session.delete(link)
    session.commit()
    return Response(status_code=204)
