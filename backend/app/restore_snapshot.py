"""Replace the database with an automatic backup. Run it only while the backend is stopped:

python -m app.restore_snapshot /app/backups/reading-assistant-20261229T080000Z.db.gz
"""

import argparse
import gzip
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.automatic_backup import SnapshotError, check_database_file
from app.config import get_settings

# SQLite keeps unfinished transactions in these files; they belong to the old database.
_COMPANION_SUFFIXES = ("", "-journal", "-wal", "-shm")


def restore_snapshot(snapshot: Path, database: Path) -> Path | None:
    """Put the checked snapshot in place and return where the previous database now lies."""
    database.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=database.parent, prefix=".restore-") as work_dir:
        unpacked = Path(work_dir) / "snapshot.db"
        with gzip.open(snapshot, "rb") as source, unpacked.open("wb") as target:
            shutil.copyfileobj(source, target)
        check_database_file(unpacked)
        previous = None
        if database.exists():
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
            previous = database.with_name(f"{database.name}.before-restore-{stamp}")
            for suffix in _COMPANION_SUFFIXES:
                old = database.with_name(database.name + suffix)
                if old.exists():
                    old.rename(previous.with_name(previous.name + suffix))
        unpacked.replace(database)
    return previous


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Restore the database from an automatic backup.")
    parser.add_argument("snapshot", type=Path)
    snapshot: Path = parser.parse_args(arguments).snapshot
    url = make_url(get_settings().database_url)
    if url.get_backend_name() != "sqlite" or url.database in (None, "", ":memory:"):
        print("Restoring needs a SQLite database file.", file=sys.stderr)
        return 1
    try:
        previous = restore_snapshot(snapshot, Path(url.database))
    except (SnapshotError, OSError, EOFError) as error:
        print(f"Not restored: {error}", file=sys.stderr)
        return 1
    print(f"Restored {snapshot.name}.")
    if previous is not None:
        print(f"The previous database was kept as {previous}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
