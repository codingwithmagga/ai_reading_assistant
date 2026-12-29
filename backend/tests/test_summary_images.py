"""An entry's summary may show images of its own facts, and nothing else (#177)."""

import json
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    Book,
    Chapter,
    ChapterSummary,
    EntitySummary,
    Fact,
    Paragraph,
    SummaryCheckpoint,
)
from app.note_images import replace_image_markers
from app.openai_client import ResponsesAPI
from app.schemas import BookKind
from app.summaries import summarize_chapter
from app.summarizer import InvalidSummaryOutputError, OpenAIChapterSummarizer
from app.summary_schemas import EntitySummaryInput
from tests.test_fact_images import _extract, _fact, _illustrated_book
from tests.test_openai_extractor import FakeResponses
from tests.test_preceding_text import EMPTY_ANSWER, _run

TEXT = "Der Risikotrichter ordnet Risiken."


def _answer(
    *texts: str, story: str | None = None, chapter: str | None = None, novel: bool = False
) -> str:
    """One summary per entry, in the order of the request."""
    answer = {
        "entities": [
            {"entity_ref": f"e{number}", "summary": text} for number, text in enumerate(texts)
        ],
        "story_summary": story,
        "chapter_summary": chapter,
    }
    if not novel:
        answer["key_points"] = None if chapter is None else [chapter]
    return json.dumps(answer)


def _summarize(session: Session, book: Book, *answers: str, chapter: int = 0) -> list[dict]:
    """Write the summaries of a chapter again and return the requests."""
    settings = Settings(_env_file=None, openai_max_attempts=len(answers))
    responses = FakeResponses(list(answers))
    target = session.scalars(
        select(Chapter).where(Chapter.book_id == book.id, Chapter.index == chapter)
    ).one()
    for checkpoint in session.scalars(select(SummaryCheckpoint)):
        session.delete(checkpoint)
    session.flush()
    summarize_chapter(
        session,
        book,
        target,
        OpenAIChapterSummarizer(settings, client=cast(ResponsesAPI, responses)),
        settings,
    )
    session.commit()
    return responses.requests


def _stored(session: Session) -> str:
    return session.scalars(
        select(EntitySummary.text).where(EntitySummary.entity_id.is_not(None))
    ).one()


def _illustrated(session: Session, *facts: dict) -> Book:
    """A book whose facts point to images; it has no narration, so only entries are written."""
    return _extract(session, *(facts or (_fact("B1"),)))[0]


def test_the_model_gets_the_images_of_the_supplied_facts(session: Session) -> None:
    book = _illustrated(session)

    [request] = _summarize(session, book, _answer(TEXT))

    [entity] = json.loads(request["input"][1]["content"])["entities"]
    assert entity["new_facts"][0]["image_ref"] == "B1"
    assert entity["images"] == [
        {"image_ref": "B1", "description": "Trichter mit drei Stufen\nAbb. 1: Der Risikotrichter"}
    ]
    assert "[[Bild:" in request["input"][0]["content"]


def test_the_model_gets_a_caption_below_the_image(session: Session) -> None:
    book = _illustrated(session)
    book.paragraphs[2].text = ""
    book.paragraphs[2].rich_text = [{"text": "", "image_id": "funnel"}]
    book.paragraphs[3].text = "Abbildung 5 : Der Risikotrichter"
    book.paragraphs[3].rich_text = None
    session.commit()

    [request] = _summarize(session, book, _answer(TEXT))

    [entity] = json.loads(request["input"][1]["content"])["entities"]
    assert entity["images"] == [
        {"image_ref": "B1", "description": "Abbildung 5 : Der Risikotrichter"}
    ]


def test_a_request_without_images_does_not_mention_them(session: Session) -> None:
    book = _illustrated(session, _fact(None))

    [request] = _summarize(session, book, _answer(TEXT))

    assert "image" not in json.dumps(request["input"])
    assert "Bild:" not in json.dumps(request["input"])


def test_a_marker_is_stored_with_the_position_of_its_image(session: Session) -> None:
    book = _illustrated(session)

    _summarize(session, book, _answer(f"{TEXT} [[Bild:B1]] Er hat Stufen."))

    assert _stored(session) == f"{TEXT} [[Bild:2]] Er hat Stufen."


@pytest.mark.parametrize(
    "marker",
    ["[[Bild:B2]]", "[[Bild:B99]]", "[[Bild:2]]", "[[Bild:]]", "[[bild: xyz ]]", "[Bild:B7]",
     "[[Image:B2]]", "[[Bild:javascript:alert(1)]]"],
)  # fmt: skip
def test_invented_and_foreign_markers_are_removed(session: Session, marker: str) -> None:
    # B2 is an image of the book, but no supplied fact of the entry points to it.
    book = _illustrated(session)

    _summarize(session, book, _answer(f"{TEXT} {marker} Er hat Stufen {marker}."))

    assert _stored(session) == f"{TEXT} Er hat Stufen."


def test_an_image_of_another_entry_is_removed(session: Session) -> None:
    facts = [_fact("B1"), {**_fact("B2", "Der Puffer deckt Risiken."), "entity_name": "Risiken"}]
    book = _illustrated_book(session)
    answer = {
        **EMPTY_ANSWER,
        "entities": [
            {"canonical_name": name, "entity_type": "term"}
            for name in ("Risikotrichter", "Risiken")
        ],
        "facts": facts,
    }
    _run(session, book, [answer], extraction_max_paragraphs_per_block=5)
    text = "Text. [[Bild:B1]] [[Bild:B2]]"

    [request] = _summarize(
        session,
        book,
        _answer(text, text),
    )

    entities = json.loads(request["input"][1]["content"])["entities"]
    own_refs = [entity["images"][0]["image_ref"] for entity in entities]
    assert sorted(own_refs) == ["B1", "B2"]
    stored = session.scalars(select(EntitySummary).where(EntitySummary.entity_id.is_not(None)))
    for summary in stored:
        [fact] = session.scalars(select(Fact).where(Fact.entity_id == summary.entity_id))
        assert summary.text == f"Text. [[Bild:{fact.image_position}]]"


def test_a_summary_of_only_a_marker_is_asked_for_again(session: Session) -> None:
    book = _illustrated(session)

    requests = _summarize(session, book, _answer("[[Bild:B9]]"), _answer(TEXT))

    assert len(requests) == 2
    assert _stored(session) == TEXT


def test_story_chapter_and_key_points_keep_no_marker(session: Session) -> None:
    book = _illustrated(session)
    checkpoint = book.jobs[0].extraction_checkpoints[0]
    result = {**json.loads(checkpoint.result_json), "block_summary": "Es geht um Risiken."}
    checkpoint.result_json = json.dumps(result)
    session.commit()

    marked = "Es geht um Risiken. [[Bild:B1]]"
    _summarize(session, book, _answer(TEXT, story=marked, chapter=marked))

    story = session.scalars(
        select(EntitySummary.text).where(EntitySummary.entity_id.is_(None))
    ).one()
    chapter = session.scalars(select(ChapterSummary)).one()
    assert [story, chapter.text, *chapter.key_points] == ["Es geht um Risiken."] * 3


def test_a_novel_keeps_the_image_of_the_previous_summary(session: Session) -> None:
    """A novel's entry is merged from its previous summary, whose facts are not sent again."""
    book = _illustrated(session)
    book.kind, book.subject = "fiction", None
    entity = session.scalars(select(Fact)).one().entity
    later = Chapter(book=book, index=1, title="Zwei", start_position=5, end_position=5)
    book.paragraphs.append(Paragraph(chapter=later, position=5, text="Der Risikotrichter."))
    session.flush()
    _summarize(session, book, _answer(f"{TEXT} [[Bild:B1]]", novel=True))
    session.add(
        Fact(
            book_id=book.id,
            entity_id=entity.id,
            chapter_id=later.id,
            position=5,
            text="Er taucht wieder auf.",
            source_excerpt="Der Risikotrichter.",
            kind="event",
        )
    )
    session.flush()

    [request] = _summarize(
        session,
        book,
        _answer(f"{TEXT} [[Bild:B1]] Er taucht auf.", story="Geschichte.", novel=True),
        chapter=1,
    )

    [sent] = json.loads(request["input"][1]["content"])["entities"]
    assert sent["previous_summary"] == f"{TEXT} [[Bild:B1]]"
    assert [image["image_ref"] for image in sent["images"]] == ["B1"]
    texts = session.scalars(
        select(EntitySummary.text)
        .where(EntitySummary.entity_id == entity.id)
        .order_by(EntitySummary.position)
    ).all()
    assert texts == [f"{TEXT} [[Bild:2]]", f"{TEXT} [[Bild:2]] Er taucht auf."]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A.\n\n[[Bild:B9]]\n\nB.", "A.\n\nB."),
        ("A [[Bild:B9]], B.", "A, B."),
        ("[[Bild:B9]] A.", "A."),
        ("A. [[Bild:B1]] B. [[Bild:B1]]", "A. [[Bild:7]] B."),
        ("Typ List[Image] und a[[0]].", "Typ List[Image] und a[[0]]."),
    ],
)
def test_replacing_markers_leaves_clean_text(text: str, expected: str) -> None:
    assert replace_image_markers(text, {"B1": "7"}) == expected


# The API


def _book_with_summary(client: TestClient, text: str) -> str:
    with Session(client.app.state.test_engine) as session:
        book = _illustrated(session)
        _summarize(session, book, _answer(TEXT))
        session.scalars(select(EntitySummary)).one().text = text
        session.commit()
        return book.id


def _summaries(client: TestClient, book_id: str) -> list[dict]:
    def get(path: str, **params: object) -> object:
        response = client.get(f"/books/{book_id}/{path}", params={"position": 4, **params})
        assert response.status_code == 200
        return response.json()

    return [
        get("entities")[0]["summaries"][0],
        get("lookup", q="Risikotrichter")["matches"][0]["summaries"][0],
        get("export")["entities"][0]["summaries"][0],
    ]


def test_a_summary_comes_with_its_images(client: TestClient) -> None:
    book_id = _book_with_summary(client, f"{TEXT} [[Bild:2]]")

    for summary in _summaries(client, book_id):
        assert summary["text"] == f"{TEXT} [[Bild:2]]"
        [image] = summary["images"]
        assert (image["position"], image["segments"][0]["image_id"]) == (2, "funnel")


def test_a_marker_without_an_image_never_reaches_the_client(client: TestClient) -> None:
    # Position 1 has no image; 99 is no paragraph of the book.
    book_id = _book_with_summary(client, f"{TEXT} [[Bild:1]] [[Bild:99]]")

    for summary in _summaries(client, book_id):
        assert (summary["text"], summary["images"]) == (TEXT, [])


def test_an_image_after_the_summary_never_reaches_the_client(client: TestClient) -> None:
    book_id = _book_with_summary(client, f"{TEXT} [[Bild:2]]")
    with Session(client.app.state.test_engine) as session:
        session.scalars(select(EntitySummary)).one().position = 1
        session.commit()

    for summary in _summaries(client, book_id):
        assert (summary["text"], summary["images"]) == (TEXT, [])


def test_an_answer_of_only_markers_stays_invalid() -> None:
    summarizer = OpenAIChapterSummarizer(
        Settings(_env_file=None, openai_max_attempts=1),
        client=cast(ResponsesAPI, FakeResponses([_answer("[[Bild:B1]]")])),
    )
    entity = EntitySummaryInput.model_validate(
        {
            "reference": "e0",
            "canonical_name": "X",
            "entity_type": "term",
            "aliases": [],
            "previous_summary": None,
            "new_facts": [{"text": "X.", "kind": "claim", "chapter_index": 0}],
        }
    )
    with pytest.raises(InvalidSummaryOutputError):
        summarizer.summarize_with_usage(
            kind=BookKind.NONFICTION,
            author=None,
            chapter_title=None,
            chapters=[],
            entities=[entity],
            story=None,
            write_chapter_summary=False,
        )
