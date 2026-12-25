"""Store per non-fiction book whether its notes are shown for the whole book."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0024_whole_book_lookup"
down_revision: str | None = "0022_second_extraction_pass"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Plain ADD COLUMN with an inline CHECK, as in 0019_book_kind_and_subject: rebuilding
    # `books` would cascade deletes into the notes.
    op.add_column(
        "books",
        sa.Column(
            "whole_book_lookup",
            sa.Boolean(),
            sa.CheckConstraint(
                "NOT whole_book_lookup OR kind = 'nonfiction'",
                name="ck_books_whole_book_lookup_nonfiction",
            ),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("books", "whole_book_lookup")
