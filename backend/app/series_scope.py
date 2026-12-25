"""Visible scope of a book inside its series and the linking of entries across volumes.

The scope is the single place that decides what a reader may see: the current book up
to the reading position and every earlier volume of its series completely. Read paths
query each scope book with the scope's position limit, so no later content is fetched.
"""

import sys
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extraction_schemas import normalize_entity_name
from app.lookup import list_entities_at_position, shown_name
from app.models import Book, Entity, EntityAlias, EntityLink, SeriesVolume

ALL_POSITIONS = sys.maxsize


@dataclass(frozen=True)
class VolumeScope:
    book_id: str
    book_title: str
    series_volume: int | None
    max_position: int
    is_current: bool

    @property
    def label_book_id(self) -> str | None:
        return None if self.is_current else self.book_id

    @property
    def label_book_title(self) -> str | None:
        return None if self.is_current else self.book_title

    @property
    def label_volume(self) -> int | None:
        return None if self.is_current else self.series_volume


@dataclass(frozen=True)
class ScopedEntity:
    scope: VolumeScope
    entity: Entity
    aliases: list[EntityAlias]

    @property
    def shown_name(self) -> str:
        """The name the reader knows the entity by at the scope's position limit."""
        return shown_name(self.entity, self.aliases)

    @property
    def link_end(self) -> tuple[str, str, str]:
        """How a manual correction references this entity."""
        return (self.scope.book_id, self.entity.type, self.entity.canonical_name)


def visible_scopes(session: Session, book: Book, position: int) -> list[VolumeScope]:
    """Earlier volumes (complete, by volume number) followed by the current book."""
    membership = session.get(SeriesVolume, book.id)
    current = VolumeScope(
        book_id=book.id,
        book_title=book.title,
        series_volume=membership.volume if membership is not None else None,
        max_position=position,
        is_current=True,
    )
    if membership is None:
        return [current]

    earlier = session.execute(
        select(SeriesVolume, Book)
        .join(Book, Book.id == SeriesVolume.book_id)
        .where(
            SeriesVolume.series_id == membership.series_id,
            SeriesVolume.volume < membership.volume,
        )
        .order_by(SeriesVolume.volume)
    )
    scopes = [
        VolumeScope(
            book_id=other.id,
            book_title=other.title,
            series_volume=volume.volume,
            max_position=ALL_POSITIONS,
            is_current=False,
        )
        for volume, other in earlier
    ]
    return [*scopes, current]


def list_scoped_entities(
    session: Session,
    scopes: list[VolumeScope],
    *,
    entity_type: str | None = None,
) -> list[ScopedEntity]:
    return [
        ScopedEntity(scope, entity, aliases)
        for scope in scopes
        for entity, aliases in list_entities_at_position(
            session,
            book_id=scope.book_id,
            position=scope.max_position,
            entity_type=entity_type,
        )
    ]


def _link_keys(item: ScopedEntity) -> set[str]:
    names = [item.entity.canonical_name, *(alias.alias for alias in item.aliases)]
    return {key for name in names if (key := normalize_entity_name(name))}


def scope_links(session: Session, scopes: list[VolumeScope]) -> list[EntityLink]:
    """Manual corrections between books of the scope, oldest first.

    Whether both entities are visible is decided per read by `resolve_links`.
    """
    book_ids = [scope.book_id for scope in scopes]
    return list(
        session.scalars(
            select(EntityLink)
            .where(EntityLink.book_a_id.in_(book_ids), EntityLink.book_b_id.in_(book_ids))
            .order_by(EntityLink.created_at, EntityLink.id)
        )
    )


def resolve_links(
    items: Sequence[ScopedEntity], links: Sequence[EntityLink]
) -> list[tuple[EntityLink, ScopedEntity, ScopedEntity]]:
    """The corrections whose two entities are both among the visible `items`.

    A merge within one book is only visible from the position that linked both.
    """
    by_end = {item.link_end: item for item in items}
    resolved = []
    for link in links:
        end_a, end_b = link.ends
        if end_a not in by_end or end_b not in by_end:
            continue
        item_a, item_b = by_end[end_a], by_end[end_b]
        if link.position is not None and link.position > item_a.scope.max_position:
            continue
        resolved.append((link, item_a, item_b))
    return resolved


def link_entities(
    items: list[ScopedEntity], links: Sequence[EntityLink]
) -> list[list[ScopedEntity]]:
    """Group entities of the same type that share an unambiguous name or alias.

    A key is ambiguous when more than one entity of the same book carries it; such
    keys never link. Links combine transitively. Manual corrections among the visible
    items apply first: merges join two entities, and splits keep two entities out of
    one group, also against chains of other links. Groups and their members keep the
    order of `items`.
    """
    index_of = {id(item): index for index, item in enumerate(items)}
    merges: list[tuple[int, int]] = []
    excluded: list[tuple[int, int]] = []
    for link, item_a, item_b in resolve_links(items, links):
        pair = (index_of[id(item_a)], index_of[id(item_b)])
        (merges if link.kind == "merge" else excluded).append(pair)

    keys = [_link_keys(item) for item in items]
    carriers: dict[tuple[str, str], list[int]] = {}
    for index, item in enumerate(items):
        for key in keys[index]:
            carriers.setdefault((item.entity.type, key), []).append(index)

    parent = list(range(len(items)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def join(first: int, second: int) -> None:
        root_a, root_b = find(first), find(second)
        if root_a == root_b:
            return
        if any({find(a), find(b)} == {root_a, root_b} for a, b in excluded):
            return
        parent[root_b] = root_a

    for first, second in merges:
        join(first, second)
    for indexes in carriers.values():
        books = [items[index].scope.book_id for index in indexes]
        if len(set(books)) != len(books):
            continue
        for index in indexes[1:]:
            join(indexes[0], index)

    groups: dict[int, list[ScopedEntity]] = {}
    for index, item in enumerate(items):
        groups.setdefault(find(index), []).append(item)
    return list(groups.values())
