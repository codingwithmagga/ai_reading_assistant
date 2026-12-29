"""Entries that may be the same person: suggested to the reader, never merged by themselves."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.entity_resolution import known_entities_at_position
from app.extraction_reset import discard_extraction_range
from app.models import Entity, EntityLink, EntityMergeProposal, Series
from tests.test_series_lookup_api import _add_volume, _entity


def _book(client: TestClient, *people: tuple) -> str:
    """A book of five paragraphs; each person is (name, first position, *(alias, position))."""

    def build(book, chapter) -> None:
        for name, first_position, *aliases in people:
            _entity(book, chapter, name, first_position, aliases=tuple(aliases))

    with Session(client.app.state.test_engine) as session:
        series = Series(name="Einzeln")
        book = _add_volume(session, series, 1, 5, build)
        session.flush()
        book.series_membership = None
        session.commit()
        return book.id


def _suggestions(client: TestClient, book_id: str, position: int = 4) -> list[set[str]]:
    response = client.get(
        f"/books/{book_id}/entity-merge-suggestions", params={"position": position}
    )
    assert response.status_code == 200, response.text
    return [
        {item["entity_a"]["canonical_name"], item["entity_b"]["canonical_name"]}
        for item in response.json()
    ]


def _decide(client: TestClient, book_id: str, kind: str, names: tuple[str, str], position: int):
    with Session(client.app.state.test_engine) as session:
        ids = [
            session.scalars(
                select(Entity.id).where(Entity.book_id == book_id, Entity.canonical_name == name)
            ).one()
            for name in names
        ]
    return client.post(
        f"/books/{book_id}/entity-links",
        json={
            "kind": kind,
            "entity_id": ids[0],
            "other_entity_id": ids[1],
            "position": position,
        },
    )


def _entries(client: TestClient, book_id: str, position: int) -> list[set[str]]:
    response = client.get(f"/books/{book_id}/entities", params={"position": position})
    return [{member["canonical_name"] for member in entry["members"]} for entry in response.json()]


@pytest.mark.parametrize(
    "names",
    [
        ("Konrad Seiler", "Konrad"),
        ("Tante Olga", "Olga"),
        ("Frau Doktor Berger", "Clara Berger"),
        ("Herr Seiler", "Konrad Seiler"),
    ],
)
def test_a_shorter_form_of_a_name_is_suggested(client: TestClient, names: tuple[str, str]) -> None:
    book_id = _book(client, (names[0], 0), (names[1], 1), ("Mara", 0))

    assert _suggestions(client, book_id) == [set(names)]
    # The reader decides: nothing is merged yet.
    assert {names[0]} in _entries(client, book_id, 4)


@pytest.mark.parametrize(
    "names",
    [
        ("Herr Seiler", "Frau Seiler"),
        ("Konrad Seiler", "Clara Seiler"),
        ("Herr Seiler", "Frau Seiler", "Konrad Seiler"),
        ("Konrad", "Konrad Seiler", "Konrad Berger"),
        ("Frau Doktor", "Frau Doktor Berger"),
        ("der Mann", "der Mann am Tor"),
    ],
)
def test_family_members_and_unclear_names_are_not_suggested(
    client: TestClient, names: tuple[str, ...]
) -> None:
    book_id = _book(client, *((name, 0) for name in names))

    assert _suggestions(client, book_id) == []


def test_aliases_count_for_and_against_a_suggestion(client: TestClient) -> None:
    book_id = _book(
        client,
        ("Die Schmiedin", 0, ("Olga Winter", 0)),
        ("Olga", 1),
        ("Konrad Seiler", 0, ("Herr Seiler", 0)),
        ("Seiler", 1, ("Frau Seiler", 1)),
    )

    assert _suggestions(client, book_id) == [{"Die Schmiedin", "Olga"}]


def test_only_persons_are_compared_by_name(client: TestClient) -> None:
    def build(book, chapter) -> None:
        _entity(book, chapter, "Haus Seiler", type="place")
        _entity(book, chapter, "Seiler", type="place")
        _entity(book, chapter, "Konrad Seiler")

    with Session(client.app.state.test_engine) as session:
        book = _add_volume(session, Series(name="Orte"), 1, 2, build)
        session.commit()
        book_id = book.id

    assert _suggestions(client, book_id, 1) == []


def test_a_suggestion_shows_only_once_both_names_are_known(client: TestClient) -> None:
    book_id = _book(
        client, ("Der Fremde", 0, ("Konrad Seiler", 3)), ("Konrad", 1), ("Olga", 0), ("Mara", 0)
    )
    with Session(client.app.state.test_engine) as session:
        session.add(
            EntityMergeProposal.between(
                book_id=book_id, entity_type="person", names=("Olga", "Mara"), position=2
            )
        )
        session.commit()

    assert _suggestions(client, book_id, 1) == []
    assert _suggestions(client, book_id, 2) == [{"Olga", "Mara"}]
    assert _suggestions(client, book_id, 3) == [{"Olga", "Mara"}, {"Der Fremde", "Konrad"}]


def test_accepting_merges_from_the_reading_position_on(client: TestClient) -> None:
    book_id = _book(client, ("Konrad Seiler", 0), ("Konrad", 1))

    response = _decide(client, book_id, "merge", ("Konrad", "Konrad Seiler"), 3)

    assert response.status_code == 201, response.text
    [link] = response.json()
    assert (link["kind"], link["position"]) == ("merge", 3)
    assert _entries(client, book_id, 3) == [{"Konrad Seiler", "Konrad"}]
    assert _suggestions(client, book_id, 3) == []
    # What the reader learned at position 3 stays hidden before it.
    assert _entries(client, book_id, 2) == [{"Konrad Seiler"}, {"Konrad"}]
    with Session(client.app.state.test_engine) as session:
        [known] = known_entities_at_position(session, book_id, 3)
        assert known.aliases == ["Konrad"]

    undone = client.delete(f"/books/{book_id}/entity-links/{link['id']}", params={"position": 3})
    assert undone.status_code == 204
    assert _suggestions(client, book_id, 3) == [{"Konrad Seiler", "Konrad"}]


def test_accepting_earlier_moves_a_later_merge_forward(client: TestClient) -> None:
    book_id = _book(client, ("Konrad Seiler", 0), ("Konrad", 1))
    _decide(client, book_id, "merge", ("Konrad", "Konrad Seiler"), 4)

    response = _decide(client, book_id, "merge", ("Konrad", "Konrad Seiler"), 2)

    assert response.status_code == 201, response.text
    assert _entries(client, book_id, 2) == [{"Konrad Seiler", "Konrad"}]
    assert _entries(client, book_id, 1) == [{"Konrad Seiler"}, {"Konrad"}]


def test_rejecting_keeps_the_entries_apart(client: TestClient) -> None:
    book_id = _book(client, ("Konrad Seiler", 0), ("Konrad", 1))

    response = _decide(client, book_id, "split", ("Konrad", "Konrad Seiler"), 2)

    assert response.status_code == 201, response.text
    assert [(link["kind"], link["position"]) for link in response.json()] == [("split", None)]
    assert _suggestions(client, book_id) == []
    assert _entries(client, book_id, 4) == [{"Konrad Seiler"}, {"Konrad"}]


def test_entries_of_one_book_merge_only_when_suggested(client: TestClient) -> None:
    book_id = _book(client, ("Konrad Seiler", 0), ("Mara", 0))

    response = _decide(client, book_id, "merge", ("Konrad Seiler", "Mara"), 4)

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "entity_link_same_book"
    with Session(client.app.state.test_engine) as session:
        assert session.scalars(select(EntityLink)).all() == []


def test_discarding_a_range_drops_the_merge_accepted_in_it(client: TestClient) -> None:
    book_id = _book(client, ("Konrad Seiler", 0), ("Konrad", 1))
    _decide(client, book_id, "merge", ("Konrad", "Konrad Seiler"), 3)

    with Session(client.app.state.test_engine) as session:
        discard_extraction_range(session, book_id, min_chapter_index=0, max_chapter_index=0)
        assert session.scalars(select(EntityLink)).all() == []


def test_volumes_of_a_series(client: TestClient) -> None:
    """Entries of volume 1 are suggested in volume 2, but merged only from its end on."""

    def first(book, chapter) -> None:
        _entity(book, chapter, "Konrad Seiler")
        _entity(book, chapter, "Konrad")

    def second(book, chapter) -> None:
        _entity(book, chapter, "Konrad")
        _entity(book, chapter, "Olga Winter", 1)

    def third(book, chapter) -> None:
        _entity(book, chapter, "Olga")

    with Session(client.app.state.test_engine) as session:
        series = Series(name="Saga")
        books = [
            _add_volume(session, series, volume, 3, build)
            for volume, build in ((1, first), (2, second), (3, third))
        ]
        session.commit()
        ids = [book.id for book in books]

    assert _suggestions(client, ids[1], 0) == [{"Konrad Seiler", "Konrad"}]
    later = client.get(f"/books/{ids[1]}/entity-merge-suggestions", params={"position": 2})
    assert "Olga" not in json.dumps(later.json())
    assert _suggestions(client, ids[2], 0) == [
        {"Konrad Seiler", "Konrad"},
        {"Olga Winter", "Olga"},
    ]

    response = _decide(client, ids[0], "merge", ("Konrad", "Konrad Seiler"), 0)
    assert response.json()[0]["position"] == 0
    client.delete(
        f"/books/{ids[0]}/entity-links/{response.json()[0]['id']}", params={"position": 0}
    )

    with Session(client.app.state.test_engine) as session:
        konrad = session.scalars(
            select(Entity.id).where(Entity.book_id == ids[1], Entity.canonical_name == "Konrad")
        ).one()
        seiler = session.scalars(
            select(Entity.id).where(
                Entity.book_id == ids[0], Entity.canonical_name == "Konrad Seiler"
            )
        ).one()
    response = client.post(
        f"/books/{ids[1]}/entity-links",
        json={"kind": "merge", "entity_id": konrad, "other_entity_id": seiler, "position": 0},
    )
    assert response.status_code == 201, response.text
    assert {"Konrad Seiler", "Konrad"} in _entries(client, ids[1], 0)
    assert _entries(client, ids[0], 1) == [{"Konrad"}, {"Konrad Seiler"}]
