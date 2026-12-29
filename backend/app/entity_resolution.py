import logging
import re
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.extraction_schemas import (
    ChapterExtraction,
    EntityType,
    FactKind,
    KnownEntity,
    inflection_key,
    normalize_entity_name,
    require_allowed_entity_type,
    require_allowed_fact_kind,
    text_names,
    text_names_entity,
)
from app.extraction_yield import DropReason, ExtractionYield, ItemKind, excerpt_parts
from app.lookup import shown_name
from app.models import (
    Book,
    Chapter,
    Entity,
    EntityAlias,
    EntityLink,
    EntityMergeProposal,
    Fact,
    Paragraph,
    Relationship,
)
from app.note_images import image_references
from app.schemas import BookKind
from app.series_scope import (
    ScopedEntity,
    link_entities,
    list_scoped_entities,
    scope_links,
    visible_scopes,
)

logger = logging.getLogger(__name__)


class AmbiguousReferenceError(ValueError):
    """A name or alias matches several entities at the requested position."""


@dataclass
class _ContextEntry:
    """One entry of the extraction context: an entity, linked across volumes."""

    canonical_name: str
    entity_type: str
    aliases: list[str]
    fact_count: int
    mentioned: bool
    partly_mentioned: bool
    definitions: list[str]
    sort_key: tuple[int, int, str, str]


def known_entities_at_position(
    session: Session,
    book_id: str,
    position: int,
    *,
    block_text: str = "",
    entity_limit: int = 30,
    main_entity_limit: int = 8,
    names_from: int | None = None,
) -> list[KnownEntity]:
    """Entities the model may reference when extracting after `position`.

    The book itself counts up to `position`; every earlier volume of its series counts
    completely. Entities of different volumes that link by an unambiguous name or alias
    form one entry, named after the current book's entity if it has one.

    An entity is named as the reader knows it at `names_from`, by default `position`. A
    second pass names it as before its block: a name revealed inside the block does not
    resolve for the block's earlier paragraphs.

    When the limit is reached, entries the block mentions by a complete name come first,
    then the main people, then people it mentions by a part of their name, then the
    earliest entries.

    Entries of a non-fiction book carry the definitions this book gave them up to
    `position`, so that a later block does not define them again.
    """
    book = session.get(Book, book_id)
    if book is None:
        return []
    scopes = visible_scopes(session, book, position)
    items = list_scoped_entities(session, scopes)
    if not items:
        return []

    fact_counts: dict[str, int] = {}
    for scope in scopes:
        fact_counts.update(
            session.execute(
                select(Fact.entity_id, func.count(Fact.id))
                .where(Fact.book_id == scope.book_id, Fact.position <= scope.max_position)
                .group_by(Fact.entity_id)
            ).all()
        )

    definitions: dict[str, list[str]] = defaultdict(list)
    if book.kind == BookKind.NONFICTION:
        for entity_id, text in session.execute(
            select(Fact.entity_id, Fact.text)
            .where(
                Fact.book_id == book_id,
                Fact.position <= position,
                Fact.kind == FactKind.DEFINITION.value,
            )
            .order_by(Fact.position, Fact.id)
        ):
            definitions[entity_id].append(text)

    scope_order = {scope.book_id: index for index, scope in enumerate(scopes)}
    entries = [
        _context_entry(
            group,
            fact_counts,
            definitions,
            block_text,
            scope_order,
            book_id,
            names_from=position if names_from is None else names_from,
        )
        for group in link_entities(items, scope_links(session, scopes))
    ]
    entries.sort(key=lambda entry: entry.sort_key)

    main = sorted(
        (entry for entry in entries if entry.entity_type == "person"),
        key=lambda entry: (-entry.fact_count, entry.sort_key),
    )[:main_entity_limit]
    ranked = [
        *(entry for entry in entries if entry.mentioned),
        *main,
        *(entry for entry in entries if entry.partly_mentioned),
        *entries,
    ]
    chosen = list({id(entry): entry for entry in ranked}.values())[:entity_limit]
    chosen.sort(key=lambda entry: entry.sort_key)

    return [
        KnownEntity(
            canonical_name=entry.canonical_name,
            entity_type=EntityType(entry.entity_type),
            # The schema bounds the list; the first names are the earliest known ones.
            aliases=entry.aliases[:_MAX_KNOWN_ALIASES],
            definitions=entry.definitions,
        )
        for entry in chosen
    ]


_MAX_KNOWN_ALIASES = 100


def _context_entry(
    group: list[ScopedEntity],
    fact_counts: dict[str, int],
    definitions: Mapping[str, list[str]],
    block_text: str,
    scope_order: dict[str, int],
    current_book_id: str,
    *,
    names_from: int,
) -> _ContextEntry:
    primary = next(
        (member for member in group if member.scope.book_id == current_book_id),
        group[0],
    )
    canonical = shown_name(
        primary.entity,
        [
            alias
            for alias in primary.aliases
            if not primary.scope.is_current or alias.first_position <= names_from
        ],
    )
    seen = {normalize_entity_name(canonical)}
    aliases: list[str] = []
    for member in group:
        for name in (member.entity.canonical_name, *(alias.alias for alias in member.aliases)):
            key = normalize_entity_name(name)
            if key not in seen:
                seen.add(key)
                aliases.append(name)
    first = group[0]
    names = [canonical, *aliases]
    normalized_block = " ".join(block_text.split()).casefold()
    return _ContextEntry(
        canonical_name=canonical,
        entity_type=primary.entity.type,
        aliases=aliases,
        fact_count=sum(fact_counts.get(member.entity.id, 0) for member in group),
        mentioned=any(_mentions(normalized_block, name) for name in names),
        partly_mentioned=primary.entity.type == EntityType.PERSON
        and any(_mentions_part(block_text, name) for name in names),
        definitions=[text for member in group for text in definitions.get(member.entity.id, [])],
        sort_key=(
            scope_order[first.scope.book_id],
            first.entity.first_position,
            first.entity.canonical_name,
            first.entity.id,
        ),
    )


def _merge_from(
    session: Session, entity: Entity, other: Entity, position: int, *, block_start: int
) -> DropReason | None:
    """Merge two stored entries of one book from `position` on, unless they must stay apart.

    One block that names both as the same only proposes the merge: a single model answer
    may be a slip that would fuse two people. A later block (its paragraphs start at
    `block_start`) confirms it. Before `position` both stay separate entries, so the
    merge reveals nothing early. Entries of different types, or that the reader kept
    apart, are not merged.
    """
    if entity.type != other.type:
        return DropReason.ALIAS_CONFLICT
    candidate = EntityLink.between(
        kind="merge",
        entity_type=entity.type,
        first=(entity.book_id, entity.canonical_name),
        second=(other.book_id, other.canonical_name),
        position=position,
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
        return _propose_or_confirm(session, candidate, position, block_start=block_start)
    if existing.kind == "split":
        return DropReason.ALIAS_CONFLICT
    if existing.position is not None and position < existing.position:
        existing.position = position
        session.flush()
    return DropReason.DUPLICATE


def _propose_or_confirm(
    session: Session, merge: EntityLink, position: int, *, block_start: int
) -> DropReason | None:
    proposal = session.scalar(
        select(EntityMergeProposal).where(
            EntityMergeProposal.book_id == merge.book_a_id,
            EntityMergeProposal.entity_type == merge.entity_type,
            EntityMergeProposal.name_a == merge.name_a,
            EntityMergeProposal.name_b == merge.name_b,
        )
    )
    if proposal is None:
        session.add(
            EntityMergeProposal.between(
                book_id=merge.book_a_id,
                entity_type=merge.entity_type,
                names=(merge.name_a, merge.name_b),
                position=position,
            )
        )
        session.flush()
        return None
    if proposal.position >= block_start:
        # The same block cannot confirm what it proposed.
        return DropReason.DUPLICATE
    session.add(merge)
    session.flush()
    return None


def _mentions(block_text: str, name: str) -> bool:
    normalized_name = " ".join(name.split()).casefold()
    if not normalized_name:
        return False
    escaped_name = re.escape(normalized_name)
    return re.search(rf"(?<!\w){escaped_name}(?!\w)", block_text) is not None


# Capitalized words of a person's name that many people share: they identify nobody.
_TITLE_WORDS = frozenset(
    {
        "herr", "herrn", "frau", "fräulein", "doktor", "professor", "professorin",
        "onkel", "tante", "mutter", "vater", "bruder", "schwester", "oma", "opa",
        "großmutter", "großvater", "vetter", "cousin", "cousine", "könig", "königin",
        "prinz", "prinzessin", "graf", "gräfin", "baron", "baronin", "kapitän", "meister",
        "mister", "miss", "mrs", "doctor", "uncle", "aunt", "mother", "father",
        "brother", "sister", "grandma", "grandpa", "grandmother", "grandfather",
        "sir", "madam", "madame", "lord", "lady", "king", "queen", "prince", "princess",
        "count", "countess", "captain", "master", "der", "die", "das", "von", "the",
    }
)  # fmt: skip
_MIN_NAME_PART = 3


def _mentions_part(block_text: str, name: str) -> bool:
    """Whether the block contains a first or last name out of a person's full name.

    The spelling must agree, capital letter included: "Ernst" is not "ernst".
    """
    parts = [word.strip(".,'’\"„“»«()") for word in name.split()]
    distinctive = [
        re.escape(part)
        for part in parts
        if len(part) >= _MIN_NAME_PART
        and part[0].isupper()
        and part.casefold() not in _TITLE_WORDS
    ]
    if not distinctive:
        return False
    # German adds the genitive ending without an apostrophe ("Konrads Hut").
    return re.search(rf"(?<!\w)(?:{'|'.join(distinctive)})s?(?!\w)", block_text) is not None


def persist_block_extraction(
    session: Session,
    *,
    book: Book,
    chapter: Chapter,
    paragraphs: list[Paragraph],
    extraction: ChapterExtraction,
    known_entities: Sequence[KnownEntity] = (),
    item_yield: ExtractionYield | None = None,
    fact_positions: Collection[int] | None = None,
) -> int:
    """Store a validated extraction and return how many items had to be dropped.

    `known_entities` is the context the model was given. Entities of it that only exist
    in earlier volumes of a series are created in this book at their first use here.
    An item that names an ambiguous or unknown entity, or an alias of another entity, is
    dropped and counted; the rest of the block is kept. Structural problems (a chapter
    or paragraphs that do not belong together) still raise.

    `item_yield` additionally receives every item's outcome: kept, or dropped with its
    reason, including items without evidence and duplicates, which the returned count
    leaves out.

    `fact_positions` limits a second pass to the paragraphs that have no fact yet: a fact
    placed at any other position is dropped as already covered, also left out of the
    returned count.
    """
    counts = item_yield if item_yield is not None else ExtractionYield()
    paragraph_texts = [paragraph.text for paragraph in paragraphs]
    if not paragraphs:
        raise ValueError("Eine Extraktion benötigt mindestens einen Absatz.")
    block_start = min(paragraph.position for paragraph in paragraphs)
    if chapter.book_id != book.id:
        raise ValueError("Das Kapitel gehört nicht zum Buch der Extraktion.")

    if any(
        paragraph.book_id != book.id
        or paragraph.chapter_id != chapter.id
        or not chapter.start_position <= paragraph.position <= chapter.end_position
        for paragraph in paragraphs
    ):
        raise ValueError("Ein Absatz der Extraktion liegt außerhalb des aktuellen Kapitels.")

    # The extractor validates against the book's kind; a stored answer (a checkpoint) or a
    # caller that skipped it must not put types of another kind of book into the notes.
    for entity in extraction.entities:
        require_allowed_entity_type(entity.entity_type, book.kind)
    for fact in extraction.facts:
        require_allowed_fact_kind(fact.kind, book.kind)

    resolver = _EntityResolver(session, book.id, known_entities)
    dropped_items = 0

    def resolve_or_drop(name: str, position: int) -> tuple[Entity | None, DropReason | None]:
        nonlocal dropped_items
        try:
            entity = resolver.find_or_inherit(name, position)
        except AmbiguousReferenceError:
            dropped_items += 1
            return None, DropReason.AMBIGUOUS_ENTITY
        if entity is None:
            dropped_items += 1
            return None, DropReason.UNKNOWN_ENTITY
        return entity, None

    def reference_position(reference: str) -> int | None:
        for index, paragraph in enumerate(paragraphs):
            if reference == f"p{index}":
                return paragraph.position
        return None

    def paragraph_evidence(reference: str, evidence_items: tuple[str, ...]) -> bool:
        position = reference_position(reference)
        if position is None:
            return False
        paragraph = next(
            (item for item in paragraphs if item.position == position),
            None,
        )
        if paragraph is None:
            return False
        normalized_text = " ".join(paragraph.text.split()).casefold()
        for evidence in (part for item in evidence_items for part in excerpt_parts(item)):
            normalized_evidence = " ".join(evidence.split()).casefold()
            if not normalized_evidence:
                continue
            matches = sum(
                1
                for item in paragraphs
                if normalized_evidence in " ".join(item.text.split()).casefold()
            )
            if matches == 1 and normalized_evidence in normalized_text:
                return True
        return False

    def omit_or_position(reference: str, evidence_items: tuple[str, ...]) -> int | None:
        if not paragraph_evidence(reference, evidence_items):
            return None
        position = reference_position(reference)
        if position is None:
            return None
        return position

    def first_evidence_position(name: str) -> int | None:
        return next(
            (paragraph.position for paragraph in paragraphs if text_names(paragraph.text, name)),
            None,
        )

    known_names = _KnownNames(session, book)

    def last_evidence_position(name: str) -> int | None:
        return next(
            (
                paragraph.position
                for paragraph in sorted(paragraphs, key=lambda item: item.position, reverse=True)
                if text_names_entity(
                    paragraph.text, name, known_names.others(name, paragraph.position)
                )
            ),
            None,
        )

    for item in sorted(
        extraction.entities,
        key=lambda entity: normalize_entity_name(entity.canonical_name),
    ):
        entity_position = first_evidence_position(item.canonical_name)
        if entity_position is None:
            counts.drop_missing_evidence(ItemKind.ENTITY, [item.canonical_name], paragraph_texts)
            continue
        try:
            entity = resolver.find(item.canonical_name, entity_position)
        except AmbiguousReferenceError:
            dropped_items += 1
            counts.drop(ItemKind.ENTITY, DropReason.AMBIGUOUS_ENTITY)
            continue
        if entity is None:
            # Another grammatical form of a stored name ("im Goldenen Hirsch") is that
            # entry, not a new one; the type must agree, so a group keeps apart.
            entity = resolver.find_inflected(
                item.canonical_name, entity_position, item.entity_type
            )
        counts.keep(ItemKind.ENTITY)
        if entity is not None:
            if entity.type != item.entity_type.value:
                # The first classification wins; one inconsistent model answer must not
                # abort a long extraction. Names are book text and stay out of the log.
                logger.warning(
                    "Entitätstyp widerspricht dem gespeicherten Typ und wird ignoriert: "
                    "stored=%s model=%s",
                    entity.type,
                    item.entity_type.value,
                )
            continue

        if resolver.reveal_stored(item.canonical_name, item.entity_type, entity_position):
            continue

        entity = Entity(
            id=_entity_id(book.id, item.entity_type, item.canonical_name),
            book_id=book.id,
            type=item.entity_type.value,
            canonical_name=item.canonical_name,
            first_position=entity_position,
        )
        session.add(entity)
        session.flush()
        resolver.add_entity(entity)

    for item in sorted(
        extraction.aliases,
        key=lambda alias: normalize_entity_name(alias.alias),
    ):
        # Only the alias itself is evidence, never its owner's name (spoiler protection).
        alias_position = first_evidence_position(item.alias)
        if alias_position is None:
            counts.drop_missing_evidence(ItemKind.ALIAS, [item.alias], paragraph_texts)
            continue
        entity, reason = resolve_or_drop(item.entity_name, alias_position)
        if entity is None:
            counts.drop(ItemKind.ALIAS, reason)
            continue
        try:
            alias_owner = resolver.find(item.alias, alias_position)
            existing_alias = resolver.find_alias(item.alias, alias_position)
        except AmbiguousReferenceError:
            dropped_items += 1
            counts.drop(ItemKind.ALIAS, DropReason.AMBIGUOUS_ENTITY)
            continue
        other = alias_owner
        if other is None and existing_alias is not None:
            other = session.get(Entity, existing_alias.entity_id)
        if other is not None and other.id != entity.id:
            # The block names a stored entry as another one: the model links the two.
            reason = _merge_from(
                session, entity, other, alias_position, block_start=block_start
            )
            if reason is None:
                counts.keep(ItemKind.ALIAS)
                continue
            if reason is DropReason.ALIAS_CONFLICT:
                dropped_items += 1
            counts.drop(ItemKind.ALIAS, reason)
            continue
        if normalize_entity_name(item.alias) == normalize_entity_name(entity.canonical_name):
            counts.drop(ItemKind.ALIAS, DropReason.DUPLICATE)
            continue

        stored_alias = next(
            (
                alias
                for alias in session.scalars(
                    select(EntityAlias).where(EntityAlias.entity_id == entity.id)
                )
                if normalize_entity_name(alias.alias) == normalize_entity_name(item.alias)
            ),
            None,
        )
        if stored_alias is None:
            counts.keep(ItemKind.ALIAS)
            stored_alias = EntityAlias(
                entity_id=entity.id,
                alias=item.alias,
                first_position=alias_position,
                reveals_name=item.reveals_name,
            )
            session.add(stored_alias)
            session.flush()
        else:
            counts.drop(ItemKind.ALIAS, DropReason.DUPLICATE)
            if alias_position < stored_alias.first_position:
                stored_alias.first_position = alias_position
                session.flush()
            if item.reveals_name and not stored_alias.reveals_name:
                stored_alias.reveals_name = True
                session.flush()
        resolver.add_alias(entity, stored_alias)

    image_positions = image_references(paragraphs)
    existing_facts = {
        (fact.entity_id, fact.position, fact.kind, fact.text)
        for fact in session.scalars(select(Fact).where(Fact.book_id == book.id))
    }
    for item in sorted(
        extraction.facts,
        key=lambda fact: (normalize_entity_name(fact.entity_name), fact.kind),
    ):
        fact_position = omit_or_position(
            item.paragraph_ref,
            (item.source_excerpt, item.text, item.entity_name),
        )
        if fact_position is None:
            counts.drop_unlocated(
                ItemKind.FACT, (item.source_excerpt, item.text), paragraph_texts
            )
            continue
        if fact_positions is not None and fact_position not in fact_positions:
            counts.drop(ItemKind.FACT, DropReason.ALREADY_COVERED)
            continue
        if book.kind == BookKind.NONFICTION and not resolver.knows(
            item.entity_name, fact_position
        ):
            # Non-fiction may explain a term before it names it, as in a table with the name
            # below. Such a fact is shown from the name on. A novel does so to hide who someone
            # is, so there the fact is dropped.
            name_position = first_evidence_position(item.entity_name)
            fact_position = max(fact_position, name_position or fact_position)
        entity, reason = resolve_or_drop(item.entity_name, fact_position)
        if entity is None:
            counts.drop(ItemKind.FACT, reason)
            continue
        fact_key = (entity.id, fact_position, item.kind.value, item.text)
        if fact_key in existing_facts:
            counts.drop(ItemKind.FACT, DropReason.DUPLICATE)
            continue
        counts.keep(ItemKind.FACT)
        session.add(
            Fact(
                book_id=book.id,
                entity_id=entity.id,
                chapter_id=chapter.id,
                text=item.text,
                position=fact_position,
                source_excerpt=item.source_excerpt,
                kind=item.kind.value,
                image_position=image_positions.get(item.image_ref),
            )
        )
        existing_facts.add(fact_key)

    existing_relationships = {
        (relation.entity_a_id, relation.entity_b_id, relation.label, relation.position)
        for relation in session.scalars(select(Relationship).where(Relationship.book_id == book.id))
    }
    for item in sorted(
        extraction.relationships,
        key=lambda relation: normalize_entity_name(relation.label),
    ):
        # The text must name both entities. Which paragraph states the bond is unknown, so it
        # is shown from the last one naming either: an earlier one could give it away.
        evidence = {
            name: last_evidence_position(name)
            for name in (item.entity_a_name, item.entity_b_name)
        }
        unnamed = [name for name, last_position in evidence.items() if last_position is None]
        if unnamed:
            counts.drop_missing_evidence(ItemKind.RELATIONSHIP, unnamed, paragraph_texts)
            continue
        position = max(
            last_position for last_position in evidence.values() if last_position is not None
        )
        entity_a, reason_a = resolve_or_drop(item.entity_a_name, position)
        entity_b, reason_b = resolve_or_drop(item.entity_b_name, position)
        if entity_a is None or entity_b is None:
            counts.drop(ItemKind.RELATIONSHIP, reason_a or reason_b)
            continue
        relationship_key = (
            entity_a.id,
            entity_b.id,
            item.label,
            position,
        )
        # A later chapter of a non-fiction book often states the same connection again.
        repeated = book.kind == BookKind.NONFICTION and any(
            key[:3] == relationship_key[:3] and key[3] <= position
            for key in existing_relationships
        )
        if repeated or relationship_key in existing_relationships:
            counts.drop(ItemKind.RELATIONSHIP, DropReason.DUPLICATE)
            continue
        counts.keep(ItemKind.RELATIONSHIP)
        session.add(
            Relationship(
                book_id=book.id,
                entity_a_id=entity_a.id,
                entity_b_id=entity_b.id,
                label=item.label,
                position=position,
            )
        )
        existing_relationships.add(relationship_key)

    session.flush()
    return dropped_items


class _KnownNames:
    """The names a reader knows an entity by, per position of the book."""

    def __init__(self, session: Session, book: Book) -> None:
        self._session = session
        self._book = book
        self._by_position: dict[int, dict[str, list[str]]] = {}

    def others(self, name: str, position: int) -> list[str]:
        """All names of the entity `name` stands for at `position`.

        Empty if `name` is unknown or ambiguous there; names several entities share are
        left out, because they are no evidence for one of them.
        """
        if position not in self._by_position:
            self._by_position[position] = self._load(position)
        return self._by_position[position].get(normalize_entity_name(name), [])

    def _load(self, position: int) -> dict[str, list[str]]:
        scopes = visible_scopes(self._session, self._book, position)
        groups = link_entities(
            list_scoped_entities(self._session, scopes), scope_links(self._session, scopes)
        )
        names_by_group = [
            {
                normalize_entity_name(name): name
                for member in group
                for name in (
                    member.entity.canonical_name,
                    *(alias.alias for alias in member.aliases),
                )
            }
            for group in groups
        ]
        owners = Counter(key for names in names_by_group for key in names)
        known: dict[str, list[str]] = {}
        for names in names_by_group:
            own = {key: name for key, name in names.items() if owners[key] == 1}
            known.update(dict.fromkeys(own, list(own.values())))
        return known


class _EntityResolver:
    def __init__(
        self,
        session: Session,
        book_id: str,
        known_entities: Sequence[KnownEntity] = (),
    ) -> None:
        self._session = session
        self._book_id = book_id
        self._known = _unambiguous_known_names(known_entities)
        self._canonical: dict[str, list[Entity]] = defaultdict(list)
        self._aliases: dict[str, list[tuple[EntityAlias, Entity]]] = defaultdict(list)
        self._inflected: dict[str, list[tuple[Entity, int]]] = defaultdict(list)

        entities = list(
            session.scalars(
                select(Entity).where(Entity.book_id == book_id).order_by(Entity.first_position)
            )
        )
        for entity in entities:
            self.add_entity(entity)
        for alias, entity in session.execute(
            select(EntityAlias, Entity)
            .join(Entity, Entity.id == EntityAlias.entity_id)
            .where(Entity.book_id == book_id)
        ):
            self.add_alias(entity, alias)

    def add_entity(self, entity: Entity) -> None:
        candidates = self._canonical[normalize_entity_name(entity.canonical_name)]
        if all(candidate.id != entity.id for candidate in candidates):
            candidates.append(entity)
            self._inflected[inflection_key(entity.canonical_name)].append(
                (entity, entity.first_position)
            )

    def add_alias(self, entity: Entity, alias: EntityAlias) -> None:
        candidates = self._aliases[normalize_entity_name(alias.alias)]
        if all(candidate[0].id != alias.id for candidate in candidates):
            candidates.append((alias, entity))
            self._inflected[inflection_key(alias.alias)].append((entity, alias.first_position))

    def find(self, name: str, position: int) -> Entity | None:
        normalized = normalize_entity_name(name)
        candidates = {
            entity.id: entity
            for entity in self._canonical.get(normalized, [])
            if entity.first_position <= position
        }
        for alias, entity in self._aliases.get(normalized, []):
            if alias.first_position <= position and entity.first_position <= position:
                candidates[entity.id] = entity
        if len(candidates) > 1:
            raise AmbiguousReferenceError(
                f"Die Entitätsreferenz {name!r} ist an dieser Stelle mehrdeutig."
            )
        return next(iter(candidates.values()), None)

    def find_inflected(
        self, name: str, position: int, entity_type: EntityType | None = None
    ) -> Entity | None:
        """The one stored entry whose name `name` is another grammatical form of.

        Several matching entries stay apart: nothing is merged on a guess. A name some
        entry has as written is never read as another entry's form.
        """
        normalized = normalize_entity_name(name)
        if normalized in self._canonical or normalized in self._aliases:
            return None
        matches = {
            entity.id: entity
            for entity, name_position in self._inflected.get(inflection_key(name), [])
            if name_position <= position
            and entity.first_position <= position
            and (entity_type is None or entity.type == entity_type.value)
        }
        return next(iter(matches.values())) if len(matches) == 1 else None

    def knows(self, name: str, position: int) -> bool:
        """Whether `name` stands for an entry up to `position`, or for several."""
        if normalize_entity_name(name) in self._known:
            return True
        try:
            return (self.find(name, position) or self.find_inflected(name, position)) is not None
        except AmbiguousReferenceError:
            return True

    def find_or_inherit(self, name: str, position: int) -> Entity | None:
        """Find an entity, or create one the model was told about from an earlier volume.

        It is created at `position`, its first use in this book, under the canonical
        name it has in the earlier volume; linking at query time joins both.
        """
        entity = self.find(name, position) or self.find_inflected(name, position)
        if entity is not None:
            return entity
        known = self._known.get(normalize_entity_name(name))
        if known is None:
            return None

        stored = self._reveal(known.canonical_name, known.entity_type, position)
        if stored is not None:
            return stored

        entity = Entity(
            id=_entity_id(self._book_id, known.entity_type, known.canonical_name),
            book_id=self._book_id,
            type=known.entity_type.value,
            canonical_name=known.canonical_name,
            first_position=position,
        )
        self._session.add(entity)
        self._session.flush()
        self.add_entity(entity)
        return entity

    def reveal_stored(self, name: str, entity_type: EntityType, position: int) -> bool:
        """Move an already stored entity of this name and type up to `position`.

        Notes of an earlier run can outlive a restart from a lower chapter; such an entity
        is hidden by `find` until its first position reaches this block.
        """
        return self._reveal(name, entity_type, position) is not None

    def _reveal(self, name: str, entity_type: EntityType, position: int) -> Entity | None:
        for candidate in self._canonical.get(normalize_entity_name(name), []):
            if candidate.type == entity_type.value:
                if position < candidate.first_position:
                    candidate.first_position = position
                    self._session.flush()
                return candidate
        return None

    def find_alias(self, alias_text: str, position: int) -> EntityAlias | None:
        normalized = normalize_entity_name(alias_text)
        candidates = [
            alias
            for alias, entity in self._aliases.get(normalized, [])
            if alias.first_position <= position and entity.first_position <= position
        ]
        entity_ids = {alias.entity_id for alias in candidates}
        entity_ids.update(
            entity.id
            for entity in self._canonical.get(normalized, [])
            if entity.first_position <= position
        )
        if len(entity_ids) > 1:
            raise AmbiguousReferenceError(
                f"Der Alias {alias_text!r} ist an dieser Stelle mehrdeutig."
            )
        return candidates[0] if candidates else None


def _entity_id(book_id: str, entity_type: EntityType, canonical_name: str) -> str:
    normalized_name = normalize_entity_name(canonical_name)
    return str(
        uuid5(
            NAMESPACE_URL,
            f"ai-reading-assistant:{book_id}:entity:{entity_type.value}:{normalized_name}",
        )
    )


def _unambiguous_known_names(
    known_entities: Sequence[KnownEntity],
) -> dict[str, KnownEntity]:
    """Names (canonical or alias) that point to exactly one known entity."""
    owners: dict[str, list[KnownEntity]] = defaultdict(list)
    for known in known_entities:
        for name in (known.canonical_name, *known.aliases):
            owners[normalize_entity_name(name)].append(known)
    return {
        name: candidates[0]
        for name, candidates in owners.items()
        if len({id(candidate) for candidate in candidates}) == 1
    }
