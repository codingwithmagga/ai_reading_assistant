"""Counts of how many items of a model answer reach the notes, and why the others were dropped.

The counts carry no book text, so they can be stored and reported freely.
"""

import re
from collections.abc import Iterable, Sequence
from difflib import SequenceMatcher
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

# A block with this much text rarely has nothing worth a note; title pages are shorter.
MIN_CHARACTERS_EXPECTING_FACTS = 400


# `…` or `...` with the full stops next to it and brackets around it ("[…]"). A quote joined right
# after a sentence reads "Ende.…Anfang": a full stop left on "Anfang" would match no paragraph.
_ELLIPSIS = re.compile(r"[\[(]?(?:[.…]*…[.…]*|\.{3,})[\])]?")


class DropReason(StrEnum):
    # The evidence (name or excerpt) is not in any paragraph of the block.
    EVIDENCE_MISSING = "evidence_missing"
    # The evidence is in several paragraphs of the block, so no paragraph is certain.
    EVIDENCE_AMBIGUOUS = "evidence_ambiguous"
    UNKNOWN_ENTITY = "unknown_entity"
    AMBIGUOUS_ENTITY = "ambiguous_entity"
    # The alias already names another entity, or one of another type.
    ALIAS_CONFLICT = "alias_conflict"
    # The item adds nothing: stored before, or repeated within the answer.
    DUPLICATE = "duplicate"
    # A second pass's fact for a paragraph that already had one from the first pass.
    ALREADY_COVERED = "already_covered"
    # The entity name or alias is a description or a phrase, not a name.
    NOT_A_NAME = "not_a_name"


class EvidenceMiss(StrEnum):
    """How close evidence that is in no paragraph comes to the text; closest first."""

    # Found once quotation marks, apostrophes and dashes are unified.
    TYPOGRAPHY = "typography"
    # Shortened with an ellipsis (`…` or `...`); every part is in the block, but the parts
    # are spread over several paragraphs, so they locate no single one.
    ABRIDGED = "abridged"
    # Most of its words are in one paragraph, in the same order.
    NEAR_MATCH = "near_match"
    # Paraphrased or made up.
    NOT_IN_TEXT = "not_in_text"


# The share of an excerpt's words that must follow the text for a near match.
NEAR_MATCH_SHARE = 0.8
# Only runs of this many words count, so that scattered common words make no match.
NEAR_MATCH_MIN_RUN = 2


class ItemKind(StrEnum):
    ENTITY = "entities"
    ALIAS = "aliases"
    FACT = "facts"
    RELATIONSHIP = "relationships"


Count = Annotated[int, Field(strict=True, ge=0)]


class KindYield(BaseModel):
    """`received` items of the answer; each is either `kept` or dropped for one reason."""

    model_config = ConfigDict(extra="forbid")

    received: Count = 0
    # Stored, or matched to an entity or alias that is already known.
    kept: Count = 0
    dropped: dict[DropReason, Count] = Field(default_factory=dict)
    # The `evidence_missing` drops by how close their evidence came; drops counted before
    # this breakdown existed are in none of them.
    evidence_missing: dict[EvidenceMiss, Count] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _misses_are_missing_evidence_drops(self) -> Self:
        if sum(self.evidence_missing.values()) > self.dropped.get(
            DropReason.EVIDENCE_MISSING, 0
        ):
            raise ValueError("More classified misses than evidence_missing drops.")
        return self

    @property
    def dropped_total(self) -> int:
        return sum(self.dropped.values())

    def __add__(self, other: "KindYield") -> "KindYield":
        return KindYield(
            received=self.received + other.received,
            kept=self.kept + other.kept,
            dropped=_summed(self.dropped, other.dropped),
            evidence_missing=_summed(self.evidence_missing, other.evidence_missing),
        )


def _summed[Key](first: dict[Key, int], second: dict[Key, int]) -> dict[Key, int]:
    total = dict(first)
    for key, count in second.items():
        total[key] = total.get(key, 0) + count
    return total


class ExtractionYield(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entities: KindYield = Field(default_factory=KindYield)
    aliases: KindYield = Field(default_factory=KindYield)
    facts: KindYield = Field(default_factory=KindYield)
    relationships: KindYield = Field(default_factory=KindYield)

    def kinds(self) -> dict[ItemKind, KindYield]:
        return {kind: getattr(self, kind.value) for kind in ItemKind}

    def receive(self, kind: ItemKind, count: int) -> None:
        getattr(self, kind.value).received += count

    def keep(self, kind: ItemKind) -> None:
        getattr(self, kind.value).kept += 1

    def drop(self, kind: ItemKind, reason: DropReason) -> None:
        dropped = getattr(self, kind.value).dropped
        dropped[reason] = dropped.get(reason, 0) + 1

    def drop_missing_evidence(
        self, kind: ItemKind, evidence: Iterable[str], paragraph_texts: Sequence[str]
    ) -> None:
        """Drop an item whose evidence is in no paragraph, noting how close it came."""
        self.drop(kind, DropReason.EVIDENCE_MISSING)
        misses = getattr(self, kind.value).evidence_missing
        miss = evidence_miss_reason(evidence, paragraph_texts)
        misses[miss] = misses.get(miss, 0) + 1

    def drop_unlocated(
        self, kind: ItemKind, evidence: Iterable[str], paragraph_texts: Sequence[str]
    ) -> None:
        """Drop an item whose evidence locates no single paragraph."""
        evidence = list(evidence)
        reason = evidence_drop_reason(evidence, paragraph_texts)
        if reason is DropReason.EVIDENCE_MISSING:
            self.drop_missing_evidence(kind, evidence, paragraph_texts)
        else:
            self.drop(kind, reason)

    def __add__(self, other: "ExtractionYield") -> "ExtractionYield":
        return ExtractionYield(
            **{
                kind.value: mine + other.kinds()[kind]
                for kind, mine in self.kinds().items()
            }
        )


def evidence_drop_reason(evidence: Iterable[str], paragraph_texts: Sequence[str]) -> DropReason:
    """Why evidence did not locate an item: it is in several paragraphs, or in none."""
    normalized_texts = [_normalized(text) for text in paragraph_texts]
    for item in evidence:
        for part in excerpt_parts(item):
            needle = _normalized(part)
            if needle and sum(needle in text for text in normalized_texts) > 1:
                return DropReason.EVIDENCE_AMBIGUOUS
    return DropReason.EVIDENCE_MISSING


def excerpt_parts(excerpt: str) -> list[str]:
    """The whole excerpt, or the parts of one that the model shortened with `…` or `...`."""
    if _ELLIPSIS.search(excerpt) is None:
        return [excerpt]
    return [segment.strip() for segment in _ELLIPSIS.split(excerpt) if segment.strip()]


def evidence_miss_reason(evidence: Iterable[str], paragraph_texts: Sequence[str]) -> EvidenceMiss:
    """How close the closest of several pieces of evidence, none of them in the text, comes."""
    texts = [_typography_normalized(text) for text in paragraph_texts]
    ranking = list(EvidenceMiss)
    return min(
        (_miss_reason(item, texts) for item in evidence),
        key=ranking.index,
        default=EvidenceMiss.NOT_IN_TEXT,
    )


def _miss_reason(evidence: str, texts: Sequence[str]) -> EvidenceMiss:
    needle = _typography_normalized(evidence)
    if not needle:
        return EvidenceMiss.NOT_IN_TEXT
    if any(needle in text for text in texts):
        return EvidenceMiss.TYPOGRAPHY
    parts = excerpt_parts(needle)
    if len(parts) > 1 and all(any(part in text for text in texts) for part in parts):
        return EvidenceMiss.ABRIDGED
    if any(_is_near_match(needle, text) for text in texts):
        return EvidenceMiss.NEAR_MATCH
    return EvidenceMiss.NOT_IN_TEXT


def _is_near_match(needle: str, text: str) -> bool:
    needle_words = re.findall(r"\w+", needle)
    if not needle_words:
        return False
    min_run = min(NEAR_MATCH_MIN_RUN, len(needle_words))
    matcher = SequenceMatcher(None, needle_words, re.findall(r"\w+", text), autojunk=False)
    matched = sum(
        block.size for block in matcher.get_matching_blocks() if block.size >= min_run
    )
    return matched >= NEAR_MATCH_SHARE * len(needle_words)


_TYPOGRAPHY = str.maketrans(
    {
        **dict.fromkeys("„“”‟«»‹›", '"'),
        **dict.fromkeys("‚‘’‛`´", "'"),
        **dict.fromkeys("‐‑‒–—―", "-"),
        "\u00ad": None,
        "…": "...",
    }
)


def _typography_normalized(value: str) -> str:
    return _normalized(value.translate(_TYPOGRAPHY))


def _normalized(value: str) -> str:
    return " ".join(value.split()).casefold()
