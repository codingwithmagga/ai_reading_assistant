import errno
import gzip
import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.automatic_backup import AutomaticBackups
from app.config import get_settings
from app.database import create_database_engine
from app.models import Job
from app.restore_snapshot import main as restore_main
from tests.api_helpers import create_lookup_book

START = datetime(2026, 12, 29, 8, 0, tzinfo=UTC)
FIRST_SNAPSHOT = "reading-assistant-20261229T080000Z.db.gz"


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    path = tmp_path / "onedrive"
    path.mkdir()
    return path


@pytest.fixture
def backups(client: TestClient, directory: Path, clock: Clock) -> AutomaticBackups:
    return AutomaticBackups(
        client.app.state.test_engine, directory, timedelta(hours=24), keep=2, now=clock
    )


def names(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir())


def database_path(client: TestClient) -> Path:
    return Path(client.app.state.test_engine.url.database)


def dump(path: Path) -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return list(connection.iterdump())
    finally:
        connection.close()


def fail_with(error: Exception) -> Callable[..., None]:
    def fail(*_args: object) -> None:
        raise error

    return fail


def test_a_restored_snapshot_equals_the_lost_database(
    client: TestClient,
    backups: AutomaticBackups,
    directory: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    book_id = create_lookup_book(client)
    assert client.put(f"/books/{book_id}/progress", json={"position": 2}).status_code == 200
    entities = client.get(f"/books/{book_id}/entities", params={"position": 2}).json()
    assert entities
    database = database_path(client)
    before = dump(database)

    backups.run_if_due()
    client.app.state.test_engine.dispose()
    database.unlink()

    assert restore_main([str(directory / FIRST_SNAPSHOT)]) == 0

    assert dump(database) == before
    assert client.get(f"/books/{book_id}/progress").json()["current_position"] == 2
    assert (
        client.get(f"/books/{book_id}/entities", params={"position": 2}).json() == entities
    )
    assert "previous database" not in capsys.readouterr().out


def test_restore_keeps_the_previous_database_and_its_journal(
    client: TestClient, backups: AutomaticBackups, directory: Path
) -> None:
    book_id = create_lookup_book(client)
    backups.run_if_due()
    assert client.delete(f"/books/{book_id}").status_code == 204
    client.app.state.test_engine.dispose()
    database = database_path(client)
    without_book = database.read_bytes()
    journal = database.with_name(database.name + "-journal")
    journal.write_bytes(b"unfinished")

    assert restore_main([str(directory / FIRST_SNAPSHOT)]) == 0

    assert [book["id"] for book in client.get("/books").json()] == [book_id]
    kept = sorted(database.parent.glob("books.db.before-restore-*"))
    assert [path.read_bytes() for path in kept] == [without_book, b"unfinished"]
    assert kept[1].name == kept[0].name + "-journal"
    assert not journal.exists()


@pytest.mark.parametrize("content", [b"no gzip", gzip.compress(b"no database"), None])
def test_restore_refuses_an_unusable_file_and_changes_nothing(
    client: TestClient, tmp_path: Path, content: bytes | None
) -> None:
    create_lookup_book(client)
    snapshot = tmp_path / FIRST_SNAPSHOT
    if content is not None:
        snapshot.write_bytes(content)
    before = database_path(client).read_bytes()

    assert restore_main([str(snapshot)]) == 1

    assert database_path(client).read_bytes() == before
    assert not list(tmp_path.glob("*before-restore*"))


def test_restore_refuses_a_truncated_snapshot(
    client: TestClient, backups: AutomaticBackups, directory: Path
) -> None:
    create_lookup_book(client)
    backups.run_if_due()
    snapshot = directory / FIRST_SNAPSHOT
    snapshot.write_bytes(snapshot.read_bytes()[:-20])

    assert restore_main([str(snapshot)]) == 1


@pytest.mark.parametrize(("status", "paused"), [("running", False), ("pending", True)])
def test_a_backup_is_taken_while_an_extraction_is_active(
    client: TestClient, backups: AutomaticBackups, directory: Path, status: str, paused: bool
) -> None:
    book_id = create_lookup_book(client)
    with Session(client.app.state.test_engine) as session:
        session.add(Job(book_id=book_id, type="extraction", status=status, paused=paused))
        session.commit()
    assert client.get("/backup").status_code == 409

    backups.run_if_due()

    assert names(directory) == [FIRST_SNAPSHOT]
    assert backups.status().last_error is None


def test_a_backup_leaves_out_an_unfinished_transaction(
    client: TestClient, backups: AutomaticBackups, directory: Path, tmp_path: Path
) -> None:
    book_id = create_lookup_book(client)
    with Session(client.app.state.test_engine) as session:
        session.add(Job(book_id=book_id, type="extraction", status="pending"))
        session.flush()
        backups.run_if_due()
        session.rollback()

    copy = tmp_path / "copy.db"
    copy.write_bytes(gzip.decompress((directory / FIRST_SNAPSHOT).read_bytes()))
    assert dump(copy) == dump(database_path(client))


def test_backups_follow_the_interval_and_keep_only_the_newest(
    client: TestClient, backups: AutomaticBackups, directory: Path, clock: Clock
) -> None:
    create_lookup_book(client)
    (directory / "notes.txt").write_text("mine")
    (directory / "reading-assistant-old.db.gz").write_text("mine")
    others = ["notes.txt", "reading-assistant-old.db.gz"]

    backups.run_if_due()
    clock.now = START + timedelta(hours=23)
    backups.run_if_due()
    assert names(directory) == sorted([FIRST_SNAPSHOT, *others])

    # The computer was off for three days: one backup, as soon as it is back.
    clock.now = START + timedelta(days=3)
    backups.run_if_due()
    clock.now = START + timedelta(days=4)
    backups.run_if_due()

    assert names(directory) == sorted(
        [
            "reading-assistant-20270101T080000Z.db.gz",
            "reading-assistant-20270102T080000Z.db.gz",
            *others,
        ]
    )
    assert backups.status().last_success_at == clock.now


def test_a_restart_continues_the_schedule_from_the_files(
    client: TestClient, backups: AutomaticBackups, directory: Path, clock: Clock
) -> None:
    create_lookup_book(client)
    backups.run_if_due()
    clock.now = START + timedelta(hours=1)
    restarted = AutomaticBackups(
        client.app.state.test_engine, directory, timedelta(hours=24), keep=2, now=clock
    )

    restarted.run_if_due()

    assert names(directory) == [FIRST_SNAPSHOT]
    assert restarted.status().last_success_at == START


def test_a_snapshot_dated_in_the_future_does_not_stop_the_backups(
    client: TestClient, backups: AutomaticBackups, directory: Path
) -> None:
    create_lookup_book(client)
    future = "reading-assistant-20300101T000000Z.db.gz"
    (directory / future).write_bytes(b"")

    backups.run_if_due()

    assert names(directory) == [FIRST_SNAPSHOT, future]


def test_an_empty_library_does_not_push_out_older_backups(
    client: TestClient, backups: AutomaticBackups, directory: Path, clock: Clock
) -> None:
    (directory / FIRST_SNAPSHOT).write_bytes(b"")
    clock.now = START + timedelta(days=30)

    backups.run_if_due()

    assert names(directory) == [FIRST_SNAPSHOT]
    assert backups.status().last_success_at == START


@pytest.mark.parametrize(
    ("number", "code"),
    [
        (errno.EACCES, "not_writable"),
        (errno.ENOSPC, "no_space"),
        (errno.EIO, "failed"),
    ],
)
def test_a_write_error_is_reported_and_leaves_no_partial_file(
    client: TestClient,
    backups: AutomaticBackups,
    directory: Path,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
    number: int,
    code: str,
) -> None:
    create_lookup_book(client)
    with monkeypatch.context() as patch:
        patch.setattr("app.automatic_backup.os.fsync", fail_with(OSError(number, "x")))
        backups.run_if_due()
    assert names(directory) == []
    assert backups.status().last_error == code
    assert backups.status().last_error_at == START
    assert backups.status().last_success_at is None

    clock.now = START + timedelta(minutes=14)
    backups.run_if_due()
    assert names(directory) == []

    clock.now = START + timedelta(minutes=15)
    backups.run_if_due()
    assert len(names(directory)) == 1
    assert backups.status().last_error is None
    assert backups.status().last_success_at == clock.now


def test_a_missing_directory_is_reported_and_not_created(
    client: TestClient, backups: AutomaticBackups, directory: Path
) -> None:
    create_lookup_book(client)
    directory.rmdir()

    backups.run_if_due()

    assert backups.status().last_error == "directory_missing"
    assert not directory.exists()


def test_a_damaged_database_is_reported_and_older_backups_stay(
    tmp_path: Path, directory: Path, clock: Clock
) -> None:
    damaged = tmp_path / "damaged.db"
    connection = sqlite3.connect(damaged)
    connection.executescript(
        "CREATE TABLE alembic_version (version_num TEXT);"
        "CREATE TABLE books (id TEXT PRIMARY KEY, title TEXT);"
        "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 2000)"
        "INSERT INTO books SELECT i, hex(randomblob(50)) FROM n;"
    )
    connection.close()
    content = bytearray(damaged.read_bytes())
    content[-20_000:-10_000] = b"\xff" * 10_000
    damaged.write_bytes(content)
    old = "reading-assistant-20261201T080000Z.db.gz"
    (directory / old).write_bytes(b"")
    engine = create_database_engine(f"sqlite:///{damaged}")
    backups = AutomaticBackups(engine, directory, timedelta(hours=24), keep=1, now=clock)

    backups.run_if_due()
    engine.dispose()

    assert backups.status().last_error == "database_damaged"
    assert names(directory) == [old]


def test_another_database_is_reported(
    client: TestClient, directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_lookup_book(client)
    engine = client.app.state.test_engine
    monkeypatch.setattr(engine.dialect, "name", "postgresql")
    backups = AutomaticBackups(engine, directory, timedelta(hours=24), keep=2)

    backups.run_if_due()

    assert backups.status().last_error == "unsupported_database"


def test_a_database_without_tables_is_reported(directory: Path) -> None:
    engine = create_engine("sqlite://")
    backups = AutomaticBackups(engine, directory, timedelta(hours=24), keep=2)

    backups.run_if_due()

    assert backups.status().last_error == "failed"


def test_the_status_says_when_no_backup_is_configured(client: TestClient) -> None:
    assert client.get("/backup/automatic").json() == {
        "enabled": False,
        "interval_hours": 24,
        "keep": 14,
        "last_success_at": None,
        "last_error": None,
        "last_error_at": None,
    }


def test_the_app_takes_a_backup_on_its_own_after_the_start(
    client: TestClient, directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_lookup_book(client)
    monkeypatch.setenv("BACKUP_DIR", str(directory))
    monkeypatch.setenv("BACKUP_KEEP", "3")
    get_settings.cache_clear()

    with TestClient(client.app) as restarted:
        deadline = time.monotonic() + 10
        status = restarted.get("/backup/automatic").json()
        while status["last_success_at"] is None and time.monotonic() < deadline:
            time.sleep(0.02)
            status = restarted.get("/backup/automatic").json()

    assert status["enabled"] is True
    assert status["keep"] == 3
    assert status["last_error"] is None
    assert status["last_success_at"].endswith("Z")
    assert len(names(directory)) == 1
