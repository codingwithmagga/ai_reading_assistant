from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import text

from alembic import command
from app.config import get_settings
from app.database import create_database_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]

PARAGRAPHS = [
    ("c0", 0, "Tideke verglich 120 Haushalte."),
    ("c0", 1, "Das  beweist nichts."),
    ("c0", 2, "Schluss."),
    ("c1", 3, "Ein neues Kapitel."),
]
# id -> (text, excerpt, stored position, expected position; None when the fact is removed)
FACTS = {
    "joined": ("A", "120 Haushalte.…Das beweist nichts.", 0, 1),
    "duplicate": ("B", "120 Haushalte.…Das beweist nichts.", 0, None),
    "already-there": ("B", "Das beweist nichts.", 1, 1),
    "one-paragraph": ("C", "Tideke … 120 Haushalte", 0, 0),
    "altered": ("D", "120 Haushalte … frei erfunden", 0, 0),
    "other-chapter": ("E", "120 Haushalte … Ein neues Kapitel", 0, 0),
    "already-last": ("F", "Tideke … Schluss", 2, 2),
}


def test_facts_move_to_the_last_paragraph_they_quote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = f"sqlite:///{(tmp_path / 'quotes.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "0027_summary_paragraph_breaks")
    engine = create_database_engine(url)
    with engine.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=OFF"))
        connection.execute(
            text(
                "INSERT INTO paragraphs (id, book_id, chapter_id, position, text)"
                " VALUES ('p' || :position, 'b', :chapter, :position, :text)"
            ),
            [{"chapter": c, "position": p, "text": t} for c, p, t in PARAGRAPHS],
        )
        connection.execute(
            text(
                "INSERT INTO facts (id, book_id, entity_id, chapter_id, position, text,"
                " source_excerpt, kind)"
                " VALUES (:id, 'b', 'e', 'c0', :position, :text, :excerpt, 'claim')"
            ),
            [
                {"id": key, "text": fact, "excerpt": excerpt, "position": position}
                for key, (fact, excerpt, position, _) in FACTS.items()
            ],
        )

    command.upgrade(config, "0028_fact_quote_positions")

    with engine.connect() as connection:
        stored = dict(connection.execute(text("SELECT id, position FROM facts")).tuples().all())
    assert stored == {key: fact[3] for key, fact in FACTS.items() if fact[3] is not None}
    engine.dispose()
    get_settings.cache_clear()
