"""Store the key takeaways of a non-fiction chapter next to its summary."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0023_chapter_key_points"
down_revision: str | None = "0022_second_extraction_pass"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("chapter_summaries", sa.Column("key_points", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("chapter_summaries", "key_points")
