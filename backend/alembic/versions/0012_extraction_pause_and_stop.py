"""Let an extraction job be paused and stopped between blocks."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012_extraction_pause_and_stop"
down_revision: str | None = "0011_book_series"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("jobs", sa.Column("stop_request", sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "stop_request")
    op.drop_column("jobs", "paused")
