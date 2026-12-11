"""Counts of how many items of a model answer reach the notes, and why the others were dropped.

The counts carry no book text, so they can be stored and reported freely.
"""

from collections.abc import Iterable, Sequence
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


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

    @property
    def dropped_total(self) -> int:
        return sum(self.dropped.values())

    def __add__(self, other: "KindYield") -> "KindYield":
        dropped = dict(self.dropped)
        for reason, count in other.dropped.items():
            dropped[reason] = dropped.get(reason, 0) + count
        return KindYield(
            received=self.received + other.received,
            kept=self.kept + other.kept,
            dropped=dropped,
        )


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
        needle = _normalized(item)
        if needle and sum(needle in text for text in normalized_texts) > 1:
            return DropReason.EVIDENCE_AMBIGUOUS
    return DropReason.EVIDENCE_MISSING


def _normalized(value: str) -> str:
    return " ".join(value.split()).casefold()
