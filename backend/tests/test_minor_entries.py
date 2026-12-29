import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.entry_importance import is_minor_entry
from app.models import Book, Chapter, Entity, Fact, Paragraph, Relationship, Series, SeriesVolume


@pytest.mark.parametrize(
    ("entity_type", "fact_count", "has_relationship", "minor"),
    [
        ("object", 0, False, True),
        ("place", 1, False, True),
        ("place", 2, False, False),
        ("object", 0, True, False),
        ("person", 0, False, False),
        ("concept", 1, False, False),
        ("term", 0, False, False),
    ],
)
def test_only_places_and_objects_with_few_notes_are_minor(
    entity_type: str, fact_count: int, has_relationship: bool, minor: bool
) -> None:
    assert (
        is_minor_entry(entity_type, fact_count=fact_count, has_relationship=has_relationship)
        is minor
    )


def add_book(
    session: Session, title: str, facts: dict[tuple[str, str], list[int]]
) -> tuple[Book, dict[str, Entity]]:
    """A book of six paragraphs with entities known from the start and facts at positions."""
    book = Book(title=title, source_hash=title[0] * 64, status="ready")
    chapter = Chapter(book=book, index=0, title="Eins", start_position=0, end_position=5)
    for position in range(6):
        book.paragraphs.append(
            Paragraph(chapter=chapter, position=position, text=f"Absatz {position}")
        )
    entities = {}
    for (entity_type, name), positions in facts.items():
        entity = Entity(book=book, type=entity_type, canonical_name=name, first_position=0)
        entities[name] = entity
        book.facts.extend(
            Fact(
                entity=entity,
                chapter=chapter,
                text=f"{name} {position}",
                position=position,
                source_excerpt=f"Absatz {position}",
                kind="description",
            )
            for position in positions
        )
    session.add(book)
    return book, entities


def minor_names(client: TestClient, book_id: str, position: int) -> set[str]:
    """The minor entries of the entity list, which the export has to agree with."""
    entities = client.get(f"/books/{book_id}/entities", params={"position": position}).json()
    export = client.get(f"/books/{book_id}/export", params={"position": position}).json()
    names = {entity["canonical_name"] for entity in entities if entity["minor"]}
    assert {item["canonical_name"] for item in export["entities"] if item["minor"]} == names
    assert len(export["entities"]) == len(entities)
    return names


def test_only_notes_up_to_the_position_decide_what_is_minor(client: TestClient) -> None:
    with Session(client.app.state.test_engine) as session:
        book, entities = add_book(
            session,
            "a",
            {
                ("person", "Marta"): [],
                ("object", "Wecker"): [0],
                ("place", "Hafen"): [0, 3],
                ("place", "Turm"): [],
            },
        )
        book.relationships.append(
            Relationship(
                entity_a=entities["Marta"], entity_b=entities["Turm"], label="wohnt in", position=4
            )
        )
        session.commit()
        book_id = book.id

    assert minor_names(client, book_id, 2) == {"Wecker", "Hafen", "Turm"}
    assert minor_names(client, book_id, 3) == {"Wecker", "Turm"}
    assert minor_names(client, book_id, 4) == {"Wecker"}

    lookup = client.get(f"/books/{book_id}/lookup", params={"q": "Wecker", "position": 2}).json()
    assert [match["entity"]["canonical_name"] for match in lookup["matches"]] == ["Wecker"]
    assert len(lookup["matches"][0]["facts"]) == 1


def test_an_entry_linked_across_volumes_counts_the_facts_of_all_of_them(
    client: TestClient,
) -> None:
    with Session(client.app.state.test_engine) as session:
        first, _ = add_book(session, "a", {("place", "Hafen"): [5], ("place", "Turm"): [5]})
        second, _ = add_book(session, "b", {("place", "Hafen"): [1]})
        series = Series(name="Reihe")
        session.add(series)
        session.flush()
        session.add_all(
            [
                SeriesVolume(series_id=series.id, book_id=first.id, volume=1),
                SeriesVolume(series_id=series.id, book_id=second.id, volume=2),
            ]
        )
        session.commit()
        second_id = second.id

    assert minor_names(client, second_id, 0) == {"Hafen", "Turm"}
    assert minor_names(client, second_id, 1) == {"Turm"}
