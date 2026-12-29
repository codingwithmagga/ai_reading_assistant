"""Entries that probably stand for the same person or thing, for the reader to decide.

Nothing here merges anything. A suggestion comes from one extraction block that named two
entries as the same, or from two names that fit together ("Konrad" and "Konrad Seiler").
Only what the reader may see at the position is used, so a suggestion reveals nothing.
Names are compared on every read and stored nowhere: they are weaker evidence than the
text, so they must not count as the proposal that a later block confirms.
"""

from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.extraction_schemas import (
    EntityType,
    distinctive_name_parts,
    form_of_address,
    starts_with_article,
)
from app.models import EntityLink, EntityMergeProposal
from app.series_scope import ScopedEntity, VolumeScope, resolve_links

Entry = list[ScopedEntity]
NameParts = frozenset[str]


def suggest_merges(
    session: Session,
    scopes: Sequence[VolumeScope],
    entries: Sequence[Entry],
    links: Sequence[EntityLink],
) -> list[tuple[Entry, Entry]]:
    """Pairs of `entries` that may be one, without those the reader keeps apart."""
    entry_of = {member.link_end: index for index, entry in enumerate(entries) for member in entry}
    items = [member for entry in entries for member in entry]
    kept_apart = {
        frozenset((entry_of[first.link_end], entry_of[second.link_end]))
        for link, first, second in resolve_links(items, links)
        if link.kind == "split"
    }
    pairs = [*_proposed_pairs(session, scopes, entry_of), *_fitting_names(entries)]
    return [
        (entries[min(pair)], entries[max(pair)])
        for pair in dict.fromkeys(pairs)
        if len(pair) == 2 and pair not in kept_apart
    ]


def _proposed_pairs(
    session: Session,
    scopes: Sequence[VolumeScope],
    entry_of: dict[tuple[str, str, str], int],
) -> list[frozenset[int]]:
    visible = or_(
        *(
            (EntityMergeProposal.book_id == scope.book_id)
            & (EntityMergeProposal.position <= scope.max_position)
            for scope in scopes
        )
    )
    proposals = session.scalars(
        select(EntityMergeProposal)
        .where(visible)
        .order_by(EntityMergeProposal.position, EntityMergeProposal.id)
    )
    ends = [
        [(item.book_id, item.entity_type, name) for name in (item.name_a, item.name_b)]
        for item in proposals
    ]
    return [
        frozenset(entry_of[end] for end in pair)
        for pair in ends
        if all(end in entry_of for end in pair)
    ]


def _fitting_names(entries: Sequence[Entry]) -> list[frozenset[int]]:
    """Persons of whom one has a shorter form of the other's name, and nobody else does.

    A shared last name alone is weak evidence, because families share it. So the shorter
    name must be part of the longer one, its words must belong to no third person, and
    the forms of address must not contradict ("Herr" and "Frau").
    """
    names = {
        index: _all_names(entry)
        for index, entry in enumerate(entries)
        if entry[0].entity.type == EntityType.PERSON
    }
    parts = {index: _name_parts(own) for index, own in names.items()}
    carriers: dict[str, set[int]] = defaultdict(set)
    for index, own in parts.items():
        for part in frozenset().union(*own):
            carriers[part].add(index)

    pairs = []
    for index, own in parts.items():
        for shorter in sorted(own, key=sorted):
            others = set().union(*(carriers[part] for part in shorter)) - {index}
            if len(others) != 1:
                continue
            other = others.pop()
            if (
                any(shorter <= longer for longer in parts[other])
                and not _different_full_names(own, parts[other])
                and not _different_address(names[index], names[other])
            ):
                pairs.append(frozenset((index, other)))
    return pairs


def _all_names(entry: Entry) -> list[str]:
    return [
        name
        for member in entry
        for name in (member.entity.canonical_name, *(alias.alias for alias in member.aliases))
    ]


def _name_parts(names: Sequence[str]) -> set[NameParts]:
    """The distinctive words of each name; "der Mann am Tor" is a description, no name."""
    parts = (
        frozenset(part.casefold() for part in distinctive_name_parts(name))
        for name in names
        if not starts_with_article(name)
    )
    return {words for words in parts if words}


def _different_full_names(first: set[NameParts], second: set[NameParts]) -> bool:
    """Whether both have a full name and none fits: "Konrad Seiler" and "Clara Seiler"."""
    full_first = [words for words in first if len(words) > 1]
    full_second = [words for words in second if len(words) > 1]
    return bool(full_first and full_second) and not any(
        one <= other or other <= one for one in full_first for other in full_second
    )


def _different_address(first: Sequence[str], second: Sequence[str]) -> bool:
    forms = [
        {form for name in names if (form := form_of_address(name))} for names in (first, second)
    ]
    return all(forms) and forms[0].isdisjoint(forms[1])
