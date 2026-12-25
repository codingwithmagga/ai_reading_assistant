"""Store which alias is the proper name an entry was revealed to have."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0025_revealed_names"
down_revision: str | None = "0024_whole_book_lookup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "entity_aliases",
        sa.Column("reveals_name", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("entity_aliases", "reveals_name")
