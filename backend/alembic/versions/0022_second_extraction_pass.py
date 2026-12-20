"""Count the items of a second extraction pass per block apart from the first."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0022_second_extraction_pass"
down_revision: str | None = "0021_nonfiction_entity_types"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "extraction_checkpoints",
        sa.Column("second_pass_item_yield_json", sa.Text(), nullable=True),
    )
    op.add_column(
        "extraction_checkpoints",
        sa.Column(
            "second_pass_skipped", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )


def downgrade() -> None:
    op.drop_column("extraction_checkpoints", "second_pass_skipped")
    op.drop_column("extraction_checkpoints", "second_pass_item_yield_json")
