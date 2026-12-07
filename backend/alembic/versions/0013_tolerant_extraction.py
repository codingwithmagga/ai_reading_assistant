"""Record skipped extraction blocks and dropped items."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013_tolerant_extraction"
down_revision: str | None = "0012_extraction_pause_and_stop"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "extraction_checkpoints",
        sa.Column("skipped", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "extraction_checkpoints",
        sa.Column("dropped_items", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "jobs",
        sa.Column("retry_skipped", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("jobs", "retry_skipped")
    op.drop_column("extraction_checkpoints", "dropped_items")
    op.drop_column("extraction_checkpoints", "skipped")
