import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import CheckConstraint, Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.config import get_settings
from app.database import create_database_engine
from app.models import (
    Chapter,
    Entity,
    EntityLink,
    EntityMergeProposal,
    EntitySummary,
    Event,
    Fact,
    Paragraph,
    Relationship,
    Series,
    SeriesVolume,
    SummaryCheckpoint,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
BEFORE = "0020_entity_merge_proposals"
AFTER = "0021_nonfiction_entity_types"
OLD_ENTITY_CHECK = "type IN ('person', 'place', 'group', 'object', 'concept')"
OLD_FACT_CHECK = "kind IN ('description', 'relationship', 'event', 'motivation')"
NEW_ENTITY_CHECK = (
    "type IN ('person', 'place', 'group', 'object', 'concept', 'term', 'tool', 'work')"
)
NEW_FACT_CHECK = (
    "kind IN ('description', 'relationship', 'event', 'motivation',"
    " 'definition', 'example', 'claim')"
)
NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def alembic_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'types.db').as_posix()}")
    get_settings.cache_clear()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return config


@pytest.fixture
def engine(alembic_config: Config) -> Engine:
    engine = create_database_engine(get_settings().database_url)
    yield engine
    engine.dispose()


def fill_every_table(engine: Engine) -> None:
    """One row in every table, wired so that each table referencing entities or facts is used."""
    with Session(engine) as session:
        # Later migrations add book columns that this revision lacks, so the rows are written
        # without the current model.
        session.execute(
            text(
                "INSERT INTO books (id, title, source_hash, status, created_at) "
                "VALUES (:id, :title, :source_hash, 'ready', :created_at)"
            ),
            [
                {"id": "book", "title": "Book", "source_hash": "a" * 64, "created_at": NOW},
                {"id": "other", "title": "Other", "source_hash": "b" * 64, "created_at": NOW},
            ],
        )
        session.add(Series(id="series", name="Series"))
        session.flush()
        session.add_all(
            [
                SeriesVolume(book_id="book", series_id="series", volume=1),
                Chapter(
                    id="chapter",
                    book_id="book",
                    index=0,
                    title="One",
                    start_position=0,
                    end_position=1,
                ),
                Paragraph(id="p0", book_id="book", chapter_id="chapter", position=0, text="Marta."),
                Paragraph(
                    id="p1", book_id="book", chapter_id="chapter", position=1, text="Kessel."
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                Entity(
                    id="marta",
                    book_id="book",
                    type="person",
                    canonical_name="Marta",
                    first_position=0,
                ),
                Entity(
                    id="kessel",
                    book_id="book",
                    type="object",
                    canonical_name="Kessel",
                    first_position=1,
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                Relationship(
                    id="relation",
                    book_id="book",
                    entity_a_id="marta",
                    entity_b_id="kessel",
                    label="owns",
                    position=1,
                ),
                Event(
                    id="event",
                    book_id="book",
                    position=1,
                    chapter_id="chapter",
                    paragraph_id="p1",
                    title="Boil",
                    description="It boils.",
                    entities=["marta"],
                ),
                EntitySummary(
                    id="summary",
                    book_id="book",
                    entity_id="marta",
                    chapter_id="chapter",
                    position=1,
                    text="Marta.",
                ),
                EntitySummary(
                    id="story",
                    book_id="book",
                    entity_id=None,
                    chapter_id="chapter",
                    position=1,
                    text="Story.",
                ),
                SummaryCheckpoint(id="summary-checkpoint", book_id="book", chapter_id="chapter"),
            ]
        )
        session.flush()
        # Later migrations add columns to these tables that this revision lacks, so the rows
        # are written without the current models.
        session.execute(
            text(
                "INSERT INTO facts (id, book_id, entity_id, text, position, chapter_id, "
                "source_excerpt, kind) VALUES "
                "('fact', 'book', 'marta', 'Marta is here.', 0, 'chapter', 'Marta.', "
                "'motivation'), "
                "('fact-2', 'book', 'kessel', 'A kettle.', 1, 'chapter', 'Kessel.', "
                "'description')"
            )
        )
        session.execute(
            text(
                "INSERT INTO entity_aliases (id, entity_id, alias, first_position) "
                "VALUES ('alias', 'marta', 'M.', 0)"
            )
        )
        session.execute(
            text(
                "INSERT INTO chapter_summaries (id, book_id, chapter_id, position, text, "
                "created_at) "
                "VALUES ('chapter-summary', 'book', 'chapter', 1, 'Chapter.', :created_at)"
            ),
            {"created_at": NOW},
        )
        session.execute(
            text(
                "INSERT INTO jobs (id, book_id, type, status, progress, input_tokens, "
                "output_tokens, created_at) "
                "VALUES ('job', 'book', 'extraction', 'completed', 100, 0, 0, :created_at)"
            ),
            {"created_at": NOW},
        )
        session.execute(
            text(
                "INSERT INTO extraction_checkpoints (id, job_id, chapter_index, block_index, "
                "first_paragraph_position, paragraph_count, result_json, input_tokens, "
                "output_tokens, created_at) "
                "VALUES ('checkpoint', 'job', 0, 0, 0, 2, '{}', 0, 0, :created_at)"
            ),
            {"created_at": NOW},
        )
        session.add_all(
            [
                EntityLink.between(
                    kind="merge",
                    entity_type="person",
                    first=("book", "Marta"),
                    second=("book", "Martha"),
                    position=1,
                ),
                EntityLink.between(
                    kind="split",
                    entity_type="object",
                    first=("book", "Kessel"),
                    second=("other", "Kessel"),
                ),
                EntityMergeProposal(
                    id="proposal",
                    book_id="book",
                    entity_type="person",
                    name_a="Marta",
                    name_b="Martha",
                    position=1,
                    created_at=NOW,
                ),
            ]
        )
        session.commit()


def table_names(engine: Engine) -> list[str]:
    with engine.connect() as connection:
        return list(
            connection.execute(
                text("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
            ).scalars()
        )


def snapshot(engine: Engine) -> dict[str, list[tuple[object, ...]]]:
    with engine.connect() as connection:
        return {
            name: sorted(
                (tuple(row) for row in connection.exec_driver_sql(f'SELECT * FROM "{name}"')),
                key=repr,
            )
            for name in table_names(engine)
        }


def split_definitions(sql: str) -> list[str]:
    """The top-level comma-separated parts of a `CREATE TABLE` body."""
    body = sql[sql.index("(") + 1 : sql.rindex(")")]
    parts, depth, start = [], 0, 0
    for index, character in enumerate(body):
        depth += {"(": 1, ")": -1}.get(character, 0)
        if character == "," and depth == 0:
            parts.append(body[start:index].strip())
            start = index + 1
    return [*parts, body[start:].strip()]


def schema(engine: Engine) -> dict[tuple[str, str], object]:
    """Normalized `CREATE` statements by object, so two schemas can be compared.

    A table is its columns in order and its constraints in any order: a rebuild may list
    the constraints differently.
    """
    with engine.connect() as connection:
        rows = connection.exec_driver_sql(
            "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL"
        ).all()
    result: dict[tuple[str, str], object] = {}
    for kind, name, sql in rows:
        normalized = re.sub(r'[\s"]+', " ", sql).replace("( ", "(").replace(" )", ")")
        if kind != "table":
            result[(kind, name)] = normalized
            continue
        definitions = split_definitions(normalized)
        constraint_prefixes = ("CONSTRAINT", "PRIMARY", "FOREIGN", "UNIQUE", "CHECK")
        columns = [item for item in definitions if not item.startswith(constraint_prefixes)]
        constraints = sorted(item for item in definitions if item.startswith(constraint_prefixes))
        result[(kind, name)] = (columns, constraints)
    return result


def test_rebuild_keeps_every_row_of_every_table(alembic_config: Config, engine: Engine) -> None:
    command.upgrade(alembic_config, BEFORE)
    fill_every_table(engine)
    before_rows = snapshot(engine)
    before_schema = schema(engine)
    assert all(before_rows[name] for name in before_rows if name != "alembic_version"), (
        "the fixture leaves a table empty"
    )

    command.upgrade(alembic_config, AFTER)

    assert snapshot(engine) == {**before_rows, "alembic_version": [(AFTER,)]}
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert connection.exec_driver_sql("PRAGMA integrity_check").scalar_one() == "ok"
    after_schema = schema(engine)
    assert after_schema.keys() == before_schema.keys()
    for key, sql in before_schema.items():
        expected = sql
        if key in {("table", "entities"), ("table", "facts")}:
            columns, constraints = sql
            expected = (
                columns,
                sorted(
                    item.replace(OLD_ENTITY_CHECK, NEW_ENTITY_CHECK).replace(
                        OLD_FACT_CHECK, NEW_FACT_CHECK
                    )
                    for item in constraints
                ),
            )
        assert after_schema[key] == expected, key


def test_foreign_keys_are_enforced_again_after_the_migration(
    alembic_config: Config, engine: Engine
) -> None:
    command.upgrade(alembic_config, AFTER)

    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO entity_aliases (id, entity_id, alias, first_position) "
            "VALUES ('x', 'missing', 'A', 0)"
        )


def test_deleting_a_book_still_cascades_after_the_rebuild(
    alembic_config: Config, engine: Engine
) -> None:
    command.upgrade(alembic_config, BEFORE)
    fill_every_table(engine)
    command.upgrade(alembic_config, AFTER)

    with engine.begin() as connection:
        connection.exec_driver_sql("DELETE FROM books WHERE id = 'book'")
    with engine.connect() as connection:
        for table in ("entities", "entity_aliases", "facts", "relationships", "entity_summaries"):
            assert connection.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one() == 0


def test_a_failing_foreign_key_check_fails_the_migration(
    alembic_config: Config, engine: Engine
) -> None:
    command.upgrade(alembic_config, BEFORE)
    fill_every_table(engine)
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.exec_driver_sql("DELETE FROM entities WHERE id = 'marta'")
        connection.commit()

    with pytest.raises(RuntimeError, match="foreign key"):
        command.upgrade(alembic_config, AFTER)


def test_new_values_are_accepted_and_unknown_ones_rejected(
    alembic_config: Config, engine: Engine
) -> None:
    command.upgrade(alembic_config, BEFORE)
    fill_every_table(engine)
    command.upgrade(alembic_config, AFTER)

    with engine.begin() as connection:
        for position, entity_type in enumerate(("term", "tool", "work")):
            connection.exec_driver_sql(
                "INSERT INTO entities (id, book_id, type, canonical_name, first_position) "
                f"VALUES ('new-{entity_type}', 'book', '{entity_type}', 'N{position}', 0)"
            )
        for kind in ("definition", "example", "claim"):
            connection.exec_driver_sql(
                "INSERT INTO facts (id, book_id, entity_id, text, position, chapter_id, "
                f"source_excerpt, kind) VALUES ('f-{kind}', 'book', 'new-term', '{kind}', 0, "
                f"'chapter', 'e', '{kind}')"
            )
    for statement in (
        "INSERT INTO entities (id, book_id, type, canonical_name, first_position) "
        "VALUES ('bad', 'book', 'theory', 'Bad', 0)",
        "INSERT INTO facts (id, book_id, entity_id, text, position, chapter_id, "
        "source_excerpt, kind) VALUES ('bad', 'book', 'marta', 'x', 0, 'chapter', 'e', 'opinion')",
    ):
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.exec_driver_sql(statement)


def test_downgrade_restores_the_old_constraints_and_keeps_the_rows(
    alembic_config: Config, engine: Engine
) -> None:
    command.upgrade(alembic_config, BEFORE)
    fill_every_table(engine)
    before_rows = snapshot(engine)
    before_schema = schema(engine)
    command.upgrade(alembic_config, AFTER)

    command.downgrade(alembic_config, BEFORE)

    assert snapshot(engine) == {**before_rows, "alembic_version": [(BEFORE,)]}
    assert schema(engine) == before_schema
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO entities (id, book_id, type, canonical_name, first_position) "
        "VALUES ('t', 'book', 'term', 'T', 0)",
        "INSERT INTO facts (id, book_id, entity_id, text, position, chapter_id, "
        "source_excerpt, kind) VALUES ('c', 'book', 'marta', 'x', 0, 'chapter', 'e', 'claim')",
    ],
    ids=["entity type", "fact kind"],
)
def test_downgrade_is_refused_while_new_values_are_stored(
    alembic_config: Config, engine: Engine, statement: str
) -> None:
    command.upgrade(alembic_config, BEFORE)
    fill_every_table(engine)
    command.upgrade(alembic_config, AFTER)
    with engine.begin() as connection:
        connection.exec_driver_sql(statement)
    before_rows = snapshot(engine)

    with pytest.raises(RuntimeError, match="non-fiction"):
        command.downgrade(alembic_config, BEFORE)

    assert snapshot(engine) == before_rows


def test_the_models_declare_the_constraints_the_migration_creates() -> None:
    declared = {
        constraint.name: str(constraint.sqltext)
        for table in (Entity.__table__, Fact.__table__)
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert declared["ck_entities_type"] == NEW_ENTITY_CHECK
    assert declared["ck_facts_kind"] == NEW_FACT_CHECK
