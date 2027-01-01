"""The work that runs in a background thread: network requests and reading EPUB files.

calibre passes `abort`, `log`, and `notifications` to every job function.
"""

from dataclasses import dataclass

from calibre_plugins.lesebegleiter import library
from calibre_plugins.lesebegleiter.api_client import (
    AppBook,
    LesebegleiterError,
    list_books,
    upload_book,
)
from calibre_plugins.lesebegleiter.matching import AppLibrary, Link, sync_links


@dataclass
class FindResult:
    link: Link | None
    was_linked: bool
    has_epub: bool


def find_book(base_url, api, calibre_id, **_job):
    """Look for one calibre book in the app."""
    before = library.read_links(api, (calibre_id,)).get(calibre_id)
    app_library = AppLibrary(list_books(base_url))
    try:
        link = app_library.find(before, lambda: library.hash_epub(api, calibre_id))
    except OSError as error:
        raise _unreadable_file(error) from error
    return FindResult(link, before is not None, bool(api.has_format(calibre_id, "EPUB")))


def upload(base_url, api, calibre_id, title, kind, subject, **_job) -> AppBook:
    try:
        content = api.format(calibre_id, "EPUB")
    except OSError as error:
        raise _unreadable_file(error) from error
    if content is None:
        raise LesebegleiterError("Die EPUB-Datei des Buches ist nicht mehr da.")
    return upload_book(base_url, f"{title}.epub", content, kind, subject)


def sync(base_url, api, *, abort, notifications, **_job):
    """Match all books of the calibre library with those of the app."""
    app_library = AppLibrary(list_books(base_url))
    return sync_links(
        app_library,
        api.all_book_ids(),
        library.read_links(api),
        lambda calibre_id: library.hash_epub(api, calibre_id),
        is_aborted=abort.is_set,
        on_progress=lambda done, total: notifications.put(
            (done / total, f"{done} von {total} Büchern geprüft")
        ),
    )


def _unreadable_file(error):
    return LesebegleiterError(f"Die EPUB-Datei des Buches lässt sich nicht lesen: {error}")
