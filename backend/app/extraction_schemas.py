import re
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from enum import StrEnum
from functools import lru_cache
from itertools import dropwhile
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.extraction_yield import DropReason, ExtractionYield, ItemKind, excerpt_parts

ParagraphReference = Annotated[
    str,
    StringConstraints(pattern=r"^p[0-9]{1,6}$", min_length=2, max_length=7),
]
# Sentence punctuation the model copies from the book text after a name ("Tante Petunia.").
_TRAILING_NAME_PUNCTUATION = ",;:!?…"
_NAME_QUOTES = '"«»“”„‹›'
# Name endings whose period belongs to the name ("King Jr."), besides initials and dotted
# abbreviations, which are recognized by their shape.
_PERIOD_NAME_SUFFIXES = frozenset({"jr", "sr"})


# German declension endings: a name the model gives in its base form ("Tropfender Kessel")
# is found in an inflected passage ("im Tropfenden Kessel").
_INFLECTION_ENDINGS = ("en", "em", "er", "es", "e", "n", "s")
# Shorter words are only matched as written; too many other words share their stem.
_MIN_INFLECTED_STEM = 4
# Nouns whose plural changes the stem, as the end of a word without its inflection ending: the
# notes use the singular ("steuerliches Risiko") where the book may only have the plural
# ("steuerliche Risiken"). A list, not a rule: "Otto" is no singular of "Otten".
_PLURAL_STEMS = {
    "risiko": "risik",
    "konto": "kont",
    "saldo": "sald",
    "portfolio": "portfoli",
    "kriterium": "kriteri",
    "zentrum": "zentr",
    "prinzip": "prinzipi",
    "satz": "sätz",
    "markt": "märkt",
    "trag": "träg",
    "spruch": "sprüch",
}
_ARTICLES = (
    "der", "die", "das", "den", "dem", "des",
    "ein", "eine", "einen", "einem", "einer", "eines",
    "im", "am", "ans", "ins", "zum", "zur", "vom", "beim",
    "the", "a", "an",
)  # fmt: skip
# A leading definite article is no part of a name's identity ("die Dursleys" = "Dursleys").
_DEFINITE_ARTICLES = frozenset({"der", "die", "das", "den", "dem", "des", "the"})
# A name never starts with an indefinite article: "ein Wald" describes, it does not name.
_INDEFINITE_ARTICLES = frozenset({"ein", "eine", "einen", "einem", "einer", "eines", "a", "an"})
# Aliases are names or titles used as names, never descriptions or phrases.
_MAX_ALIAS_WORDS = 5
_DESCRIPTION_WORDS = frozenset({"namens", "named", "called"})
_LEADING_PREPOSITIONS = frozenset(
    {"im", "in", "am", "auf", "unter", "hinter", "neben", "zum", "zur", "beim", "at", "on"}
)
# Lowercase words that belong to a name after an article: "die von Trottas", "the de Winters".
_NAME_PARTICLES = frozenset(
    {
        "von", "vom", "zu", "zum", "zur", "van", "der", "den", "ten", "ter", "de", "des",
        "del", "della", "di", "da", "dos", "du", "la", "le", "al", "el", "bin", "ibn", "of",
    }
)  # fmt: skip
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
_MALE_ADDRESS = frozenset(
    {
        "herr", "herrn", "onkel", "vater", "bruder", "opa", "großvater", "vetter", "cousin",
        "könig", "prinz", "graf", "baron", "mister", "mr", "uncle", "father", "brother",
        "grandpa", "grandfather", "sir", "lord", "king", "prince", "count",
    }
)  # fmt: skip
_FEMALE_ADDRESS = frozenset(
    {
        "frau", "fräulein", "professorin", "tante", "mutter", "schwester", "oma",
        "großmutter", "cousine", "königin", "prinzessin", "gräfin", "baronin", "miss",
        "mrs", "ms", "aunt", "mother", "sister", "grandma", "grandmother", "madam",
        "madame", "lady", "queen", "princess", "countess",
    }
)  # fmt: skip


def _period_belongs_to_name(name: str) -> bool:
    last_word = name[:-1].rsplit(maxsplit=1)[-1] if name[:-1].strip() else ""
    if last_word.endswith("."):
        return False
    return (
        (len(last_word) == 1 and last_word.isalpha())
        or "." in last_word
        or last_word.casefold() in _PERIOD_NAME_SUFFIXES
    )


def _strip_trailing_punctuation(name: str) -> str:
    """Remove sentence punctuation after a model-provided name; keep initials like "Mr H."."""
    while True:
        stripped = name.strip().rstrip(_TRAILING_NAME_PUNCTUATION).rstrip()
        without_quotes = stripped.rstrip(_NAME_QUOTES).rstrip()
        if not any(quote in without_quotes for quote in _NAME_QUOTES):
            stripped = without_quotes
        if stripped.endswith(".") and not _period_belongs_to_name(stripped):
            stripped = stripped[:-1]
        if stripped == name:
            break
        name = stripped
    if not name:
        raise ValueError("Ein Name darf nicht nur aus Satzzeichen bestehen.")
    return name


ModelEntityName = Annotated[
    str,
    StringConstraints(min_length=1, max_length=500),
    AfterValidator(_strip_trailing_punctuation),
]
ExcerptText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
]


class EntityType(StrEnum):
    PERSON = "person"
    PLACE = "place"
    GROUP = "group"
    OBJECT = "object"
    CONCEPT = "concept"
    # Entity types of non-fiction: a term, principle, method, theory, or metric; a
    # technology, library, product, or financial instrument; a book, paper, or study the
    # book cites.
    TERM = "term"
    TOOL = "tool"
    WORK = "work"


class FactKind(StrEnum):
    DESCRIPTION = "description"
    RELATIONSHIP = "relationship"
    EVENT = "event"
    MOTIVATION = "motivation"
    # Fact kinds of non-fiction; a claim is an argument, recommendation, or opinion of
    # the author.
    DEFINITION = "definition"
    EXAMPLE = "example"
    CLAIM = "claim"


# Each kind of book allows its own entity types and fact kinds, keyed by `BookKind` value.
_ENTITY_TYPES_BY_BOOK_KIND = {
    "fiction": frozenset(
        {
            EntityType.PERSON,
            EntityType.PLACE,
            EntityType.GROUP,
            EntityType.OBJECT,
            EntityType.CONCEPT,
        }
    ),
    "nonfiction": frozenset(
        {
            EntityType.PERSON,
            EntityType.GROUP,
            EntityType.PLACE,
            EntityType.TERM,
            EntityType.TOOL,
            EntityType.WORK,
        }
    ),
}
_FACT_KINDS_BY_BOOK_KIND = {
    "fiction": frozenset(
        {FactKind.DESCRIPTION, FactKind.RELATIONSHIP, FactKind.EVENT, FactKind.MOTIVATION}
    ),
    "nonfiction": frozenset(
        {
            FactKind.DEFINITION,
            FactKind.DESCRIPTION,
            FactKind.EXAMPLE,
            FactKind.CLAIM,
            FactKind.RELATIONSHIP,
            FactKind.EVENT,
        }
    ),
}
BOOK_KIND_CONTEXT_KEY = "book_kind"


def allowed_entity_types(book_kind: str) -> frozenset[EntityType]:
    """The entity types a book of this kind (a `BookKind` value) may have."""
    try:
        return _ENTITY_TYPES_BY_BOOK_KIND[str(book_kind)]
    except KeyError:
        raise ValueError(f"Unknown book kind {str(book_kind)!r}.") from None


def allowed_fact_kinds(book_kind: str) -> frozenset[FactKind]:
    """The fact kinds a book of this kind (a `BookKind` value) may have."""
    try:
        return _FACT_KINDS_BY_BOOK_KIND[str(book_kind)]
    except KeyError:
        raise ValueError(f"Unknown book kind {str(book_kind)!r}.") from None


def require_allowed_entity_type(entity_type: EntityType | str, book_kind: str) -> None:
    if EntityType(entity_type) not in allowed_entity_types(book_kind):
        raise ValueError(
            f"Der Entitätstyp {EntityType(entity_type).value!r} ist für ein Buch der Art "
            f"{str(book_kind)!r} nicht erlaubt."
        )


def require_allowed_fact_kind(fact_kind: FactKind | str, book_kind: str) -> None:
    if FactKind(fact_kind) not in allowed_fact_kinds(book_kind):
        raise ValueError(
            f"Die Faktenart {FactKind(fact_kind).value!r} ist für ein Buch der Art "
            f"{str(book_kind)!r} nicht erlaubt."
        )


BlockSummaryText = Annotated[str, StringConstraints(min_length=1, max_length=4_000)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _book_kind_in(info: ValidationInfo) -> str | None:
    """The kind of book an answer is validated for; without it, any known value passes."""
    context = info.context
    return context.get(BOOK_KIND_CONTEXT_KEY) if isinstance(context, dict) else None


class EntityExtraction(StrictModel):
    canonical_name: ModelEntityName
    entity_type: EntityType
    first_mention_ref: ParagraphReference = "p0"

    @field_validator("entity_type")
    @classmethod
    def entity_type_fits_book_kind(cls, value: EntityType, info: ValidationInfo) -> EntityType:
        book_kind = _book_kind_in(info)
        if book_kind is not None:
            require_allowed_entity_type(value, book_kind)
        return value


class AliasExtraction(StrictModel):
    entity_name: ModelEntityName
    alias: ModelEntityName
    paragraph_ref: ParagraphReference = "p0"
    # The alias is the proper name of an entity known only by a description so far.
    reveals_name: bool = False


class FactExtraction(StrictModel):
    entity_name: ModelEntityName
    text: Annotated[str, StringConstraints(min_length=1, max_length=2_000)]
    paragraph_ref: ParagraphReference = "p0"
    source_excerpt: ExcerptText
    kind: FactKind
    # Unchecked on purpose: a reference the block does not have is dropped when the fact is
    # stored, and must not make the whole answer invalid.
    image_ref: str | None = None

    @field_validator("kind")
    @classmethod
    def kind_fits_book_kind(cls, value: FactKind, info: ValidationInfo) -> FactKind:
        book_kind = _book_kind_in(info)
        if book_kind is not None:
            require_allowed_fact_kind(value, book_kind)
        return value


class RelationshipExtraction(StrictModel):
    entity_a_name: ModelEntityName
    entity_b_name: ModelEntityName
    label: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    paragraph_ref: ParagraphReference = "p0"


class ChapterExtraction(StrictModel):
    entities: list[EntityExtraction] = Field(max_length=500)
    aliases: list[AliasExtraction] = Field(max_length=1_000)
    facts: list[FactExtraction] = Field(max_length=2_000)
    relationships: list[RelationshipExtraction] = Field(max_length=1_000)
    # Short narration of the supplied block, from its text only: context for the chapter's
    # summaries, never returned on its own. Checkpoints stored before it existed lack it.
    block_summary: BlockSummaryText | None = None


def chapter_extraction_json_schema(book_kind: str, *, with_images: bool = False) -> dict[str, Any]:
    """The output schema of `ChapterExtraction` offering only the values the kind allows.

    Only a request `with_images` offers `image_ref`; the others stay as they were before it.
    """
    schema = ChapterExtraction.model_json_schema()
    definitions = schema["$defs"]
    allowed_types = allowed_entity_types(book_kind)
    allowed_kinds = allowed_fact_kinds(book_kind)
    definitions["EntityType"]["enum"] = [item.value for item in EntityType if item in allowed_types]
    definitions["FactKind"]["enum"] = [item.value for item in FactKind if item in allowed_kinds]
    if not with_images:
        del definitions["FactExtraction"]["properties"]["image_ref"]
    return schema


class ChapterParagraph(StrictModel):
    reference: ParagraphReference
    # Empty only for an image without description and caption.
    text: str
    image_ref: str | None = None

    @model_validator(mode="after")
    def has_text_or_image(self) -> "ChapterParagraph":
        if not self.text and self.image_ref is None:
            raise ValueError("A paragraph needs a text or an image.")
        return self


class KnownEntity(StrictModel):
    canonical_name: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    entity_type: EntityType
    aliases: list[Annotated[str, StringConstraints(min_length=1, max_length=500)]] = Field(
        default_factory=list,
        max_length=100,
    )
    definitions: list[str] = Field(default_factory=list)


def normalize_extraction(
    result: ChapterExtraction,
    paragraphs: list[ChapterParagraph],
    known_entities: list[KnownEntity],
    item_yield: ExtractionYield | None = None,
) -> ChapterExtraction:
    """Map names onto known entities and drop items whose entity cannot be resolved.

    Dropped items, and entities settled here, are counted in `item_yield`.
    """
    counts = item_yield if item_yield is not None else ExtractionYield()
    normalized = result.model_copy(deep=True)
    named_entities = []
    for entity in normalized.entities:
        if _starts_as_a_name(entity.canonical_name):
            named_entities.append(entity)
        else:
            counts.drop(ItemKind.ENTITY, DropReason.NOT_A_NAME)
    normalized.entities = named_entities
    merged_entities = _merge_duplicate_entities(normalized.entities)
    for _ in range(len(named_entities) - len(merged_entities)):
        counts.drop(ItemKind.ENTITY, DropReason.DUPLICATE)
    normalized.entities = merged_entities
    candidates: dict[str, list[tuple[str, EntityType]]] = {}
    known_names = set()

    def add_candidate(name: str, candidate: tuple[str, EntityType]) -> None:
        key = normalize_entity_name(name)
        if candidate not in candidates.setdefault(key, []):
            candidates[key].append(candidate)

    for known in known_entities:
        canonical = known.canonical_name
        known_names.add(normalize_entity_name(canonical))
        add_candidate(canonical, (canonical, known.entity_type))
        for alias in known.aliases:
            known_names.add(normalize_entity_name(alias))
            add_candidate(alias, (canonical, known.entity_type))

    kept_entities = []
    for entity in normalized.entities:
        known_match = _resolve_known_name(
            entity.canonical_name, candidates
        ) or _resolve_inflected_name(entity.canonical_name, candidates, entity.entity_type)
        if known_match is not None:
            canonical, entity_type = known_match
            entity.canonical_name = canonical
            entity.entity_type = entity_type
            counts.keep(ItemKind.ENTITY)
            continue
        kept_entities.append(entity)
    normalized.entities = kept_entities

    for entity in normalized.entities:
        add_candidate(
            entity.canonical_name,
            (entity.canonical_name, entity.entity_type),
        )

    def resolve_name(name: str) -> tuple[str, EntityType] | None:
        known_match = _resolve_known_name(name, candidates)
        if known_match is not None:
            return known_match
        normalized_name = normalize_entity_name(name)
        for entity in normalized.entities:
            if normalize_entity_name(entity.canonical_name) == normalized_name:
                return entity.canonical_name, entity.entity_type
        return _resolve_inflected_name(name, candidates)

    def unresolved_reason(name: str) -> DropReason:
        if len(candidates.get(normalize_entity_name(name), [])) > 1:
            return DropReason.AMBIGUOUS_ENTITY
        return DropReason.UNKNOWN_ENTITY

    def keep_resolved[Item](
        items: list[Item], kind: ItemKind, names_of: Callable[[Item], list[str]]
    ) -> list[Item]:
        kept = []
        for item in items:
            unresolved = next((name for name in names_of(item) if resolve_name(name) is None), None)
            if unresolved is None:
                kept.append(item)
            else:
                counts.drop(kind, unresolved_reason(unresolved))
        return kept

    def names_of(owner: tuple[str, EntityType]) -> set[str]:
        """The owner's names that can stand behind an adjective, never a description itself."""
        names = [owner[0]]
        for known in known_entities:
            if known.canonical_name == owner[0]:
                names.extend(known.aliases)
        names.extend(
            alias.alias for alias in normalized.aliases if resolve_name(alias.entity_name) == owner
        )
        return {normalize_entity_name(name) for name in names if not _starts_with_adjective(name)}

    merge_targets: dict[str, tuple[str, EntityType]] = {}
    kept_aliases = []
    for alias in normalized.aliases:
        if not _is_name(alias.alias):
            counts.drop(ItemKind.ALIAS, DropReason.NOT_A_NAME)
            continue
        owner = resolve_name(alias.entity_name)
        target = resolve_name(alias.alias)
        if owner is None:
            counts.drop(ItemKind.ALIAS, unresolved_reason(alias.entity_name))
            continue
        if target is None and _describes_known_name(alias.alias, names_of(owner), owner[1]):
            counts.drop(ItemKind.ALIAS, DropReason.NOT_A_NAME)
            continue
        if target is None or owner[0] == target[0]:
            kept_aliases.append(alias)
            continue
        if owner[1] != target[1]:
            counts.drop(ItemKind.ALIAS, DropReason.ALIAS_CONFLICT)
            continue
        owner_known = normalize_entity_name(owner[0]) in known_names
        target_known = normalize_entity_name(target[0]) in known_names
        if target_known and not owner_known:
            canonical = target
            alternate_name = owner
            alias.entity_name = canonical[0]
            alias.alias = alternate_name[0]
        else:
            canonical = owner
            alternate_name = target
            alias.entity_name = canonical[0]
        owner_name = canonical[0]
        owner_type = canonical[1]
        target_name = alternate_name[0]
        merge_targets[normalize_entity_name(target_name)] = (owner_name, owner_type)
        candidates[normalize_entity_name(target_name)] = [(owner_name, owner_type)]
        kept_aliases.append(alias)

    normalized.aliases = kept_aliases

    if merge_targets:
        # An entity that turned out to be another one's alias lives on as that alias.
        merged_away = [
            entity
            for entity in normalized.entities
            if normalize_entity_name(entity.canonical_name) in merge_targets
        ]
        for _ in merged_away:
            counts.keep(ItemKind.ENTITY)
        normalized.entities = [
            entity for entity in normalized.entities if entity not in merged_away
        ]

    # Names are first mapped to their canonical form, then items whose (mapped) names do
    # not resolve are dropped.
    for alias in normalized.aliases:
        owner = resolve_name(alias.entity_name)
        if owner is not None:
            alias.entity_name = owner[0]
    normalized.aliases = keep_resolved(
        normalized.aliases, ItemKind.ALIAS, lambda alias: [alias.entity_name]
    )
    for fact in normalized.facts:
        owner = resolve_name(fact.entity_name)
        if owner is not None:
            fact.entity_name = owner[0]
    normalized.facts = keep_resolved(
        normalized.facts, ItemKind.FACT, lambda fact: [fact.entity_name]
    )
    for relationship in normalized.relationships:
        entity_a = resolve_name(relationship.entity_a_name)
        entity_b = resolve_name(relationship.entity_b_name)
        if entity_a is not None:
            relationship.entity_a_name = entity_a[0]
        if entity_b is not None:
            relationship.entity_b_name = entity_b[0]
    normalized.relationships = keep_resolved(
        normalized.relationships,
        ItemKind.RELATIONSHIP,
        lambda relationship: [relationship.entity_a_name, relationship.entity_b_name],
    )

    return normalized


def _merge_duplicate_entities(entities: list[EntityExtraction]) -> list[EntityExtraction]:
    """Keep one entry per canonical name: the earliest mention, with its spelling and type.

    The first classification wins, like for a type that contradicts a stored entity.
    """
    earliest: dict[str, EntityExtraction] = {}
    for entity in entities:
        key = normalize_entity_name(entity.canonical_name)
        current = earliest.get(key)
        if current is None or _reference_index(entity) < _reference_index(current):
            earliest[key] = entity
    return list(earliest.values())


def _reference_index(entity: EntityExtraction) -> int:
    return int(entity.first_mention_ref[1:])


def _resolve_known_name(
    name: str,
    candidates: dict[str, list[tuple[str, EntityType]]],
) -> tuple[str, EntityType] | None:
    normalized_name = normalize_entity_name(name)
    matches = candidates.get(normalized_name, [])
    if len(matches) == 1:
        return matches[0]
    return None


def _resolve_inflected_name(
    name: str,
    candidates: dict[str, list[tuple[str, EntityType]]],
    entity_type: EntityType | None = None,
) -> tuple[str, EntityType] | None:
    """The one candidate that `name` is another grammatical form of, if any.

    A name some candidate has as written is settled by that alone, ambiguous or not.
    """
    if normalize_entity_name(name) in candidates:
        return None
    key = inflection_key(name)
    matches = {
        candidate
        for candidate_name, named in candidates.items()
        if inflection_key(candidate_name) == key
        for candidate in named
        if entity_type is None or candidate[1] == entity_type
    }
    return next(iter(matches)) if len(matches) == 1 else None


def validate_chapter_references(
    result: ChapterExtraction,
    paragraphs: list[ChapterParagraph],
    item_yield: ExtractionYield | None = None,
    known_entities: Sequence[KnownEntity] = (),
) -> ChapterExtraction:
    """Point each item at the paragraph its evidence is in; drop items without evidence.

    A relationship is also located by the other names of its entities, from
    `known_entities` and from the answer's own aliases. Dropped items are counted in
    `item_yield`.
    """
    counts = item_yield if item_yield is not None else ExtractionYield()
    paragraph_texts = [paragraph.text for paragraph in paragraphs]

    def drop(kind: ItemKind, evidence: list[str]) -> None:
        counts.drop_unlocated(kind, evidence, paragraph_texts)

    allowed_refs = {paragraph.reference for paragraph in paragraphs}
    issues: list[str] = []
    if len(allowed_refs) != len(paragraphs):
        issues.append("Absatzreferenzen in der Eingabe müssen eindeutig sein.")
    if issues:
        raise ValueError("\n".join(issues))

    repaired = result.model_copy(deep=True)
    kept_entities = []
    for entity in repaired.entities:
        first_mention = _first_paragraph_naming(entity.canonical_name, paragraphs)
        if first_mention is None:
            drop(ItemKind.ENTITY, [entity.canonical_name])
            continue
        entity.first_mention_ref = first_mention.reference
        kept_entities.append(entity)
    repaired.entities = kept_entities
    kept_aliases = []
    for alias in repaired.aliases:
        # Only the alias itself is evidence: a model that knows a later name of the owner
        # would otherwise reveal it where the owner is named.
        first_mention = _first_paragraph_naming(alias.alias, paragraphs)
        if first_mention is None:
            counts.drop_missing_evidence(ItemKind.ALIAS, [alias.alias], paragraph_texts)
            continue
        alias.paragraph_ref = first_mention.reference
        kept_aliases.append(alias)
    repaired.aliases = kept_aliases

    kept_facts = []
    for fact in repaired.facts:
        resolved = _resolve_fact_reference(fact, allowed_refs, paragraphs)
        if resolved is None:
            drop(ItemKind.FACT, [fact.source_excerpt, fact.text])
            continue
        kept_facts.append(resolved)
    repaired.facts = kept_facts

    other_names = _unambiguous_names(known_entities, repaired)
    kept_relationships = []
    for relationship in repaired.relationships:
        resolved = _resolve_relationship_reference(relationship, paragraphs, other_names)
        if resolved is None:
            drop(
                ItemKind.RELATIONSHIP,
                [relationship.entity_a_name, relationship.entity_b_name],
            )
            continue
        kept_relationships.append(resolved)
    repaired.relationships = kept_relationships
    return repaired


def _unambiguous_names(
    known_entities: Sequence[KnownEntity], extraction: ChapterExtraction
) -> dict[str, list[str]]:
    """Per normalized canonical name, the entity's names that no other entity shares."""
    names: dict[str, list[str]] = defaultdict(list)
    for known in known_entities:
        names[normalize_entity_name(known.canonical_name)] += [
            known.canonical_name,
            *known.aliases,
        ]
    for entity in extraction.entities:
        names[normalize_entity_name(entity.canonical_name)].append(entity.canonical_name)
    for alias in extraction.aliases:
        names[normalize_entity_name(alias.entity_name)].append(alias.alias)
    owners = Counter(
        name for owned in names.values() for name in {normalize_entity_name(n) for n in owned}
    )
    return {
        owner: [name for name in owned if owners[normalize_entity_name(name)] == 1]
        for owner, owned in names.items()
    }


def text_names_entity(text: str, name: str, other_names: Iterable[str]) -> bool:
    """Whether `text` contains an entity's `name` or, as a whole word, another name of it.

    Aliases are often short: "Ron" must not be found in "Elektronik".
    """
    return text_names(text, name) or any(_text_names_word(text, other) for other in other_names)


def _text_names_word(text: str, name: str) -> bool:
    needle = _normalized_text(name)
    if not needle:
        return False
    haystack = _normalized_text(text)
    # German adds the genitive ending without an apostrophe, also to short names ("Rons").
    if re.search(rf"(?<!\w){re.escape(needle)}s?(?!\w)", haystack) is not None:
        return True
    pattern = _inflected_name_pattern(needle)
    return pattern is not None and pattern.search(haystack) is not None


def text_names(text: str, name: str) -> bool:
    """Whether `text` contains `name`, as written or in an inflected form."""
    needle = _normalized_text(name)
    if not needle:
        return False
    haystack = _normalized_text(text)
    if needle in haystack:
        return True
    pattern = _inflected_name_pattern(needle)
    return pattern is not None and pattern.search(haystack) is not None


@lru_cache(maxsize=4_096)
def _inflected_name_pattern(needle: str) -> re.Pattern[str] | None:
    words = needle.split(" ")
    article = ""
    if len(words) > 1 and words[0] in _ARTICLES:
        words = words[1:]
        any_article = "(?:" + "|".join(_ARTICLES) + r")\s"
        # Without its article a single word is often an ordinary adjective ("fremd").
        article = any_article if len(words) == 1 else f"(?:{any_article})?"
    parts = [_inflected_word(word) for word in words]
    if not any(inflected for _, inflected in parts):
        return None
    body = r"\s".join(part for part, _ in parts)
    return re.compile(rf"(?<!\w){article}{body}(?!\w)")


def _inflected_word(word: str) -> tuple[str, bool]:
    if len(word) < _MIN_INFLECTED_STEM or not word.isalpha():
        return re.escape(word), False
    stem = _word_stem(word)
    forms = re.escape(stem)
    for singular, plural in _PLURAL_STEMS.items():
        if stem.casefold().endswith(singular):
            forms = re.escape(stem[: -len(singular)]) + f"(?:{singular}|{plural})"
            break
    return forms + "(?:" + "|".join(_INFLECTION_ENDINGS) + ")?", True


def _word_stem(word: str) -> str:
    if len(word) < _MIN_INFLECTED_STEM or not word.isalpha():
        return word
    stem = next(
        (
            word[: -len(ending)]
            for ending in _INFLECTION_ENDINGS
            if word.endswith(ending) and len(word) - len(ending) >= _MIN_INFLECTED_STEM
        ),
        word,
    )
    for singular, plural in _PLURAL_STEMS.items():
        if stem != word and stem.endswith(plural):
            return stem[: -len(plural)] + singular
    return stem


def inflection_key(name: str) -> str:
    """The identity of a name regardless of its grammatical form.

    "Goldener Hirsch" and "Goldenen Hirsch" share it; words shorter than the minimum
    stem are kept as written, as in `text_names`.
    """
    return " ".join(_word_stem(word) for word in normalize_entity_name(name).split())


def _starts_as_a_name(name: str) -> bool:
    words = name.casefold().split()
    return len(words) < 2 or words[0] not in _INDEFINITE_ARTICLES


def _is_name(alias: str) -> bool:
    words = alias.casefold().split()
    return (
        _starts_as_a_name(alias)
        and "," not in alias
        and len(words) <= _MAX_ALIAS_WORDS
        and words[0] not in _LEADING_PREPOSITIONS
        and not _DESCRIPTION_WORDS.intersection(words)
    )


def distinctive_name_parts(name: str) -> list[str]:
    """The capitalized words of a person's name that are no title or form of address."""
    parts = [word.strip(".,'’\"„“»«()") for word in name.split()]
    return [
        part
        for part in parts
        if len(part) >= _MIN_NAME_PART and part[0].isupper() and part.casefold() not in _TITLE_WORDS
    ]


def form_of_address(name: str) -> str | None:
    """ "male" or "female" if the name starts with such a form of address, else None."""
    first = name.split()[0].rstrip(".").casefold() if name.strip() else ""
    if first in _MALE_ADDRESS:
        return "male"
    return "female" if first in _FEMALE_ADDRESS else None


def starts_with_article(name: str) -> bool:
    words = name.casefold().split()
    return bool(words) and words[0] in _DEFINITE_ARTICLES | _INDEFINITE_ARTICLES


def _without_article(name: str) -> list[str]:
    words = name.split()
    return words[1:] if len(words) > 1 and words[0].casefold() in _DEFINITE_ARTICLES else words


def _starts_with_adjective(name: str) -> bool:
    """Whether a lowercase word that is no particle comes first, after any article.

    A name capitalizes its adjectives ("der Große Bär"), a description does not.
    """
    first = _without_article(name)[0]
    return first[0].islower() and first not in _NAME_PARTICLES


def _describes_known_name(
    alias: str, known_names: Collection[str], entity_type: EntityType
) -> bool:
    """Whether `alias` only adds an adjective to one of the entity's normalized names.

    "die grimmige Frau Berger" describes Frau Berger. Without an article the lowercase word
    can be a form of address ("uncle Emil"). Terms and places are left alone: "die kognitive
    Last" is the usual spelling of a term.
    """
    words = _without_article(alias)
    if (
        entity_type not in (EntityType.PERSON, EntityType.GROUP)
        or len(words) == len(alias.split())
        or not _starts_with_adjective(alias)
    ):
        return False
    named = " ".join(dropwhile(lambda word: word[0].islower(), words))
    if normalize_entity_name(named) in known_names:
        return True
    parts = {part.casefold() for part in distinctive_name_parts(named)}
    return (
        entity_type == EntityType.PERSON
        and bool(parts)
        and any(parts.issubset(known.split()) for known in known_names)
    )


def _normalize_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _normalized_text(value: str) -> str:
    return _normalize_whitespace(value).casefold()


def _find_unique_evidence(
    evidence: str,
    paragraphs: list[ChapterParagraph],
) -> ChapterParagraph | None:
    needle = _normalized_text(evidence)
    if not needle:
        return None
    matches = [paragraph for paragraph in paragraphs if needle in _normalized_text(paragraph.text)]
    return matches[0] if len(matches) == 1 else None


def _first_index_of(evidence: str, paragraphs: list[ChapterParagraph]) -> int | None:
    needle = _normalized_text(evidence)
    return next(
        (
            index
            for index, paragraph in enumerate(paragraphs)
            if needle in _normalized_text(paragraph.text)
        ),
        None,
    )


def _first_paragraph_naming(
    name: str, paragraphs: list[ChapterParagraph]
) -> ChapterParagraph | None:
    """The block's first paragraph with the name: its earliest mention, never a later one."""
    return next((paragraph for paragraph in paragraphs if text_names(paragraph.text, name)), None)


def _resolve_fact_reference(
    fact: FactExtraction,
    allowed_refs: set[str],
    paragraphs: list[ChapterParagraph],
) -> FactExtraction | None:
    source_match = _find_unique_evidence(fact.source_excerpt, paragraphs)
    if source_match is not None:
        fact.paragraph_ref = source_match.reference
        return fact
    segments = excerpt_parts(fact.source_excerpt)
    if len(segments) > 1:
        if any(_find_unique_evidence(segment, paragraphs) is not None for segment in segments):
            # A fact quoting several paragraphs may state what the last of them reveals, so it
            # must not be shown before every quote has appeared, also one that appears again.
            first_uses = [
                index
                for segment in segments
                if (index := _first_index_of(segment, paragraphs)) is not None
            ]
            fact.paragraph_ref = paragraphs[max(first_uses)].reference
            return fact
    text_match = _find_unique_evidence(fact.text, paragraphs)
    if text_match is not None:
        fact.paragraph_ref = text_match.reference
        return fact
    return None


def _resolve_relationship_reference(
    relationship: RelationshipExtraction,
    paragraphs: list[ChapterParagraph],
    other_names: Mapping[str, Sequence[str]],
) -> RelationshipExtraction | None:
    """Point the relationship at the last paragraph naming one of its entities."""
    for paragraph in reversed(paragraphs):
        if any(
            text_names_entity(
                paragraph.text, name, other_names.get(normalize_entity_name(name), ())
            )
            for name in (relationship.entity_a_name, relationship.entity_b_name)
        ):
            relationship.paragraph_ref = paragraph.reference
            return relationship
    return None


def _resolve_reference(
    *,
    current_ref: str,
    evidence: list[str],
    paragraphs: list[ChapterParagraph],
    fallback_ref: str | None,
) -> str:
    for item in evidence:
        if not item:
            continue
        normalized_item = _normalize_whitespace(item).casefold()
        for paragraph in paragraphs:
            paragraph_text = _normalize_whitespace(paragraph.text).casefold()
            if normalized_item in paragraph_text:
                return paragraph.reference
    if any(paragraph.reference == current_ref for paragraph in paragraphs):
        return current_ref
    return fallback_ref or current_ref


def _resolve_later_relationship_reference(
    *,
    current_ref: str,
    evidence: list[str],
    paragraphs: list[ChapterParagraph],
    fallback_ref: str | None,
) -> str:
    matched_positions: list[int] = []
    for item in evidence:
        normalized_item = _normalize_whitespace(item).casefold()
        for index, paragraph in enumerate(paragraphs):
            paragraph_text = _normalize_whitespace(paragraph.text).casefold()
            if normalized_item and normalized_item in paragraph_text:
                matched_positions.append(index)
                break
    if matched_positions:
        return paragraphs[max(matched_positions)].reference
    if any(paragraph.reference == current_ref for paragraph in paragraphs):
        return current_ref
    return fallback_ref or current_ref


def normalize_entity_name(value: str) -> str:
    words = value.casefold().split()
    if len(words) > 1 and words[0] in _DEFINITE_ARTICLES:
        words = words[1:]
    return " ".join(words)


def validate_entity_references(
    result: ChapterExtraction,
    paragraphs: list[ChapterParagraph],
    known_entities: list[KnownEntity],
) -> ChapterExtraction:
    order = {paragraph.reference: index for index, paragraph in enumerate(paragraphs)}
    names: dict[str, list[tuple[int, int]]] = defaultdict(list)
    entity_types: dict[int, EntityType] = {}
    next_id = 0
    issues: list[str] = []

    def add_name(name: str, entity_id: int, position: int) -> None:
        names[normalize_entity_name(name)].append((position, entity_id))

    def resolve(name: str, position: int, context: str) -> int | None:
        matches = {
            entity_id
            for first_position, entity_id in names.get(normalize_entity_name(name), [])
            if first_position <= position
        }
        if len(matches) > 1:
            issues.append(f"{context}: entity reference is ambiguous at this paragraph.")
        return next(iter(matches), None)

    def require(name: str, position: int, context: str) -> int:
        entity_id = resolve(name, position, context)
        if entity_id is None:
            issues.append(
                f"{context}: entity is not known at this paragraph. "
                "Only reference entities introduced at this paragraph or earlier; "
                "do not move or infer a paragraph reference."
            )
        return entity_id

    for known in known_entities:
        entity_id = next_id
        next_id += 1
        entity_types[entity_id] = known.entity_type
        add_name(known.canonical_name, entity_id, -1)
        for alias in known.aliases:
            add_name(alias, entity_id, -1)

    for index, entity in sorted(
        enumerate(result.entities),
        key=lambda item: (
            order.get(item[1].first_mention_ref, len(order)),
            normalize_entity_name(item[1].canonical_name),
        ),
    ):
        position = order.get(entity.first_mention_ref)
        if position is None:
            continue
        context = f"entities[{index}]"
        entity_id = resolve(entity.canonical_name, position, context)
        if entity_id is None:
            entity_id = next_id
            next_id += 1
            entity_types[entity_id] = entity.entity_type
            add_name(entity.canonical_name, entity_id, position)
        elif entity_types[entity_id] != entity.entity_type:
            issues.append(
                f"{context}.entity_type: entity type conflict; "
                f"existing type: {entity_types[entity_id].value}; "
                f"received type: {entity.entity_type.value}. "
                "Use the existing type for this canonical entity."
            )

    for index, alias in sorted(
        enumerate(result.aliases),
        key=lambda item: (
            order.get(item[1].paragraph_ref, len(order)),
            normalize_entity_name(item[1].alias),
        ),
    ):
        position = order.get(alias.paragraph_ref)
        if position is None:
            continue
        context = f"aliases[{index}]"
        entity_id = require(alias.entity_name, position, context)
        owner = resolve(alias.alias, position, context)
        if owner is not None and owner != entity_id:
            issues.append(f"{context}: alias belongs to a different entity at this paragraph.")
        elif entity_id is not None:
            add_name(alias.alias, entity_id, position)

    for index, fact in enumerate(result.facts):
        position = order.get(fact.paragraph_ref)
        if position is not None:
            require(fact.entity_name, position, f"facts[{index}]")
    for index, relationship in enumerate(result.relationships):
        position = order.get(relationship.paragraph_ref)
        if position is not None:
            require(
                relationship.entity_a_name,
                position,
                f"relationships[{index}].entity_a_name",
            )
            require(
                relationship.entity_b_name,
                position,
                f"relationships[{index}].entity_b_name",
            )
    if issues:
        raise ValueError("\n".join(dict.fromkeys(issues)))
    return result
