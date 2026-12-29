"""Let a fact point to an image of the book. Facts stored before point to none."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0030_fact_image_position"
down_revision: str | None = "0029_book_images"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("facts", sa.Column("image_position", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("facts", "image_position")
