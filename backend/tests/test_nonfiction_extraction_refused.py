"""Non-fiction books of a subject without an extraction prompt: every way to start or resume
extraction work for them is refused, and so is a worker that meets such a book anyway.

Every current subject has a prompt, so these tests take the section of finance away."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.extraction_jobs import process_extraction_job
from app.extraction_prompt import _PROFILES, UnsupportedBookKindError
from app.models import Book, Chapter, Job, Paragraph
from app.schemas import BookKind, BookSubject
from tests.summary_fakes import RecordingSummarizer
from tests.test_book_kind_api import NONFICTION as PROGRAMMING
from tests.test_book_kind_api import add_job, error_code, uploaded_id
from tests.test_extraction_jobs import FakeExtractor

FINANCE = {"kind": "nonfiction", "subject": "finance"}
NOT_SUPPORTED = "book_kind_not_supported"


@pytest.fixture(autouse=True)
def finance_without_a_section(monkeypatch: pytest.MonkeyPatch) -> None:
    profile = _PROFILES[BookKind.NONFICTION]
    monkeypatch.setitem(
        _PROFILES,
        BookKind.NONFICTION,
        replace(profile, subjects=profile.subjects - {BookSubject.FINANCE}),
    )


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    jobs: list[str] = []
    monkeypatch.setattr("app.books.run_extraction_job_background", jobs.append)
    return jobs


def _first_job(client: TestClient, book_id: str) -> Job:
    with Session(client.app.state.test_engine) as session:
        job = session.scalar(select(Job).where(Job.book_id == book_id, Job.type == "extraction"))
        assert job is not None
        return job


def _extraction_jobs(client: TestClient, book_id: str) -> list[dict]:
    jobs = client.get(f"/books/{book_id}/jobs").json()
    return [job for job in jobs if job["type"] == "extraction"]


def test_starting_an_extraction_is_refused(client: TestClient, queued: list[str]) -> None:
    book_id = uploaded_id(client, "start", FINANCE)

    response = client.post(f"/books/{book_id}/extraction-jobs")

    assert response.status_code == 409
    assert error_code(response) == NOT_SUPPORTED
    assert "Fachgebiet" in response.json()["detail"]["message"]
    assert _extraction_jobs(client, book_id) == []
    assert queued == []


def test_a_programming_book_can_be_extracted(client: TestClient, queued: list[str]) -> None:
    book_id = uploaded_id(client, "programming", PROGRAMMING)

    response = client.post(f"/books/{book_id}/extraction-jobs")

    assert response.status_code == 202, response.text
    assert len(_extraction_jobs(client, book_id)) == 1


def test_re_extraction_is_refused_and_keeps_the_notes(
    client: TestClient, queued: list[str]
) -> None:
    book_id = uploaded_id(client, "re", FINANCE)
    add_job(client, book_id, status="completed", checkpoint=True)

    response = client.post(f"/books/{book_id}/re-extraction")

    assert response.status_code == 409
    assert error_code(response) == NOT_SUPPORTED
    assert len(_extraction_jobs(client, book_id)) == 1
    assert queued == []


def test_re_extraction_into_an_unsupported_subject_is_refused_and_changes_nothing(
    client: TestClient, queued: list[str]
) -> None:
    book_id = uploaded_id(client, "into")
    add_job(client, book_id, status="completed", checkpoint=True)

    response = client.post(f"/books/{book_id}/re-extraction", json=FINANCE)

    assert response.status_code == 409
    assert error_code(response) == NOT_SUPPORTED
    assert client.get(f"/books/{book_id}").json()["kind"] == "fiction"
    assert len(_extraction_jobs(client, book_id)) == 1
    assert queued == []


def test_retrying_skipped_blocks_is_refused(client: TestClient, queued: list[str]) -> None:
    book_id = uploaded_id(client, "retry", FINANCE)
    add_job(client, book_id, status="completed")
    job = _first_job(client, book_id)
    with Session(client.app.state.test_engine) as session:
        session.get(Job, job.id).skipped_blocks = 1
        session.commit()

    response = client.post(f"/books/{book_id}/extraction-jobs/{job.id}/retry-skipped")

    assert response.status_code == 409
    assert error_code(response) == NOT_SUPPORTED
    assert queued == []


def test_resuming_a_paused_job_is_refused(client: TestClient, queued: list[str]) -> None:
    book_id = uploaded_id(client, "resume", FINANCE)
    add_job(client, book_id, status="pending")
    job = _first_job(client, book_id)
    with Session(client.app.state.test_engine) as session:
        session.get(Job, job.id).paused = True
        session.commit()

    response = client.post(f"/books/{book_id}/extraction-jobs/{job.id}/resume")

    assert response.status_code == 409
    assert error_code(response) == NOT_SUPPORTED
    assert queued == []
    assert _first_job(client, book_id).paused is True


def test_worker_fails_a_job_of_an_unsupported_subject_with_a_safe_error(session: Session) -> None:
    book = Book(
        title="Sachbuch",
        source_hash="d" * 64,
        status="parsed",
        kind="nonfiction",
        subject="finance",
    )
    chapter = Chapter(book=book, index=0, start_position=0, end_position=0, title="Eins")
    book.paragraphs.append(Paragraph(chapter=chapter, position=0, text="Eine Funktion."))
    job = Job(book=book, type="extraction", status="pending", min_chapter_index=0)
    session.add_all([book, job])
    session.commit()
    extractor = FakeExtractor()

    with pytest.raises(UnsupportedBookKindError):
        process_extraction_job(
            session,
            job.id,
            extractor=extractor,
            settings=Settings(_env_file=None),
            summarizer=RecordingSummarizer(),
        )

    session.refresh(job)
    session.refresh(book)
    assert extractor.calls == []
    assert job.status == "error"
    assert job.error_code == "UnsupportedBookKindError"
    assert job.error == "Notizen für dieses Fachgebiet sind noch nicht verfügbar."
    assert book.status == "parsed"
