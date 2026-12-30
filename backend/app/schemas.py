from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.extraction_schemas import EntityType, FactKind

SERIES_NAME_MAX_LENGTH = 200
SeriesName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=SERIES_NAME_MAX_LENGTH),
]


class BookKind(StrEnum):
    FICTION = "fiction"
    NONFICTION = "nonfiction"


class BookSubject(StrEnum):
    """The subjects a non-fiction book can have; a new subject is a new member."""

    PROGRAMMING = "programming"
    FINANCE = "finance"
    PARENTING = "parenting"


class BookResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    author: str | None
    language: str | None
    created_at: datetime
    status: str
    series_id: str | None = None
    series_name: str | None = None
    series_volume: int | None = None
    kind: BookKind
    subject: BookSubject | None
    whole_book_lookup: bool


class BookKindUpdate(BaseModel):
    kind: BookKind
    subject: BookSubject | None = None


class WholeBookLookupUpdate(BaseModel):
    enabled: bool = Field(strict=True)


class SeriesCreate(BaseModel):
    name: SeriesName


class SeriesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def _normalize_timestamp(cls, value: datetime) -> datetime:
        # SQLite returns stored UTC timestamps without timezone information.
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class SeriesVolumeUpdate(BaseModel):
    series_id: str
    volume: Annotated[int, Field(strict=True, ge=1)]


class UploadResponse(BookResponse):
    source_hash: str
    reused: bool
    error: str | None = None


class ChapterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    book_id: str
    index: int
    title: str | None
    start_position: int
    end_position: int


class ExtractionCoverageChapterResponse(BaseModel):
    chapter_index: int
    chapter_title: str | None
    paragraph_count: int
    # Paragraphs of skipped blocks do not count.
    extracted_paragraph_count: int


class RichTextSegment(BaseModel):
    text: str
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    code: bool = False
    sub: bool = False
    sup: bool = False
    # Set on every segment of a table: the cell it belongs to, counted within its row.
    row: int | None = None
    column: int | None = None
    header: bool = False
    colspan: int = 1
    rowspan: int = 1
    # Set on an image, whose text is its alt text; the size is known for most images.
    image_id: str | None = None
    width: int | None = None
    height: int | None = None
    # The text belongs to the caption below the images of its paragraph.
    caption: bool = False


class ParagraphResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    chapter_id: str
    position: int
    text: str
    rich_text: list[RichTextSegment] | None = None


class ChapterContentResponse(ChapterResponse):
    paragraphs: list[ParagraphResponse]


class ReadingProgressResponse(BaseModel):
    book_id: str
    current_position: int | None


class ReadingProgressUpdate(BaseModel):
    position: int = Field(strict=True)


class ExtractionJobStartRequest(BaseModel):
    min_chapter_index: int = Field(default=0, strict=True, ge=0)
    max_chapter_index: int | None = Field(default=None, strict=True, ge=0)


class ReExtractionRequest(ExtractionJobStartRequest):
    """A re-extraction can also give the book a new kind; both fields are given or omitted."""

    kind: BookKind | None = None
    subject: BookSubject | None = None


class ExtractionJobCancelRequest(BaseModel):
    keep_notes: bool = Field(strict=True)


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    book_id: str
    type: str
    status: str
    progress: int
    min_chapter_index: int
    max_chapter_index: int | None
    last_completed_chapter_index: int | None
    last_completed_block_index: int | None
    error_code: str | None
    error: str | None
    input_tokens: int
    output_tokens: int
    lease_expires_at: datetime | None
    paused: bool
    # When a job that hit the provider's usage limit continues by itself.
    resume_at: datetime | None
    stop_request: str | None
    skipped_blocks: int
    # Long blocks whose valid answers left no fact in the notes.
    blocks_without_facts: int
    dropped_items: int
    # Counted for the whole book, because summaries chain across jobs.
    skipped_summaries: int
    created_at: datetime

    @field_validator("lease_expires_at", "resume_at", "created_at")
    @classmethod
    def _normalize_job_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        # SQLite returns stored UTC timestamps without timezone information.
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class VolumeLabel(BaseModel):
    """Names the earlier volume an entry comes from; empty for the current book.

    Positions of such entries are positions within that volume.
    """

    book_id: str | None = None
    book_title: str | None = None
    series_volume: int | None = None


class EntityAliasResponse(VolumeLabel):
    model_config = ConfigDict(from_attributes=True)

    alias: str
    first_position: int


class NoteImageResponse(BaseModel):
    """The images of one paragraph a note points to, followed by their caption."""

    position: int
    segments: list[RichTextSegment]


class SummaryResponse(VolumeLabel):
    """A running summary as known at the end of its chapter.

    `[[Bild:<position>]]` in the text marks the place of one of the `images`.
    """

    text: str
    position: int
    chapter_id: str
    chapter_index: int
    chapter_title: str | None
    images: list[NoteImageResponse] = Field(default_factory=list)


class LookupEntitySummaryResponse(VolumeLabel):
    id: str
    type: EntityType
    canonical_name: str
    first_position: int


class EntityListItemResponse(VolumeLabel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    type: EntityType
    canonical_name: str
    first_position: int
    aliases: list[EntityAliasResponse]
    # The latest visible summary of each linked entry, earlier volumes first.
    summaries: list[SummaryResponse]
    # Every linked entity, earlier volumes first; a single entity is its own member.
    members: list[LookupEntitySummaryResponse]
    # The visible notes say little about this place or object; lists set it aside.
    minor: bool


class LookupFactResponse(VolumeLabel):
    id: str
    text: str
    kind: FactKind
    position: int
    chapter_id: str
    chapter_index: int
    chapter_title: str | None
    source_excerpt: str
    # Only once the reading position has reached the image, which can come after the fact.
    image: NoteImageResponse | None


class LookupRelationshipResponse(VolumeLabel):
    id: str
    entity_a: LookupEntitySummaryResponse
    entity_b: LookupEntitySummaryResponse
    label: str
    position: int


class EntityLookupMatchResponse(BaseModel):
    entity: LookupEntitySummaryResponse
    members: list[LookupEntitySummaryResponse]
    aliases: list[EntityAliasResponse]
    summaries: list[SummaryResponse]
    facts: list[LookupFactResponse]
    relationships: list[LookupRelationshipResponse]


class EntityLookupResponse(BaseModel):
    query: str
    position: int
    matches: list[EntityLookupMatchResponse]


class RecapEventResponse(VolumeLabel):
    id: str
    text: str
    position: int
    chapter_id: str
    chapter_index: int
    chapter_title: str | None
    source_excerpt: str
    entity: LookupEntitySummaryResponse


class RecapResponse(BaseModel):
    position: int
    # The latest visible story summary of each volume, earlier volumes first.
    story_summaries: list[SummaryResponse]
    # The summary of each completed chapter of the current book, in reading order.
    chapter_summaries: list[SummaryResponse]
    events: list[RecapEventResponse]
    characters: list[EntityListItemResponse]


class ChapterOverviewFactResponse(VolumeLabel):
    id: str
    text: str
    kind: FactKind
    position: int
    source_excerpt: str
    entity: LookupEntitySummaryResponse
    # As in `LookupFactResponse`.
    image: NoteImageResponse | None


class ChapterOverviewChapterResponse(VolumeLabel):
    id: str
    index: int
    title: str | None
    start_position: int
    end_position: int
    # The chapter's own summary, once its last paragraph is read; None before that or when
    # the chapter has none (not yet summarized, skipped or an older extraction).
    summary: str | None
    # The key takeaways stored with that summary; always empty for novels.
    key_points: list[str]
    facts: list[ChapterOverviewFactResponse]
    relationships: list[LookupRelationshipResponse]


class ChapterOverviewResponse(BaseModel):
    position: int
    chapters: list[ChapterOverviewChapterResponse]


class NotesExportEntityResponse(LookupEntitySummaryResponse):
    aliases: list[EntityAliasResponse]
    # The latest visible summary of each linked entry, earlier volumes first.
    summaries: list[SummaryResponse]
    facts: list[LookupFactResponse]
    # As in `EntityListItemResponse`.
    minor: bool


class NotesExportChapterResponse(VolumeLabel):
    """A completely read chapter that has a summary."""

    id: str
    index: int
    title: str | None
    summary: str
    key_points: list[str]


class NotesExportResponse(BaseModel):
    book_id: str
    title: str
    author: str | None
    language: str | None
    position: int
    # The latest visible story summary of each volume, earlier volumes first.
    story_summaries: list[SummaryResponse]
    # Earlier volumes first, each in reading order.
    chapters: list[NotesExportChapterResponse]
    entities: list[NotesExportEntityResponse]
    relationships: list[LookupRelationshipResponse]
    events: list[RecapEventResponse]


class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    book_id: str
    position: int
    chapter_id: str | None
    paragraph_id: str | None
    title: str
    description: str
    event_type: str | None
    entities: list[str] | None
    created_at: datetime


class EventsListResponse(BaseModel):
    events: list[EventResponse]
    total: int


class EntityLinkCreate(BaseModel):
    kind: Literal["merge", "split"]
    entity_id: str
    # The entry to merge with or to keep apart from. A split without it detaches the entity
    # from its own entry.
    other_entity_id: str | None = None
    position: Annotated[int, Field(strict=True, ge=0)]


class EntityLinkResponse(BaseModel):
    """A manual correction; both entities are visible at the requested position."""

    id: str
    kind: Literal["merge", "split"]
    entity_a: LookupEntitySummaryResponse
    entity_b: LookupEntitySummaryResponse
    # Set for a merge within one book: it applies from here on.
    position: int | None = None


class EntityMergeSuggestionResponse(BaseModel):
    """Two entries, each named by one entity, that may be the same."""

    entity_a: LookupEntitySummaryResponse
    entity_b: LookupEntitySummaryResponse
