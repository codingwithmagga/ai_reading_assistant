"""Store running summaries per chapter and the chapters whose summary step ran."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014_rolling_summaries"
down_revision: str | None = "0013_tolerant_extraction"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "entity_summaries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "book_id", sa.String(36), sa.ForeignKey("books.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "entity_id",
            sa.String(36),
            sa.ForeignKey("entities.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "chapter_id",
            sa.String(36),
            sa.ForeignKey("chapters.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("position >= 0", name="ck_entity_summaries_position"),
        sa.UniqueConstraint(
            "entity_id", "chapter_id", name="uq_entity_summaries_entity_chapter"
        ),
    )
    op.create_index(
        "uq_entity_summaries_story_chapter",
        "entity_summaries",
        ["book_id", "chapter_id"],
        unique=True,
        sqlite_where=sa.text("entity_id IS NULL"),
        postgresql_where=sa.text("entity_id IS NULL"),
    )
    op.create_index(
        "ix_entity_summaries_book_position", "entity_summaries", ["book_id", "position"]
    )
    op.create_table(
        "summary_checkpoints",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "book_id", sa.String(36), sa.ForeignKey("books.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "chapter_id",
            sa.String(36),
            sa.ForeignKey("chapters.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("skipped", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0",
            name="ck_summary_checkpoints_tokens_nonnegative",
        ),
        sa.UniqueConstraint("chapter_id", name="uq_summary_checkpoints_chapter"),
    )


def downgrade() -> None:
    op.drop_table("summary_checkpoints")
    op.drop_index("ix_entity_summaries_book_position", table_name="entity_summaries")
    op.drop_index("uq_entity_summaries_story_chapter", table_name="entity_summaries")
    op.drop_table("entity_summaries")
