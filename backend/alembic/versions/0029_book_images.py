"""Keep the images a book's text shows. Books imported before keep having none."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0029_book_images"
down_revision: str | None = "0028_fact_quote_positions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "book_images",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("book_id", sa.String(length=36), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("media_type", sa.String(length=32), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("book_id", "path", name="uq_book_images_book_path"),
    )


def downgrade() -> None:
    op.drop_table("book_images")
