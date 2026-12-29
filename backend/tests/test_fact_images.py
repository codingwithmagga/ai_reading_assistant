"""Facts can point to an image of their block; the server checks every reference (#177)."""

import json
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Book, BookImage, Chapter, Fact, Paragraph
from app.note_images import image_references, is_image_caption
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from tests.api_helpers import TEST_PNG
from tests.test_openai_extractor import FakeResponses
from tests.test_preceding_text import EMPTY_ANSWER, _create_book, _run

TEXTS = [
    "Der Risikotrichter ordnet Risiken nach ihrer Größe.",
    "Die folgende Abbildung zeigt den Risikotrichter.",
    "Trichter mit drei Stufen\nAbb. 1: Der Risikotrichter",
    "",
    "Danach folgt ein neues Thema.",
]
FIGURE = [
    {"text": "Trichter mit drei Stufen", "image_id": "funnel", "width": 800, "height": 600},
    {"text": "Abb. 1: ", "caption": True},
    {"text": "Der Risikotrichter", "italic": True, "caption": True},
]
FACT = "Der Risikotrichter ordnet Risiken nach Größe."


def _fact(image_ref: str | None, text: str = FACT) -> dict:
    return {
        "entity_name": "Risikotrichter",
        "text": text,
        "source_excerpt": TEXTS[0],
        "kind": "definition",
        "image_ref": image_ref,
    }


def _answer(*facts: dict) -> dict:
    return {
        **EMPTY_ANSWER,
        "entities": [{"canonical_name": "Risikotrichter", "entity_type": "term"}],
        "facts": list(facts),
    }


def _illustrated_book(session: Session) -> Book:
    book = _create_book(session, [TEXTS])
    book.kind, book.subject = "nonfiction", "finance"
    book.paragraphs[2].rich_text = FIGURE
    book.paragraphs[3].rich_text = [{"text": "", "image_id": "plain"}]
    book.images.extend(
        BookImage(id=name, path=f"{name}.png", media_type="image/png", content=TEST_PNG)
        for name in ("funnel", "plain")
    )
    session.commit()
    return book


def _extract(session: Session, *facts: dict, **settings: object) -> tuple[Book, list[dict]]:
    book = _illustrated_book(session)
    values = {"extraction_max_paragraphs_per_block": 5, **settings}
    return book, _run(session, book, [_answer(*facts)], **values)


def _image_positions(session: Session) -> list[int | None]:
    return list(session.scalars(select(Fact.image_position).order_by(Fact.text)))


def test_image_paragraphs_are_sent_with_a_short_reference(session: Session) -> None:
    _, [payload] = _extract(session)

    assert payload["paragraphs"] == [
        {"text": TEXTS[0]},
        {"text": TEXTS[1]},
        {"text": TEXTS[2], "image_ref": "B1"},
        # Only the text around it can say what an image without a description shows.
        {"text": "", "image_ref": "B2"},
        {"text": TEXTS[4]},
    ]
    assert "image_ref" in payload["required_output_shape"]["facts"][0]


def test_a_fact_stores_the_position_of_its_image(session: Session) -> None:
    _extract(session, _fact("B1"))

    assert _image_positions(session) == [2]


@pytest.mark.parametrize("reference", ["B3", "B0", "p2", "funnel", "", "x" * 5_000, None])
def test_an_unknown_reference_is_dropped_and_the_fact_kept(
    session: Session, reference: str | None
) -> None:
    _, payloads = _extract(session, _fact(reference))

    assert len(payloads) == 1
    assert _image_positions(session) == [None]


def test_a_reference_is_valid_only_within_its_block(session: Session) -> None:
    book = _illustrated_book(session)
    # The images are in the second block, so the first one has no B1.
    _run(
        session,
        book,
        [_answer(_fact("B1")), EMPTY_ANSWER, EMPTY_ANSWER],
        extraction_max_paragraphs_per_block=2,
    )

    assert _image_positions(session) == [None]


def _request(session: Session, book: Book) -> dict:
    from app.config import Settings
    from app.extraction_jobs import create_extraction_job, process_extraction_job
    from tests.summary_fakes import RecordingSummarizer

    settings = Settings(
        _env_file=None, extraction_max_paragraphs_per_block=5, extraction_second_pass=False
    )
    responses = FakeResponses([json.dumps(_answer(_fact(None)))])
    process_extraction_job(
        session,
        create_extraction_job(session, book.id).id,
        extractor=OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses)),
        settings=settings,
        summarizer=RecordingSummarizer(),
    )
    return responses.requests[0]


@pytest.mark.parametrize("with_images", [True, False])
def test_only_a_block_with_images_mentions_them(session: Session, with_images: bool) -> None:
    book = _illustrated_book(session)
    if not with_images:
        for paragraph in book.paragraphs:
            paragraph.rich_text = None
        session.commit()

    request = _request(session, book)

    system = request["input"][0]["content"]
    assert ("You do not see the image" in system) is with_images
    assert ("image_ref" in json.dumps(request)) is with_images
    if with_images:
        fact_schema = request["text"]["schema"]["$defs"]["FactExtraction"]
        assert "image_ref" in fact_schema["required"]


@pytest.mark.parametrize(
    ("segments", "shows_an_image"),
    [
        (None, False),
        ([{"text": "Nur Text."}], False),
        # Alone in its paragraph even a small image is meant to be looked at.
        ([{"text": "", "image_id": "a", "width": 20, "height": 20}], True),
        ([{"text": "", "image_id": "a", "width": 20, "height": 20}, {"text": " Tipp:"}], False),
        ([{"text": "", "image_id": "a", "width": 800, "height": 30}, {"text": " = x"}], False),
        ([{"text": "", "image_id": "a", "width": 800, "height": 600}, {"text": "Abb. 1"}], True),
        ([{"text": "", "image_id": "a"}, {"text": "Abb. 1"}], True),
    ],
)
def test_small_images_within_a_text_are_no_illustrations(
    segments: list[dict] | None, shows_an_image: bool
) -> None:
    paragraph = Paragraph(position=7, text="x", rich_text=segments)

    assert image_references([paragraph]) == ({"B1": 7} if shows_an_image else {})


# The API, with the fact at position 0 and its image at position 2.


@pytest.fixture
def book_id(client: TestClient) -> str:
    with Session(client.app.state.test_engine) as session:
        return _extract(session, _fact("B1"))[0].id


def _images(client: TestClient, book_id: str, position: int) -> list[object]:
    """The fact's image in every response that carries facts."""

    def get(path: str, **params: object) -> dict:
        response = client.get(f"/books/{book_id}/{path}", params={"position": position, **params})
        assert response.status_code == 200
        if position < 2:
            assert "funnel" not in response.text
            assert "Trichter mit drei Stufen" not in response.text
        return response.json()

    return [
        get("lookup", q="Risikotrichter")["matches"][0]["facts"][0]["image"],
        get("chapter-overview")["chapters"][0]["facts"][0]["image"],
        get("export")["entities"][0]["facts"][0]["image"],
    ]


@pytest.mark.parametrize("position", [0, 1])
def test_an_image_after_the_position_never_reaches_the_client(
    client: TestClient, book_id: str, position: int
) -> None:
    assert _images(client, book_id, position) == [None, None, None]


@pytest.mark.parametrize("position", [2, 4])
def test_a_visible_image_comes_with_its_caption(
    client: TestClient, book_id: str, position: int
) -> None:
    for image in _images(client, book_id, position):
        assert image["position"] == 2
        assert [segment["text"] for segment in image["segments"]] == [
            "Trichter mit drei Stufen",
            "Abb. 1: ",
            "Der Risikotrichter",
        ]
        assert image["segments"][0]["image_id"] == "funnel"
        assert [segment["caption"] for segment in image["segments"]] == [False, True, True]


def _set_paragraph(client: TestClient, position: int, **values: object) -> None:
    with Session(client.app.state.test_engine) as session:
        paragraph = session.scalar(select(Paragraph).where(Paragraph.position == position))
        for name, value in values.items():
            setattr(paragraph, name, value)
        session.commit()


CAPTION = "Abbildung 5 : Der Risikotrichter"


@pytest.fixture
def separate_caption_id(client: TestClient, book_id: str) -> str:
    """Many books print the caption as a paragraph of its own below the image."""
    _set_paragraph(client, 2, text="", rich_text=[{"text": "", "image_id": "funnel"}])
    _set_paragraph(client, 3, text=CAPTION, rich_text=None)
    return book_id


def test_the_caption_can_be_the_paragraph_below(
    client: TestClient, separate_caption_id: str
) -> None:
    for image in _images(client, separate_caption_id, 3):
        assert image["position"] == 2
        assert [(item["text"], item["caption"]) for item in image["segments"]] == [
            ("", False),
            (CAPTION, True),
        ]


def test_a_caption_after_the_position_never_reaches_the_client(
    client: TestClient, separate_caption_id: str
) -> None:
    for image in _images(client, separate_caption_id, 2):
        assert [item["image_id"] for item in image["segments"]] == ["funnel"]
    for path, params in (
        ("lookup", {"q": "Risikotrichter"}), ("chapter-overview", {}), ("export", {}),
    ):  # fmt: skip
        response = client.get(
            f"/books/{separate_caption_id}/{path}", params={"position": 2, **params}
        )
        assert CAPTION not in response.text


def test_a_separate_caption_keeps_its_formatting(
    client: TestClient, separate_caption_id: str
) -> None:
    formatted = [{"text": "Abbildung 5 : ", "bold": True}, {"text": "Der Risikotrichter"}]
    _set_paragraph(client, 3, rich_text=formatted)

    [image, *_] = _images(client, separate_caption_id, 3)

    assert [(item["text"], item["bold"]) for item in image["segments"][1:]] == [
        ("Abbildung 5 : ", True),
        ("Der Risikotrichter", False),
    ]


@pytest.mark.parametrize(
    "values",
    [
        {"text": "Danach folgt ein neues Thema."},
        # The caption of the image it stands with, and the first cell of a table.
        {"rich_text": [{"text": CAPTION}, {"text": "", "image_id": "plain"}]},
        {"rich_text": [{"text": CAPTION, "row": 0, "column": 0}]},
    ],
)
def test_another_paragraph_below_is_no_caption(
    client: TestClient, separate_caption_id: str, values: dict
) -> None:
    _set_paragraph(client, 3, **values)

    for image in _images(client, separate_caption_id, 3):
        assert len(image["segments"]) == 1


def test_a_caption_of_the_next_chapter_is_not_used(
    client: TestClient, separate_caption_id: str
) -> None:
    with Session(client.app.state.test_engine) as session:
        book = session.scalars(select(Book)).one()
        book.chapters[0].end_position = 2
        moved = book.paragraphs[3:]
        chapter = Chapter(book=book, index=1, title="Zwei", start_position=3, end_position=4)
        for paragraph in moved:
            paragraph.chapter = chapter
        session.commit()

    for image in _images(client, separate_caption_id, 3):
        assert len(image["segments"]) == 1


def test_an_image_with_its_own_caption_takes_no_other(client: TestClient, book_id: str) -> None:
    _set_paragraph(client, 3, text="Abb. 2: Ein anderer Trichter", rich_text=None)

    for image in _images(client, book_id, 3):
        assert "Abb. 2: Ein anderer Trichter" not in [item["text"] for item in image["segments"]]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Abbildung 5 : Wertentwicklung", True),
        ("Abb. 2.3: Ein Trichter", True),
        ("Abb. 4a – Ein Trichter", True),
        ("Figure 1-2. A funnel", True),
        ("FIG. 7: A funnel", True),
        ("Abbildung 5 zeigt den Trichter.", False),
        ("Abbildung 5.3 zeigt den Trichter.", False),
        ("Abbildung 5 – 7 zeigen den Trichter.", False),
        ("Abbildung: Trichter", False),
        ("Wie Abbildung 5: sagt", False),
        ("Tabelle 5: Werte", False),
        ("Abbildung 5: " + "x" * 1_000, False),
    ],
)
def test_only_a_numbered_label_makes_a_caption(text: str, expected: bool) -> None:
    assert is_image_caption(Paragraph(position=3, text=text)) is expected


def test_only_the_image_of_a_table_or_text_is_returned(client: TestClient, book_id: str) -> None:
    with Session(client.app.state.test_engine) as session:
        paragraph = session.scalar(select(Paragraph).where(Paragraph.position == 2))
        paragraph.rich_text = [
            {"text": "Stufe", "row": 0, "column": 0, "header": True},
            {"text": "", "row": 1, "column": 0, "colspan": 2, "image_id": "funnel"},
        ]
        session.commit()

    [image, *_] = _images(client, book_id, 2)

    [segment] = image["segments"]
    assert (segment["image_id"], segment["row"], segment["colspan"]) == ("funnel", None, 1)


def test_a_backup_keeps_the_image_of_a_fact(client: TestClient, book_id: str) -> None:
    backup = client.get("/backup")
    assert backup.status_code == 200
    assert backup.json()["books"][0]["facts"][0]["image_position"] == 2

    with Session(client.app.state.test_engine) as session:
        session.scalars(select(Fact)).one().image_position = None
        session.commit()
    restored = client.post("/backup", files={"file": ("backup.json", backup.content)})

    assert restored.status_code == 200
    assert _images(client, book_id, 2)[0]["position"] == 2


def test_an_older_backup_restores_facts_without_images(client: TestClient, book_id: str) -> None:
    backup = client.get("/backup").json()
    del backup["books"][0]["facts"][0]["image_position"]

    restored = client.post("/backup", files={"file": ("backup.json", json.dumps(backup))})

    assert restored.status_code == 200
    assert _images(client, book_id, 2) == [None, None, None]


def test_a_backup_with_an_image_outside_the_chapter_is_refused(
    client: TestClient, book_id: str
) -> None:
    backup = client.get("/backup").json()
    backup["books"][0]["facts"][0]["image_position"] = 99

    refused = client.post("/backup", files={"file": ("backup.json", json.dumps(backup))})

    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "backup_notes_mismatch"
