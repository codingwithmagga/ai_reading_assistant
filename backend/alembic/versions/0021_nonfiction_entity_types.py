"""Allow the entity types and fact kinds of non-fiction books.

Revision ID: 0021_nonfiction_entity_types
Revises: 0020_entity_merge_proposals
Create Date: 2026-12-18

"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager

import sqlalchemy as sa

from alembic import op

revision: str = "0021_nonfiction_entity_types"
down_revision: str | None = "0020_entity_merge_proposals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOVEL_ENTITY_TYPES = ("person", "place", "group", "object", "concept")
NONFICTION_ENTITY_TYPES = ("term", "tool", "work")
NOVEL_FACT_KINDS = ("description", "relationship", "event", "motivation")
NONFICTION_FACT_KINDS = ("definition", "example", "claim")


def _check(column: str, values: Sequence[str]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _set_checks(entity_types: Sequence[str], fact_kinds: Sequence[str]) -> None:
    entity_check = _check("type", entity_types)
    fact_check = _check("kind", fact_kinds)
    if op.get_bind().dialect.name == "sqlite":
        # SQLite cannot alter a CHECK: both tables are rebuilt.
        with _sqlite_foreign_keys_off():
            with op.batch_alter_table("entities", recreate="always") as batch_op:
                batch_op.drop_constraint("ck_entities_type", type_="check")
                batch_op.create_check_constraint("ck_entities_type", entity_check)
            with op.batch_alter_table("facts", recreate="always") as batch_op:
                batch_op.drop_constraint("ck_facts_kind", type_="check")
                batch_op.create_check_constraint("ck_facts_kind", fact_check)
        return
    op.drop_constraint("ck_entities_type", "entities", type_="check")
    op.create_check_constraint("ck_entities_type", "entities", entity_check)
    op.drop_constraint("ck_facts_kind", "facts", type_="check")
    op.create_check_constraint("ck_facts_kind", "facts", fact_check)


@contextmanager
def _sqlite_foreign_keys_off() -> Iterator[None]:
    """Rebuild tables with foreign keys off, and prove afterwards that nothing broke.

    The connection enforces foreign keys (`create_database_engine`). Dropping `entities`
    during the rebuild would then run `ON DELETE CASCADE` on its aliases, facts,
    relationships, and summaries, and so lose the user's notes. `PRAGMA foreign_keys` does
    nothing inside a transaction, so the rebuild runs in Alembic's `autocommit_block`: it
    commits the migrations before and leaves the driver without an open transaction. The
    pragma is read back, because a silent no-op would be disastrous. The rebuild is then
    one explicit transaction of its own, so a failure leaves the tables as they were.
    `foreign_key_check` before and after shows that no row was orphaned.
    """
    with op.get_context().autocommit_block():
        bind = op.get_bind()
        bind.exec_driver_sql("PRAGMA foreign_keys=OFF")
        try:
            if bind.exec_driver_sql("PRAGMA foreign_keys").scalar_one() != 0:
                raise RuntimeError("Could not turn off SQLite foreign keys for the rebuild.")
            _require_no_foreign_key_violations(bind, "before")
            bind.exec_driver_sql("BEGIN")
            try:
                yield
                _require_no_foreign_key_violations(bind, "after")
            except BaseException:
                bind.exec_driver_sql("ROLLBACK")
                raise
            bind.exec_driver_sql("COMMIT")
        finally:
            bind.exec_driver_sql("PRAGMA foreign_keys=ON")


def _require_no_foreign_key_violations(bind: sa.Connection, when: str) -> None:
    violations = bind.exec_driver_sql("PRAGMA foreign_key_check").all()
    if violations:
        raise RuntimeError(
            f"SQLite foreign key check found {len(violations)} violation(s) {when} the "
            f"table rebuild, first: {tuple(violations[0])}"
        )


def upgrade() -> None:
    _set_checks(
        NOVEL_ENTITY_TYPES + NONFICTION_ENTITY_TYPES,
        NOVEL_FACT_KINDS + NONFICTION_FACT_KINDS,
    )


def downgrade() -> None:
    bind = op.get_bind()
    stored = bind.execute(
        sa.text(
            "SELECT (SELECT count(*) FROM entities WHERE type IN :types)"
            " + (SELECT count(*) FROM facts WHERE kind IN :kinds)"
        ).bindparams(
            sa.bindparam("types", NONFICTION_ENTITY_TYPES, expanding=True),
            sa.bindparam("kinds", NONFICTION_FACT_KINDS, expanding=True),
        )
    ).scalar_one()
    if stored:
        raise RuntimeError(
            "Cannot downgrade: non-fiction entities or facts are stored. Delete the notes "
            "of non-fiction books first."
        )
    _set_checks(NOVEL_ENTITY_TYPES, NOVEL_FACT_KINDS)
