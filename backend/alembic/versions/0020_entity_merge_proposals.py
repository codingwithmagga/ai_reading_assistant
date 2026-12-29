"""Store a merge within a book that one extraction block proposed, until another confirms it.

Revision ID: 0020_entity_merge_proposals
Revises: 0019_book_kind_and_subject
Create Date: 2026-12-17

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0020_entity_merge_proposals"
down_revision: str | None = "0019_book_kind_and_subject"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "entity_merge_proposals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "book_id", sa.String(36), sa.ForeignKey("books.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("entity_type", sa.String(16), nullable=False),
        sa.Column("name_a", sa.String(500), nullable=False),
        sa.Column("name_b", sa.String(500), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("name_a < name_b", name="ck_entity_merge_proposals_pair_order"),
        sa.CheckConstraint("position >= 0", name="ck_entity_merge_proposals_position"),
        sa.UniqueConstraint(
            "book_id", "entity_type", "name_a", "name_b", name="uq_entity_merge_proposals_pair"
        ),
    )


def downgrade() -> None:
    op.drop_table("entity_merge_proposals")
