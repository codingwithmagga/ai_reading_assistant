"""Store when a job that hit the provider's usage limit may continue."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0026_job_resume_at"
down_revision: str | None = "0025_revealed_names"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("resume_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "resume_at")
