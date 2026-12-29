"""The report-only check of stored facts and name assignments (issue 202)."""

import json
from typing import cast

import httpx
import pytest
from openai import AuthenticationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.extraction_check import (
    CheckReport,
    check_blocks,
    format_check_report,
    load_check_blocks,
    main,
)
from app.extraction_checker import (
    FactDoubt,
    InvalidCheckOutputError,
    NameDoubt,
    OpenAIExtractionChecker,
)
from app.models import (
    Base,
    Book,
    Chapter,
    Entity,
    EntityAlias,
    ExtractionCheckpoint,
    Fact,
    Job,
    Paragraph,
)
from app.openai_client import ResponsesAPI
from tests.test_openai_extractor import FakeResponses

NOTHING_DOUBTFUL = {"doubtful_facts": [], "doubtful_names": []}
TEXTS = [
    "Ein alter Gast sitzt am Fenster.",
    "Frau Berger, die Wirtin, reicht ihm Tee.",
    "Der Koch tritt ein. »Guten Abend, Gustav«, sagt Frau Berger.",
    "Gustav schließt die Küche ab.",
    "Später reist Frau Berger nach Lindau.",
]


def _create_book(session: Session) -> Book:
    """Three blocks: positions 0-1, 2-3, and 4 in a second chapter."""
    book = Book(title="Goldener Hirsch", source_hash="c" * 64, status="parsed")
    first = Chapter(book=book, index=0, start_position=0, end_position=3, title="Ankunft")
    second = Chapter(book=book, index=1, start_position=4, end_position=4, title="Abreise")
    for position, text in enumerate(TEXTS):
        chapter = first if position < 4 else second
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    session.add(book)
    session.flush()
    guest = Entity(book_id=book.id, type="person", canonical_name="alter Gast", first_position=0)
    landlady = Entity(
        book_id=book.id, type="person", canonical_name="Frau Berger", first_position=1
    )
    session.add_all([guest, landlady])
    session.flush()
    session.add_all(
        [
            EntityAlias(entity_id=landlady.id, alias="die Wirtin", first_position=1),
            EntityAlias(entity_id=guest.id, alias="Gustav", first_position=2),
            EntityAlias(entity_id=landlady.id, alias="die Reisende", first_position=4),
        ]
    )
    for entity, position, text, chapter in (
        (guest, 0, "Der alte Gast sitzt am Fenster.", first),
        (landlady, 1, "Frau Berger reicht dem Gast Tee.", first),
        (landlady, 2, "Frau Berger wird mit Gustav angesprochen.", first),
        (guest, 3, "Gustav schließt die Küche ab.", first),
        (landlady, 4, "Frau Berger reist nach Lindau.", second),
    ):
        session.add(
            Fact(
                book_id=book.id,
                entity_id=entity.id,
                chapter_id=chapter.id,
                position=position,
                kind="event",
                text=text,
                source_excerpt=TEXTS[position][:200],
            )
        )
    job = Job(book_id=book.id, type="extraction", status="completed")
    for chapter_index, block_index, start, count in ((0, 0, 0, 2), (0, 1, 2, 2), (1, 0, 4, 1)):
        job.extraction_checkpoints.append(
            ExtractionCheckpoint(
                chapter_index=chapter_index,
                block_index=block_index,
                first_paragraph_position=start,
                paragraph_count=count,
                result_json="{}",
            )
        )
    session.add(job)
    session.commit()
    return book


def _checker(
    responses: object, *, max_attempts: int = 1, model: str | None = None
) -> OpenAIExtractionChecker:
    settings = Settings(_env_file=None, openai_model="gpt-test", openai_max_attempts=max_attempts)
    return OpenAIExtractionChecker(settings, model=model, client=cast(ResponsesAPI, responses))


def _responses(*answers: dict | str) -> FakeResponses:
    return FakeResponses(
        [answer if isinstance(answer, str) else json.dumps(answer) for answer in answers]
    )


def _payloads(responses: FakeResponses) -> list[dict]:
    return [json.loads(request["input"][1]["content"]) for request in responses.requests]


def _check(session: Session, *answers: dict | str, max_attempts: int = 1) -> CheckReport:
    blocks = load_check_blocks(session, _create_book(session).id)
    return check_blocks(blocks, _checker(_responses(*answers), max_attempts=max_attempts))


def test_a_request_holds_its_block_and_nothing_from_later_blocks(session: Session) -> None:
    blocks = load_check_blocks(session, _create_book(session).id)
    responses = _responses(*[NOTHING_DOUBTFUL] * 3)

    check_blocks(blocks, _checker(responses))

    first, second, third = _payloads(responses)
    assert [paragraph["text"] for paragraph in first["paragraphs"]] == TEXTS[:2]
    assert [paragraph["text"] for paragraph in second["paragraphs"]] == TEXTS[2:4]
    assert "Gustav" not in json.dumps(first, ensure_ascii=False)
    assert "Lindau" not in json.dumps(second, ensure_ascii=False)
    assert "die Reisende" not in json.dumps(second, ensure_ascii=False)
    assert [fact["number"] for fact in second["facts"]] == [1, 2]
    assert second["facts"][1] == {
        "number": 2,
        "entity_name": "alter Gast",
        "text": "Gustav schließt die Küche ab.",
    }
    assert second["paragraphs"][0] == {"text": TEXTS[2]}
    assert third["chapter_title"] == "Abreise"


def test_a_name_is_checked_where_it_first_appears_with_earlier_facts_of_its_entity(
    session: Session,
) -> None:
    blocks = load_check_blocks(session, _create_book(session).id)
    responses = _responses(*[NOTHING_DOUBTFUL] * 3)

    check_blocks(blocks, _checker(responses))

    first, second, _ = _payloads(responses)
    assert [name["alias"] for name in first["names"]] == ["die Wirtin"]
    assert second["names"] == [
        {
            "number": 1,
            "alias": "Gustav",
            "entity_name": "alter Gast",
            "earlier_facts": ["Der alte Gast sitzt am Fenster."],
        }
    ]
    assert {"entity_name": "Frau Berger", "aliases": ["die Wirtin"]} in second["known_names"]


def test_entities_with_the_same_name_are_kept_apart(session: Session) -> None:
    book = _create_book(session)
    inn = Entity(book_id=book.id, type="place", canonical_name="alter Gast", first_position=2)
    session.add(inn)
    session.flush()
    session.add(EntityAlias(entity_id=inn.id, alias="das Gasthaus", first_position=2))
    session.commit()

    names = {name.alias: name for name in load_check_blocks(session, book.id)[1].names}

    assert names["das Gasthaus"].earlier_facts == ()
    assert names["Gustav"].earlier_facts == ("Der alte Gast sitzt am Fenster.",)


def test_doubtful_facts_and_names_are_reported_separately(session: Session) -> None:
    report = _check(
        session,
        NOTHING_DOUBTFUL,
        {
            "doubtful_facts": [{"number": 1, "reason": "wrong_person"}],
            "doubtful_names": [{"number": 1, "reason": "wrong_alias"}],
        },
        NOTHING_DOUBTFUL,
    )

    assert [(item.position, item.reason) for item in report.doubtful_facts] == [
        (2, FactDoubt.WRONG_PERSON)
    ]
    assert [(item.alias, item.entity_name, item.reason) for item in report.doubtful_names] == [
        ("Gustav", "alter Gast", NameDoubt.WRONG_ALIAS)
    ]
    assert (report.checked_facts, report.checked_names, report.checked_blocks) == (5, 3, 3)
    assert (report.input_tokens, report.output_tokens) == (36, 15)
    text = format_check_report(report)
    assert "facts: 1 of 5 doubtful (20 %)" in text
    assert "  wrong_person: 1" in text
    assert "names: 1 of 3 doubtful (33 %)" in text
    assert "  wrong_alias: 1" in text
    assert "2 | wrong_person | Frau Berger | Frau Berger wird mit Gustav angesprochen." in text
    assert "2 | wrong_alias | Gustav -> alter Gast" in text
    assert "tokens: 36 input, 15 output" in text


def test_unknown_numbers_are_counted_and_repeated_ones_reported_once(session: Session) -> None:
    report = _check(
        session,
        {
            "doubtful_facts": [
                {"number": 2, "reason": "wrong_content"},
                {"number": 2, "reason": "not_supported"},
                {"number": 0, "reason": "not_supported"},
                {"number": 99, "reason": "not_supported"},
            ],
            "doubtful_names": [{"number": 7, "reason": "not_a_name"}],
        },
        NOTHING_DOUBTFUL,
        NOTHING_DOUBTFUL,
    )

    assert [(item.position, item.reason) for item in report.doubtful_facts] == [
        (1, FactDoubt.WRONG_CONTENT)
    ]
    assert report.doubtful_names == []
    assert report.unknown_numbers == 3
    assert "unknown numbers: 3" in format_check_report(report)


def test_an_invalid_answer_is_corrected_with_a_second_attempt(session: Session) -> None:
    blocks = load_check_blocks(session, _create_book(session).id)[:1]
    responses = _responses(
        {"doubtful_facts": [{"number": 1, "reason": "boring"}], "doubtful_names": []},
        NOTHING_DOUBTFUL,
    )

    report = check_blocks(blocks, _checker(responses, max_attempts=2))

    assert report.failed_blocks == 0
    assert report.input_tokens == 24
    assert "reason" in responses.requests[1]["input"][-1]["content"]


def test_a_block_that_stays_invalid_is_counted_and_the_others_are_checked(
    session: Session,
) -> None:
    report = _check(session, "kein JSON", NOTHING_DOUBTFUL, NOTHING_DOUBTFUL)

    assert (report.checked_blocks, report.failed_blocks) == (2, 1)
    assert (report.checked_facts, report.checked_names) == (3, 2)
    assert report.input_tokens == 36
    assert "blocks: 2 of 3 checked, 1 failed" in format_check_report(report)


def test_the_checker_raises_after_its_last_attempt_with_the_tokens_spent(
    session: Session,
) -> None:
    block = load_check_blocks(session, _create_book(session).id)[0]

    with pytest.raises(InvalidCheckOutputError) as raised:
        _checker(_responses("{}", "{}"), max_attempts=2).check(block)

    assert (raised.value.input_tokens, raised.value.output_tokens) == (24, 10)


def test_blocks_without_facts_and_names_are_not_sent(session: Session) -> None:
    book = _create_book(session)
    for fact in session.scalars(select(Fact).where(Fact.position == 4)):
        session.delete(fact)
    for alias in session.scalars(select(EntityAlias).where(EntityAlias.first_position == 4)):
        session.delete(alias)
    session.commit()

    assert len(load_check_blocks(session, book.id)) == 2


def test_an_unknown_book_and_one_without_blocks_are_refused(session: Session) -> None:
    book = Book(title="Leer", source_hash="d" * 64, status="parsed")
    session.add(book)
    session.commit()

    with pytest.raises(LookupError, match="not found"):
        load_check_blocks(session, "missing")
    with pytest.raises(LookupError, match="no extracted blocks"):
        load_check_blocks(session, book.id)


def test_the_model_can_be_chosen_for_a_run(session: Session) -> None:
    block = load_check_blocks(session, _create_book(session).id)[0]
    default, chosen = _responses(NOTHING_DOUBTFUL), _responses(NOTHING_DOUBTFUL)

    _checker(default).check(block)
    _checker(chosen, model="gpt-strong").check(block)

    assert default.requests[0]["model"] == "gpt-test"
    assert chosen.requests[0]["model"] == "gpt-strong"


class _FailsAfterFirstBlock(FakeResponses):
    def create(self, **kwargs: object):
        if self.requests:
            request = httpx.Request("POST", "https://example.invalid")
            raise AuthenticationError(
                "invalid key", response=httpx.Response(401, request=request), body=None
            )
        return super().create(**kwargs)


@pytest.fixture
def session_factory() -> sessionmaker[Session]:
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


def _stored_rows(session_factory: sessionmaker[Session]) -> list[list[tuple]]:
    with session_factory() as session:
        return [
            [tuple(row) for row in session.execute(select(table).order_by(table.c.id))]
            for table in Base.metadata.sorted_tables
            if "id" in table.c
        ]


def test_the_command_reports_and_changes_no_data(
    session_factory: sessionmaker[Session], capsys: pytest.CaptureFixture[str]
) -> None:
    with session_factory() as session:
        book_id = _create_book(session).id
    before = _stored_rows(session_factory)
    doubtful = {
        "doubtful_facts": [{"number": 1, "reason": "not_supported"}],
        "doubtful_names": [{"number": 1, "reason": "wrong_alias"}],
    }
    checker = _checker(_responses(doubtful, doubtful, doubtful))

    exit_code = main([book_id], session_factory=session_factory, checker=checker)

    assert exit_code == 0
    assert "facts: 3 of 5 doubtful" in capsys.readouterr().out
    assert _stored_rows(session_factory) == before


def test_the_command_keeps_the_partial_report_when_openai_fails(
    session_factory: sessionmaker[Session], capsys: pytest.CaptureFixture[str]
) -> None:
    with session_factory() as session:
        book_id = _create_book(session).id
    checker = _checker(
        _FailsAfterFirstBlock(
            [
                json.dumps(
                    NOTHING_DOUBTFUL | {"doubtful_names": [{"number": 1, "reason": "wrong_alias"}]}
                )
            ]
        )
    )

    exit_code = main([book_id], session_factory=session_factory, checker=checker)

    output = capsys.readouterr()
    assert exit_code == 1
    assert "blocks: 1 of 3 checked, 0 failed" in output.out
    assert "die Wirtin -> Frau Berger" in output.out
    assert "AuthenticationError" in output.err


def test_the_command_lists_books_and_refuses_an_unknown_one(
    session_factory: sessionmaker[Session], capsys: pytest.CaptureFixture[str]
) -> None:
    with session_factory() as session:
        book_id = _create_book(session).id

    assert main([], session_factory=session_factory) == 0
    assert f"{book_id}  Goldener Hirsch" in capsys.readouterr().out
    assert main(["missing"], session_factory=session_factory) == 1
    assert "not found" in capsys.readouterr().err


def test_the_command_reports_a_missing_key(
    session_factory: sessionmaker[Session], capsys: pytest.CaptureFixture[str]
) -> None:
    with session_factory() as session:
        book_id = _create_book(session).id

    assert main([book_id], session_factory=session_factory) == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().err
