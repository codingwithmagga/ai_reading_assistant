"""Summaries in the reading API: the latest summary at or before the reading position."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chapter, ChapterSummary, Entity, EntitySummary
from tests.api_helpers import create_lookup_book
from tests.test_series_lookup_api import series_books  # noqa: F401  (fixture)


def _add_summary(
    client: TestClient, book_id: str, entity_name: str | None, chapter_index: int, text: str
) -> None:
    with Session(client.app.state.test_engine) as session:
        chapter = session.scalar(
            select(Chapter).where(Chapter.book_id == book_id, Chapter.index == chapter_index)
        )
        entity_id = None
        if entity_name is not None:
            entity_id = session.scalar(
                select(Entity.id).where(
                    Entity.book_id == book_id, Entity.canonical_name == entity_name
                )
            )
        session.add(
            EntitySummary(
                book_id=book_id,
                entity_id=entity_id,
                chapter_id=chapter.id,
                position=chapter.end_position,
                text=text,
            )
        )
        session.commit()


def _add_chapter_summary(
    client: TestClient,
    book_id: str,
    chapter_index: int,
    text: str,
    key_points: list[str] | None = None,
) -> None:
    with Session(client.app.state.test_engine) as session:
        chapter = session.scalar(
            select(Chapter).where(Chapter.book_id == book_id, Chapter.index == chapter_index)
        )
        session.add(
            ChapterSummary(
                book_id=book_id,
                chapter_id=chapter.id,
                position=chapter.end_position,
                text=text,
                key_points=key_points,
            )
        )
        session.commit()


def _summarized_book(client: TestClient) -> str:
    """Chapter 0 covers positions 0–2, chapter 1 positions 3–5."""
    book_id = create_lookup_book(client)
    _add_summary(client, book_id, "Marta", 0, "Marta bis Kapitel 1.")
    _add_summary(client, book_id, "Marta", 1, "Marta bis Kapitel 2.")
    _add_summary(client, book_id, None, 0, "Handlung bis Kapitel 1.")
    _add_summary(client, book_id, None, 1, "Handlung bis Kapitel 2.")
    return book_id


def _marta(client: TestClient, book_id: str, position: int) -> dict:
    entities = client.get(f"/books/{book_id}/entities", params={"position": position}).json()
    return next(entity for entity in entities if entity["canonical_name"] == "Marta")


def test_entity_list_shows_the_latest_summary_up_to_the_position(client: TestClient) -> None:
    book_id = _summarized_book(client)

    # A chapter's summary becomes visible only at its last paragraph.
    assert _marta(client, book_id, 1)["summaries"] == []
    assert [s["text"] for s in _marta(client, book_id, 2)["summaries"]] == ["Marta bis Kapitel 1."]
    assert [s["text"] for s in _marta(client, book_id, 4)["summaries"]] == ["Marta bis Kapitel 1."]
    (latest,) = _marta(client, book_id, 5)["summaries"]
    assert latest == {
        "text": "Marta bis Kapitel 2.",
        "position": 5,
        "chapter_id": latest["chapter_id"],
        "chapter_index": 1,
        "chapter_title": "Später",
        "images": [],
        "book_id": None,
        "book_title": None,
        "series_volume": None,
    }
    lea = next(
        entity
        for entity in client.get(f"/books/{book_id}/entities", params={"position": 5}).json()
        if entity["canonical_name"] == "Lea"
    )
    assert lea["summaries"] == []


def test_lookup_and_recap_return_summaries_up_to_the_position(client: TestClient) -> None:
    book_id = _summarized_book(client)

    lookup = client.get(f"/books/{book_id}/lookup", params={"q": "Marta", "position": 4}).json()
    recap = client.get(f"/books/{book_id}/recap", params={"position": 4}).json()

    assert [s["text"] for s in lookup["matches"][0]["summaries"]] == ["Marta bis Kapitel 1."]
    assert [s["text"] for s in recap["story_summaries"]] == ["Handlung bis Kapitel 1."]
    assert [s["text"] for s in recap["characters"][0]["summaries"]] == ["Marta bis Kapitel 1."]
    early = client.get(f"/books/{book_id}/recap", params={"position": 1}).json()
    assert early["story_summaries"] == []


def test_recap_lists_the_summary_of_each_completed_chapter(client: TestClient) -> None:
    book_id = _summarized_book(client)
    _add_chapter_summary(client, book_id, 1, "Kapitel 2 erzählt.")
    _add_chapter_summary(client, book_id, 0, "Kapitel 1 erzählt.")

    def chapters(position: int) -> list[tuple[int, str]]:
        recap = client.get(f"/books/{book_id}/recap", params={"position": position}).json()
        return [(s["chapter_index"], s["text"]) for s in recap["chapter_summaries"]]

    # A chapter summary becomes visible only at the chapter's last paragraph.
    assert chapters(1) == []
    assert chapters(2) == [(0, "Kapitel 1 erzählt.")]
    assert chapters(4) == [(0, "Kapitel 1 erzählt.")]
    assert chapters(5) == [(0, "Kapitel 1 erzählt."), (1, "Kapitel 2 erzählt.")]


def test_earlier_volumes_contribute_their_final_summary_labeled(
    client: TestClient,
    series_books: dict[int, str],  # noqa: F811
) -> None:
    _add_summary(client, series_books[1], "Liora", 0, "Liora in Band 1.")
    _add_summary(client, series_books[1], None, 0, "Handlung Band 1.")
    _add_summary(client, series_books[2], "Liora", 0, "Liora in Band 2.")
    _add_summary(client, series_books[4], "Liora", 0, "Spoiler Band 4")

    early = client.get(f"/books/{series_books[2]}/entities", params={"position": 1}).json()
    liora = next(e for e in early if e["canonical_name"] == "Liora" and e["type"] == "person")
    assert [(s["text"], s["series_volume"]) for s in liora["summaries"]] == [
        ("Liora in Band 1.", 1)
    ]

    end = client.get(f"/books/{series_books[2]}/entities", params={"position": 2}).json()
    liora = next(e for e in end if e["canonical_name"] == "Liora" and e["type"] == "person")
    assert [(s["text"], s["series_volume"]) for s in liora["summaries"]] == [
        ("Liora in Band 1.", 1),
        ("Liora in Band 2.", None),
    ]
    recap = client.get(f"/books/{series_books[2]}/recap", params={"position": 0}).json()
    assert [(s["text"], s["series_volume"]) for s in recap["story_summaries"]] == [
        ("Handlung Band 1.", 1)
    ]
    # Earlier volumes contribute their story recap, not every chapter.
    _add_chapter_summary(client, series_books[1], 0, "Kapitel aus Band 1.")
    recap = client.get(f"/books/{series_books[2]}/recap", params={"position": 0}).json()
    assert recap["chapter_summaries"] == []
    assert "Spoiler Band 4" not in str(
        client.get(f"/books/{series_books[3]}/entities", params={"position": 5}).json()
    )


def test_chapter_overview_shows_a_chapter_summary_only_once_the_chapter_is_read(
    client: TestClient,
) -> None:
    book_id = create_lookup_book(client)
    _add_chapter_summary(client, book_id, 0, "Kapitel 1 erzählt.")
    _add_chapter_summary(client, book_id, 1, "Kapitel 2 erzählt.")

    def summaries(position: int) -> list[tuple[int, str | None]]:
        overview = client.get(
            f"/books/{book_id}/chapter-overview", params={"position": position}
        ).json()
        return [(chapter["index"], chapter["summary"]) for chapter in overview["chapters"]]

    assert summaries(1) == [(0, None)]
    assert summaries(2) == [(0, "Kapitel 1 erzählt.")]
    assert summaries(4) == [(0, "Kapitel 1 erzählt.")]
    assert summaries(5) == [(0, "Kapitel 1 erzählt."), (1, "Kapitel 2 erzählt.")]


def test_chapter_overview_without_summaries_keeps_listing_facts(client: TestClient) -> None:
    book_id = create_lookup_book(client)

    overview = client.get(f"/books/{book_id}/chapter-overview", params={"position": 5}).json()

    assert [chapter["summary"] for chapter in overview["chapters"]] == [None, None]
    assert all(chapter["facts"] for chapter in overview["chapters"])


def test_chapter_overview_lists_a_summarized_chapter_without_facts(client: TestClient) -> None:
    book_id = create_lookup_book(client, with_extraction=False)
    _add_chapter_summary(client, book_id, 0, "Kapitel 1 erzählt.")

    overview = client.get(f"/books/{book_id}/chapter-overview", params={"position": 2}).json()

    (chapter,) = overview["chapters"]
    assert (chapter["index"], chapter["summary"]) == (0, "Kapitel 1 erzählt.")
    assert chapter["facts"] == []
    assert chapter["relationships"] == []


def test_chapter_overview_shows_summaries_of_earlier_volumes(
    client: TestClient,
    series_books: dict[int, str],  # noqa: F811
) -> None:
    _add_chapter_summary(client, series_books[1], 0, "Kapitel aus Band 1.")
    _add_chapter_summary(client, series_books[3], 0, "Kapitel aus Band 3.")
    _add_chapter_summary(client, series_books[4], 0, "Spoiler Band 4")

    def summaries(position: int) -> list[tuple[int | None, str | None]]:
        overview = client.get(
            f"/books/{series_books[3]}/chapter-overview", params={"position": position}
        ).json()
        return [(chapter["series_volume"], chapter["summary"]) for chapter in overview["chapters"]]

    assert summaries(0) == [(1, "Kapitel aus Band 1."), (2, None), (None, None)]
    assert summaries(5) == [(1, "Kapitel aus Band 1."), (2, None), (None, "Kapitel aus Band 3.")]


def test_chapter_overview_shows_key_points_only_once_the_chapter_is_read(
    client: TestClient,
) -> None:
    book_id = create_lookup_book(client)
    _add_chapter_summary(client, book_id, 0, "Kapitel 1 erklärt.", ["Erstens.", "Zweitens."])
    _add_chapter_summary(client, book_id, 1, "Kapitel 2 erklärt.")

    def key_points(position: int) -> list[list[str]]:
        overview = client.get(
            f"/books/{book_id}/chapter-overview", params={"position": position}
        ).json()
        return [chapter["key_points"] for chapter in overview["chapters"]]

    assert key_points(1) == [[]]
    assert key_points(2) == [["Erstens.", "Zweitens."]]
    assert key_points(5) == [["Erstens.", "Zweitens."], []]


def test_notes_export_contains_only_the_summaries_visible_at_the_position(
    client: TestClient,
) -> None:
    book_id = _summarized_book(client)
    _add_chapter_summary(client, book_id, 1, "Kapitel 2 erklärt.")
    _add_chapter_summary(client, book_id, 0, "Kapitel 1 erklärt.", ["Erstens.", "Zweitens."])

    def export(position: int) -> tuple[list, list[str], list[str]]:
        data = client.get(f"/books/{book_id}/export", params={"position": position}).json()
        marta = next(e for e in data["entities"] if e["canonical_name"] == "Marta")
        return (
            [(c["index"], c["title"], c["summary"], c["key_points"]) for c in data["chapters"]],
            [s["text"] for s in data["story_summaries"]],
            [s["text"] for s in marta["summaries"]],
        )

    first = (0, "Anfang", "Kapitel 1 erklärt.", ["Erstens.", "Zweitens."])
    second = (1, "Später", "Kapitel 2 erklärt.", [])
    assert export(1) == ([], [], [])
    after_first = ([first], ["Handlung bis Kapitel 1."], ["Marta bis Kapitel 1."])
    assert export(2) == after_first
    assert export(4) == after_first
    assert export(5) == (
        [first, second],
        ["Handlung bis Kapitel 2."],
        ["Marta bis Kapitel 2."],
    )


def test_notes_export_labels_summaries_of_earlier_volumes(
    client: TestClient,
    series_books: dict[int, str],  # noqa: F811
) -> None:
    for volume in (1, 2, 4):
        _add_summary(client, series_books[volume], "Liora", 0, f"Liora in Band {volume}.")
        _add_summary(client, series_books[volume], None, 0, f"Handlung Band {volume}.")
        _add_chapter_summary(client, series_books[volume], 0, f"Kapitel aus Band {volume}.")

    response = client.get(f"/books/{series_books[2]}/export", params={"position": 0})
    data = response.json()

    liora = next(
        e for e in data["entities"] if e["canonical_name"] == "Liora" and e["type"] == "person"
    )
    assert [(s["text"], s["series_volume"]) for s in liora["summaries"]] == [
        ("Liora in Band 1.", 1)
    ]
    assert [(s["text"], s["series_volume"]) for s in data["story_summaries"]] == [
        ("Handlung Band 1.", 1)
    ]
    assert [(c["summary"], c["series_volume"]) for c in data["chapters"]] == [
        ("Kapitel aus Band 1.", 1)
    ]
    assert "Band 2." not in response.text
    assert "Band 4." not in response.text
