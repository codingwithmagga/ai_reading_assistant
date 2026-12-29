"""The per-book switch that lets a non-fiction reader look up the whole book; novels never can."""

from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.config import get_settings
from app.database import create_database_engine
from app.models import Book
from tests.conftest import BACKEND_DIR
from tests.test_backup_api import restore
from tests.test_book_kind_api import NONFICTION, error_code, uploaded_id


def switch(client: TestClient, book_id: str, enabled: object):
    return client.put(f"/books/{book_id}/whole-book-lookup", json={"enabled": enabled})


def is_enabled(client: TestClient, book_id: str) -> bool:
    return client.get(f"/books/{book_id}").json()["whole_book_lookup"]


@pytest.mark.parametrize("data", [None, NONFICTION])
def test_a_new_book_follows_the_reading_position(
    client: TestClient, data: dict[str, str] | None
) -> None:
    book_id = uploaded_id(client, "default", data)

    assert is_enabled(client, book_id) is False
    assert client.get("/books").json()[0]["whole_book_lookup"] is False


def test_a_nonfiction_book_can_be_switched_on_and_off(client: TestClient) -> None:
    book_id = uploaded_id(client, "switch", NONFICTION)
    other_id = uploaded_id(client, "other", NONFICTION)

    response = switch(client, book_id, True)

    assert response.status_code == 200
    assert response.json()["whole_book_lookup"] is True
    assert is_enabled(client, book_id) is True
    assert is_enabled(client, other_id) is False
    assert switch(client, book_id, False).json()["whole_book_lookup"] is False
    assert is_enabled(client, book_id) is False


def test_a_novel_is_refused(client: TestClient) -> None:
    book_id = uploaded_id(client, "novel")

    response = switch(client, book_id, True)

    assert response.status_code == 409
    assert error_code(response) == "whole_book_lookup_not_allowed"
    assert is_enabled(client, book_id) is False
    assert switch(client, book_id, False).status_code == 200


def test_the_database_refuses_the_switch_for_a_novel(client: TestClient) -> None:
    uploaded_id(client, "novel")

    with Session(client.app.state.test_engine) as session, pytest.raises(IntegrityError):
        session.execute(update(Book).values(whole_book_lookup=True))


@pytest.mark.parametrize("enabled", [None, "yes", 1])
def test_only_a_boolean_is_accepted(client: TestClient, enabled: object) -> None:
    book_id = uploaded_id(client, "invalid", NONFICTION)

    assert switch(client, book_id, enabled).status_code == 422


def test_an_unknown_book_is_not_found(client: TestClient) -> None:
    response = switch(client, "missing", True)

    assert response.status_code == 404
    assert error_code(response) == "book_not_found"


def test_turning_the_book_into_a_novel_switches_it_off(client: TestClient) -> None:
    book_id = uploaded_id(client, "kind-change", NONFICTION)
    switch(client, book_id, True)

    finance = client.patch(f"/books/{book_id}", json={"kind": "nonfiction", "subject": "finance"})
    assert finance.json()["whole_book_lookup"] is True

    novel = client.patch(f"/books/{book_id}", json={"kind": "fiction"})

    assert novel.status_code == 200
    assert novel.json()["whole_book_lookup"] is False


def test_re_extraction_as_a_novel_switches_it_off(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    book_id = uploaded_id(client, "re-extract", NONFICTION)
    switch(client, book_id, True)

    response = client.post(f"/books/{book_id}/re-extraction", json={"kind": "fiction"})

    assert response.status_code == 202, response.text
    assert is_enabled(client, book_id) is False


def test_a_backup_keeps_the_switch(client: TestClient) -> None:
    book_id = uploaded_id(client, "backup", NONFICTION)
    switch(client, book_id, True)
    backup = client.get("/backup").json()
    switch(client, book_id, False)

    assert restore(client, backup).status_code == 200
    assert is_enabled(client, book_id) is True


def test_a_backup_without_the_switch_restores_it_as_off(client: TestClient) -> None:
    book_id = uploaded_id(client, "old-backup", NONFICTION)
    backup = client.get("/backup").json()
    del backup["books"][0]["whole_book_lookup"]
    switch(client, book_id, True)

    assert restore(client, backup).status_code == 200
    assert is_enabled(client, book_id) is False


def test_a_backup_cannot_switch_it_on_for_a_novel(client: TestClient) -> None:
    book_id = uploaded_id(client, "novel-backup")
    backup = client.get("/backup").json()
    backup["books"][0]["whole_book_lookup"] = True

    response = restore(client, backup)

    assert response.status_code == 422
    assert error_code(response) == "invalid_backup"
    assert is_enabled(client, book_id) is False


def test_the_migration_keeps_existing_books_with_the_switch_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'switch.db').as_posix()}")
    get_settings.cache_clear()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "0023_chapter_key_points")
    engine = create_database_engine(get_settings().database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO books (id, title, source_hash, status, created_at) "
                f"VALUES ('book', 'Buch', '{'a' * 64}', 'ready', '2026-01-01')"
            )
        )

    command.upgrade(config, "0024_whole_book_lookup")

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT whole_book_lookup FROM books")) == 0

    command.downgrade(config, "0023_chapter_key_points")

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT title FROM books")) == "Buch"
    engine.dispose()
