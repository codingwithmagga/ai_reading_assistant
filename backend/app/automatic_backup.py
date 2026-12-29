"""Automatic backups: compressed snapshots of the whole SQLite database.

Unlike the JSON backup, a snapshot contains the stored book text and the extraction jobs as
they are. It therefore needs neither the EPUBs to restore nor idle jobs to be taken.
"""

import errno
import gzip
import logging
import os
import re
import shutil
import sqlite3
import tempfile
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Request
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.backup_schemas import AutomaticBackupError, AutomaticBackupStatus

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/backup", tags=["backup"])

_TIMESTAMP_FORMAT = "%Y%m%dT%H%M%SZ"
_SNAPSHOT_NAME = re.compile(r"^reading-assistant-(?P<timestamp>\d{8}T\d{6}Z)\.db\.gz$")
# Sync programs commonly ignore this suffix, so they do not upload half a file.
_PARTIAL_SUFFIX = ".partial"
_RETRY_AFTER_FAILURE = timedelta(minutes=15)

_ERRORS_BY_ERRNO: dict[int, AutomaticBackupError] = {
    errno.ENOENT: "directory_missing",
    errno.ENOTDIR: "directory_missing",
    errno.EACCES: "not_writable",
    errno.EPERM: "not_writable",
    errno.EROFS: "not_writable",
    errno.ENOSPC: "no_space",
    errno.EDQUOT: "no_space",
}


class SnapshotError(Exception):
    """A snapshot that cannot be taken or used; carries a stable category code."""

    def __init__(self, code: AutomaticBackupError) -> None:
        super().__init__(code)
        self.code = code


def check_database_file(path: Path) -> None:
    """Refuse a damaged file, or one that is not a database of this app."""
    try:
        with closing(sqlite3.connect(path)) as connection:
            intact = connection.execute("PRAGMA quick_check(1)").fetchone() == ("ok",)
            connection.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.DatabaseError as error:
        raise SnapshotError("database_damaged") from error
    if not intact:
        raise SnapshotError("database_damaged")


def _snapshot_times(directory: Path) -> dict[Path, datetime]:
    snapshots = {}
    for path in directory.iterdir():
        match = _SNAPSHOT_NAME.match(path.name)
        if match is not None:
            taken_at = datetime.strptime(match["timestamp"], _TIMESTAMP_FORMAT)
            snapshots[path] = taken_at.replace(tzinfo=UTC)
    return snapshots


def _copy_database(engine: Engine, target: Path) -> None:
    if engine.dialect.name != "sqlite":
        raise SnapshotError("unsupported_database")
    with closing(engine.raw_connection()) as source, closing(sqlite3.connect(target)) as copy:
        # SQLite's online backup is consistent while the app keeps reading and writing.
        source.driver_connection.backup(copy)


def write_snapshot(engine: Engine, directory: Path, taken_at: datetime) -> Path:
    """Write one checked snapshot; the final name appears only once the file is complete."""
    snapshot = directory / f"reading-assistant-{taken_at.strftime(_TIMESTAMP_FORMAT)}.db.gz"
    partial = snapshot.with_name(snapshot.name + _PARTIAL_SUFFIX)
    with tempfile.TemporaryDirectory() as work_dir:
        copy = Path(work_dir) / "snapshot.db"
        _copy_database(engine, copy)
        check_database_file(copy)
        try:
            with partial.open("wb") as raw:
                with copy.open("rb") as source, gzip.GzipFile(fileobj=raw, mode="wb") as target:
                    shutil.copyfileobj(source, target)
                raw.flush()
                os.fsync(raw.fileno())
            partial.replace(snapshot)
        except OSError:
            partial.unlink(missing_ok=True)
            raise
    return snapshot


def delete_old_snapshots(directory: Path, keep: int) -> None:
    """Delete all but the newest snapshots; files with other names are never touched."""
    snapshots = _snapshot_times(directory)
    for path in sorted(snapshots, key=snapshots.__getitem__, reverse=True)[keep:]:
        path.unlink()
        logger.info("Automatic backup deleted by rotation: %s", path.name)


def _has_books(engine: Engine) -> bool:
    with engine.connect() as connection:
        return connection.exec_driver_sql("SELECT 1 FROM books LIMIT 1").first() is not None


@dataclass(frozen=True)
class _Result:
    last_success_at: datetime | None = None
    last_error: AutomaticBackupError | None = None
    last_error_at: datetime | None = None


class AutomaticBackups:
    """Takes a snapshot whenever the newest one in the directory is older than the interval.

    The schedule follows the files, not the clock, so a computer that was off or asleep
    catches up, and a restart neither repeats nor skips a backup.
    """

    def __init__(
        self,
        engine: Engine,
        directory: Path | None,
        interval: timedelta,
        keep: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._engine = engine
        self._directory = directory
        self._interval = interval
        self._keep = keep
        self._now = now
        self._result = _Result()

    @property
    def enabled(self) -> bool:
        return self._directory is not None

    def status(self) -> AutomaticBackupStatus:
        result = self._result
        return AutomaticBackupStatus(
            enabled=self.enabled,
            interval_hours=int(self._interval / timedelta(hours=1)),
            keep=self._keep,
            last_success_at=result.last_success_at,
            last_error=result.last_error,
            last_error_at=result.last_error_at,
        )

    def run_if_due(self) -> None:
        if self._directory is None:
            return
        now = self._now()
        failed_at = self._result.last_error_at
        if failed_at is not None and failed_at <= now < failed_at + _RETRY_AFTER_FAILURE:
            return
        try:
            self._run(self._directory, now)
        except SnapshotError as error:
            self._record_failure(error.code, now)
        except OSError as error:
            self._record_failure(_ERRORS_BY_ERRNO.get(error.errno or 0, "failed"), now)
        except (sqlite3.Error, SQLAlchemyError):
            self._record_failure("failed", now)

    def _run(self, directory: Path, now: datetime) -> None:
        # A time in the future comes from a wrong clock and must not stop the backups.
        past = [taken_at for taken_at in _snapshot_times(directory).values() if taken_at <= now]
        newest = max(past, default=None)
        self._result = replace(self._result, last_success_at=newest)
        if newest is not None and now - newest < self._interval:
            return
        # After a lost disk the app starts empty; empty snapshots would push out the good ones.
        if not _has_books(self._engine):
            return
        snapshot = write_snapshot(self._engine, directory, now)
        logger.info("Automatic backup written: %s", snapshot.name)
        self._result = replace(self._result, last_success_at=now)
        delete_old_snapshots(directory, self._keep)
        self._result = _Result(last_success_at=now)

    def _record_failure(self, code: AutomaticBackupError, now: datetime) -> None:
        logger.exception("Automatic backup failed: category=%s", code)
        self._result = replace(self._result, last_error=code, last_error_at=now)


@router.get("/automatic", response_model=AutomaticBackupStatus)
def automatic_backup_status(request: Request) -> AutomaticBackupStatus:
    backups: AutomaticBackups = request.app.state.automatic_backups
    return backups.status()
