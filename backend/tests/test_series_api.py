import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Book, SeriesVolume
from tests.api_helpers import build_test_epub


def upload(client: TestClient, identifier: str) -> str:
    response = client.post(
        "/books",
        files={
            "file": (
                "sample.epub",
                build_test_epub(identifier),
                "application/epub+zip",
            )
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def create_series(client: TestClient, name: str = "Die Reihe") -> str:
    response = client.post("/series", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def assign(client: TestClient, book_id: str, series_id: str, volume: int):
    return client.put(
        f"/books/{book_id}/series", json={"series_id": series_id, "volume": volume}
    )


def test_series_are_created_listed_renamed_and_deleted(client: TestClient) -> None:
    assert client.get("/series").json() == []

    created = client.post("/series", json={"name": "  Die Reihe  "})

    assert created.status_code == 201
    series = created.json()
    assert series["name"] == "Die Reihe"
    assert client.get("/series").json() == [series]

    renamed = client.patch(f"/series/{series['id']}", json={"name": "Neue Reihe"})

    assert renamed.status_code == 200
    assert renamed.json() == {**series, "name": "Neue Reihe"}
    assert client.delete(f"/series/{series['id']}").status_code == 204
    assert client.get("/series").json() == []


@pytest.mark.parametrize("name", ["", "   ", "x" * 201])
def test_invalid_series_names_are_rejected(client: TestClient, name: str) -> None:
    assert client.post("/series", json={"name": name}).status_code == 422


def test_series_names_are_unique_regardless_of_case(client: TestClient) -> None:
    series_id = create_series(client, "Die Reihe")
    other_id = create_series(client, "Andere Reihe")

    duplicate = client.post("/series", json={"name": "die REIHE"})
    renamed = client.patch(f"/series/{other_id}", json={"name": "DIE Reihe"})

    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "series_name_taken"
    assert renamed.status_code == 409
    assert client.patch(
        f"/series/{series_id}", json={"name": "DIE REIHE"}
    ).status_code == 200


def test_unknown_series_returns_not_found(client: TestClient) -> None:
    book_id = upload(client, "book-a")

    for response in (
        client.patch("/series/missing", json={"name": "X"}),
        client.delete("/series/missing"),
        assign(client, book_id, "missing", 1),
    ):
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "series_not_found"


def test_books_report_their_series_and_volume(client: TestClient) -> None:
    book_id = upload(client, "book-a")
    other_id = upload(client, "book-b")
    series_id = create_series(client)

    assert client.get(f"/books/{book_id}").json()["series_id"] is None

    response = assign(client, book_id, series_id, 2)

    assert response.status_code == 200
    expected = {"series_id": series_id, "series_name": "Die Reihe", "series_volume": 2}
    assert expected.items() <= response.json().items()
    assert expected.items() <= client.get(f"/books/{book_id}").json().items()
    listed = {book["id"]: book for book in client.get("/books").json()}
    assert expected.items() <= listed[book_id].items()
    assert listed[other_id]["series_id"] is None
    assert listed[other_id]["series_volume"] is None


def test_renaming_a_series_is_visible_on_its_books(client: TestClient) -> None:
    book_id = upload(client, "book-a")
    series_id = create_series(client)
    assign(client, book_id, series_id, 1)

    client.patch(f"/series/{series_id}", json={"name": "Neue Reihe"})

    assert client.get(f"/books/{book_id}").json()["series_name"] == "Neue Reihe"


def test_a_book_can_change_its_volume_and_series_and_leave(client: TestClient) -> None:
    book_id = upload(client, "book-a")
    first = create_series(client, "Erste")
    second = create_series(client, "Zweite")
    assign(client, book_id, first, 1)

    assert assign(client, book_id, first, 3).json()["series_volume"] == 3
    moved = assign(client, book_id, second, 1).json()
    assert (moved["series_id"], moved["series_volume"]) == (second, 1)

    left = client.delete(f"/books/{book_id}/series")

    assert left.status_code == 200
    assert left.json()["series_id"] is None
    assert left.json()["series_volume"] is None
    # Leaving without a series is not an error.
    assert client.delete(f"/books/{book_id}/series").status_code == 200


def test_volume_numbers_are_unique_within_a_series(client: TestClient) -> None:
    first_id = upload(client, "book-a")
    second_id = upload(client, "book-b")
    series_id = create_series(client)
    other_series = create_series(client, "Andere Reihe")
    assign(client, first_id, series_id, 1)

    clash = assign(client, second_id, series_id, 1)

    assert clash.status_code == 409
    assert clash.json()["detail"]["code"] == "series_volume_taken"
    assert client.get(f"/books/{second_id}").json()["series_id"] is None
    assert assign(client, second_id, series_id, 2).status_code == 200
    assert assign(client, second_id, other_series, 1).status_code == 200
    # Keeping its own volume is not a clash.
    assert assign(client, first_id, series_id, 1).status_code == 200


@pytest.mark.parametrize("volume", [0, -1, 1.5, "1", None])
def test_invalid_volumes_are_rejected(client: TestClient, volume: object) -> None:
    book_id = upload(client, "book-a")
    series_id = create_series(client)

    response = client.put(
        f"/books/{book_id}/series", json={"series_id": series_id, "volume": volume}
    )

    assert response.status_code == 422
    assert client.get(f"/books/{book_id}").json()["series_id"] is None


def test_unknown_books_return_not_found(client: TestClient) -> None:
    series_id = create_series(client)

    for response in (
        assign(client, "missing", series_id, 1),
        client.delete("/books/missing/series"),
    ):
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "book_not_found"


def test_deleting_a_series_keeps_its_books(client: TestClient) -> None:
    book_id = upload(client, "book-a")
    series_id = create_series(client)
    assign(client, book_id, series_id, 1)

    assert client.delete(f"/series/{series_id}").status_code == 204

    book = client.get(f"/books/{book_id}").json()
    assert book["series_id"] is None
    assert book["series_name"] is None
    assert book["series_volume"] is None
    with Session(client.app.state.test_engine) as session:
        assert session.get(Book, book_id) is not None
        assert session.scalars(select(SeriesVolume)).all() == []


def test_deleting_a_book_keeps_the_series_free_for_its_volume(
    client: TestClient,
) -> None:
    book_id = upload(client, "book-a")
    other_id = upload(client, "book-b")
    series_id = create_series(client)
    assign(client, book_id, series_id, 1)

    assert client.delete(f"/books/{book_id}").status_code == 204

    assert client.get("/series").json()[0]["id"] == series_id
    assert assign(client, other_id, series_id, 1).status_code == 200


def test_uploading_a_known_book_reports_its_series(client: TestClient) -> None:
    book_id = upload(client, "book-a")
    series_id = create_series(client)
    assign(client, book_id, series_id, 4)

    again = client.post(
        "/books",
        files={"file": ("again.epub", build_test_epub("book-a"), "application/epub+zip")},
    )

    assert again.status_code == 200
    assert again.json()["reused"] is True
    assert again.json()["series_id"] == series_id
    assert again.json()["series_volume"] == 4
