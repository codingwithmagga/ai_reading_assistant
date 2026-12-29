import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Entity, EntityLink, Series
from tests.test_series_lookup_api import _add_volume, _entity


def _volume_one(book, chapter) -> None:
    _entity(book, chapter, "Liora", facts=(("Liora aus Band 1.", 0),))
    _entity(book, chapter, "Mara", facts=(("Mara heilt Kranke.", 1),))
    _entity(book, chapter, "Tomas", facts=(("Tomas ist Schmied.", 2),))
    _entity(book, chapter, "Hafen", type="place")


def _volume_two(book, chapter) -> None:
    _entity(book, chapter, "Liora", facts=(("Eine andere Liora.", 0),))
    _entity(book, chapter, "Die Fremde", facts=(("Die Fremde heilt einen Jungen.", 1),))
    _entity(book, chapter, "Spätling", 2, facts=(("Der Spätling taucht auf.", 2),))
    _entity(book, chapter, "Bote", facts=(("Der Bote kommt.", 0),))
    _entity(book, chapter, "Kaimauer", type="place", facts=(("Die Kaimauer bröckelt.", 1),))


def _volume_three(book, chapter) -> None:
    _entity(book, chapter, "Mara", facts=(("Spoiler Band 3", 0),))
    _entity(book, chapter, "Fürstin", aliases=(("Schattenfürstin", 0),))


@pytest.fixture
def books(client: TestClient) -> dict[int, str]:
    with Session(client.app.state.test_engine) as session:
        series = Series(name="Die Saga")
        session.add(series)
        books = {
            1: _add_volume(session, series, 1, 4, _volume_one),
            2: _add_volume(session, series, 2, 3, _volume_two),
            3: _add_volume(session, series, 3, 2, _volume_three),
        }
        session.commit()
        return {volume: book.id for volume, book in books.items()}


def _entity_id(client: TestClient, book_id: str, name: str, type: str = "person") -> str:
    with Session(client.app.state.test_engine) as session:
        return session.scalar(
            select(Entity.id).where(
                Entity.book_id == book_id, Entity.canonical_name == name, Entity.type == type
            )
        )


def _entries(client: TestClient, book_id: str, position: int) -> list[dict]:
    response = client.get(f"/books/{book_id}/entities", params={"position": position})
    assert response.status_code == 200, response.text
    return response.json()


def _members(entry: dict) -> list[tuple[str, int | None]]:
    return [(member["canonical_name"], member["series_volume"]) for member in entry["members"]]


def _grouping(client: TestClient, book_id: str, position: int) -> list[list[tuple]]:
    return [_members(entry) for entry in _entries(client, book_id, position)]


def _post(client: TestClient, book_id: str, payload: dict):
    return client.post(f"/books/{book_id}/entity-links", json=payload)


def _links(client: TestClient, book_id: str, position: int) -> list[dict]:
    response = client.get(f"/books/{book_id}/entity-links", params={"position": position})
    assert response.status_code == 200, response.text
    return response.json()


def test_entries_list_their_linked_members(client: TestClient, books: dict[int, str]) -> None:
    grouping = _grouping(client, books[2], 2)

    assert [("Liora", 1), ("Liora", None)] in grouping
    assert [("Mara", 1)] in grouping
    assert [("Die Fremde", None)] in grouping
    assert _links(client, books[2], 2) == []


def test_split_detaches_a_wrong_automatic_link_and_can_be_undone(
    client: TestClient, books: dict[int, str]
) -> None:
    liora = _entity_id(client, books[2], "Liora")

    response = _post(client, books[2], {"kind": "split", "entity_id": liora, "position": 2})

    assert response.status_code == 201, response.text
    [link] = response.json()
    assert link["kind"] == "split"
    assert {
        (link["entity_a"]["canonical_name"], link["entity_a"]["series_volume"]),
        (link["entity_b"]["canonical_name"], link["entity_b"]["series_volume"]),
    } == {("Liora", 1), ("Liora", None)}
    grouping = _grouping(client, books[2], 2)
    assert [("Liora", 1)] in grouping
    assert [("Liora", None)] in grouping
    lookup = client.get(f"/books/{books[2]}/lookup", params={"q": "Liora", "position": 2})
    assert len(lookup.json()["matches"]) == 2
    assert [item["id"] for item in _links(client, books[2], 2)] == [link["id"]]

    deleted = client.delete(f"/books/{books[2]}/entity-links/{link['id']}", params={"position": 2})

    assert deleted.status_code == 204
    assert [("Liora", 1), ("Liora", None)] in _grouping(client, books[2], 2)
    assert _links(client, books[2], 2) == []


def test_merge_joins_differently_named_entries_in_every_read(
    client: TestClient, books: dict[int, str]
) -> None:
    fremde = _entity_id(client, books[2], "Die Fremde")
    mara = _entity_id(client, books[1], "Mara")

    response = _post(
        client,
        books[2],
        {"kind": "merge", "entity_id": fremde, "other_entity_id": mara, "position": 2},
    )

    assert response.status_code == 201, response.text
    entries = _entries(client, books[2], 2)
    merged = next(entry for entry in entries if entry["canonical_name"] == "Mara")
    assert _members(merged) == [("Mara", 1), ("Die Fremde", None)]
    assert [alias["alias"] for alias in merged["aliases"]] == ["Die Fremde"]
    assert not any(entry["canonical_name"] == "Die Fremde" for entry in entries)

    lookup = client.get(f"/books/{books[2]}/lookup", params={"q": "Die Fremde", "position": 2})
    [match] = lookup.json()["matches"]
    assert _members(match) == [("Mara", 1), ("Die Fremde", None)]
    assert [fact["text"] for fact in match["facts"]] == [
        "Mara heilt Kranke.",
        "Die Fremde heilt einen Jungen.",
    ]

    overview = client.get(f"/books/{books[2]}/chapter-overview", params={"position": 2}).json()
    fact_entities = {
        fact["text"]: fact["entity"]["canonical_name"]
        for chapter in overview["chapters"]
        for fact in chapter["facts"]
    }
    assert fact_entities["Die Fremde heilt einen Jungen."] == "Mara"

    recap = client.get(f"/books/{books[2]}/recap", params={"position": 2}).json()
    assert "Die Fremde" not in [item["canonical_name"] for item in recap["characters"]]

    export = client.get(f"/books/{books[2]}/export", params={"position": 2}).json()
    exported = next(item for item in export["entities"] if item["canonical_name"] == "Mara")
    assert [fact["text"] for fact in exported["facts"]] == [
        "Mara heilt Kranke.",
        "Die Fremde heilt einen Jungen.",
    ]


@pytest.mark.parametrize("type", ["place", "group", "object", "concept"])
def test_entries_of_every_type_can_be_merged_and_split(
    client: TestClient, books: dict[int, str], type: str
) -> None:
    with Session(client.app.state.test_engine) as session:
        session.add_all(
            [
                Entity(book_id=books[1], type=type, canonical_name="Alt", first_position=0),
                Entity(book_id=books[2], type=type, canonical_name="Neu", first_position=0),
            ]
        )
        session.commit()
    old = _entity_id(client, books[1], "Alt", type)
    new = _entity_id(client, books[2], "Neu", type)

    merged = _post(
        client,
        books[2],
        {"kind": "merge", "entity_id": new, "other_entity_id": old, "position": 2},
    )
    assert merged.status_code == 201, merged.text
    assert [("Alt", 1), ("Neu", None)] in _grouping(client, books[2], 2)

    split = _post(client, books[2], {"kind": "split", "entity_id": new, "position": 2})
    assert split.status_code == 201, split.text
    grouping = _grouping(client, books[2], 2)
    assert [("Alt", 1)] in grouping
    assert [("Neu", None)] in grouping


def test_merge_replaces_a_split_of_the_same_pair(client: TestClient, books: dict[int, str]) -> None:
    liora_two = _entity_id(client, books[2], "Liora")
    liora_one = _entity_id(client, books[1], "Liora")
    _post(client, books[2], {"kind": "split", "entity_id": liora_two, "position": 2})

    response = _post(
        client,
        books[2],
        {"kind": "merge", "entity_id": liora_two, "other_entity_id": liora_one, "position": 2},
    )

    assert response.status_code == 201, response.text
    assert [link["kind"] for link in _links(client, books[2], 2)] == ["merge"]
    assert [("Liora", 1), ("Liora", None)] in _grouping(client, books[2], 2)


def test_split_wins_over_a_chain_of_automatic_links(client: TestClient) -> None:
    def first(book, chapter) -> None:
        _entity(book, chapter, "Kai", aliases=(("der Seher", 0),))

    def second(book, chapter) -> None:
        _entity(book, chapter, "Kai")
        _entity(book, chapter, "Der Seher")

    with Session(client.app.state.test_engine) as session:
        series = Series(name="Kette")
        session.add(series)
        _add_volume(session, series, 1, 1, first)
        book = _add_volume(session, series, 2, 1, second)
        session.commit()
        book_id = book.id

    # Volume 1 joins both entities of volume 2 into one entry.
    assert _grouping(client, book_id, 0) == [[("Kai", 1), ("Der Seher", None), ("Kai", None)]]

    seher = _entity_id(client, book_id, "Der Seher")
    response = _post(client, book_id, {"kind": "split", "entity_id": seher, "position": 0})
    assert response.status_code == 201

    assert _grouping(client, book_id, 0) == [[("Kai", 1), ("Kai", None)], [("Der Seher", None)]]


def test_corrections_never_reveal_later_volumes_or_positions(
    client: TestClient, books: dict[int, str]
) -> None:
    mara_three = _entity_id(client, books[3], "Mara")
    fremde_two = _entity_id(client, books[2], "Die Fremde")
    spaetling = _entity_id(client, books[2], "Spätling")
    tomas = _entity_id(client, books[1], "Tomas")
    later = _post(
        client,
        books[3],
        {"kind": "merge", "entity_id": mara_three, "other_entity_id": fremde_two, "position": 1},
    )
    assert later.status_code == 201, later.text
    late_position = _post(
        client,
        books[2],
        {"kind": "merge", "entity_id": spaetling, "other_entity_id": tomas, "position": 2},
    )
    assert late_position.status_code == 201, late_position.text

    for position in (0, 1):
        links = _links(client, books[2], position)
        entries = _entries(client, books[2], position)
        text = json.dumps([links, entries], ensure_ascii=False)
        assert links == []
        assert "Spätling" not in text
        assert "Spoiler Band 3" not in text
        assert "Schattenfürstin" not in text
        assert [("Tomas", 1)] in [_members(entry) for entry in entries]
        assert [("Die Fremde", None)] in [_members(entry) for entry in entries]

    hidden = client.delete(
        f"/books/{books[2]}/entity-links/{late_position.json()[0]['id']}", params={"position": 1}
    )
    assert hidden.status_code == 404
    assert hidden.json()["detail"]["code"] == "entity_link_not_found"
    assert [link["id"] for link in _links(client, books[2], 2)] == [late_position.json()[0]["id"]]


def test_entities_of_later_volumes_or_positions_cannot_be_corrected(
    client: TestClient, books: dict[int, str]
) -> None:
    mara_three = _entity_id(client, books[3], "Mara")
    spaetling = _entity_id(client, books[2], "Spätling")
    tomas = _entity_id(client, books[1], "Tomas")

    for entity_id, other_id in ((tomas, mara_three), (spaetling, tomas)):
        response = _post(
            client,
            books[2],
            {"kind": "merge", "entity_id": entity_id, "other_entity_id": other_id, "position": 1},
        )
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "entity_link_entity_not_found"
        assert "Mara" not in response.text and "Spätling" not in response.text


@pytest.mark.parametrize(
    ("payload", "status", "code"),
    [
        ({"kind": "merge", "entity": "Liora@2", "other": "Bote@2"}, 409, "entity_link_same_book"),
        ({"kind": "merge", "entity": "Liora@2", "other": "Liora@1"}, 409, "entity_link_same_entry"),
        (
            {"kind": "merge", "entity": "Bote@2", "other": "Hafen@1"},
            409,
            "entity_link_type_mismatch",
        ),
        ({"kind": "split", "entity": "Bote@2"}, 409, "entity_link_not_linked"),
        ({"kind": "split", "entity": "Liora@2", "other": "Liora@1"}, 409, "entity_link_same_entry"),
        (
            {"kind": "split", "entity": "Bote@2", "other": "Hafen@1"},
            409,
            "entity_link_type_mismatch",
        ),
        ({"kind": "merge", "entity": "Bote@2"}, 422, "invalid_entity_link"),
    ],
)
def test_invalid_corrections_are_rejected(
    client: TestClient,
    books: dict[int, str],
    payload: dict,
    status: int,
    code: str,
) -> None:
    def resolve(reference: str) -> str:
        name, volume = reference.split("@")
        type = "place" if name == "Hafen" else "person"
        return _entity_id(client, books[int(volume)], name, type)

    body = {"kind": payload["kind"], "entity_id": resolve(payload["entity"]), "position": 2}
    if "other" in payload:
        body["other_entity_id"] = resolve(payload["other"])

    response = _post(client, books[2], body)

    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code
    assert _links(client, books[2], 2) == []


def test_corrections_survive_re_extraction_and_book_deletion_removes_them(
    client: TestClient, books: dict[int, str]
) -> None:
    fremde = _entity_id(client, books[2], "Die Fremde")
    mara = _entity_id(client, books[1], "Mara")
    _post(
        client,
        books[2],
        {"kind": "merge", "entity_id": fremde, "other_entity_id": mara, "position": 2},
    )
    with Session(client.app.state.test_engine) as session:
        # Re-extraction stores the entity again under a new id.
        session.execute(delete(Entity).where(Entity.id == fremde))
        session.add(
            Entity(book_id=books[2], type="person", canonical_name="Die Fremde", first_position=0)
        )
        session.commit()

    assert [("Mara", 1), ("Die Fremde", None)] in _grouping(client, books[2], 2)

    assert client.delete(f"/books/{books[1]}").status_code == 204
    with Session(client.app.state.test_engine) as session:
        assert session.scalars(select(EntityLink)).all() == []


def test_book_without_series_is_unchanged(client: TestClient) -> None:
    def single(book, chapter) -> None:
        _entity(book, chapter, "Ada", aliases=(("die Ärztin", 0),))
        _entity(book, chapter, "Ben")

    with Session(client.app.state.test_engine) as session:
        series = Series(name="Temporär")
        book = _add_volume(session, series, 1, 1, single)
        session.flush()
        book.series_membership = None
        session.commit()
        book_id = book.id

    entries = _entries(client, book_id, 0)
    assert [_members(entry) for entry in entries] == [[("Ada", None)], [("Ben", None)]]
    assert [entry["series_volume"] for entry in entries] == [None, None]
    response = _post(
        client,
        book_id,
        {
            "kind": "merge",
            "entity_id": _entity_id(client, book_id, "Ada"),
            "other_entity_id": _entity_id(client, book_id, "Ben"),
            "position": 0,
        },
    )
    assert response.json()["detail"]["code"] == "entity_link_same_book"
