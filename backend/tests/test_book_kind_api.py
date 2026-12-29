import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Book, Chapter, Entity, ExtractionCheckpoint, Job
from tests.api_helpers import build_test_epub
from tests.test_backup_api import restore

NONFICTION = {"kind": "nonfiction", "subject": "programming"}


def upload(client: TestClient, identifier: str = "kind", data: dict[str, str] | None = None):
    return client.post(
        "/books",
        files={"file": (f"{identifier}.epub", build_test_epub(identifier), "application/epub+zip")},
        data=data or {},
    )


def uploaded_id(client: TestClient, identifier: str, data: dict[str, str] | None = None) -> str:
    response = upload(client, identifier, data)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def add_job(client: TestClient, book_id: str, *, status: str, checkpoint: bool = False) -> None:
    with Session(client.app.state.test_engine) as session:
        job = Job(book_id=book_id, type="extraction", status=status, min_chapter_index=0)
        session.add(job)
        if checkpoint:
            chapter = session.scalar(select(Chapter).where(Chapter.book_id == book_id))
            assert chapter is not None
            session.add(
                ExtractionCheckpoint(
                    job=job,
                    chapter_index=chapter.index,
                    block_index=0,
                    first_paragraph_position=0,
                    paragraph_count=1,
                    result_json="{}",
                )
            )
        session.commit()


def put_in_series(client: TestClient, book_id: str, series_id: str, volume: int):
    return client.put(f"/books/{book_id}/series", json={"series_id": series_id, "volume": volume})


def create_series(client: TestClient) -> str:
    return client.post("/series", json={"name": "Die Reihe"}).json()["id"]


def error_code(response) -> str:
    return response.json()["detail"]["code"]


def test_upload_without_kind_is_fiction(client: TestClient) -> None:
    response = upload(client)

    assert response.status_code == 201
    assert response.json()["kind"] == "fiction"
    assert response.json()["subject"] is None


def test_upload_nonfiction_with_subject_is_listed_and_fetched(client: TestClient) -> None:
    response = upload(client, data=NONFICTION)

    assert response.status_code == 201
    book_id = response.json()["id"]
    assert response.json()["kind"] == "nonfiction"
    assert response.json()["subject"] == "programming"
    assert client.get(f"/books/{book_id}").json()["subject"] == "programming"
    listed = client.get("/books").json()[0]
    assert (listed["kind"], listed["subject"]) == ("nonfiction", "programming")


@pytest.mark.parametrize(
    "data",
    [
        {"kind": "nonfiction"},
        {"kind": "fiction", "subject": "finance"},
        {"subject": "finance"},
        {"kind": "poetry"},
        {"kind": "nonfiction", "subject": "cooking"},
    ],
)
def test_upload_with_invalid_kind_or_subject_is_refused(
    client: TestClient, data: dict[str, str]
) -> None:
    response = upload(client, data=data)

    assert response.status_code == 422
    assert error_code(response) == "invalid_book_kind"
    assert client.get("/books").json() == []


def test_reused_upload_keeps_the_values_of_the_existing_book(client: TestClient) -> None:
    first = upload(client, "same", NONFICTION)
    second = upload(client, "same", {"kind": "fiction"})

    assert second.status_code == 200
    assert second.json()["reused"] is True
    # An upload never changes a stored book; PATCH or re-extraction does.
    assert second.json()["id"] == first.json()["id"]
    assert (second.json()["kind"], second.json()["subject"]) == ("nonfiction", "programming")


def test_patch_changes_kind_and_subject(client: TestClient) -> None:
    book_id = uploaded_id(client, "patch")

    response = client.patch(f"/books/{book_id}", json={"kind": "nonfiction", "subject": "finance"})

    assert response.status_code == 200
    assert (response.json()["kind"], response.json()["subject"]) == ("nonfiction", "finance")
    back = client.patch(f"/books/{book_id}", json={"kind": "fiction", "subject": None})
    assert (back.json()["kind"], back.json()["subject"]) == ("fiction", None)
    assert client.get(f"/books/{book_id}").json()["kind"] == "fiction"


def test_patch_of_an_unknown_book_is_404(client: TestClient) -> None:
    response = client.patch("/books/missing", json=NONFICTION)

    assert response.status_code == 404
    assert error_code(response) == "book_not_found"


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "nonfiction", "subject": None},
        {"kind": "nonfiction"},
        {"kind": "fiction", "subject": "finance"},
        {"kind": "poetry", "subject": None},
        {"kind": "nonfiction", "subject": "cooking"},
        {"subject": "finance"},
    ],
)
def test_patch_with_invalid_kind_or_subject_is_422(
    client: TestClient, body: dict[str, str | None]
) -> None:
    book_id = uploaded_id(client, "invalid")

    response = client.patch(f"/books/{book_id}", json=body)

    assert response.status_code == 422
    assert client.get(f"/books/{book_id}").json()["kind"] == "fiction"


def test_patch_with_an_invalid_combination_has_a_stable_code(client: TestClient) -> None:
    book_id = uploaded_id(client, "code")

    response = client.patch(f"/books/{book_id}", json={"kind": "nonfiction", "subject": None})

    assert error_code(response) == "invalid_book_kind"


@pytest.mark.parametrize("status", ["pending", "running"])
def test_patch_is_refused_while_an_extraction_job_is_active(
    client: TestClient, status: str
) -> None:
    book_id = uploaded_id(client, "active")
    add_job(client, book_id, status=status)

    response = client.patch(f"/books/{book_id}", json=NONFICTION)

    assert response.status_code == 409
    assert error_code(response) == "extraction_job_active"


def test_patch_is_refused_while_an_extraction_job_is_paused(client: TestClient) -> None:
    book_id = uploaded_id(client, "paused")
    with Session(client.app.state.test_engine) as session:
        session.add(
            Job(
                book_id=book_id,
                type="extraction",
                status="pending",
                min_chapter_index=0,
                paused=True,
            )
        )
        session.commit()

    response = client.patch(f"/books/{book_id}", json=NONFICTION)

    assert response.status_code == 409
    assert error_code(response) == "extraction_job_active"


@pytest.mark.parametrize("notes", ["entity", "checkpoint"])
def test_patch_is_refused_for_a_book_with_extraction_results(
    client: TestClient, notes: str
) -> None:
    book_id = uploaded_id(client, "notes")
    if notes == "entity":
        with Session(client.app.state.test_engine) as session:
            session.add(
                Entity(book_id=book_id, type="person", canonical_name="A", first_position=0)
            )
            session.commit()
    else:
        add_job(client, book_id, status="completed", checkpoint=True)

    response = client.patch(f"/books/{book_id}", json=NONFICTION)

    assert response.status_code == 409
    assert error_code(response) == "book_has_notes"
    assert client.get(f"/books/{book_id}").json()["kind"] == "fiction"


def test_patch_is_refused_when_another_volume_has_a_different_kind(client: TestClient) -> None:
    series_id = create_series(client)
    first = uploaded_id(client, "vol-1")
    second = uploaded_id(client, "vol-2")
    assert put_in_series(client, first, series_id, 1).status_code == 200
    assert put_in_series(client, second, series_id, 2).status_code == 200

    response = client.patch(f"/books/{second}", json=NONFICTION)

    assert response.status_code == 409
    assert error_code(response) == "series_kind_mismatch"


def test_patch_of_the_only_volume_of_a_series_is_allowed(client: TestClient) -> None:
    series_id = create_series(client)
    book_id = uploaded_id(client, "alone")
    assert put_in_series(client, book_id, series_id, 1).status_code == 200

    assert client.patch(f"/books/{book_id}", json=NONFICTION).status_code == 200


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    jobs: list[str] = []
    monkeypatch.setattr("app.books.run_extraction_job_background", jobs.append)
    return jobs


def test_re_extraction_applies_the_new_kind_for_the_whole_book(
    client: TestClient, queued: list[str]
) -> None:
    book_id = uploaded_id(client, "reextract", NONFICTION)
    add_job(client, book_id, status="completed", checkpoint=True)

    response = client.post(f"/books/{book_id}/re-extraction", json={"kind": "fiction"})

    assert response.status_code == 202
    assert queued == [response.json()["id"]]
    book = client.get(f"/books/{book_id}").json()
    assert (book["kind"], book["subject"]) == ("fiction", None)


def test_re_extraction_leaves_no_checkpoint_of_the_old_kind(
    client: TestClient, queued: list[str]
) -> None:
    """A book's checkpoints always belong to its current kind: a kind changes only for a book
    without notes and jobs, or together with a re-extraction that discards everything."""
    book_id = uploaded_id(client, "invariant", NONFICTION)
    add_job(client, book_id, status="completed", checkpoint=True)
    with Session(client.app.state.test_engine) as session:
        old_job_ids = set(session.scalars(select(Job.id).where(Job.book_id == book_id)))

    response = client.post(f"/books/{book_id}/re-extraction", json={"kind": "fiction"})

    assert response.status_code == 202
    with Session(client.app.state.test_engine) as session:
        surviving = set(session.scalars(select(ExtractionCheckpoint.job_id)))
        assert surviving.isdisjoint(old_job_ids)
        assert session.scalars(select(Entity).where(Entity.book_id == book_id)).first() is None


def test_re_extraction_without_kind_keeps_the_kind(client: TestClient, queued: list[str]) -> None:
    book_id = uploaded_id(client, "keep")

    assert client.post(f"/books/{book_id}/re-extraction").status_code == 202

    book = client.get(f"/books/{book_id}").json()
    assert (book["kind"], book["subject"]) == ("fiction", None)


@pytest.mark.parametrize("range_", [{"max_chapter_index": 0}, {"min_chapter_index": 1}])
def test_re_extraction_with_kind_must_cover_the_whole_book(
    client: TestClient, queued: list[str], range_: dict[str, int]
) -> None:
    book_id = uploaded_id(client, "partial")

    response = client.post(f"/books/{book_id}/re-extraction", json={**NONFICTION, **range_})

    assert response.status_code == 422
    assert error_code(response) == "kind_change_needs_whole_book"
    assert client.get(f"/books/{book_id}").json()["kind"] == "fiction"
    assert queued == []


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "nonfiction"},
        {"kind": "fiction", "subject": "finance"},
        {"subject": "finance"},
    ],
)
def test_re_extraction_refuses_an_invalid_kind_combination(
    client: TestClient, queued: list[str], body: dict[str, str]
) -> None:
    book_id = uploaded_id(client, "bad-combination")

    response = client.post(f"/books/{book_id}/re-extraction", json=body)

    assert response.status_code == 422
    assert error_code(response) == "invalid_book_kind"
    assert queued == []


def test_re_extraction_refuses_a_kind_other_volumes_do_not_share(
    client: TestClient, queued: list[str]
) -> None:
    series_id = create_series(client)
    first = uploaded_id(client, "vol-1")
    second = uploaded_id(client, "vol-2")
    put_in_series(client, first, series_id, 1)
    put_in_series(client, second, series_id, 2)

    response = client.post(f"/books/{second}/re-extraction", json=NONFICTION)

    assert response.status_code == 409
    assert error_code(response) == "series_kind_mismatch"
    assert client.get(f"/books/{second}").json()["kind"] == "fiction"


def test_re_extraction_keeps_the_old_kind_while_a_job_is_active(
    client: TestClient, queued: list[str]
) -> None:
    book_id = uploaded_id(client, "active-reextract", NONFICTION)
    add_job(client, book_id, status="pending")

    response = client.post(f"/books/{book_id}/re-extraction", json={"kind": "fiction"})

    assert response.status_code == 409
    assert error_code(response) == "extraction_job_active"
    assert client.get(f"/books/{book_id}").json()["kind"] == "nonfiction"


def test_adding_a_book_to_a_series_of_another_kind_is_refused(client: TestClient) -> None:
    series_id = create_series(client)
    novel = uploaded_id(client, "novel")
    manual = uploaded_id(client, "manual", NONFICTION)
    assert put_in_series(client, novel, series_id, 1).status_code == 200

    refused = put_in_series(client, manual, series_id, 2)

    assert refused.status_code == 409
    assert error_code(refused) == "series_kind_mismatch"
    other_nonfiction = uploaded_id(client, "manual-2", {"kind": "nonfiction", "subject": "finance"})
    assert put_in_series(client, other_nonfiction, series_id, 2).status_code == 409


def test_nonfiction_volumes_of_different_subjects_can_share_a_series(client: TestClient) -> None:
    series_id = create_series(client)
    first = uploaded_id(client, "course-1", NONFICTION)
    second = uploaded_id(client, "course-2", {"kind": "nonfiction", "subject": "finance"})

    assert put_in_series(client, first, series_id, 1).status_code == 200
    assert put_in_series(client, second, series_id, 2).status_code == 200


def test_changing_the_volume_of_a_book_in_a_series_is_not_a_kind_conflict(
    client: TestClient,
) -> None:
    series_id = create_series(client)
    book_id = uploaded_id(client, "move")
    assert put_in_series(client, book_id, series_id, 1).status_code == 200

    assert put_in_series(client, book_id, series_id, 2).status_code == 200


def test_backup_roundtrip_keeps_kind_and_subject(client: TestClient) -> None:
    book_id = uploaded_id(client, "backup", NONFICTION)
    backup = client.get("/backup").json()
    assert backup["books"][0]["kind"] == "nonfiction"
    assert backup["books"][0]["subject"] == "programming"
    with Session(client.app.state.test_engine) as session:
        book = session.get(Book, book_id)
        assert book is not None
        book.kind, book.subject = "fiction", None
        session.commit()

    result = restore(client, backup)

    assert result.status_code == 200, result.text
    restored = client.get(f"/books/{book_id}").json()
    assert (restored["kind"], restored["subject"]) == ("nonfiction", "programming")


def test_backup_without_kind_and_subject_restores_a_fiction_book(client: TestClient) -> None:
    book_id = uploaded_id(client, "old-backup", NONFICTION)
    backup = client.get("/backup").json()
    for book in backup["books"]:
        del book["kind"]
        del book["subject"]

    result = restore(client, backup)

    assert result.status_code == 200, result.text
    restored = client.get(f"/books/{book_id}").json()
    assert (restored["kind"], restored["subject"]) == ("fiction", None)


@pytest.mark.parametrize(
    "fields",
    [
        {"kind": "nonfiction", "subject": None},
        {"kind": "fiction", "subject": "finance"},
        {"kind": "poetry", "subject": None},
        {"kind": "nonfiction", "subject": "cooking"},
        {"subject": "finance"},
    ],
)
def test_backup_with_an_invalid_kind_or_subject_is_rejected(
    client: TestClient, fields: dict[str, str | None]
) -> None:
    uploaded_id(client, "bad-backup")
    backup = client.get("/backup").json()
    backup["books"][0].update(fields)

    result = restore(client, backup)

    assert result.status_code == 422
    assert result.json()["detail"]["code"] == "invalid_backup"


def test_backup_with_a_series_of_mixed_kinds_is_rejected(client: TestClient) -> None:
    series_id = create_series(client)
    first = uploaded_id(client, "mixed-1")
    second = uploaded_id(client, "mixed-2")
    put_in_series(client, first, series_id, 1)
    put_in_series(client, second, series_id, 2)
    backup = client.get("/backup").json()
    backup["books"][1].update(NONFICTION)

    result = restore(client, backup)

    assert result.status_code == 422
    assert result.json()["detail"]["code"] == "invalid_backup"


def test_backup_json_is_valid_json_with_the_new_fields(client: TestClient) -> None:
    uploaded_id(client, "fields")

    book = json.loads(client.get("/backup").content)["books"][0]

    assert (book["kind"], book["subject"]) == ("fiction", None)


def test_restore_refuses_a_series_whose_other_volumes_have_another_kind(
    client: TestClient,
) -> None:
    series_id = create_series(client)
    manual = uploaded_id(client, "restored", NONFICTION)
    novel = uploaded_id(client, "outside")
    backup = client.get("/backup").json()
    backup["books"] = [item for item in backup["books"] if item["kind"] == "nonfiction"]
    backup["series"] = [{"name": "Die Reihe"}]
    backup["books"][0].update(series_name="Die Reihe", series_volume=1)
    assert put_in_series(client, novel, series_id, 2).status_code == 200

    result = restore(client, backup)

    assert result.status_code == 409
    assert result.json()["detail"]["code"] == "backup_series_kind_mismatch"
    assert client.get(f"/books/{manual}").json()["series_id"] is None
