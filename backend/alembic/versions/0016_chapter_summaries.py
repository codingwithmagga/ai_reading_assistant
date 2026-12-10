"""Store one summary per chapter, combined from the narrations of its extraction blocks."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016_chapter_summaries"
down_revision: str | None = "0015_entity_links"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chapter_summaries",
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
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("position >= 0", name="ck_chapter_summaries_position"),
        sa.UniqueConstraint("chapter_id", name="uq_chapter_summaries_chapter"),
    )
    op.create_index(
        "ix_chapter_summaries_book_position", "chapter_summaries", ["book_id", "position"]
    )


def downgrade() -> None:
    op.drop_index("ix_chapter_summaries_book_position", table_name="chapter_summaries")
    op.drop_table("chapter_summaries")
