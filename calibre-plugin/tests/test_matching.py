import hashlib
from dataclasses import dataclass

from matching import AppLibrary, HashSink, Link, sync_links


@dataclass
class Listed:
    id: str
    source_hash: str
    readable: bool = True


def _sync(books, stored, hashes, **options):
    def hash_file(calibre_id):
        value = hashes[calibre_id]
        if isinstance(value, OSError):
            raise value
        return value

    return sync_links(AppLibrary(books), hashes, stored, hash_file, **options)


def test_matches_an_identical_file() -> None:
    result = _sync([Listed("a", "h1")], {}, {1: "h1", 2: "h2", 3: None})

    assert result.links == {1: Link("a", "h1")}
    assert result.added == {1}
    assert result.removed == set()


def test_keeps_the_link_after_the_file_changed_without_reading_it() -> None:
    unreadable = OSError("must not be read")
    result = _sync([Listed("a", "h1")], {1: Link("a", "h1")}, {1: unreadable})

    assert result.links == {1: Link("a", "h1")}
    assert result.added == result.removed == result.unreadable == set()


def test_finds_a_book_again_that_got_a_new_id() -> None:
    result = _sync([Listed("new", "h1")], {1: Link("old", "h1")}, {1: "changed"})

    assert result.links == {1: Link("new", "h1")}
    assert result.removed == set()


def test_clears_the_link_of_a_deleted_book() -> None:
    result = _sync([], {1: Link("a", "h1")}, {1: "h1"})

    assert result.links == {}
    assert result.removed == {1}


def test_a_failed_import_does_not_count_as_present() -> None:
    result = _sync([Listed("a", "h1", readable=False)], {1: Link("a", "h1")}, {1: "h1", 2: "h1"})

    assert result.links == {}
    assert result.removed == {1}


def test_reports_an_unreadable_file_and_goes_on() -> None:
    result = _sync([Listed("a", "h1")], {}, {1: OSError("gone"), 2: "h1"})

    assert result.unreadable == {1}
    assert result.links == {2: Link("a", "h1")}


def test_stops_when_aborted_and_reports_progress() -> None:
    progress = []
    result = _sync(
        [Listed("a", "h1")],
        {},
        {1: "h1", 2: "h1"},
        is_aborted=lambda: len(progress) == 1,
        on_progress=lambda done, total: progress.append((done, total)),
    )

    assert result.links == {1: Link("a", "h1")}
    assert progress == [(1, 2)]


def test_link_data_round_trip_and_invalid_data() -> None:
    link = Link("a", "h1")

    assert Link.from_data(link.to_data()) == link
    assert Link.from_data(None) is None
    assert Link.from_data({"app_book_id": 3, "source_hash": "h"}) is None


def test_hash_sink_matches_sha256() -> None:
    sink = HashSink()
    sink.write(b"ab")
    sink.write(b"c")

    assert sink.hexdigest() == hashlib.sha256(b"abc").hexdigest()
