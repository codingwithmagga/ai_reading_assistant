"""Input and output of the per-chapter summarization call.

The call never sees book text itself: it gets previous summaries, stored facts, each
identified by a short reference that the server maps back to an entity, and the block
narrations the extraction call wrote from the text of chapters up to the current one.
"""

import re
from typing import Annotated

from pydantic import AfterValidator, Field, StringConstraints

from app.extraction_schemas import EntityType, FactKind, StrictModel
from app.note_images import replace_image_markers

EntityReference = Annotated[
    str,
    StringConstraints(pattern=r"^e[0-9]{1,6}$", min_length=2, max_length=7),
]


def _repair_paragraph_breaks(text: str) -> str:
    """Turn a paragraph break the model wrote as the characters `\\n\\n` into a real one.

    A single `\\n` stays: a programming book may be talking about it.
    """
    return re.sub(r" *(?:\\n){2,} *", "\n\n", text)


SummaryText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
    AfterValidator(_repair_paragraph_breaks),
]
MAX_KEY_POINTS = 5
KeyPoints = Annotated[list[SummaryText], Field(max_length=MAX_KEY_POINTS)]


class SummaryFact(StrictModel):
    text: str
    kind: FactKind
    chapter_index: int
    image_ref: str | None = None


class SummaryImage(StrictModel):
    """An image a summary may show; the model gets its alt text and caption only."""

    image_ref: str
    description: str


class StoryEvent(StrictModel):
    entity_name: str
    text: str
    chapter_index: int


class EntitySummaryInput(StrictModel):
    reference: EntityReference
    canonical_name: str
    entity_type: EntityType
    aliases: list[str]
    previous_summary: str | None
    new_facts: list[SummaryFact] = Field(min_length=1)
    # Those of its facts, also of the facts behind its previous summary.
    images: list[SummaryImage] = Field(default_factory=list)


class ChapterContext(StrictModel):
    """What happened in a chapter: its block narrations in reading order, or, for a chapter
    without narrations (extracted before they existed), its event facts."""

    chapter_index: int
    chapter_title: str | None
    narration: list[str]
    events: list[StoryEvent]


class StorySummaryInput(StrictModel):
    previous_summary: str | None


class EntitySummaryOutput(StrictModel):
    entity_ref: EntityReference
    summary: SummaryText


class ChapterSummaries(StrictModel):
    entities: list[EntitySummaryOutput] = Field(max_length=500)
    story_summary: SummaryText | None
    chapter_summary: SummaryText | None


class NonfictionChapterSummaries(ChapterSummaries):
    """A separate schema, so that the request for a novel does not mention key points."""

    key_points: KeyPoints | None


def validate_summary_references(
    result: ChapterSummaries,
    entities: list[EntitySummaryInput],
    story: StorySummaryInput | None,
    write_chapter_summary: bool,
) -> ChapterSummaries:
    """Require exactly one summary per supplied entity, and a story recap and a chapter
    summary only if asked."""
    expected = [entity.reference for entity in entities]
    returned = [item.entity_ref for item in result.entities]
    if len(set(returned)) != len(returned):
        raise ValueError("entities: each entity_ref may appear only once.")
    if set(returned) != set(expected):
        missing = sorted(set(expected) - set(returned))
        unknown = sorted(set(returned) - set(expected))
        raise ValueError(
            f"entities: return one summary for each supplied entity; missing={missing}, "
            f"unknown={unknown}."
        )
    texts = [
        *(item.summary for item in result.entities),
        *(text for text in (result.story_summary, result.chapter_summary) if text is not None),
        *((result.key_points or []) if isinstance(result, NonfictionChapterSummaries) else []),
    ]
    if any(not replace_image_markers(text, {}) for text in texts):
        raise ValueError("Every summary and key point needs a text besides its image markers.")
    if (story is None) != (result.story_summary is None):
        raise ValueError(
            "story_summary: required when story is supplied, otherwise it must be null."
        )
    if write_chapter_summary != (result.chapter_summary is not None):
        raise ValueError(
            "chapter_summary: required when write_chapter_summary is true, otherwise it "
            "must be null."
        )
    if isinstance(result, NonfictionChapterSummaries) and write_chapter_summary != (
        result.key_points is not None
    ):
        raise ValueError(
            "key_points: a list is required when write_chapter_summary is true, otherwise "
            "it must be null."
        )
    return result
