"""A first or last name alone brings the known person into the extraction context."""

import pytest
from sqlalchemy.orm import Session

from app.entity_resolution import known_entities_at_position
from app.models import Book, EntityAlias
from tests.test_series_extraction_context import _book, _entity


@pytest.fixture
def book(session: Session) -> Book:
    """Early places fill the context before any later person gets a place."""
    book = _book(session, "gasthaus", [f"Absatz {number}." for number in range(6)])
    for name in ("Ahorn", "Birkenau", "Cedernheim"):
        _entity(book, name, type="place")
    return book


def _context(
    session: Session, book: Book, block_text: str, *, limit: int = 3, main_limit: int = 0
) -> list[str]:
    session.commit()
    return [
        entity.canonical_name
        for entity in known_entities_at_position(
            session,
            book.id,
            3,
            block_text=block_text,
            entity_limit=limit,
            main_entity_limit=main_limit,
        )
    ]


@pytest.mark.parametrize(
    ("name", "block_text"),
    [
        ("Konrad Seiler", "Da kam Konrad herein."),
        ("Konrad Seiler", "Konrads Hut lag am Boden."),
        ("Konrad Seiler", "Seiler schwieg."),
        ("Tante Olga", "»Olga!«, rief jemand."),
        ("Professor Berger", "Gezeichnet: Clara Berger"),
        ("Jean-Luc Moreau", "Jean-Luc lachte."),
    ],
)
def test_a_part_of_the_name_brings_the_person_into_the_context(
    session: Session, book: Book, name: str, block_text: str
) -> None:
    _entity(book, name, first_position=2)

    assert name in _context(session, book, block_text)


def test_a_part_of_an_alias_counts_as_well(session: Session, book: Book) -> None:
    person = _entity(book, "Landstreicher", first_position=2)
    person.aliases.append(EntityAlias(alias="Jonas Weidner", first_position=3))

    assert "Landstreicher" in _context(session, book, "Jonas trat ein.")


def test_a_part_of_an_alias_from_a_later_paragraph_does_not_count(
    session: Session, book: Book
) -> None:
    person = _entity(book, "Landstreicher", first_position=2)
    person.aliases.append(EntityAlias(alias="Jonas Weidner", first_position=4))

    assert "Landstreicher" not in _context(session, book, "Jonas trat ein.")


@pytest.mark.parametrize(
    ("name", "block_text"),
    [
        ("Professor Berger", "Der Professor las."),
        ("Tante Olga", "Die Tante kam zu Besuch."),
        ("Mrs. Miller", "Mrs. Jones waved."),
        ("Karl von Stein", "Er kam von weit her."),
        ("Clara Berg", "Er stieg über die Berge und sah das Bergwerk."),
        ("Ernst Klein", "Er blieb ernst, und das Haus war klein."),
        ("Al Bo", "Al kam."),
    ],
)
def test_titles_and_other_words_do_not_count(
    session: Session, book: Book, name: str, block_text: str
) -> None:
    _entity(book, name, first_position=2)

    assert name not in _context(session, book, block_text)


def test_only_people_are_recognised_by_a_part_of_their_name(session: Session, book: Book) -> None:
    _entity(book, "Goldener Hirsch", type="place", first_position=2)

    assert "Goldener Hirsch" not in _context(session, book, "Ein Hirsch stand im Wald.")


def test_complete_names_and_main_people_come_before_partial_matches(
    session: Session, book: Book
) -> None:
    _entity(book, "Konrad Seiler", first_position=1)
    _entity(book, "Emil", first_position=2)
    _entity(book, "Nora", first_position=2, facts=3)

    known = _context(session, book, "Konrad traf Emil.", limit=2, main_limit=1)

    assert known == ["Emil", "Nora"]


def test_family_members_with_the_same_last_name_stay_separate_entries(
    session: Session, book: Book
) -> None:
    for name in ("Herr Seiler", "Frau Seiler", "Konrad Seiler"):
        _entity(book, name, first_position=2)

    known = _context(session, book, "Seiler schwieg.")

    assert sorted(known) == ["Frau Seiler", "Herr Seiler", "Konrad Seiler"]
