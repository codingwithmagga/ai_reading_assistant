import logging
import threading
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.extraction_jobs import process_extraction_job, recover_interrupted_extraction_jobs
from app.models import Book, Chapter, ExtractionCheckpoint, Job, Paragraph
from tests.api_helpers import build_test_epub
from tests.summary_fakes import RecordingSummarizer
from tests.test_extraction_jobs import FakeExtractor as QueueFakeExtractor


def test_background_error_logs_safe_diagnostic_location(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from app.books import run_extraction_job_background

    def fail_with_sensitive_details(session: Session, job_id: str) -> None:
        raise ValueError("private source text and fake-secret")

    monkeypatch.setattr("app.books.SessionLocal", lambda: Session(client.app.state.test_engine))
    monkeypatch.setattr("app.books.process_extraction_job", fail_with_sensitive_details)
    monkeypatch.setattr("app.books.logger.disabled", False)
    with caplog.at_level(logging.ERROR, logger="app.books"):
        run_extraction_job_background("test-job-id")

    assert "test-job-id" in caplog.text
    assert "ValueError" in caplog.text
    assert "test_extraction_jobs_api.py" in caplog.text
    assert "fail_with_sensitive_details" in caplog.text
    assert "private source text" not in caplog.text
    assert "fake-secret" not in caplog.text
    assert caplog.records[-1].exc_info is None


def test_extraction_job_api_starts_once_and_reports_job_status(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    queued_job_ids: list[str] = []
    monkeypatch.setattr(
        "app.books.run_extraction_job_background",
        lambda job_id: queued_job_ids.append(job_id),
    )
    upload_response = client.post(
        "/books",
        files={"file": ("sample.epub", build_test_epub(), "application/epub+zip")},
    )
    book_id = upload_response.json()["id"]

    start_response = client.post(f"/books/{book_id}/extraction-jobs")

    assert start_response.status_code == 202
    job = start_response.json()
    assert job["book_id"] == book_id
    assert job["type"] == "extraction"
    assert job["status"] == "pending"
    assert job["progress"] == 0
    assert job["error"] is None
    assert job["input_tokens"] == 0
    assert job["output_tokens"] == 0
    assert queued_job_ids == [job["id"]]

    duplicate_start = client.post(f"/books/{book_id}/extraction-jobs")
    assert duplicate_start.status_code == 202
    assert duplicate_start.json()["id"] == job["id"]
    assert queued_job_ids == [job["id"], job["id"]]

    lease_expires_at = datetime.now(UTC) + timedelta(minutes=5)
    created_at = datetime.fromisoformat(job["created_at"]).replace(tzinfo=UTC)
    with Session(client.app.state.test_engine) as session:
        extraction_job = session.get(Job, job["id"])
        assert extraction_job is not None
        extraction_job.status = "running"
        extraction_job.lease_expires_at = lease_expires_at
        session.commit()

    running_response = client.get(f"/books/{book_id}/jobs")
    assert running_response.status_code == 200
    running_job = next(entry for entry in running_response.json() if entry["id"] == job["id"])
    assert datetime.fromisoformat(running_job["lease_expires_at"]) == lease_expires_at
    assert datetime.fromisoformat(running_job["created_at"]) == created_at

    active_start = client.post(f"/books/{book_id}/extraction-jobs")
    assert active_start.status_code == 409
    assert active_start.json()["detail"]["code"] == "extraction_job_active"

    with Session(client.app.state.test_engine) as session:
        extraction_job = session.get(Job, job["id"])
        assert extraction_job is not None
        extraction_job.status = "error"
        extraction_job.lease_expires_at = None
        extraction_job.progress = 50
        extraction_job.error_code = "OpenAIError"
        extraction_job.error = "Extraktionsjob fehlgeschlagen (OpenAIError)."
        extraction_job.last_completed_chapter_index = 0
        extraction_job.last_completed_block_index = 1
        extraction_job.input_tokens = 123
        extraction_job.output_tokens = 45
        session.commit()

    jobs_response = client.get(f"/books/{book_id}/jobs")
    assert jobs_response.status_code == 200
    jobs = jobs_response.json()
    assert jobs[0]["id"] == job["id"]
    assert jobs[0]["status"] == "error"
    assert jobs[0]["lease_expires_at"] is None
    assert jobs[0]["progress"] == 50
    assert jobs[0]["last_completed_chapter_index"] == 0
    assert jobs[0]["last_completed_block_index"] == 1
    assert jobs[0]["error_code"] == "OpenAIError"
    assert jobs[0]["error"] == "Extraktionsjob fehlgeschlagen (OpenAIError)."
    assert jobs[0]["input_tokens"] == 123
    assert jobs[0]["output_tokens"] == 45
    assert jobs[1]["type"] == "parsing"

    with Session(client.app.state.test_engine) as session:
        book_record = session.get(Book, book_id)
        assert book_record is not None
        book_record.status = "error"
        session.commit()

    resumed_response = client.post(f"/books/{book_id}/extraction-jobs")
    assert resumed_response.status_code == 202
    assert resumed_response.json()["id"] == job["id"]
    assert resumed_response.json()["status"] == "pending"
    assert resumed_response.json()["progress"] == 50
    assert resumed_response.json()["input_tokens"] == 123
    assert queued_job_ids == [job["id"], job["id"], job["id"]]
    with Session(client.app.state.test_engine) as session:
        book_record = session.get(Book, book_id)
        assert book_record is not None
        assert book_record.status == "parsed"


def test_extraction_job_api_reports_missing_and_unready_books(client: TestClient) -> None:
    assert client.post("/books/missing/extraction-jobs").status_code == 404
    assert client.get("/books/missing/jobs").status_code == 404

    response = client.post(
        "/books",
        files={"file": ("sample.epub", build_test_epub(), "application/epub+zip")},
    )
    book_id = response.json()["id"]
    with Session(client.app.state.test_engine) as session:
        book = session.get(Book, book_id)
        assert book is not None
        book.status = "extracting"
        session.commit()

    start_response = client.post(f"/books/{book_id}/extraction-jobs")
    assert start_response.status_code == 409
    assert start_response.json()["detail"]["code"] == "book_not_ready_for_extraction"


def test_extraction_job_api_accepts_a_chapter_limit(client: TestClient) -> None:
    response = client.post(
        "/books",
        files={"file": ("sample.epub", build_test_epub(), "application/epub+zip")},
    )
    book_id = response.json()["id"]
    chapters = client.get(f"/books/{book_id}/chapters").json()

    start_response = client.post(
        f"/books/{book_id}/extraction-jobs",
        json={"max_chapter_index": chapters[0]["index"]},
    )

    assert start_response.status_code == 202
    assert start_response.json()["max_chapter_index"] == chapters[0]["index"]

    invalid_limit = client.post(
        f"/books/{book_id}/extraction-jobs",
        json={"max_chapter_index": len(chapters) + 10},
    )
    assert invalid_limit.status_code == 409
    assert invalid_limit.json()["detail"]["code"] == "book_not_ready_for_extraction"


def test_extraction_job_api_validates_and_persists_chapter_range(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    response = client.post(
        "/books",
        files={"file": ("sample.epub", build_test_epub(), "application/epub+zip")},
    )
    book_id = response.json()["id"]
    with Session(client.app.state.test_engine) as session:
        chapter = Chapter(
            book_id=book_id, index=1, title="Second", start_position=3, end_position=3
        )
        session.add(chapter)
        session.add(Paragraph(book_id=book_id, chapter=chapter, position=3, text="Sample."))
        session.commit()

    url = f"/books/{book_id}/extraction-jobs"
    assert client.post(url, json={"min_chapter_index": -1}).status_code == 422
    invalid = client.post(url, json={"min_chapter_index": 1, "max_chapter_index": 0})
    assert invalid.status_code == 409
    started = client.post(url, json={"min_chapter_index": 1, "max_chapter_index": 1})
    assert started.status_code == 202
    assert started.json()["min_chapter_index"] == 1
    assert started.json()["max_chapter_index"] == 1
    listed = client.get(f"/books/{book_id}/jobs").json()[0]
    assert (listed["min_chapter_index"], listed["max_chapter_index"]) == (1, 1)


def test_starting_over_extracted_chapters_is_refused(client: TestClient) -> None:
    upload = client.post(
        "/books",
        files={"file": ("sample.epub", build_test_epub(), "application/epub+zip")},
    )
    book_id = upload.json()["id"]
    with Session(client.app.state.test_engine) as session:
        first_index = session.scalar(
            select(func.min(Chapter.index)).where(Chapter.book_id == book_id)
        )
        session.add(
            Chapter(
                book_id=book_id,
                index=first_index + 1,
                title="Second",
                start_position=3,
                end_position=3,
            )
        )
        job = Job(
            book_id=book_id,
            type="extraction",
            status="completed",
            min_chapter_index=first_index,
            max_chapter_index=None,
        )
        job.extraction_checkpoints.append(
            ExtractionCheckpoint(
                chapter_index=first_index + 1,
                block_index=0,
                first_paragraph_position=3,
                paragraph_count=1,
                result_json="{}",
                input_tokens=0,
                output_tokens=0,
            )
        )
        session.add(job)
        session.commit()

    response = client.post(
        f"/books/{book_id}/extraction-jobs", json={"min_chapter_index": first_index + 1}
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "chapters_already_extracted"
    assert "Second" in response.json()["detail"]["message"]


def test_extraction_job_api_recovers_expired_worker_lease(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    queued_job_ids: list[str] = []
    monkeypatch.setattr(
        "app.books.run_extraction_job_background",
        lambda job_id: queued_job_ids.append(job_id),
    )
    upload_response = client.post(
        "/books",
        files={"file": ("sample.epub", build_test_epub(), "application/epub+zip")},
    )
    book_id = upload_response.json()["id"]
    start_response = client.post(f"/books/{book_id}/extraction-jobs")
    job_id = start_response.json()["id"]

    with Session(client.app.state.test_engine) as session:
        job = session.get(Job, job_id)
        book = session.get(Book, book_id)
        assert job is not None
        assert book is not None
        job.status = "running"
        job.progress = 50
        job.last_completed_chapter_index = 0
        job.last_completed_block_index = 0
        job.lease_expires_at = datetime.now(UTC) - timedelta(minutes=5)
        book.status = "extracting"
        session.commit()

    response = client.post(f"/books/{book_id}/extraction-jobs")

    assert response.status_code == 202
    assert response.json()["id"] == job_id
    assert response.json()["status"] == "pending"
    assert response.json()["progress"] == 50
    assert response.json()["last_completed_chapter_index"] == 0
    assert response.json()["last_completed_block_index"] == 0
    assert queued_job_ids == [job_id, job_id]
    with Session(client.app.state.test_engine) as session:
        job = session.get(Job, job_id)
        book = session.get(Book, book_id)
        assert job is not None
        assert book is not None
        assert job.lease_expires_at is None
        assert book.status == "parsed"


def _upload_book(client: TestClient, identifier: str) -> str:
    response = client.post(
        "/books",
        files={
            "file": (
                f"{identifier}.epub",
                build_test_epub(identifier),
                "application/epub+zip",
            )
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _set_job_start_times(client: TestClient, job_ids: list[str]) -> None:
    """Give the jobs a strictly increasing creation time independent of the clock."""
    with Session(client.app.state.test_engine) as session:
        base = datetime(2026, 1, 1, tzinfo=UTC)
        for offset, job_id in enumerate(job_ids):
            job = session.get(Job, job_id)
            assert job is not None
            job.created_at = base + timedelta(minutes=offset)
        session.commit()


def test_queue_runs_pending_jobs_one_at_a_time_in_creation_order(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.books import run_extraction_queue_background

    started: list[str] = []
    running_at_start: list[int] = []

    def run_job(job_id: str) -> None:
        with Session(client.app.state.test_engine) as session:
            running_at_start.append(
                len(
                    session.scalars(
                        select(Job).where(Job.type == "extraction", Job.status == "running")
                    ).all()
                )
            )
            started.append(job_id)
            process_extraction_job(
                session,
                job_id,
                extractor=QueueFakeExtractor(),
                summarizer=RecordingSummarizer(),
            )

    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    job_ids = [
        client.post(f"/books/{_upload_book(client, name)}/extraction-jobs").json()["id"]
        for name in ("first", "second", "third")
    ]
    _set_job_start_times(client, job_ids)
    monkeypatch.setattr("app.books.run_extraction_job_background", run_job)

    run_extraction_queue_background(client.app.state.test_engine)

    assert started == job_ids
    assert running_at_start == [0, 0, 0]
    with Session(client.app.state.test_engine) as session:
        statuses = [session.get(Job, job_id).status for job_id in job_ids]  # type: ignore[union-attr]
    assert statuses == ["completed"] * 3


def test_starting_two_books_together_queues_the_second_job(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    first_book = _upload_book(client, "first")
    second_book = _upload_book(client, "second")
    with Session(client.app.state.test_engine) as session:
        first_job = Job(book_id=first_book, type="extraction", status="running", progress=10)
        first_job.worker_id = "worker"
        first_job.lease_expires_at = datetime.now(UTC) + timedelta(minutes=5)
        session.add(first_job)
        session.commit()

    started = client.post(f"/books/{second_book}/extraction-jobs")

    assert started.status_code == 202
    assert started.json()["status"] == "pending"


def test_queue_waits_while_another_job_holds_a_live_lease(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.books import run_extraction_queue_background

    started: list[str] = []
    monkeypatch.setattr("app.books.run_extraction_job_background", started.append)
    running_book = _upload_book(client, "running")
    waiting_book = _upload_book(client, "waiting")
    with Session(client.app.state.test_engine) as session:
        session.add(
            Job(
                book_id=running_book,
                type="extraction",
                status="running",
                worker_id="worker",
                lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )
        )
        session.add(Job(book_id=waiting_book, type="extraction", status="pending"))
        session.commit()

    run_extraction_queue_background(client.app.state.test_engine)

    assert started == []


def test_queue_picks_up_a_job_added_while_a_runner_is_active(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.books import run_extraction_queue_background

    first_book = _upload_book(client, "first")
    second_book = _upload_book(client, "second")
    started: list[str] = []
    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    first_job_id = client.post(f"/books/{first_book}/extraction-jobs").json()["id"]
    second_job_id: list[str] = []

    def run_job(job_id: str) -> None:
        started.append(job_id)
        with Session(client.app.state.test_engine) as session:
            session.get(Job, job_id).status = "completed"  # type: ignore[union-attr]
            session.commit()
        if job_id == first_job_id:
            # A start request arrives while the runner is busy: its own trigger returns at once.
            second_job_id.append(client.post(f"/books/{second_book}/extraction-jobs").json()["id"])

    monkeypatch.setattr("app.books.run_extraction_job_background", run_job)

    run_extraction_queue_background(client.app.state.test_engine)

    assert started == [first_job_id, second_job_id[0]]


def test_restart_requeues_interrupted_job_and_runs_pending_jobs_in_order(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.books import run_extraction_queue_background

    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    books = [_upload_book(client, name) for name in ("first", "second", "third")]
    job_ids = [client.post(f"/books/{book}/extraction-jobs").json()["id"] for book in books]
    _set_job_start_times(client, job_ids)
    with Session(client.app.state.test_engine) as session:
        interrupted = session.get(Job, job_ids[1])
        assert interrupted is not None
        interrupted.status = "running"
        interrupted.worker_id = "crashed"
        interrupted.lease_expires_at = datetime.now(UTC) - timedelta(minutes=1)
        session.commit()
        recovered = recover_interrupted_extraction_jobs(session)
    assert [job.id for job in recovered] == job_ids

    started: list[str] = []
    monkeypatch.setattr("app.books.run_extraction_job_background", started.append)
    run_extraction_queue_background(client.app.state.test_engine)

    assert started == job_ids


def _extraction_job_ids(client: TestClient, book_id: str) -> list[str]:
    jobs = client.get(f"/books/{book_id}/jobs").json()
    return [job["id"] for job in jobs if job["type"] == "extraction"]


def _complete_job(client: TestClient, book_id: str) -> str:
    with Session(client.app.state.test_engine) as session:
        chapters = list(
            session.scalars(
                select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.index)
            )
        )
        job = Job(
            book_id=book_id,
            type="extraction",
            status="completed",
            progress=100,
            min_chapter_index=0,
            max_chapter_index=None,
        )
        session.add(job)
        session.add(
            ExtractionCheckpoint(
                job=job,
                chapter_index=chapters[0].index,
                block_index=0,
                first_paragraph_position=0,
                paragraph_count=1,
                result_json="{}",
            )
        )
        session.commit()
        return job.id


def test_re_extraction_discards_old_job_and_queues_a_new_one(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    queued: list[str] = []
    monkeypatch.setattr("app.books.run_extraction_job_background", queued.append)
    book_id = _upload_book(client, "again")
    old_job_id = _complete_job(client, book_id)
    assert client.put(f"/books/{book_id}/progress", json={"position": 1}).status_code == 200

    response = client.post(f"/books/{book_id}/re-extraction")

    assert response.status_code == 202
    new_job = response.json()
    assert new_job["id"] != old_job_id
    assert new_job["status"] == "pending"
    assert queued == [new_job["id"]]
    assert _extraction_job_ids(client, book_id) == [new_job["id"]]
    assert client.get(f"/books/{book_id}/progress").json()["current_position"] == 1


def test_re_extraction_is_refused_while_a_job_is_active(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    book_id = _upload_book(client, "busy")
    client.post(f"/books/{book_id}/extraction-jobs")

    response = client.post(f"/books/{book_id}/re-extraction")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "extraction_job_active"
    assert len(_extraction_job_ids(client, book_id)) == 1


def test_re_extraction_rejects_unknown_chapter_and_book(client: TestClient) -> None:
    book_id = _upload_book(client, "range")

    invalid = client.post(f"/books/{book_id}/re-extraction", json={"min_chapter_index": 9})

    assert invalid.status_code == 409
    assert invalid.json()["detail"]["code"] == "book_not_ready_for_extraction"
    assert client.post("/books/missing/re-extraction").status_code == 404


def _start_job(client: TestClient, book_id: str) -> str:
    response = client.post(f"/books/{book_id}/extraction-jobs")
    assert response.status_code == 202
    return response.json()["id"]


def test_pause_resume_and_cancel_a_queued_job_through_the_api(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    queued: list[str] = []
    monkeypatch.setattr("app.books.run_extraction_job_background", queued.append)
    book_id = _upload_book(client, "controls")
    job_id = _start_job(client, book_id)
    base = f"/books/{book_id}/extraction-jobs/{job_id}"

    paused = client.post(f"{base}/pause")

    assert paused.status_code == 200
    assert (paused.json()["status"], paused.json()["paused"]) == ("pending", True)

    queued.clear()
    resumed = client.post(f"{base}/resume")

    assert resumed.status_code == 200
    assert resumed.json()["paused"] is False
    assert queued == [job_id]
    assert client.post(f"{base}/resume").json()["detail"]["code"] == "extraction_job_not_paused"

    assert client.post(f"{base}/cancel", json={"keep_notes": True}).status_code == 204
    assert _extraction_job_ids(client, book_id) == []


def test_paused_jobs_are_not_started_by_the_queue(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.books import run_extraction_queue_background

    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    books = [_upload_book(client, name) for name in ("one", "two")]
    job_ids = [_start_job(client, book) for book in books]
    _set_job_start_times(client, job_ids)
    assert client.post(f"/books/{books[0]}/extraction-jobs/{job_ids[0]}/pause").status_code == 200

    started: list[str] = []
    monkeypatch.setattr("app.books.run_extraction_job_background", started.append)
    run_extraction_queue_background(client.app.state.test_engine)

    assert started == [job_ids[1]]


def test_job_actions_report_unknown_and_unsuitable_jobs(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    book_id = _upload_book(client, "errors")
    other_book = _upload_book(client, "other")
    job_id = _start_job(client, book_id)

    for action, body in (("pause", None), ("resume", None), ("cancel", {"keep_notes": True})):
        response = client.post(f"/books/{other_book}/extraction-jobs/{job_id}/{action}", json=body)
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "job_not_found"
        missing = client.post(f"/books/{book_id}/extraction-jobs/missing/{action}", json=body)
        assert missing.status_code == 404

    assert client.post(f"/books/{book_id}/extraction-jobs/{job_id}/cancel").status_code == 422
    assert (
        client.post(
            f"/books/{book_id}/extraction-jobs/{job_id}/cancel", json={"keep_notes": "yes"}
        ).status_code
        == 422
    )
    with Session(client.app.state.test_engine) as session:
        session.get(Job, job_id).status = "completed"  # type: ignore[union-attr]
        session.commit()
    for action, body in (("pause", None), ("cancel", {"keep_notes": False})):
        response = client.post(f"/books/{book_id}/extraction-jobs/{job_id}/{action}", json=body)
        assert response.status_code == 409
        assert response.json()["detail"]["code"].startswith("extraction_job_not_")


def test_running_job_stops_when_the_cancel_request_is_stored(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    book_id = _upload_book(client, "running")
    job_id = _start_job(client, book_id)
    with Session(client.app.state.test_engine) as session:
        job = session.get(Job, job_id)
        job.status = "running"
        job.worker_id = "worker"
        job.lease_expires_at = datetime.now(UTC) + timedelta(minutes=5)
        session.commit()
    base = f"/books/{book_id}/extraction-jobs/{job_id}"

    assert client.post(f"{base}/pause").json()["stop_request"] == "pause"
    assert client.post(f"{base}/resume").json()["stop_request"] is None
    assert client.post(f"{base}/pause").status_code == 200
    assert client.post(f"{base}/cancel", json={"keep_notes": False}).status_code == 204
    job = client.get(f"/books/{book_id}/jobs").json()[0]
    assert (job["status"], job["stop_request"]) == ("running", "cancel_discard")
    assert client.post(f"{base}/pause").json()["detail"]["code"] == "extraction_job_cancelling"


def test_backup_is_refused_while_a_job_is_paused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    book_id = _upload_book(client, "backup")
    job_id = _start_job(client, book_id)
    assert client.post(f"/books/{book_id}/extraction-jobs/{job_id}/pause").status_code == 200

    response = client.get("/backup")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "backup_jobs_active"


def test_startup_resumes_a_job_whose_live_lease_belongs_to_an_earlier_process(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.main import app

    monkeypatch.setattr("app.books.run_extraction_job_background", lambda job_id: None)
    book_id = _upload_book(client, "restarted")
    job_id = client.post(f"/books/{book_id}/extraction-jobs").json()["id"]
    with Session(client.app.state.test_engine) as session:
        job = session.get(Job, job_id)
        book = session.get(Book, book_id)
        assert job is not None
        assert book is not None
        # The container was recreated while this job ran: the lease is still valid,
        # but the worker that held it is gone.
        job.status = "running"
        job.worker_id = "worker-of-the-previous-process"
        job.lease_expires_at = datetime.now(UTC) + timedelta(minutes=10)
        book.status = "extracting"
        session.commit()

    started: list[str] = []
    job_started = threading.Event()

    def run_job(started_job_id: str) -> None:
        started.append(started_job_id)
        job_started.set()

    monkeypatch.setattr("app.books.run_extraction_job_background", run_job)
    with TestClient(app):
        assert job_started.wait(timeout=5)

    assert started == [job_id]
    with Session(client.app.state.test_engine) as session:
        job = session.get(Job, job_id)
        assert job is not None
        assert (job.status, job.worker_id, job.lease_expires_at) == ("pending", None, None)
