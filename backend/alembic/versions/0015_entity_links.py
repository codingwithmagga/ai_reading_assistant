"""Store manual merge and split corrections of entries across series volumes.

Revision ID: 0015_entity_links
Revises: 0014_rolling_summaries
Create Date: 2026-12-09

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015_entity_links"
down_revision: str | None = "0014_rolling_summaries"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "entity_links",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("entity_type", sa.String(16), nullable=False),
        sa.Column("book_a_id", sa.String(36), nullable=False),
        sa.Column("name_a", sa.String(500), nullable=False),
        sa.Column("book_b_id", sa.String(36), nullable=False),
        sa.Column("name_b", sa.String(500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('merge', 'split')", name="ck_entity_links_kind"),
        sa.CheckConstraint(
            "book_a_id < book_b_id OR (book_a_id = book_b_id AND name_a < name_b)",
            name="ck_entity_links_pair_order",
        ),
        sa.CheckConstraint(
            "kind = 'split' OR book_a_id <> book_b_id",
            name="ck_entity_links_merge_books",
        ),
        sa.ForeignKeyConstraint(["book_a_id"], ["books.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["book_b_id"], ["books.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "entity_type",
            "book_a_id",
            "name_a",
            "book_b_id",
            "name_b",
            name="uq_entity_links_pair",
        ),
    )
    op.create_index("ix_entity_links_book_b", "entity_links", ["book_b_id"])


def downgrade() -> None:
    op.drop_index("ix_entity_links_book_b", table_name="entity_links")
    op.drop_table("entity_links")
