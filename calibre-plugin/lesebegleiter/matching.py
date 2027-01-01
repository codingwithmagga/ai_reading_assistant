"""Match calibre books with books of the app; free of calibre and Qt so it can be unit tested."""

import hashlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Protocol


class ListedBook(Protocol):
    id: str
    source_hash: str
    readable: bool


@dataclass(frozen=True)
class Link:
    """The app book of a calibre book.

    The hash is the one the app knows, not that of the current calibre file. It finds the book
    again when the app gave it a new id, for example after restoring a backup.
    """

    app_book_id: str
    source_hash: str

    def to_data(self) -> dict[str, str]:
        return {"app_book_id": self.app_book_id, "source_hash": self.source_hash}

    @classmethod
    def from_data(cls, data: object) -> "Link | None":
        """Read a stored link; anything else counts as not linked."""
        if not isinstance(data, dict):
            return None
        app_book_id, source_hash = data.get("app_book_id"), data.get("source_hash")
        if not isinstance(app_book_id, str) or not isinstance(source_hash, str):
            return None
        return cls(app_book_id, source_hash)


class HashSink:
    """A writable target that keeps only the SHA-256 of what is written to it."""

    def __init__(self) -> None:
        self._digest = hashlib.sha256()

    def write(self, data: bytes) -> int:
        self._digest.update(data)
        return len(data)

    def hexdigest(self) -> str:
        return self._digest.hexdigest()


class AppLibrary:
    """The books the app can open, by id and by file hash."""

    def __init__(self, books: Iterable[ListedBook]) -> None:
        readable = [book for book in books if book.readable]
        self._links_by_id = {book.id: Link(book.id, book.source_hash) for book in readable}
        self._links_by_hash = {link.source_hash: link for link in self._links_by_id.values()}

    def find(self, link: Link | None, file_hash: Callable[[], str | None]) -> Link | None:
        """Find a calibre book: by its stored link first, so a changed file does not lose it."""
        if link is not None:
            known = self._links_by_id.get(link.app_book_id) or self._links_by_hash.get(
                link.source_hash
            )
            if known is not None:
                return known
        current_hash = file_hash()
        return self._links_by_hash.get(current_hash) if current_hash is not None else None


@dataclass
class SyncResult:
    links: dict[int, Link] = field(default_factory=dict)
    added: set[int] = field(default_factory=set)
    removed: set[int] = field(default_factory=set)
    unreadable: set[int] = field(default_factory=set)


def sync_links(
    app_library: AppLibrary,
    calibre_ids: Iterable[int],
    stored: Mapping[int, Link],
    hash_file: Callable[[int], str | None],
    *,
    is_aborted: Callable[[], bool] = lambda: False,
    on_progress: Callable[[int, int], None] = lambda done, total: None,
) -> SyncResult:
    """Match all calibre books. `hash_file` returns None for a book without an EPUB.

    An aborted run returns the books matched so far.
    """
    result = SyncResult()
    ids = sorted(calibre_ids)
    for done, calibre_id in enumerate(ids, start=1):
        if is_aborted():
            break
        before = stored.get(calibre_id)
        try:
            link = app_library.find(before, lambda book_id=calibre_id: hash_file(book_id))
        except OSError:
            result.unreadable.add(calibre_id)
            link = None
        if link is not None:
            result.links[calibre_id] = link
            if before is None:
                result.added.add(calibre_id)
        elif before is not None:
            result.removed.add(calibre_id)
        on_progress(done, len(ids))
    return result
