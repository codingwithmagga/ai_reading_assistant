"""Which chapters of a book are extracted, counted in paragraphs."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import ExtractionCheckpoint, Job
from tests.api_helpers import create_lookup_book


def _add_job(
    client: TestClient,
    book_id: str,
    blocks: list[tuple[int, int, int, int]],
    *,
    status: str = "completed",
    skipped_positions: frozenset[int] = frozenset(),
) -> None:
    """Each block is (chapter index, block index, first position, paragraph count)."""
    with Session(client.app.state.test_engine) as session:
        job = Job(book_id=book_id, type="extraction", status=status, progress=0)
        job.extraction_checkpoints = [
            ExtractionCheckpoint(
                chapter_index=chapter_index,
                block_index=block_index,
                first_paragraph_position=first,
                paragraph_count=count,
                result_json="{}",
                skipped=first in skipped_positions,
            )
            for chapter_index, block_index, first, count in blocks
        ]
        session.add(job)
        session.commit()


def _extracted(client: TestClient, book_id: str) -> list[tuple[int, int]]:
    response = client.get(f"/books/{book_id}/extraction-coverage")
    assert response.status_code == 200
    return [
        (chapter["extracted_paragraph_count"], chapter["paragraph_count"])
        for chapter in response.json()
    ]


def test_book_without_extraction_lists_all_chapters_as_open(client: TestClient) -> None:
    """Chapter 0 covers positions 0–2, chapter 1 positions 3–5."""
    book_id = create_lookup_book(client)

    response = client.get(f"/books/{book_id}/extraction-coverage")

    assert response.json() == [
        {
            "chapter_index": 0,
            "chapter_title": "Anfang",
            "paragraph_count": 3,
            "extracted_paragraph_count": 0,
        },
        {
            "chapter_index": 1,
            "chapter_title": "Später",
            "paragraph_count": 3,
            "extracted_paragraph_count": 0,
        },
    ]


def test_unfinished_job_covers_its_last_chapter_partly(client: TestClient) -> None:
    book_id = create_lookup_book(client)
    _add_job(client, book_id, [(0, 0, 0, 2), (0, 1, 2, 1), (1, 0, 3, 2)], status="error")

    assert _extracted(client, book_id) == [(3, 3), (2, 3)]


def test_jobs_are_combined_without_counting_a_paragraph_twice(client: TestClient) -> None:
    book_id = create_lookup_book(client)
    _add_job(client, book_id, [(0, 0, 0, 2)], status="error")
    _add_job(client, book_id, [(0, 0, 0, 2), (0, 1, 2, 1)])

    assert _extracted(client, book_id) == [(3, 3), (0, 3)]


def test_skipped_block_counts_as_not_extracted(client: TestClient) -> None:
    book_id = create_lookup_book(client)
    _add_job(client, book_id, [(0, 0, 0, 2), (0, 1, 2, 1)], skipped_positions=frozenset({2}))

    assert _extracted(client, book_id) == [(2, 3), (0, 3)]


def test_extractions_of_other_books_do_not_count(client: TestClient) -> None:
    book_id = create_lookup_book(client)
    other_id = create_lookup_book(client, with_extraction=False)
    _add_job(client, other_id, [(0, 0, 0, 3)])

    assert _extracted(client, book_id) == [(0, 3), (0, 3)]


def test_unknown_book_is_not_found(client: TestClient) -> None:
    response = client.get("/books/missing/extraction-coverage")

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "book_not_found"
