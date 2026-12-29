"""A block's request holds the last paragraphs before it, for understanding only (#221)."""

import json
from typing import cast

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.extraction_prompt import extraction_system_prompt
from app.models import Book, Chapter, Fact, Paragraph
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from app.schemas import BookKind, BookSubject
from tests.summary_fakes import RecordingSummarizer
from tests.test_openai_extractor import FakeResponses

CHAPTERS = [
    [
        "Clara betrat das Gasthaus am Hafen.",
        "Der Wirt zeigte ihr zwei Zimmer.",
        "Zimmer vierzig blieb verschlossen.",
        "Clara trug den Koffer nach oben.",
        "Sie sah lange aus dem Fenster.",
    ],
    ["Am Morgen regnete es.", "Clara blieb im Bett."],
]
EMPTY_ANSWER = {
    "entities": [],
    "aliases": [],
    "facts": [],
    "relationships": [],
    "block_summary": None,
}


def _create_book(session: Session, chapters: list[list[str]] = CHAPTERS) -> Book:
    book = Book(title="Hafen", source_hash="f" * 64, status="parsed")
    position = 0
    for index, texts in enumerate(chapters):
        chapter = Chapter(
            book=book,
            index=index,
            title=f"Kapitel {index}",
            start_position=position,
            end_position=position + len(texts) - 1,
        )
        for text in texts:
            book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
            position += 1
    session.add(book)
    session.commit()
    return book


def _run(session: Session, book: Book, answers: list[dict], **overrides: object) -> list[dict]:
    """The user payloads of all requests, in order."""
    values: dict[str, object] = {
        "extraction_max_paragraphs_per_block": 2,
        "extraction_max_block_characters": 5_000,
        "extraction_second_pass": False,
        "openai_max_attempts": 1,
        **overrides,
    }
    settings = Settings(_env_file=None, **values)  # type: ignore[arg-type]
    responses = FakeResponses([json.dumps(answer) for answer in answers])
    job = create_extraction_job(session, book.id)
    process_extraction_job(
        session,
        job.id,
        extractor=OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses)),
        settings=settings,
        summarizer=RecordingSummarizer(),
    )
    return [
        json.loads(next(m["content"] for m in request["input"] if m["role"] == "user"))
        for request in responses.requests
    ]


def test_each_block_gets_the_paragraphs_right_before_it_in_reading_order(
    session: Session,
) -> None:
    first, second = CHAPTERS

    payloads = _run(
        session, _create_book(session), [EMPTY_ANSWER] * 4, extraction_preceding_paragraphs=3
    )

    assert [payload.get("preceding_paragraphs") for payload in payloads] == [
        None,
        first[0:2],
        first[1:4],
        # A new chapter starts without text of the chapter before it.
        None,
    ]
    assert [[p["text"] for p in payload["paragraphs"]] for payload in payloads] == [
        first[0:2],
        first[2:4],
        first[4:],
        second,
    ]


def test_five_paragraphs_are_sent_by_default(session: Session) -> None:
    texts = [f"Absatz {number}." for number in range(8)]

    payloads = _run(
        session,
        _create_book(session, [texts]),
        [EMPTY_ANSWER] * 2,
        extraction_max_paragraphs_per_block=7,
    )

    assert payloads[1]["preceding_paragraphs"] == texts[2:7]


def test_zero_paragraphs_turn_it_off(session: Session) -> None:
    payloads = _run(
        session, _create_book(session), [EMPTY_ANSWER] * 4, extraction_preceding_paragraphs=0
    )

    assert all("preceding_paragraphs" not in payload for payload in payloads)


@pytest.mark.parametrize(
    ("lengths", "sent"),
    [
        ([1_500, 600, 1_400], 2),  # 2,000 characters are allowed exactly
        ([100, 1_500, 600], 1),  # stops at the first that does not fit, so no gap arises
        ([100, 100, 2_001], 0),
    ],
)
def test_long_paragraphs_are_left_out_whole(
    session: Session, lengths: list[int], sent: int
) -> None:
    before = [str(index) * length for index, length in enumerate(lengths)]

    payloads = _run(
        session,
        _create_book(session, [[*before, "Clara blieb."]]),
        [EMPTY_ANSWER] * 2,
        extraction_max_paragraphs_per_block=3,
    )

    assert payloads[1].get("preceding_paragraphs", []) == before[len(before) - sent :]


def test_the_second_pass_gets_the_same_paragraphs(session: Session) -> None:
    payloads = _run(
        session,
        _create_book(session, [CHAPTERS[0][:4]]),
        [EMPTY_ANSWER] * 4,
        extraction_second_pass=True,
    )

    assert "already_extracted_facts" in payloads[3]
    assert payloads[2]["preceding_paragraphs"] == CHAPTERS[0][:2]
    assert payloads[3]["preceding_paragraphs"] == CHAPTERS[0][:2]


def test_a_fact_needs_a_quote_from_the_block_itself(session: Session) -> None:
    book = _create_book(session, [CHAPTERS[0][:4]])
    fact = {"entity_name": "Clara", "kind": "event"}
    from_before = {
        **fact,
        "text": "Clara betritt das Gasthaus.",
        "source_excerpt": "Clara betrat das Gasthaus am Hafen.",
    }
    across_the_boundary = {
        **fact,
        "text": "Der Wirt zeigt Clara Zimmer; sie trägt den Koffer nach oben.",
        "source_excerpt": "Der Wirt zeigte ihr zwei Zimmer. … Clara trug den Koffer nach oben.",
    }
    from_block = {
        **fact,
        "text": "Clara trägt den Koffer nach oben.",
        "source_excerpt": "Clara trug den Koffer nach oben.",
    }
    answer = {
        **EMPTY_ANSWER,
        "entities": [{"canonical_name": "Clara", "entity_type": "person"}],
        "facts": [from_before, across_the_boundary, from_block],
    }

    _run(session, book, [EMPTY_ANSWER, answer])

    stored = session.execute(select(Fact.text, Fact.position).order_by(Fact.position)).all()
    # The spanning fact is placed at the quote inside the block, so it never shows too early.
    assert {tuple(row) for row in stored} == {
        (across_the_boundary["text"], 3),
        (from_block["text"], 3),
    }


@pytest.mark.parametrize(
    ("kind", "subject"),
    [(BookKind.FICTION, None), (BookKind.NONFICTION, BookSubject.PROGRAMMING)],
)
def test_prompt_allows_the_preceding_text_for_understanding_only(
    kind: BookKind, subject: BookSubject | None
) -> None:
    prompt = " ".join(extraction_system_prompt(kind, subject).split())

    assert "preceding_paragraphs" in prompt
    assert "Never quote them" in prompt


def test_both_passes_of_nonfiction_and_its_summaries_get_the_authors(session: Session) -> None:
    book = _create_book(session, [CHAPTERS[0][:2]])
    book.kind, book.subject, book.author = "nonfiction", "finance", "Olaf Eins, Gerd Zwei"
    session.commit()
    settings = Settings(_env_file=None, extraction_second_pass=True, openai_max_attempts=1)
    responses = FakeResponses([json.dumps(EMPTY_ANSWER)] * 2)
    summarizer = RecordingSummarizer()
    job = create_extraction_job(session, book.id)

    process_extraction_job(
        session,
        job.id,
        extractor=OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses)),
        settings=settings,
        summarizer=summarizer,
    )

    payloads = [json.loads(request["input"][1]["content"]) for request in responses.requests]
    assert [payload["book_author"] for payload in payloads] == ["Olaf Eins, Gerd Zwei"] * 2
    assert all(call["author"] == book.author for call in summarizer.calls)
