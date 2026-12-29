"""Store whether a book is fiction or non-fiction, and the subject of a non-fiction book.

Revision ID: 0019_book_kind_and_subject
Revises: 0018_entity_link_position
Create Date: 2026-12-17

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0019_book_kind_and_subject"
down_revision: str | None = "0018_entity_link_position"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Plain ADD COLUMN: rebuilding `books` would cascade deletes into the notes. The CHECKs
    # sit inline on their own column, so SQLite can drop the columns again. The valid
    # subjects are not listed here: a new subject must not need a table rebuild.
    op.add_column(
        "books",
        sa.Column(
            "kind",
            sa.String(16),
            sa.CheckConstraint("kind IN ('fiction', 'nonfiction')", name="ck_books_kind"),
            nullable=False,
            server_default="fiction",
        ),
    )
    op.add_column(
        "books",
        sa.Column(
            "subject",
            sa.String(32),
            sa.CheckConstraint(
                "(kind = 'fiction' AND subject IS NULL)"
                " OR (kind = 'nonfiction' AND subject IS NOT NULL)",
                name="ck_books_subject_matches_kind",
            ),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("books", "subject")
    op.drop_column("books", "kind")
