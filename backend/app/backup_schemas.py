from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.book_kind import kind_and_subject_problem
from app.extraction_schemas import (
    EntityType,
    FactKind,
    require_allowed_entity_type,
    require_allowed_fact_kind,
)
from app.schemas import SERIES_NAME_MAX_LENGTH, BookKind, BookSubject
from app.summary_schemas import MAX_KEY_POINTS

Position = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]
Name = Annotated[str, StringConstraints(min_length=1, max_length=500, pattern=r"\S")]
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=36)]


class BackupModel(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class BackupSeries(BackupModel):
    name: Annotated[
        str, StringConstraints(min_length=1, max_length=SERIES_NAME_MAX_LENGTH, pattern=r"\S")
    ]


SourceHash = Annotated[
    str, StringConstraints(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
]


class BackupEntityLink(BackupModel):
    """A manual correction; books are referenced by source hash, entities by name."""

    kind: Literal["merge", "split"]
    entity_type: EntityType
    book_a: SourceHash
    name_a: Name
    book_b: SourceHash
    name_b: Name
    # Only for a merge within one book: the position the extraction linked both from.
    position: Position | None = None

    @model_validator(mode="after")
    def validate_pair(self) -> "BackupEntityLink":
        if (self.book_a, self.name_a) == (self.book_b, self.name_b):
            raise ValueError("A correction needs two entities")
        within_book_merge = self.kind == "merge" and self.book_a == self.book_b
        if within_book_merge != (self.position is not None):
            raise ValueError("Only a merge within one book has a position")
        return self

    @property
    def pair_key(self) -> tuple[str, frozenset[tuple[str, str]]]:
        return (
            self.entity_type.value,
            frozenset({(self.book_a, self.name_a), (self.book_b, self.name_b)}),
        )


class BackupMergeProposal(BackupModel):
    """A merge within the book that one extraction block proposed and none confirmed yet."""

    entity_type: EntityType
    name_a: Name
    name_b: Name
    position: Position

    @model_validator(mode="after")
    def validate_pair(self) -> "BackupMergeProposal":
        if not self.name_a < self.name_b:
            raise ValueError("A proposal names two entities in order")
        return self


class BackupChapter(BackupModel):
    index: Position
    start_position: Position
    end_position: Position
    positions: list[Position]


class BackupAlias(BackupModel):
    alias: Name
    first_position: Position
    # Missing in backups written before it existed.
    reveals_name: Annotated[bool, Field(strict=True)] = False


class BackupEntity(BackupModel):
    id: Identifier
    type: EntityType
    canonical_name: Name
    first_position: Position
    aliases: list[BackupAlias]


class BackupFact(BackupModel):
    entity_id: Identifier
    chapter_index: Position
    text: Annotated[str, StringConstraints(min_length=1, max_length=2000, pattern=r"\S")]
    position: Position
    source_excerpt: Annotated[str, StringConstraints(min_length=1, max_length=200, pattern=r"\S")]
    kind: FactKind
    # Missing in backups written before facts could point to an image.
    image_position: Position | None = None


class BackupRelationship(BackupModel):
    entity_a_id: Identifier
    entity_b_id: Identifier
    label: Name
    position: Position


class BackupSummary(BackupModel):
    # None for the story recap.
    entity_id: Identifier | None
    chapter_index: Position
    position: Position
    text: Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]


class BackupChapterSummary(BackupModel):
    chapter_index: Position
    position: Position
    text: Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
    # Null for novels; backups made before key points existed lack the field.
    key_points: (
        Annotated[
            list[Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]],
            Field(max_length=MAX_KEY_POINTS),
        ]
        | None
    ) = None


class BackupSummaryCheckpoint(BackupModel):
    chapter_index: Position
    skipped: bool
    input_tokens: Position
    output_tokens: Position
    created_at: datetime


class BackupCheckpoint(BackupModel):
    chapter_index: Position
    block_index: Position
    first_paragraph_position: Position
    paragraph_count: Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]
    result_json: str
    input_tokens: Position
    output_tokens: Position
    # Backups made before skipped blocks existed lack both fields.
    skipped: bool = False
    dropped_items: Position = 0
    # Backups made before item counting existed lack it; skipped blocks have none.
    item_yield_json: str | None = None
    # Backups made before the second pass existed lack both fields.
    second_pass_item_yield_json: str | None = None
    second_pass_skipped: bool = False
    created_at: datetime


class BackupJob(BackupModel):
    type: Literal["parsing", "extraction"]
    status: Literal["completed", "error"]
    progress: Annotated[int, Field(strict=True, ge=0, le=100)]
    error: str | None
    error_code: Annotated[str, StringConstraints(max_length=100)] | None
    min_chapter_index: Position = 0
    max_chapter_index: Position | None = None
    last_completed_chapter_index: Position | None
    last_completed_block_index: Position | None
    input_tokens: Position
    output_tokens: Position
    created_at: datetime
    extraction_checkpoints: list[BackupCheckpoint]


class BackupBook(BackupModel):
    source_hash: SourceHash
    title: Name
    author: Annotated[str, StringConstraints(max_length=500)] | None
    language: Annotated[str, StringConstraints(max_length=32)] | None
    created_at: datetime
    status: Literal["parsed", "ready", "error"]
    current_position: Position | None
    # Backups made before series existed lack both fields: no series.
    series_name: str | None = None
    series_volume: Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)] | None = None
    # Backups made before non-fiction books existed lack both fields: a novel.
    kind: BookKind = BookKind.FICTION
    subject: BookSubject | None = None
    # Backups made before the switch existed lack the field: notes follow the position.
    whole_book_lookup: Annotated[bool, Field(strict=True)] = False
    chapters: list[BackupChapter]
    entities: list[BackupEntity]
    facts: list[BackupFact]
    relationships: list[BackupRelationship]
    # Backups made before summaries existed lack both fields: the next extraction run
    # builds them.
    summaries: list[BackupSummary] = Field(default_factory=list)
    summary_checkpoints: list[BackupSummaryCheckpoint] = Field(default_factory=list)
    # Backups made before chapter summaries existed lack the field: none until rebuilt.
    chapter_summaries: list[BackupChapterSummary] = Field(default_factory=list)
    # Backups made before merge proposals existed lack the field: none pending.
    merge_proposals: list[BackupMergeProposal] = Field(default_factory=list)
    jobs: list[BackupJob]

    @model_validator(mode="after")
    def validate_kind_and_subject(self) -> "BackupBook":
        problem = kind_and_subject_problem(self.kind, self.subject)
        if problem is not None:
            raise ValueError(problem)
        if self.whole_book_lookup and self.kind is BookKind.FICTION:
            raise ValueError("Only a non-fiction book can show the notes of the whole book.")
        return self

    @model_validator(mode="after")
    def validate_types_and_kinds_of_book_kind(self) -> "BackupBook":
        for entity in self.entities:
            require_allowed_entity_type(entity.type, self.kind)
        for proposal in self.merge_proposals:
            require_allowed_entity_type(proposal.entity_type, self.kind)
        for fact in self.facts:
            require_allowed_fact_kind(fact.kind, self.kind)
        return self

    @model_validator(mode="after")
    def validate_key_points_of_book_kind(self) -> "BackupBook":
        if self.kind is BookKind.FICTION and any(
            item.key_points is not None for item in self.chapter_summaries
        ):
            raise ValueError("Only non-fiction chapters have key points")
        return self


class LibraryBackup(BackupModel):
    version: Literal[1]
    series: list[BackupSeries] = Field(default_factory=list)
    # Backups made before manual corrections existed lack the field: no corrections.
    entity_links: list[BackupEntityLink] = Field(default_factory=list)
    books: list[BackupBook]

    @model_validator(mode="after")
    def validate_series(self) -> "LibraryBackup":
        names = [item.name.casefold() for item in self.series]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate series name")
        volumes: set[tuple[str, int]] = set()
        kinds: dict[str, BookKind] = {}
        for book in self.books:
            if (book.series_name is None) != (book.series_volume is None):
                raise ValueError("A series needs a name and a volume")
            if book.series_name is None or book.series_volume is None:
                continue
            key = (book.series_name.casefold(), book.series_volume)
            if key[0] not in names or key in volumes:
                raise ValueError("Unknown series or duplicate volume")
            volumes.add(key)
            if kinds.setdefault(key[0], book.kind) != book.kind:
                raise ValueError("A series cannot mix fiction and non-fiction")
        return self

    @model_validator(mode="after")
    def validate_entity_links(self) -> "LibraryBackup":
        hashes = {book.source_hash for book in self.books}
        pairs = [link.pair_key for link in self.entity_links]
        if len(set(pairs)) != len(pairs):
            raise ValueError("Duplicate correction")
        if any({link.book_a, link.book_b} - hashes for link in self.entity_links):
            raise ValueError("Correction of an unknown book")
        return self

    @field_validator("version", mode="before")
    @classmethod
    def validate_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("Invalid version")
        return value


class RestoreResponse(BaseModel):
    restored: int = Field(ge=0)


AutomaticBackupError = Literal[
    "directory_missing",
    "not_writable",
    "no_space",
    "database_damaged",
    "unsupported_database",
    "failed",
]


class AutomaticBackupStatus(BaseModel):
    """The last automatic backup; an error stays until a later backup succeeds."""

    enabled: bool
    interval_hours: int
    keep: int
    last_success_at: datetime | None
    last_error: AutomaticBackupError | None
    last_error_at: datetime | None
