"""Add series and the place of a book in a series.

Revision ID: 0011_book_series
Revises: 0010_events_table
Create Date: 2026-12-02

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011_book_series"
down_revision: str | None = "0010_events_table"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "series",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_series_name"),
    )
    # A separate table: SQLite can only add this to `books` by rebuilding it,
    # which cascades deletes into the notes of every book.
    op.create_table(
        "series_volumes",
        sa.Column("book_id", sa.String(36), nullable=False),
        sa.Column("series_id", sa.String(36), nullable=False),
        sa.Column("volume", sa.Integer(), nullable=False),
        sa.CheckConstraint("volume >= 1", name="ck_series_volumes_volume_positive"),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["series_id"], ["series.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("book_id"),
        sa.UniqueConstraint("series_id", "volume", name="uq_series_volumes_series_volume"),
    )


def downgrade() -> None:
    op.drop_table("series_volumes")
    op.drop_table("series")
