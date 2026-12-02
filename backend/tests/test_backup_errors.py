import json
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Book, Job
from tests.api_helpers import build_test_epub
from tests.test_backup_api import add_fact, restore, upload

BOOK_TITLE = "API Testbuch"
SECRET_EXCERPT = "Geheimer Beleg ... steht nirgends im Buch"


def _detail(response) -> dict:
    return response.json()["detail"]


def test_export_names_the_book_and_reports_notes_that_do_not_match_the_text(
    client: TestClient, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Alembic's logging setup disables existing loggers during the client fixture.
    monkeypatch.setattr("app.backup.logger.disabled", False)
    book_id = upload(client)
    add_fact(client, book_id, position=2, excerpt=SECRET_EXCERPT)

    with caplog.at_level(logging.DEBUG):
        response = client.get("/backup")

    assert response.status_code == 409
    detail = _detail(response)
    assert detail["code"] == "backup_notes_mismatch"
    assert (detail["book_id"], detail["book_title"]) == (book_id, BOOK_TITLE)
    for text in (SECRET_EXCERPT, "Geheimer Beleg", "Wirtin", "Marta"):
        assert text not in response.text
        assert text not in caplog.text
    assert book_id in caplog.text
    assert "backup_notes_mismatch" in caplog.text


def test_export_reports_a_reading_position_outside_the_text(client: TestClient) -> None:
    book_id = upload(client)
    with Session(client.app.state.test_engine) as session:
        session.get(Book, book_id).current_position = 999
        session.commit()

    response = client.get("/backup")

    assert response.status_code == 409
    assert _detail(response)["code"] == "backup_progress_invalid"
    assert _detail(response)["book_id"] == book_id


def test_export_reports_inconsistent_extraction_jobs(client: TestClient) -> None:
    book_id = upload(client)
    with Session(client.app.state.test_engine) as session:
        session.add(Job(book_id=book_id, type="extraction", status="completed", progress=100))
        session.commit()

    response = client.get("/backup")

    assert response.status_code == 409
    assert _detail(response)["code"] == "backup_job_inconsistent"
    assert _detail(response)["book_id"] == book_id


def _skipped(response) -> dict:
    return json.loads(response.headers["X-Backup-Skipped-Books"])


def test_export_skips_a_book_without_processed_text_and_names_it(client: TestClient) -> None:
    good_id = upload(client)
    failed = client.post(
        "/books", files={"file": ("bad.epub", b"invalid epub", "application/epub+zip")}
    )
    bad_id = failed.json()["detail"]["book_id"]
    with Session(client.app.state.test_engine) as session:
        session.get(Book, bad_id).current_position = 0
        session.commit()

    response = client.get("/backup")

    assert response.status_code == 200
    assert [book["source_hash"] for book in response.json()["books"]] != []
    skipped = _skipped(response)
    assert skipped["count"] == 1
    assert [(b["book_id"], b["code"]) for b in skipped["books"]] == [
        (bad_id, "backup_unrestorable_book")
    ]
    assert good_id not in response.headers["X-Backup-Skipped-Books"]


def test_export_with_mixed_books_keeps_the_consistent_ones_and_reports_the_rest(
    client: TestClient, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.backup.logger.disabled", False)
    good_id = upload(client)
    bad_id = upload(client, build_test_epub("other-book"))
    add_fact(client, bad_id, position=2, excerpt=SECRET_EXCERPT)
    with Session(client.app.state.test_engine) as session:
        session.get(Book, bad_id).title = "Schönes Buch – Ärger"
        session.commit()

    with caplog.at_level(logging.DEBUG):
        response = client.get("/backup")

    assert response.status_code == 200
    backup = response.json()
    with Session(client.app.state.test_engine) as session:
        hashes = {session.get(Book, book_id).source_hash for book_id in (good_id, bad_id)}
        good_hash = session.get(Book, good_id).source_hash
    assert hashes and [book["source_hash"] for book in backup["books"]] == [good_hash]
    assert SECRET_EXCERPT not in response.text
    skipped = _skipped(response)
    assert skipped == {
        "count": 1,
        "books": [
            {
                "book_id": bad_id,
                "book_title": "Schönes Buch – Ärger",
                "code": "backup_notes_mismatch",
            }
        ],
    }
    response.headers["X-Backup-Skipped-Books"].encode("ascii")
    for text in (SECRET_EXCERPT, "Geheimer Beleg"):
        assert text not in response.headers["X-Backup-Skipped-Books"]
        assert text not in caplog.text
    assert bad_id in caplog.text

    # The file stays a normal backup: restore accepts it unchanged.
    assert restore(client, backup).status_code == 200


def test_consistent_library_has_no_skipped_books_header(client: TestClient) -> None:
    upload(client)

    response = client.get("/backup")

    assert response.status_code == 200
    assert "X-Backup-Skipped-Books" not in response.headers


def test_export_fails_when_no_book_can_be_backed_up(client: TestClient) -> None:
    first = upload(client)
    second = upload(client, build_test_epub("other-book"))
    add_fact(client, first, position=2, excerpt=SECRET_EXCERPT)
    add_fact(client, second, position=2, excerpt=SECRET_EXCERPT)

    response = client.get("/backup")

    assert response.status_code == 409
    assert _detail(response)["code"] == "backup_notes_mismatch"
    assert _detail(response)["book_id"] in {first, second}
    assert "X-Backup-Skipped-Books" not in response.headers


def test_skipped_books_header_is_bounded_but_counts_every_book(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    good_id = upload(client)
    with Session(client.app.state.test_engine) as session:
        for index in range(25):
            session.add(
                Book(
                    title="T" * 300,
                    source_hash=f"{index:064x}",
                    status="parsed",
                    current_position=0,
                )
            )
        session.commit()

    response = client.get("/backup")

    assert response.status_code == 200
    skipped = _skipped(response)
    assert skipped["count"] == 25
    assert len(skipped["books"]) == 20
    assert all(len(book["book_title"]) == 100 for book in skipped["books"])
    assert len(response.headers["X-Backup-Skipped-Books"]) < 6000
    assert good_id not in response.headers["X-Backup-Skipped-Books"]


def test_restore_reports_a_layout_mismatch_with_the_book(client: TestClient) -> None:
    book_id = upload(client)
    backup = client.get("/backup").json()
    backup["books"][0]["chapters"][0]["positions"].pop()

    response = restore(client, backup)

    assert response.status_code == 409
    detail = _detail(response)
    assert detail["code"] == "backup_layout_mismatch"
    assert (detail["book_id"], detail["book_title"]) == (book_id, BOOK_TITLE)


@pytest.mark.parametrize(
    ("mutation", "code"),
    [
        ("excerpt", "backup_notes_mismatch"),
        ("progress", "backup_progress_invalid"),
        ("checkpoint", "backup_job_inconsistent"),
    ],
)
def test_restore_reports_the_kind_of_problem_in_the_backup(
    client: TestClient, mutation: str, code: str
) -> None:
    book_id = upload(client)
    add_fact(client, book_id, position=2, excerpt="Marta, die Wirtin")
    with Session(client.app.state.test_engine) as session:
        session.add(Job(book_id=book_id, type="parsing", status="completed", progress=100))
        session.commit()
    backup = client.get("/backup").json()
    item = backup["books"][0]
    if mutation == "excerpt":
        item["facts"][0]["source_excerpt"] = "nicht im Buch"
    elif mutation == "progress":
        item["current_position"] = 999
    else:
        item["jobs"][0]["last_completed_chapter_index"] = 0

    response = restore(client, backup)

    assert response.status_code == 422
    detail = _detail(response)
    assert detail["code"] == code
    assert (detail["book_id"], detail["book_title"]) == (book_id, BOOK_TITLE)
    assert "nicht im Buch" not in response.text
