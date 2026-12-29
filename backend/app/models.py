from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    and_,
    exists,
    false,
    func,
    select,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, column_property, mapped_column, relationship

from app.extraction_schemas import EntityType, FactKind
from app.extraction_yield import MIN_CHARACTERS_EXPECTING_FACTS


def _one_of(column: str, values: type[EntityType] | type[FactKind]) -> str:
    return f"{column} IN ({', '.join(repr(member.value) for member in values)})"


class Base(DeclarativeBase):
    pass


def utc_now() -> datetime:
    return datetime.now(UTC)


class Series(Base):
    __tablename__ = "series"
    __table_args__ = (UniqueConstraint("name", name="uq_series_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    volumes: Mapped[list["SeriesVolume"]] = relationship(
        back_populates="series",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class SeriesVolume(Base):
    """A book's place in a series. Kept apart from `books`, which SQLite cannot
    rebuild without cascading deletes into the notes."""

    __tablename__ = "series_volumes"
    __table_args__ = (
        CheckConstraint("volume >= 1", name="ck_series_volumes_volume_positive"),
        UniqueConstraint("series_id", "volume", name="uq_series_volumes_series_volume"),
    )

    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        primary_key=True,
    )
    series_id: Mapped[str] = mapped_column(
        ForeignKey("series.id", ondelete="CASCADE"),
        nullable=False,
    )
    volume: Mapped[int] = mapped_column(Integer, nullable=False)

    book: Mapped["Book"] = relationship(back_populates="series_membership")
    series: Mapped[Series] = relationship(back_populates="volumes", lazy="joined")


ENTITY_LINK_KINDS = ("merge", "split")


class EntityLink(Base):
    """A manual correction of how entries of a series are linked.

    `merge` links two entities, `split` keeps them apart. Entities are referenced by
    book, type, and canonical name, which survive re-extraction and restore, unlike
    entity ids. The pair is stored in a fixed order, so it carries one correction.
    """

    __tablename__ = "entity_links"
    __table_args__ = (
        CheckConstraint("kind IN ('merge', 'split')", name="ck_entity_links_kind"),
        CheckConstraint(
            "book_a_id < book_b_id OR (book_a_id = book_b_id AND name_a < name_b)",
            name="ck_entity_links_pair_order",
        ),
        # A merge within one book, found by the extraction or accepted by the reader,
        # applies from `position` on; merges across volumes and splits apply everywhere.
        CheckConstraint(
            "(kind = 'merge' AND book_a_id = book_b_id AND position IS NOT NULL"
            " AND position >= 0)"
            " OR ((kind = 'split' OR book_a_id <> book_b_id) AND position IS NULL)",
            name="ck_entity_links_merge_position",
        ),
        UniqueConstraint(
            "entity_type",
            "book_a_id",
            "name_a",
            "book_b_id",
            "name_b",
            name="uq_entity_links_pair",
        ),
        Index("ix_entity_links_book_b", "book_b_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(16), nullable=False)
    book_a_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"), nullable=False
    )
    name_a: Mapped[str] = mapped_column(String(500), nullable=False)
    book_b_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"), nullable=False
    )
    name_b: Mapped[str] = mapped_column(String(500), nullable=False)
    position: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    @classmethod
    def between(
        cls,
        *,
        kind: str,
        entity_type: str,
        first: tuple[str, str],
        second: tuple[str, str],
        position: int | None = None,
    ) -> "EntityLink":
        (book_a_id, name_a), (book_b_id, name_b) = sorted((first, second))
        return cls(
            kind=kind,
            entity_type=entity_type,
            book_a_id=book_a_id,
            name_a=name_a,
            book_b_id=book_b_id,
            name_b=name_b,
            position=position,
        )

    @property
    def ends(self) -> tuple[tuple[str, str, str], tuple[str, str, str]]:
        """Both entities as (book id, type, canonical name)."""
        return (
            (self.book_a_id, self.entity_type, self.name_a),
            (self.book_b_id, self.entity_type, self.name_b),
        )


class EntityMergeProposal(Base):
    """One extraction block named two stored entries of a book as the same.

    A single model answer may be a slip, so the entries are merged (an `EntityLink`)
    only when a later block confirms it. The proposal stays after that, so discarding
    only the confirming block leaves it for the next run.
    """

    __tablename__ = "entity_merge_proposals"
    __table_args__ = (
        CheckConstraint("name_a < name_b", name="ck_entity_merge_proposals_pair_order"),
        CheckConstraint("position >= 0", name="ck_entity_merge_proposals_position"),
        UniqueConstraint(
            "book_id", "entity_type", "name_a", "name_b", name="uq_entity_merge_proposals_pair"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(16), nullable=False)
    name_a: Mapped[str] = mapped_column(String(500), nullable=False)
    name_b: Mapped[str] = mapped_column(String(500), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    @classmethod
    def between(
        cls, *, book_id: str, entity_type: str, names: tuple[str, str], position: int
    ) -> "EntityMergeProposal":
        name_a, name_b = sorted(names)
        return cls(
            book_id=book_id,
            entity_type=entity_type,
            name_a=name_a,
            name_b=name_b,
            position=position,
        )


class Book(Base):
    __tablename__ = "books"
    __table_args__ = (
        CheckConstraint(
            "status IN ('uploaded', 'parsing', 'extracting', 'parsed', 'ready', 'error')",
            name="ck_books_status",
        ),
        CheckConstraint(
            "current_position IS NULL OR current_position >= 0",
            name="ck_books_current_position_nonnegative",
        ),
        UniqueConstraint("source_hash", name="uq_books_source_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    author: Mapped[str | None] = mapped_column(String(500))
    language: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="uploaded")
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    current_position: Mapped[int | None] = mapped_column(Integer)
    # Plain columns with inline CHECKs, like the migration: see 0019_book_kind_and_subject.
    kind: Mapped[str] = mapped_column(
        String(16),
        CheckConstraint("kind IN ('fiction', 'nonfiction')", name="ck_books_kind"),
        nullable=False,
        default="fiction",
        server_default="fiction",
    )
    subject: Mapped[str | None] = mapped_column(
        String(32),
        CheckConstraint(
            "(kind = 'fiction' AND subject IS NULL)"
            " OR (kind = 'nonfiction' AND subject IS NOT NULL)",
            name="ck_books_subject_matches_kind",
        ),
    )
    # Shows the notes of the whole book instead of up to the reading position. The CHECK
    # keeps the spoiler guarantee of novels in the database.
    whole_book_lookup: Mapped[bool] = mapped_column(
        Boolean,
        CheckConstraint(
            "NOT whole_book_lookup OR kind = 'nonfiction'",
            name="ck_books_whole_book_lookup_nonfiction",
        ),
        nullable=False,
        default=False,
        server_default=false(),
    )

    series_membership: Mapped[SeriesVolume | None] = relationship(
        back_populates="book",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
    )
    chapters: Mapped[list["Chapter"]] = relationship(
        back_populates="book",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Chapter.index",
    )
    paragraphs: Mapped[list["Paragraph"]] = relationship(
        back_populates="book",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Paragraph.position",
    )
    images: Mapped[list["BookImage"]] = relationship(
        back_populates="book",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    jobs: Mapped[list["Job"]] = relationship(
        back_populates="book",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    entities: Mapped[list["Entity"]] = relationship(
        back_populates="book",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    facts: Mapped[list["Fact"]] = relationship(
        back_populates="book",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    relationships: Mapped[list["Relationship"]] = relationship(
        back_populates="book",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    events: Mapped[list["Event"]] = relationship(
        back_populates="book",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    summaries: Mapped[list["EntitySummary"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    summary_checkpoints: Mapped[list["SummaryCheckpoint"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    chapter_summaries: Mapped[list["ChapterSummary"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    @property
    def series_id(self) -> str | None:
        return self.series_membership.series_id if self.series_membership else None

    @property
    def series_name(self) -> str | None:
        return self.series_membership.series.name if self.series_membership else None

    @property
    def series_volume(self) -> int | None:
        return self.series_membership.volume if self.series_membership else None


class Chapter(Base):
    __tablename__ = "chapters"
    __table_args__ = (
        UniqueConstraint("book_id", "index", name="uq_chapters_book_index"),
        CheckConstraint('"index" >= 0', name="ck_chapters_index_nonnegative"),
        CheckConstraint("start_position >= 0", name="ck_chapters_start_nonnegative"),
        CheckConstraint(
            "end_position >= start_position",
            name="ck_chapters_position_range",
        ),
        Index("ix_chapters_book_range", "book_id", "start_position", "end_position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    )
    index: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(String(500))
    start_position: Mapped[int] = mapped_column(Integer, nullable=False)
    end_position: Mapped[int] = mapped_column(Integer, nullable=False)

    book: Mapped[Book] = relationship(back_populates="chapters")
    paragraphs: Mapped[list["Paragraph"]] = relationship(
        back_populates="chapter",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Paragraph.position",
    )


class Paragraph(Base):
    __tablename__ = "paragraphs"
    __table_args__ = (
        UniqueConstraint("book_id", "position", name="uq_paragraphs_book_position"),
        CheckConstraint("position >= 0", name="ck_paragraphs_position_nonnegative"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    )
    chapter_id: Mapped[str] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    rich_text: Mapped[list[dict[str, object]] | None] = mapped_column(JSON, nullable=True)

    book: Mapped[Book] = relationship(back_populates="paragraphs")
    chapter: Mapped[Chapter] = relationship(back_populates="paragraphs")


class BookImage(Base):
    """An image the book's text shows; `rich_text` of its paragraphs refers to it by id."""

    __tablename__ = "book_images"
    __table_args__ = (UniqueConstraint("book_id", "path", name="uq_book_images_book_path"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Within the EPUB; it never leaves the backend and never reaches the file system.
    path: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)

    book: Mapped[Book] = relationship(back_populates="images")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("progress >= 0 AND progress <= 100", name="ck_jobs_progress_range"),
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'error')",
            name="ck_jobs_status",
        ),
        CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0",
            name="ck_jobs_token_counts_nonnegative",
        ),
        CheckConstraint(
            "max_chapter_index IS NULL OR max_chapter_index >= 0",
            name="ck_jobs_max_chapter_index_nonnegative",
        ),
        Index(
            "uq_jobs_active_extraction_book",
            "book_id",
            unique=True,
            sqlite_where=text("type = 'extraction' AND status IN ('pending', 'running')"),
            postgresql_where=text("type = 'extraction' AND status IN ('pending', 'running')"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    )
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(String(100))
    max_chapter_index: Mapped[int | None] = mapped_column(Integer)
    min_chapter_index: Mapped[int] = mapped_column(
        Integer,
        CheckConstraint("min_chapter_index >= 0"),
        nullable=False,
        default=0,
        server_default="0",
    )
    last_completed_chapter_index: Mapped[int | None] = mapped_column(Integer)
    last_completed_block_index: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    worker_id: Mapped[str | None] = mapped_column(String(36))
    # A paused job stays "pending" so it keeps its book's single active-job slot, but the
    # queue skips it until it is resumed.
    paused: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # Set on a pending job that hit the provider's usage limit; the queue skips it until then.
    resume_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set on a running job; its worker stops before the next block: "pause",
    # "cancel_keep", or "cancel_discard".
    stop_request: Mapped[str | None] = mapped_column(String(16))
    # Set while a "retry skipped blocks" run re-extracts the skipped checkpoints of a job
    # and those of long blocks without facts.
    retry_skipped: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    book: Mapped[Book] = relationship(back_populates="jobs")
    extraction_checkpoints: Mapped[list["ExtractionCheckpoint"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="(ExtractionCheckpoint.chapter_index, ExtractionCheckpoint.block_index)",
    )


class ExtractionCheckpoint(Base):
    __tablename__ = "extraction_checkpoints"
    __table_args__ = (
        CheckConstraint("chapter_index >= 0", name="ck_extraction_checkpoints_chapter_nonnegative"),
        CheckConstraint("block_index >= 0", name="ck_extraction_checkpoints_block_nonnegative"),
        CheckConstraint(
            "first_paragraph_position >= 0",
            name="ck_extraction_checkpoints_position_nonnegative",
        ),
        CheckConstraint(
            "paragraph_count > 0",
            name="ck_extraction_checkpoints_paragraph_count_positive",
        ),
        CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0",
            name="ck_extraction_checkpoints_tokens_nonnegative",
        ),
        UniqueConstraint(
            "job_id",
            "chapter_index",
            "block_index",
            name="uq_extraction_checkpoints_job_chapter_block",
        ),
        Index(
            "ix_extraction_checkpoints_job_order",
            "job_id",
            "chapter_index",
            "block_index",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    chapter_index: Mapped[int] = mapped_column(Integer, nullable=False)
    block_index: Mapped[int] = mapped_column(Integer, nullable=False)
    first_paragraph_position: Mapped[int] = mapped_column(Integer, nullable=False)
    paragraph_count: Mapped[int] = mapped_column(Integer, nullable=False)
    result_json: Mapped[str] = mapped_column(Text, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # A skipped block stayed invalid after all attempts: it stores an empty extraction and
    # produced no notes.
    skipped: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # Items of the answer that could not be stored (ambiguous or unknown entities).
    dropped_items: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Every item's outcome, kept or dropped by reason, as an `ExtractionYield`. Counts only,
    # no book text; missing for skipped blocks and checkpoints stored before counting.
    item_yield_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The second pass's item outcomes (`EXTRACTION_SECOND_PASS`), counted apart from the
    # first; missing when no second pass ran or its answer stayed invalid.
    second_pass_item_yield_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    second_pass_skipped: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    job: Mapped[Job] = relationship(back_populates="extraction_checkpoints")


# Counted in SQL so that listing jobs does not load every checkpoint's result.
Job.skipped_blocks = column_property(
    select(func.count(ExtractionCheckpoint.id))
    .where(ExtractionCheckpoint.job_id == Job.id, ExtractionCheckpoint.skipped.is_(True))
    .correlate_except(ExtractionCheckpoint)
    .scalar_subquery()
)
Job.dropped_items = column_property(
    select(func.coalesce(func.sum(ExtractionCheckpoint.dropped_items), 0))
    .where(ExtractionCheckpoint.job_id == Job.id)
    .correlate_except(ExtractionCheckpoint)
    .scalar_subquery()
)


class Entity(Base):
    __tablename__ = "entities"
    __table_args__ = (
        # The union over all kinds of book; which of them a book may have is checked by
        # `allowed_entity_types`.
        CheckConstraint(_one_of("type", EntityType), name="ck_entities_type"),
        CheckConstraint("first_position >= 0", name="ck_entities_first_position"),
        UniqueConstraint(
            "book_id",
            "type",
            "canonical_name",
            name="uq_entities_book_type_name",
        ),
        Index("ix_entities_book_canonical_name", "book_id", "canonical_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    )
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    canonical_name: Mapped[str] = mapped_column(String(500), nullable=False)
    first_position: Mapped[int] = mapped_column(Integer, nullable=False)

    book: Mapped[Book] = relationship(back_populates="entities")
    aliases: Mapped[list["EntityAlias"]] = relationship(
        back_populates="entity",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    facts: Mapped[list["Fact"]] = relationship(
        back_populates="entity",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    relationships_from: Mapped[list["Relationship"]] = relationship(
        back_populates="entity_a",
        foreign_keys="Relationship.entity_a_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    relationships_to: Mapped[list["Relationship"]] = relationship(
        back_populates="entity_b",
        foreign_keys="Relationship.entity_b_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class EntityAlias(Base):
    __tablename__ = "entity_aliases"
    __table_args__ = (
        CheckConstraint("first_position >= 0", name="ck_entity_aliases_first_position"),
        UniqueConstraint("entity_id", "alias", name="uq_entity_aliases_entity_alias"),
        Index("ix_entity_aliases_entity_position", "entity_id", "first_position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    entity_id: Mapped[str] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    alias: Mapped[str] = mapped_column(String(500), nullable=False)
    first_position: Mapped[int] = mapped_column(Integer, nullable=False)
    # The proper name of an entry stored under a description; it is shown under this name
    # from `first_position` on (`app.lookup.shown_name`).
    reveals_name: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    entity: Mapped[Entity] = relationship(back_populates="aliases")


class Fact(Base):
    __tablename__ = "facts"
    __table_args__ = (
        CheckConstraint(_one_of("kind", FactKind), name="ck_facts_kind"),
        CheckConstraint("position >= 0", name="ck_facts_position"),
        CheckConstraint("length(source_excerpt) <= 200", name="ck_facts_excerpt_length"),
        UniqueConstraint(
            "entity_id",
            "position",
            "kind",
            "text",
            name="uq_facts_entity_position_kind_text",
        ),
        Index("ix_facts_book_position", "book_id", "position"),
        Index("ix_facts_entity_position", "entity_id", "position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    )
    entity_id: Mapped[str] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    chapter_id: Mapped[str] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_excerpt: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    # Position of the paragraph whose image illustrates the fact. It can lie after the fact's
    # own position, so the image has to be filtered on its own.
    image_position: Mapped[int | None] = mapped_column(Integer)

    book: Mapped[Book] = relationship(back_populates="facts")
    entity: Mapped[Entity] = relationship(back_populates="facts")
    chapter: Mapped[Chapter] = relationship()


class Relationship(Base):
    __tablename__ = "relationships"
    __table_args__ = (
        CheckConstraint("position >= 0", name="ck_relationships_position"),
        UniqueConstraint(
            "entity_a_id",
            "entity_b_id",
            "label",
            "position",
            name="uq_relationships_pair_label_position",
        ),
        Index("ix_relationships_book_position", "book_id", "position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    )
    entity_a_id: Mapped[str] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    entity_b_id: Mapped[str] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    label: Mapped[str] = mapped_column(String(500), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    book: Mapped[Book] = relationship(back_populates="relationships")
    entity_a: Mapped[Entity] = relationship(
        back_populates="relationships_from",
        foreign_keys=[entity_a_id],
    )
    entity_b: Mapped[Entity] = relationship(
        back_populates="relationships_to",
        foreign_keys=[entity_b_id],
    )


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("position >= 0", name="ck_events_position_nonnegative"),
        Index("ix_events_book_position", "book_id", "position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    chapter_id: Mapped[str | None] = mapped_column(
        ForeignKey("chapters.id", ondelete="SET NULL"),
        nullable=True,
    )
    paragraph_id: Mapped[str | None] = mapped_column(
        ForeignKey("paragraphs.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    event_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    entities: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    book: Mapped[Book] = relationship(back_populates="events")
    chapter: Mapped[Chapter | None] = relationship()
    paragraph: Mapped[Paragraph | None] = relationship()


class EntitySummary(Base):
    """Running summary of an entity, or of the story when `entity_id` is NULL, as known at
    the end of a chapter. Only chapters that brought new facts get a row."""

    __tablename__ = "entity_summaries"
    __table_args__ = (
        CheckConstraint("position >= 0", name="ck_entity_summaries_position"),
        UniqueConstraint("entity_id", "chapter_id", name="uq_entity_summaries_entity_chapter"),
        Index(
            "uq_entity_summaries_story_chapter",
            "book_id",
            "chapter_id",
            unique=True,
            sqlite_where=text("entity_id IS NULL"),
            postgresql_where=text("entity_id IS NULL"),
        ),
        Index("ix_entity_summaries_book_position", "book_id", "position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    )
    entity_id: Mapped[str | None] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"),
        nullable=True,
    )
    chapter_id: Mapped[str] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"),
        nullable=False,
    )
    # End position of the chapter: the summary holds nothing the reader learns later.
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ChapterSummary(Base):
    """Recap of one chapter, combined from the narrations its extraction blocks wrote, and
    for non-fiction its key takeaways (`key_points`; NULL for novels and older summaries).
    It sits at the chapter's end position, so it is visible only once the chapter is read."""

    __tablename__ = "chapter_summaries"
    __table_args__ = (
        CheckConstraint("position >= 0", name="ck_chapter_summaries_position"),
        UniqueConstraint("chapter_id", name="uq_chapter_summaries_chapter"),
        Index("ix_chapter_summaries_book_position", "book_id", "position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    )
    chapter_id: Mapped[str] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    key_points: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class SummaryCheckpoint(Base):
    """Marks a chapter whose summarization step ran. It belongs to the book, not to a job,
    because summaries chain across the chapters of every job."""

    __tablename__ = "summary_checkpoints"
    __table_args__ = (
        CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0",
            name="ck_summary_checkpoints_tokens_nonnegative",
        ),
        UniqueConstraint("chapter_id", name="uq_summary_checkpoints_chapter"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    )
    chapter_id: Mapped[str] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"),
        nullable=False,
    )
    # The answer stayed invalid: the chapter has no (or only some) summaries, and the next
    # chapter's step catches up on its facts.
    skipped: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


# Summaries chain across jobs, so a job reports the skipped summaries of its whole book.
Job.skipped_summaries = column_property(
    select(func.count(SummaryCheckpoint.id))
    .where(SummaryCheckpoint.book_id == Job.book_id, SummaryCheckpoint.skipped.is_(True))
    .correlate_except(SummaryCheckpoint)
    .scalar_subquery()
)

# Long blocks whose valid answers left no fact in the notes. They are found by their text
# and facts instead of a flag, so blocks extracted before this check count as well.
BLOCK_WITHOUT_FACTS = and_(
    ExtractionCheckpoint.job_id == Job.id,
    ExtractionCheckpoint.skipped.is_(False),
    select(func.coalesce(func.sum(func.length(Paragraph.text)), 0))
    .where(
        Paragraph.book_id == Job.book_id,
        Paragraph.position >= ExtractionCheckpoint.first_paragraph_position,
        Paragraph.position
        < ExtractionCheckpoint.first_paragraph_position + ExtractionCheckpoint.paragraph_count,
    )
    .correlate(Job, ExtractionCheckpoint)
    .scalar_subquery()
    >= MIN_CHARACTERS_EXPECTING_FACTS,
    ~exists()
    .where(
        Fact.book_id == Job.book_id,
        Fact.position >= ExtractionCheckpoint.first_paragraph_position,
        Fact.position
        < ExtractionCheckpoint.first_paragraph_position + ExtractionCheckpoint.paragraph_count,
    )
    .correlate(Job, ExtractionCheckpoint),
)
Job.blocks_without_facts = column_property(
    select(func.count(ExtractionCheckpoint.id))
    .where(BLOCK_WITHOUT_FACTS)
    .correlate_except(ExtractionCheckpoint)
    .scalar_subquery()
)
