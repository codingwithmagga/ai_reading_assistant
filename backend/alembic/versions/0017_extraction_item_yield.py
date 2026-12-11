"""Record per extraction block how many items were kept and why the others were dropped."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0017_extraction_item_yield"
down_revision: str | None = "0016_chapter_summaries"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "extraction_checkpoints",
        sa.Column("item_yield_json", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("extraction_checkpoints", "item_yield_json")
