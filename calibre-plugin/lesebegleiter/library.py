"""Everything the plugin stores in or reads from the calibre library.

The links live in calibre's per-book plugin data, so they move with the library and disappear
with a book. The column only displays them.
"""

from calibre_plugins.lesebegleiter.matching import HashSink, Link

DATA_NAME = "lesebegleiter_link"
PREFS_NAMESPACE = "LesebegleiterPlugin"
COLUMN_LABEL = "lesebegleiter"
COLUMN = f"#{COLUMN_LABEL}"
COLUMN_HEADING = "Lesebegleiter"


def read_links(api, calibre_ids=()):
    """The stored links by calibre id; without ids those of all books."""
    stored = api.get_custom_book_data(DATA_NAME, calibre_ids)
    links = {calibre_id: Link.from_data(data) for calibre_id, data in stored.items()}
    return {calibre_id: link for calibre_id, link in links.items() if link is not None}


def update_links(api, links, removed=()):
    # Books can have been deleted in calibre while a job was running.
    existing = api.all_book_ids()
    data = {key: link.to_data() for key, link in links.items() if key in existing}
    if data:
        api.add_custom_book_data(DATA_NAME, data)
    if removed:  # Without ids calibre would delete the data of all books.
        api.delete_custom_book_data(DATA_NAME, tuple(removed))


def hash_epub(api, calibre_id):
    """SHA-256 of the EPUB, or None for a book without one. Raises OSError if unreadable."""
    if not api.has_format(calibre_id, "EPUB"):
        return None
    sink = HashSink()
    if api.copy_format_to(calibre_id, "EPUB", sink) is False:
        raise FileNotFoundError(f"EPUB of calibre book {calibre_id}")
    return sink.hexdigest()


def column_metadata(db):
    return db.field_metadata.custom_field_metadata().get(COLUMN)


def column_usable(db):
    """Whether the column exists as the plugin creates it, not as a column of another type."""
    metadata = column_metadata(db)
    return metadata is not None and metadata["datatype"] == "bool"


def create_column(db):
    """Create the yes/no column. calibre shows it only after a restart."""
    db.create_custom_column(COLUMN_LABEL, COLUMN_HEADING, "bool", False)


def refresh_column(db):
    """Make the column show the stored links and return the ids of the changed books."""
    if not column_usable(db):
        return set()
    api = db.new_api
    linked = set(read_links(api))
    shown = api.all_field_for(COLUMN, api.all_book_ids())
    changes = {
        calibre_id: True if calibre_id in linked else None
        for calibre_id, value in shown.items()
        if bool(value) != (calibre_id in linked)
    }
    if changes:
        api.set_field(COLUMN, changes)
    return set(changes)


def column_declined(db):
    return bool(db.prefs.get_namespaced(PREFS_NAMESPACE, "column_declined", False))


def set_column_declined(db, declined):
    db.prefs.set_namespaced(PREFS_NAMESPACE, "column_declined", declined)
