"""Key takeaways of non-fiction chapters: written with the chapter summary, stored next to
it, kept by backups, and absent for novels."""

import json
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from alembic import command
from app.config import get_settings
from app.database import create_database_engine
from app.models import (
    Book,
    Chapter,
    ChapterSummary,
    Entity,
    EntitySummary,
    ExtractionCheckpoint,
    Fact,
    Job,
    SummaryCheckpoint,
)
from app.schemas import BookKind
from app.summaries import summarize_chapter
from tests.summary_fakes import RecordingSummarizer
from tests.test_book_kind_api import NONFICTION, error_code, uploaded_id
from tests.test_extraction_jobs import _create_parsed_book, _settings
from tests.test_rolling_summaries import EMPTY

BACKEND_DIR = Path(__file__).resolve().parents[1]
KEY_POINTS = ["Ein Hebel spart Kraft.", "Der Drehpunkt bestimmt die Wirkung."]


def _book_with_explained_chapter(session: Session, kind: BookKind) -> Book:
    """Chapter 0 has two narrated blocks and one term with its definition."""
    book = _create_parsed_book(session)
    book.kind = kind.value
    book.subject = "programming" if kind is BookKind.NONFICTION else None
    chapter = book.chapters[0]
    entity_type, fact_kind = (
        ("term", "definition") if kind is BookKind.NONFICTION else ("object", "description")
    )
    term = Entity(book_id=book.id, type=entity_type, canonical_name="Hebel", first_position=0)
    job = Job(book_id=book.id, type="extraction", status="completed", min_chapter_index=0)
    session.add_all([term, job])
    session.flush()
    session.add(
        Fact(
            book_id=book.id,
            entity_id=term.id,
            chapter_id=chapter.id,
            position=0,
            text="Ein Hebel ist ein drehbarer Stab.",
            source_excerpt="Marta",
            kind=fact_kind,
        )
    )
    for block_index, narration in enumerate(KEY_POINTS):
        session.add(
            ExtractionCheckpoint(
                job_id=job.id,
                chapter_index=0,
                block_index=block_index,
                first_paragraph_position=block_index,
                paragraph_count=1,
                result_json=EMPTY.model_copy(update={"block_summary": narration}).model_dump_json(),
            )
        )
    session.commit()
    return book


def _summarize(session: Session, book: Book) -> RecordingSummarizer:
    summarizer = RecordingSummarizer()
    summarize_chapter(session, book, book.chapters[0], summarizer, _settings())
    session.commit()
    return summarizer


def test_nonfiction_chapter_stores_its_key_points(session: Session) -> None:
    book = _book_with_explained_chapter(session, BookKind.NONFICTION)

    summarizer = _summarize(session, book)

    (call,) = summarizer.calls
    assert call["kind"] is BookKind.NONFICTION
    [entity] = call["entities"]
    assert (entity.entity_type, entity.new_facts[0].kind) == ("term", "definition")
    stored = session.scalars(select(ChapterSummary)).one()
    assert stored.key_points == KEY_POINTS
    assert stored.position == book.chapters[0].end_position
    # The glossary entry and the overview use the summaries novels use.
    entity_ids = set(session.scalars(select(EntitySummary.entity_id)))
    assert entity_ids == {None, session.scalar(select(Entity.id))}


def test_novel_chapter_stores_no_key_points(session: Session) -> None:
    book = _book_with_explained_chapter(session, BookKind.FICTION)

    summarizer = _summarize(session, book)

    assert summarizer.calls[0]["kind"] is BookKind.FICTION
    assert session.scalars(select(ChapterSummary)).one().key_points is None
    # SQL NULL, not the JSON value null.
    assert (
        session.scalar(text("SELECT count(*) FROM chapter_summaries WHERE key_points IS NULL")) == 1
    )


def _uploaded_book(
    client: TestClient, kind: dict[str, str] | None, key_points: list[str] | None
) -> None:
    book_id = uploaded_id(client, "key-points", kind)
    with Session(client.app.state.test_engine) as session:
        chapter = session.scalars(
            select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.index)
        ).first()
        session.add_all(
            [
                ChapterSummary(
                    book_id=book_id,
                    chapter_id=chapter.id,
                    position=chapter.end_position,
                    text="Das Kapitel erklärt Hebel.",
                    key_points=key_points,
                ),
                SummaryCheckpoint(book_id=book_id, chapter_id=chapter.id),
            ]
        )
        session.commit()


def _restore(client: TestClient, backup: dict):
    return client.post(
        "/backup", files={"file": ("backup.json", json.dumps(backup), "application/json")}
    )


def _stored_key_points(client: TestClient) -> list[str] | None:
    with Session(client.app.state.test_engine) as session:
        return session.scalars(select(ChapterSummary)).one().key_points


def test_backup_round_trip_keeps_key_points(client: TestClient) -> None:
    _uploaded_book(client, NONFICTION, KEY_POINTS)
    backup = client.get("/backup").json()
    assert backup["books"][0]["chapter_summaries"][0]["key_points"] == KEY_POINTS

    restored = _restore(client, backup)

    assert restored.status_code == 200, restored.text
    assert _stored_key_points(client) == KEY_POINTS


def test_backup_made_before_key_points_existed_restores(client: TestClient) -> None:
    _uploaded_book(client, None, None)
    backup = client.get("/backup").json()
    del backup["books"][0]["chapter_summaries"][0]["key_points"]

    restored = _restore(client, backup)

    assert restored.status_code == 200, restored.text
    assert _stored_key_points(client) is None


@pytest.mark.parametrize(
    ("kind", "key_points"),
    [(NONFICTION, ["Punkt."] * 6), (NONFICTION, [" "]), (None, ["Punkt."])],
    ids=["too many", "blank", "novel"],
)
def test_backup_with_invalid_key_points_is_rejected(
    client: TestClient, kind: dict[str, str] | None, key_points: list[str]
) -> None:
    _uploaded_book(client, kind, None)
    backup = client.get("/backup").json()
    backup["books"][0]["chapter_summaries"][0]["key_points"] = key_points

    rejected = _restore(client, backup)

    assert rejected.status_code == 422
    assert error_code(rejected) == "invalid_backup"


def test_migration_keeps_existing_chapter_summaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'points.db').as_posix()}")
    get_settings.cache_clear()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "0022_second_extraction_pass")
    engine = create_database_engine(get_settings().database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO books (id, title, source_hash, status, created_at) "
                f"VALUES ('book', 'Buch', '{'a' * 64}', 'ready', '2026-01-01')"
            )
        )
        connection.execute(
            text(
                'INSERT INTO chapters (id, book_id, "index", start_position, end_position) '
                "VALUES ('chapter', 'book', 0, 0, 1)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO chapter_summaries "
                "(id, book_id, chapter_id, position, text, created_at) "
                "VALUES ('summary', 'book', 'chapter', 1, 'Kapitel.', '2026-01-01')"
            )
        )

    command.upgrade(config, "0023_chapter_key_points")

    with engine.connect() as connection:
        row = connection.execute(text("SELECT text, key_points FROM chapter_summaries")).one()
    assert tuple(row) == ("Kapitel.", None)

    command.downgrade(config, "0022_second_extraction_pass")

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT text FROM chapter_summaries")) == "Kapitel."
    engine.dispose()
