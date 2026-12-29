import json
from hashlib import sha256
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.backup import _excerpt_supported
from app.config import get_settings
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.extraction_schemas import ChapterExtraction
from app.models import (
    Book,
    Chapter,
    Entity,
    EntityAlias,
    EntityLink,
    ExtractionCheckpoint,
    Fact,
    Job,
    Paragraph,
    Relationship,
)
from app.openai_extractor import ExtractionResponse
from tests.api_helpers import build_test_epub
from tests.summary_fakes import RecordingSummarizer
from tests.test_workflow_integration import FakeExtractor


def upload(client: TestClient, content: bytes | None = None) -> str:
    response = client.post(
        "/books",
        files={"file": ("sample.epub", content or build_test_epub(), "application/epub+zip")},
    )
    assert response.status_code == 201
    return response.json()["id"]


def restore(client: TestClient, backup: object):
    return client.post(
        "/backup", files={"file": ("backup.json", json.dumps(backup), "application/json")}
    )


def test_backup_roundtrip_preserves_resume_and_spoiler_boundary(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book_id = upload(client)

    def run_job(job_id: str) -> None:
        with Session(client.app.state.test_engine) as session:
            process_extraction_job(
                session,
                job_id,
                extractor=FakeExtractor(),
                summarizer=RecordingSummarizer(),
            )

    monkeypatch.setattr("app.books.run_extraction_job_background", run_job)
    assert client.post(f"/books/{book_id}/extraction-jobs").status_code == 202
    assert client.put(f"/books/{book_id}/progress", json={"position": 2}).status_code == 200
    response = client.get("/backup")
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    backup = response.json()
    assert backup["version"] == 1
    assert '"paragraphs"' not in json.dumps(backup)
    assert '"text": "Kapitel Eins"' not in json.dumps(backup)
    for saved_job in backup["books"][0]["jobs"]:
        saved_job.pop("min_chapter_index")
        saved_job.pop("max_chapter_index")

    with Session(client.app.state.test_engine) as session:
        session.execute(delete(Entity).where(Entity.book_id == book_id))
        session.execute(delete(Job).where(Job.book_id == book_id))
        book = session.get(Book, book_id)
        book.current_position = None
        book.status = "parsed"
        session.commit()

    result = restore(client, backup)
    assert result.status_code == 200, result.text
    assert result.json() == {"restored": 1}
    assert client.get(f"/books/{book_id}/progress").json()["current_position"] == 2
    assert [
        entity["canonical_name"]
        for entity in client.get(f"/books/{book_id}/entities", params={"position": 0}).json()
    ] == []
    assert (
        client.get(f"/books/{book_id}/lookup", params={"q": "die Wirtin", "position": 1}).json()[
            "matches"
        ]
        == []
    )
    match = client.get(
        f"/books/{book_id}/lookup", params={"q": "die Wirtin", "position": 2}
    ).json()["matches"][0]
    assert [fact["position"] for fact in match["facts"]] == [1, 2]
    with Session(client.app.state.test_engine) as session:
        job = session.scalar(select(Job).where(Job.book_id == book_id, Job.type == "extraction"))
        assert job.status == "completed"
        assert (job.input_tokens, job.output_tokens) == (12 + 7, 6 + 3)
        assert len(list(session.scalars(select(ExtractionCheckpoint)))) == 1


def test_backup_roundtrip_preserves_bounded_extraction_range(client: TestClient) -> None:
    book_id = upload(client)

    class EmptyExtractor:
        def extract_with_usage(self, **kwargs: object) -> ExtractionResponse:
            return ExtractionResponse(
                ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[]), 1, 1
            )

    with Session(client.app.state.test_engine) as session:
        book = session.get(Book, book_id)
        assert book is not None
        for index in (1, 2):
            chapter = Chapter(
                book=book,
                index=index,
                title=f"Teil {index}",
                start_position=index + 2,
                end_position=index + 2,
            )
            session.add(chapter)
            book.paragraphs.append(
                Paragraph(chapter=chapter, position=index + 2, text="Synthetischer Text.")
            )
        session.commit()
        job = create_extraction_job(session, book_id, min_chapter_index=1, max_chapter_index=1)
        process_extraction_job(
            session,
            job.id,
            extractor=EmptyExtractor(),
            summarizer=RecordingSummarizer(),
        )

    response = client.get("/backup")
    assert response.status_code == 200, response.text
    data = response.json()
    job = next(item for item in data["books"][0]["jobs"] if item["type"] == "extraction")
    assert (job["min_chapter_index"], job["max_chapter_index"]) == (1, 1)
    assert restore(client, data).status_code == 200
    with Session(client.app.state.test_engine) as session:
        restored = session.scalar(
            select(Job).where(Job.book_id == book_id, Job.type == "extraction")
        )
        assert restored is not None
        assert (restored.min_chapter_index, restored.max_chapter_index) == (1, 1)
        assert [checkpoint.chapter_index for checkpoint in restored.extraction_checkpoints] == [1]


@pytest.mark.parametrize("mutation", ["version", "missing", "layout", "position", "reference"])
def test_invalid_backup_is_atomic(client: TestClient, mutation: str) -> None:
    book_id = upload(client)
    assert client.put(f"/books/{book_id}/progress", json={"position": 1}).status_code == 200
    backup = client.get("/backup").json()
    item = backup["books"][0]
    if mutation == "version":
        backup["version"] = 2
    elif mutation == "missing":
        item["source_hash"] = "a" * 64
    elif mutation == "layout":
        item["chapters"][0]["positions"].pop()
    elif mutation == "position":
        item["current_position"] = 999
    else:
        item["facts"].append(
            {
                "entity_id": "missing",
                "chapter_index": 0,
                "position": 0,
                "text": "x",
                "source_excerpt": "x",
                "kind": "event",
            }
        )
    result = restore(client, backup)
    assert result.status_code in (409, 422)
    assert client.get(f"/books/{book_id}/progress").json()["current_position"] == 1


def test_rejects_malformed_and_active_jobs(client: TestClient) -> None:
    book_id = upload(client)
    backup = client.get("/backup").json()
    assert (
        client.post("/backup", files={"file": ("bad.json", "{", "application/json")}).status_code
        == 422
    )
    with Session(client.app.state.test_engine) as session:
        session.add(Job(book_id=book_id, type="extraction", status="pending", progress=0))
        session.commit()
    assert client.get("/backup").status_code == 409
    assert restore(client, backup).status_code == 409


def test_backup_download_and_upload_share_size_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload(client)
    original = client.get("/backup")
    assert original.status_code == 200
    size = len(original.content)
    monkeypatch.setattr(
        "app.backup.get_settings",
        lambda: SimpleNamespace(epub_max_upload_bytes=size + 64 * 1024),
    )
    assert client.get("/backup").status_code == 200
    response = client.post(
        "/backup", files={"file": ("backup.json", original.content, "application/json")}
    )
    assert response.status_code == 200
    monkeypatch.setattr(
        "app.backup.get_settings",
        lambda: SimpleNamespace(epub_max_upload_bytes=size - 1 + 64 * 1024),
    )
    assert client.get("/backup").json()["detail"]["code"] == "backup_too_large"
    response = client.post(
        "/backup", files={"file": ("backup.json", original.content, "application/json")}
    )
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "backup_too_large"


def test_restore_to_reuploaded_epub_remaps_references_and_relationships(client: TestClient) -> None:
    content = build_test_epub()
    old_id = upload(client, content)
    with Session(client.app.state.test_engine) as session:
        first = Entity(book_id=old_id, type="person", canonical_name="Marta", first_position=0)
        second = Entity(book_id=old_id, type="person", canonical_name="Lea", first_position=2)
        session.add_all([first, second])
        session.flush()
        session.add(
            Relationship(
                book_id=old_id,
                entity_a_id=first.id,
                entity_b_id=second.id,
                label="knows",
                position=2,
            )
        )
        session.commit()
    backup = client.get("/backup").json()
    with Session(client.app.state.test_engine) as session:
        session.delete(session.get(Book, old_id))
        session.commit()
    new_id = upload(client, content)
    assert new_id != old_id
    assert restore(client, backup).json() == {"restored": 1}
    early = client.get(f"/books/{new_id}/lookup", params={"q": "Marta", "position": 1}).json()
    late = client.get(f"/books/{new_id}/lookup", params={"q": "Marta", "position": 2}).json()
    assert early["matches"][0]["relationships"] == []
    assert len(late["matches"][0]["relationships"]) == 1


def test_missing_second_book_does_not_change_first_and_extra_books_are_untouched(
    client: TestClient,
) -> None:
    content = build_test_epub("first")
    first = upload(client, content)
    second = upload(client, build_test_epub("second"))
    assert client.put(f"/books/{first}/progress", json={"position": 1}).status_code == 200
    backup = client.get("/backup").json()
    assert client.put(f"/books/{first}/progress", json={"position": 2}).status_code == 200
    with Session(client.app.state.test_engine) as session:
        session.delete(session.get(Book, second))
        session.commit()
    assert restore(client, backup).status_code == 409
    assert client.get(f"/books/{first}/progress").json()["current_position"] == 2
    extra = upload(client, build_test_epub("extra"))
    backup["books"] = [
        item for item in backup["books"] if item["source_hash"] == sha256(content).hexdigest()
    ]
    assert restore(client, backup).json() == {"restored": 1}
    assert client.get(f"/books/{first}/progress").json()["current_position"] == 1
    assert client.get(f"/books/{extra}").status_code == 200


def test_restore_failed_job_resumes_from_checkpoint(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book_id = upload(client)
    settings = get_settings().model_copy(update={"extraction_max_paragraphs_per_block": 1})
    calls = []

    class Extractor:
        def extract_with_usage(self, *, paragraphs, **kwargs):
            calls.append(paragraphs[0].text)
            if len(calls) == 2:
                raise ValueError("interrupted")
            return ExtractionResponse(
                ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[]), 1, 1
            )

    with Session(client.app.state.test_engine) as session:
        job = create_extraction_job(session, book_id)
        with pytest.raises(ValueError, match="interrupted"):
            process_extraction_job(
                session,
                job.id,
                extractor=Extractor(),
                settings=settings,
                summarizer=RecordingSummarizer(),
            )
    monkeypatch.setattr("app.backup.get_settings", lambda: settings)
    backup = client.get("/backup").json()
    assert restore(client, backup).status_code == 200
    assert client.get(f"/books/{book_id}").json()["status"] == "parsed"
    chapter_id = client.get(f"/books/{book_id}/chapters").json()[0]["id"]
    assert client.get(f"/books/{book_id}/content/{chapter_id}").status_code == 200
    with Session(client.app.state.test_engine) as session:
        resumed = create_extraction_job(session, book_id)
        process_extraction_job(
            session,
            resumed.id,
            extractor=Extractor(),
            settings=settings,
            summarizer=RecordingSummarizer(),
        )
        assert resumed.status == "completed"
        assert resumed.input_tokens == 3
    assert calls == [
        "Kapitel Eins",
        "Marta betritt den Raum.",
        "Marta betritt den Raum.",
        "Marta, die Wirtin, spricht den Gast an.",
    ]


def test_empty_parsing_error_is_excluded_and_existing_record_is_untouched(
    client: TestClient,
) -> None:
    book_id = upload(client)
    backup = client.get("/backup").json()
    assert client.put(f"/books/{book_id}/progress", json={"position": 1}).status_code == 200
    content = b"invalid epub"
    response = client.post("/books", files={"file": ("bad.epub", content, "application/epub+zip")})
    assert response.status_code == 422
    bad_id = response.json()["detail"]["book_id"]
    response = client.get("/backup")
    assert response.status_code == 200
    assert len(response.json()["books"]) == 1
    assert restore(client, response.json()).json() == {"restored": 1}
    assert client.get(f"/books/{bad_id}").json()["status"] == "error"
    assert client.put(f"/books/{book_id}/progress", json={"position": 1}).status_code == 200
    bad_book = backup["books"][0].copy()
    bad_book.update(
        source_hash=sha256(content).hexdigest(),
        status="error",
        chapters=[],
        jobs=[],
    )
    backup["books"].append(bad_book)
    response = restore(client, backup)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "backup_unrestorable_book"
    assert client.get(f"/books/{book_id}/progress").json()["current_position"] == 1


@pytest.mark.parametrize("data", ["entity", "progress", "job", "paragraph"])
def test_unparsed_record_with_data_is_reported_as_skipped(client: TestClient, data: str) -> None:
    book_id = upload(client)
    response = client.post(
        "/books", files={"file": ("bad.epub", b"invalid epub", "application/epub+zip")}
    )
    bad_id = response.json()["detail"]["book_id"]
    with Session(client.app.state.test_engine) as session:
        if data == "entity":
            session.add(
                Entity(book_id=bad_id, type="person", canonical_name="Marta", first_position=0)
            )
        elif data == "progress":
            session.get(Book, bad_id).current_position = 0
        elif data == "job":
            session.add(Job(book_id=bad_id, type="extraction", status="error", progress=0))
        else:
            chapter = session.scalar(select(Chapter).where(Chapter.book_id == book_id))
            session.add(Paragraph(book_id=bad_id, chapter_id=chapter.id, position=0, text="x"))
        session.commit()
    response = client.get("/backup")
    assert response.status_code == 200
    skipped = json.loads(response.headers["X-Backup-Skipped-Books"])
    assert [(book["book_id"], book["code"]) for book in skipped["books"]] == [
        (bad_id, "backup_unrestorable_book")
    ]
    assert len(response.json()["books"]) == 1


def test_library_with_only_failed_upload_has_empty_backup(client: TestClient) -> None:
    response = client.post(
        "/books", files={"file": ("bad.epub", b"invalid epub", "application/epub+zip")}
    )
    assert response.status_code == 422
    response = client.get("/backup")
    assert response.status_code == 200
    assert response.json() == {"version": 1, "series": [], "entity_links": [], "books": []}


def test_resume_settings_mismatch_is_rejected(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    book_id = upload(client)
    original_settings = get_settings().model_copy(update={"extraction_max_paragraphs_per_block": 1})

    class InterruptedExtractor:
        calls = 0

        def extract_with_usage(self, *, paragraphs, **kwargs):
            self.calls += 1
            if self.calls == 2:
                raise ValueError("interrupted")
            return ExtractionResponse(
                ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[]), 1, 1
            )

    with Session(client.app.state.test_engine) as session:
        job = create_extraction_job(session, book_id)
        with pytest.raises(ValueError):
            process_extraction_job(
                session,
                job.id,
                extractor=InterruptedExtractor(),
                settings=original_settings,
                summarizer=RecordingSummarizer(),
            )
    monkeypatch.setattr("app.backup.get_settings", lambda: original_settings)
    response = client.get("/backup")
    assert response.status_code == 200
    backup = response.json()
    changed_settings = original_settings.model_copy(
        update={"extraction_max_paragraphs_per_block": 2}
    )
    monkeypatch.setattr("app.backup.get_settings", lambda: changed_settings)
    response = client.get("/backup")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "backup_checkpoint_incompatible"
    response = restore(client, backup)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "backup_checkpoint_incompatible"
    monkeypatch.setattr("app.backup.get_settings", lambda: original_settings)
    assert restore(client, backup).status_code == 200


def test_export_rejects_unrestorable_persisted_data(client: TestClient) -> None:
    book_id = upload(client)
    with Session(client.app.state.test_engine) as session:
        entity = Entity(book_id=book_id, type="person", canonical_name="Marta", first_position=2)
        entity.aliases.append(EntityAlias(alias="M", first_position=1))
        session.add(entity)
        session.commit()
    response = client.get("/backup")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "backup_notes_mismatch"


def test_extraction_whitespace_evidence_and_completed_job_survive_settings_change(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book_id = upload(client)

    class WhitespaceExtractor(FakeExtractor):
        def extract_with_usage(self, **kwargs):
            result = super().extract_with_usage(**kwargs)
            result.extraction.facts[0].source_excerpt = "Marta   betritt den Raum."
            return result

    with Session(client.app.state.test_engine) as session:
        job = create_extraction_job(session, book_id)
        process_extraction_job(
            session,
            job.id,
            extractor=WhitespaceExtractor(),
            summarizer=RecordingSummarizer(),
        )
    changed_settings = get_settings().model_copy(update={"extraction_max_paragraphs_per_block": 1})
    monkeypatch.setattr("app.backup.get_settings", lambda: changed_settings)
    backup = client.get("/backup")
    assert backup.status_code == 200
    assert restore(client, backup.json()).status_code == 200
    match = client.get(
        f"/books/{book_id}/lookup", params={"q": "die Wirtin", "position": 2}
    ).json()["matches"][0]
    assert match["facts"][0]["source_excerpt"] == "Marta   betritt den Raum."


@pytest.mark.parametrize("mutation", ["excerpt", "checkpoint", "duplicate_fact", "boolean_version"])
def test_rejects_tampered_backup_without_replacement(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    book_id = upload(client)

    def run_job(job_id: str) -> None:
        with Session(client.app.state.test_engine) as session:
            process_extraction_job(
                session,
                job_id,
                extractor=FakeExtractor(),
                summarizer=RecordingSummarizer(),
            )

    monkeypatch.setattr("app.books.run_extraction_job_background", run_job)
    assert client.post(f"/books/{book_id}/extraction-jobs").status_code == 202
    backup = client.get("/backup").json()
    book = backup["books"][0]
    if mutation == "excerpt":
        book["facts"][0]["source_excerpt"] = "not in book"
    elif mutation == "checkpoint":
        job = next(item for item in book["jobs"] if item["type"] == "extraction")
        job["extraction_checkpoints"][0]["first_paragraph_position"] = 1
    elif mutation == "duplicate_fact":
        book["facts"].append(book["facts"][0].copy())
    else:
        backup["version"] = True
    book["current_position"] = 2
    assert restore(client, backup).status_code == 422
    assert client.get(f"/books/{book_id}/progress").json()["current_position"] is None
    assert (
        len(
            client.get(f"/books/{book_id}/lookup", params={"q": "Marta", "position": 2}).json()[
                "matches"
            ][0]["facts"]
        )
        == 2
    )


def series_book(client: TestClient, identifier: str, series_name: str, volume: int) -> str:
    book_id = upload(client, build_test_epub(identifier))
    series = client.get("/series").json()
    series_id = (
        next((item["id"] for item in series if item["name"] == series_name), None)
        or client.post("/series", json={"name": series_name}).json()["id"]
    )
    response = client.put(
        f"/books/{book_id}/series", json={"series_id": series_id, "volume": volume}
    )
    assert response.status_code == 200, response.text
    return book_id


def clear_series(client: TestClient, book_ids: list[str]) -> None:
    for book_id in book_ids:
        assert client.delete(f"/books/{book_id}/series").status_code == 200
    for series in client.get("/series").json():
        assert client.delete(f"/series/{series['id']}").status_code == 204


def test_backup_roundtrip_preserves_series_and_volumes(client: TestClient) -> None:
    first = series_book(client, "series-a", "Die Reihe", 1)
    second = series_book(client, "series-b", "Die Reihe", 3)
    single = upload(client, build_test_epub("series-c"))
    backup = client.get("/backup").json()

    assert backup["version"] == 1
    assert backup["series"] == [{"name": "Die Reihe"}]
    by_hash = {
        item["source_hash"]: (item["series_name"], item["series_volume"])
        for item in backup["books"]
    }
    assert set(by_hash.values()) == {(None, None), ("Die Reihe", 1), ("Die Reihe", 3)}

    clear_series(client, [first, second])
    result = restore(client, backup)

    assert result.status_code == 200, result.text
    restored = {book["id"]: book for book in client.get("/books").json()}
    assert (restored[first]["series_name"], restored[first]["series_volume"]) == ("Die Reihe", 1)
    assert (restored[second]["series_name"], restored[second]["series_volume"]) == ("Die Reihe", 3)
    assert restored[first]["series_id"] == restored[second]["series_id"]
    assert restored[single]["series_id"] is None


def test_restore_reuses_a_series_with_the_same_name(client: TestClient) -> None:
    first = series_book(client, "series-a", "Die Reihe", 1)
    backup = client.get("/backup").json()
    client.delete(f"/books/{first}/series")

    assert restore(client, backup).status_code == 200

    assert [series["name"] for series in client.get("/series").json()] == ["Die Reihe"]
    assert client.get(f"/books/{first}").json()["series_volume"] == 1


def test_restore_can_exchange_volume_numbers(client: TestClient) -> None:
    first = series_book(client, "series-a", "Die Reihe", 1)
    second = series_book(client, "series-b", "Die Reihe", 2)
    backup = client.get("/backup").json()
    series_id = client.get(f"/books/{first}").json()["series_id"]
    for book_id, volume in ((first, 2), (second, 1)):
        client.delete(f"/books/{book_id}/series")
    for book_id, volume in ((first, 2), (second, 1)):
        client.put(f"/books/{book_id}/series", json={"series_id": series_id, "volume": volume})

    assert restore(client, backup).status_code == 200

    assert client.get(f"/books/{first}").json()["series_volume"] == 1
    assert client.get(f"/books/{second}").json()["series_volume"] == 2


def test_backup_without_series_data_still_restores(client: TestClient) -> None:
    first = series_book(client, "series-a", "Die Reihe", 1)
    backup = client.get("/backup").json()
    del backup["series"]
    for book in backup["books"]:
        del book["series_name"]
        del book["series_volume"]

    result = restore(client, backup)

    assert result.status_code == 200, result.text
    # The backup predates series, so it restores the book without one.
    assert client.get(f"/books/{first}").json()["series_id"] is None


def test_restore_refuses_a_volume_held_by_a_book_outside_the_backup(
    client: TestClient,
) -> None:
    first = series_book(client, "series-a", "Die Reihe", 1)
    backup = client.get("/backup").json()
    backup["books"] = [item for item in backup["books"] if item["series_volume"] == 1]
    other = series_book(client, "series-b", "Die Reihe", 2)
    client.delete(f"/books/{first}/series")
    series_id = client.get("/series").json()[0]["id"]
    client.put(f"/books/{other}/series", json={"series_id": series_id, "volume": 1})

    result = restore(client, backup)

    assert result.status_code == 409
    assert result.json()["detail"]["code"] == "backup_series_conflict"
    assert client.get(f"/books/{other}").json()["series_volume"] == 1
    assert client.get(f"/books/{first}").json()["series_id"] is None


@pytest.mark.parametrize(
    "mutation",
    ["unknown_series", "volume_only", "name_only", "duplicate_volume", "duplicate_name"],
)
def test_invalid_series_data_in_a_backup_is_rejected(client: TestClient, mutation: str) -> None:
    series_book(client, "series-a", "Die Reihe", 1)
    series_book(client, "series-b", "Die Reihe", 2)
    backup = client.get("/backup").json()
    first, second = backup["books"]
    if mutation == "unknown_series":
        first["series_name"] = "Andere Reihe"
    elif mutation == "volume_only":
        first["series_name"] = None
    elif mutation == "name_only":
        first["series_volume"] = None
    elif mutation == "duplicate_volume":
        second["series_volume"] = first["series_volume"]
    else:
        backup["series"].append({"name": "die reihe"})

    result = restore(client, backup)

    assert result.status_code == 422
    assert result.json()["detail"]["code"] == "invalid_backup"


def add_entity_link(
    client: TestClient, kind: str, book_a: str, name_a: str, book_b: str, name_b: str
) -> None:
    # Corrections reference entities by name, so the books need no notes for this test.
    with Session(client.app.state.test_engine) as session:
        session.add(
            EntityLink.between(
                kind=kind,
                entity_type="person",
                first=(book_a, name_a),
                second=(book_b, name_b),
            )
        )
        session.commit()


def stored_entity_links(client: TestClient) -> set[tuple]:
    with Session(client.app.state.test_engine) as session:
        return {
            (link.kind, link.entity_type, link.book_a_id, link.name_a, link.book_b_id, link.name_b)
            for link in session.scalars(select(EntityLink))
        }


def test_backup_roundtrip_preserves_entity_corrections(client: TestClient) -> None:
    first = series_book(client, "series-a", "Die Reihe", 1)
    second = series_book(client, "series-b", "Die Reihe", 2)
    add_entity_link(client, "merge", first, "Mara", second, "Die Fremde")
    add_entity_link(client, "split", first, "Liora", second, "Liora")
    expected = stored_entity_links(client)
    backup = client.get("/backup").json()

    hashes = {item["source_hash"] for item in backup["books"]}
    assert len(backup["entity_links"]) == 2
    assert all({link["book_a"], link["book_b"]} <= hashes for link in backup["entity_links"])

    with Session(client.app.state.test_engine) as session:
        session.execute(delete(EntityLink))
        session.commit()
    add_entity_link(client, "merge", first, "Andere", second, "Fremde")
    result = restore(client, backup)

    assert result.status_code == 200, result.text
    assert stored_entity_links(client) == expected


def test_backup_without_entity_corrections_keeps_corrections_of_other_books(
    client: TestClient,
) -> None:
    first = series_book(client, "series-a", "Die Reihe", 1)
    backup = client.get("/backup").json()
    del backup["entity_links"]
    second = series_book(client, "series-b", "Die Reihe", 2)
    third = series_book(client, "series-c", "Die Reihe", 3)
    add_entity_link(client, "merge", first, "Mara", second, "Die Fremde")
    add_entity_link(client, "split", second, "Liora", third, "Liora")

    result = restore(client, backup)

    assert result.status_code == 200, result.text
    # Restoring the first book replaces its corrections; the others stay.
    assert {
        (kind, frozenset({book_a, book_b}))
        for kind, _, book_a, _, book_b, _ in stored_entity_links(client)
    } == {("split", frozenset({second, third}))}


@pytest.mark.parametrize("mutation", ["unknown_book", "same_book_merge", "duplicate", "kind"])
def test_invalid_entity_corrections_in_a_backup_are_rejected(
    client: TestClient, mutation: str
) -> None:
    first = series_book(client, "series-a", "Die Reihe", 1)
    second = series_book(client, "series-b", "Die Reihe", 2)
    add_entity_link(client, "merge", first, "Mara", second, "Die Fremde")
    backup = client.get("/backup").json()
    [link] = backup["entity_links"]
    if mutation == "unknown_book":
        link["book_b"] = "f" * 64
    elif mutation == "same_book_merge":
        link["book_b"] = link["book_a"]
    elif mutation == "duplicate":
        backup["entity_links"].append({**link, "kind": "split"})
    else:
        link["kind"] = "join"

    result = restore(client, backup)

    assert result.status_code == 422
    assert result.json()["detail"]["code"] == "invalid_backup"
    assert len(stored_entity_links(client)) == 1


def add_fact(client: TestClient, book_id: str, *, position: int, excerpt: str) -> None:
    with Session(client.app.state.test_engine) as session:
        paragraph = session.scalar(
            select(Paragraph).where(Paragraph.book_id == book_id, Paragraph.position == position)
        )
        assert paragraph is not None
        entity = Entity(
            book_id=book_id, type="person", canonical_name="Marta", first_position=position
        )
        session.add(entity)
        session.flush()
        session.add(
            Fact(
                book_id=book_id,
                entity_id=entity.id,
                chapter_id=paragraph.chapter_id,
                text="Marta ist die Wirtin.",
                position=position,
                source_excerpt=excerpt,
                kind="description",
            )
        )
        session.commit()


@pytest.mark.parametrize(
    "excerpt",
    [
        "Marta, die Wirtin ... spricht den Gast an",
        "Marta, die Wirtin ...",
        "... spricht den Gast an",
        "Marta, die Wirtin … spricht den Gast an",
    ],
)
def test_backup_accepts_an_excerpt_assembled_from_parts_of_its_paragraph(
    client: TestClient, excerpt: str
) -> None:
    # Extraction keeps such excerpts when every part is in the paragraph of the fact.
    book_id = upload(client)
    add_fact(client, book_id, position=2, excerpt=excerpt)

    response = client.get("/backup")

    assert response.status_code == 200, response.text
    assert restore(client, response.json()).status_code == 200


def test_backup_rejects_an_excerpt_part_from_a_later_paragraph(client: TestClient) -> None:
    # The fact would be shown before its evidence: a spoiler.
    book_id = upload(client)
    add_fact(client, book_id, position=1, excerpt="Marta betritt den Raum ... spricht den Gast an")

    response = client.get("/backup")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "backup_notes_mismatch"


@pytest.mark.parametrize(
    ("excerpt", "supported"),
    [
        # Quoted from paragraph 0; that its words appear again after the fact reveals nothing.
        ("Der Zins … Er steigt", True),
        ("Er steigt.…Danach fällt er", False),
        # The model never saw the next chapter, so the match there is chance.
        ("Er steigt … Ende", True),
        # A non-fiction fact starts where its entry is named, which can be after the excerpt.
        ("Der Zins.", True),
        ("Danach fällt er", False),
        ("frei erfunden", False),
    ],
)
def test_only_a_quote_first_found_later_in_the_chapter_is_refused(
    excerpt: str, supported: bool
) -> None:
    texts = [
        ("a", "Der Zins."),
        ("a", "Er steigt."),
        ("a", "Danach fällt er: der Zins."),
        ("b", "Ende."),
    ]
    paragraphs = {
        position: Paragraph(chapter_id=chapter_id, position=position, text=text)
        for position, (chapter_id, text) in enumerate(texts)
    }

    assert _excerpt_supported(excerpt, 1, paragraphs) is supported


def test_backup_accepts_an_excerpt_part_from_an_earlier_paragraph(client: TestClient) -> None:
    # A fact combining paragraphs quotes each of them and is stored at the last one (#192).
    book_id = upload(client)
    add_fact(client, book_id, position=2, excerpt="Marta betritt den Raum ... spricht den Gast an")

    response = client.get("/backup")

    assert response.status_code == 200, response.text
    assert restore(client, response.json()).status_code == 200


def test_backup_accepts_an_excerpt_part_that_is_not_in_the_book(client: TestClient) -> None:
    # Extraction keeps "a ... b" when one part matches the paragraph and the model
    # altered the other, which then appears nowhere.
    book_id = upload(client)
    add_fact(client, book_id, position=2, excerpt="Marta, die Wirtin ... und so weiter erfunden")

    response = client.get("/backup")

    assert response.status_code == 200, response.text
    assert restore(client, response.json()).status_code == 200


def test_backup_rejects_an_excerpt_without_any_part_in_the_book(
    client: TestClient,
) -> None:
    book_id = upload(client)
    add_fact(client, book_id, position=2, excerpt="Nichts davon ... steht im Buch")

    response = client.get("/backup")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "backup_notes_mismatch"
