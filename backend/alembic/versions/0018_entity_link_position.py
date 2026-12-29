"""Let an extraction merge two entries of one book from the position that links them.

Revision ID: 0018_entity_link_position
Revises: 0017_extraction_item_yield
Create Date: 2026-12-13

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0018_entity_link_position"
down_revision: str | None = "0017_extraction_item_yield"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MERGE_POSITION = (
    "(kind = 'merge' AND book_a_id = book_b_id AND position IS NOT NULL AND position >= 0)"
    " OR ((kind = 'split' OR book_a_id <> book_b_id) AND position IS NULL)"
)


def upgrade() -> None:
    with op.batch_alter_table("entity_links", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("position", sa.Integer(), nullable=True))
        batch_op.drop_constraint("ck_entity_links_merge_books", type_="check")
        batch_op.create_check_constraint("ck_entity_links_merge_position", MERGE_POSITION)


def downgrade() -> None:
    op.execute("DELETE FROM entity_links WHERE position IS NOT NULL")
    with op.batch_alter_table("entity_links", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_entity_links_merge_position", type_="check")
        batch_op.drop_column("position")
        batch_op.create_check_constraint(
            "ck_entity_links_merge_books", "kind = 'split' OR book_a_id <> book_b_id"
        )
