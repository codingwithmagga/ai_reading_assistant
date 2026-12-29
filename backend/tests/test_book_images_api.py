from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.models import BookImage, ExtractionCheckpoint, Paragraph
from tests.api_helpers import TEST_PNG, build_test_epub
from tests.summary_fakes import RecordingSummarizer
from tests.test_extraction_jobs import FakeExtractor


def upload(client: TestClient, identifier: str = "images") -> str:
    content = build_test_epub(identifier, with_image=True)
    response = client.post("/books", files={"file": ("book.epub", content)})
    assert response.status_code == 201
    return response.json()["id"]


def image_paragraph(client: TestClient, book_id: str) -> dict:
    chapter = client.get(f"/books/{book_id}/chapters").json()[0]
    return client.get(f"/books/{book_id}/content/{chapter['id']}").json()["paragraphs"][3]


def test_reader_content_refers_to_an_image_that_is_served(client: TestClient) -> None:
    book_id = upload(client)

    paragraph = image_paragraph(client, book_id)
    [segment] = paragraph["rich_text"]
    response = client.get(f"/books/{book_id}/images/{segment['image_id']}")

    assert (paragraph["position"], paragraph["text"]) == (3, "")
    assert (segment["width"], segment["height"]) == (3, 2)
    assert "karte" not in str(paragraph)
    assert response.status_code == 200
    assert response.content == TEST_PNG
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in response.headers["content-security-policy"]


def test_an_image_is_served_only_for_its_own_book(client: TestClient) -> None:
    first, second = upload(client, "first"), upload(client, "second")
    image_id = image_paragraph(client, first)["rich_text"][0]["image_id"]

    foreign = client.get(f"/books/{second}/images/{image_id}")
    assert foreign.status_code == 404
    assert foreign.json()["detail"]["code"] == "image_not_found"
    assert client.get(f"/books/{first}/images/karte.png").status_code == 404
    assert client.get(f"/books/unknown/images/{image_id}").status_code == 404


def test_deleting_a_book_deletes_its_images(client: TestClient) -> None:
    book_id, kept = upload(client, "first"), upload(client, "second")

    assert client.delete(f"/books/{book_id}").status_code == 204

    with Session(client.app.state.test_engine) as session:
        assert session.scalars(select(BookImage.book_id)).all() == [kept]


def test_a_backup_restores_a_book_whose_images_return_with_its_file(client: TestClient) -> None:
    book_id = upload(client)
    assert client.put(f"/books/{book_id}/progress", json={"position": 3}).status_code == 200
    backup = client.get("/backup")
    assert backup.status_code == 200
    client.delete(f"/books/{book_id}")

    new_id = upload(client)
    restored = client.post("/backup", files={"file": ("backup.json", backup.content)})

    assert restored.json() == {"restored": 1}
    assert client.get(f"/books/{new_id}/progress").json()["current_position"] == 3
    image_id = image_paragraph(client, new_id)["rich_text"][0]["image_id"]
    assert client.get(f"/books/{new_id}/images/{image_id}").content == TEST_PNG


def run_extraction(session: Session, book_id: str) -> FakeExtractor:
    extractor = FakeExtractor()
    job = create_extraction_job(session, book_id)
    completed = process_extraction_job(
        session, job.id, extractor=extractor, summarizer=RecordingSummarizer()
    )
    assert completed.status == "completed"
    return extractor


def test_the_model_gets_no_paragraph_for_an_image_without_text(client: TestClient) -> None:
    book_id = upload(client)
    with Session(client.app.state.test_engine) as session:
        # The image stands first, so that the others keep their references.
        image = session.scalar(select(Paragraph).where(Paragraph.position == 3))
        heading = session.scalar(select(Paragraph).where(Paragraph.position == 0))
        image.text, heading.text = heading.text, ""
        session.commit()

        [call] = run_extraction(session, book_id).calls

        assert [item.reference for item in call["paragraphs"]] == ["p1", "p2", "p3"]
        assert session.scalar(select(ExtractionCheckpoint.paragraph_count)) == 4


def test_a_block_of_images_only_needs_no_model_call(client: TestClient) -> None:
    book_id = upload(client)
    with Session(client.app.state.test_engine) as session:
        for paragraph in session.scalars(select(Paragraph)):
            paragraph.text = ""
        session.commit()

        assert run_extraction(session, book_id).calls == []

        assert session.scalar(select(func.count(ExtractionCheckpoint.id))) == 1
    assert client.get("/backup").status_code == 200
