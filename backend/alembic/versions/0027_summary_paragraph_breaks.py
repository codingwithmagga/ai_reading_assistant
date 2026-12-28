"""Turn paragraph breaks stored as the characters backslash-n into real ones."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0027_summary_paragraph_breaks"
down_revision: str | None = "0026_job_resume_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ESCAPED_BREAK = "\\n\\n"


def upgrade() -> None:
    for table_name in ("entity_summaries", "chapter_summaries"):
        table = sa.table(table_name, sa.column("text", sa.Text))
        op.execute(
            table.update()
            .where(sa.func.instr(table.c.text, _ESCAPED_BREAK) > 0)
            .values(text=sa.func.replace(table.c.text, _ESCAPED_BREAK, "\n\n"))
        )


def downgrade() -> None:
    # The texts were damaged before; there is nothing to restore.
    pass
