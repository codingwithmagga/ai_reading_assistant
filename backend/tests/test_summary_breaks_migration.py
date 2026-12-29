from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import text

from alembic import command
from app.config import get_settings
from app.database import create_database_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_stored_escaped_paragraph_breaks_are_repaired(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = f"sqlite:///{(tmp_path / 'breaks.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "0026_job_resume_at")
    engine = create_database_engine(url)
    with engine.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=OFF"))
        for table in ("entity_summaries", "chapter_summaries"):
            for number, stored in enumerate((r"Eins.\n\nZwei.", r"Das Zeichen `\n`.")):
                connection.execute(
                    text(
                        f"INSERT INTO {table} (id, book_id, chapter_id, position, text,"
                        " created_at) VALUES (:id, 'b', :chapter, :position, :text,"
                        " '2026-01-01')"
                    ),
                    {
                        "id": str(number),
                        "chapter": f"c{number}",
                        "position": number,
                        "text": stored,
                    },
                )

    command.upgrade(config, "0027_summary_paragraph_breaks")

    with engine.connect() as connection:
        for table in ("entity_summaries", "chapter_summaries"):
            stored = connection.execute(text(f"SELECT text FROM {table} ORDER BY id")).scalars()
            assert list(stored) == ["Eins.\n\nZwei.", r"Das Zeichen `\n`."]
    engine.dispose()
    get_settings.cache_clear()
