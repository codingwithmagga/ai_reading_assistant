import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import (
    Book,
    Chapter,
    Entity,
    EntityAlias,
    Fact,
    Paragraph,
    Relationship,
    Series,
    SeriesVolume,
)

SPOILERS_OF_LATER_VOLUME = ("Spoiler Band 4", "Schattenfürstin", "Verbannter")


def _add_volume(
    session: Session,
    series: Series,
    volume: int,
    paragraphs: int,
    build,
) -> Book:
    book = Book(title=f"Band {volume}", source_hash=f"{volume}" * 64, status="ready")
    chapter = Chapter(book=book, index=0, start_position=0, end_position=paragraphs - 1)
    for position in range(paragraphs):
        book.paragraphs.append(
            Paragraph(chapter=chapter, position=position, text=f"Absatz {position}")
        )
    build(book, chapter)
    book.series_membership = SeriesVolume(series=series, volume=volume)
    session.add(book)
    return book


def _entity(
    book: Book,
    chapter: Chapter,
    name: str,
    first_position: int = 0,
    *,
    type: str = "person",
    aliases: tuple[tuple[str, int], ...] = (),
    facts: tuple[tuple[str, int], ...] = (),
) -> Entity:
    entity = Entity(book=book, type=type, canonical_name=name, first_position=first_position)
    entity.aliases.extend(EntityAlias(alias=alias, first_position=p) for alias, p in aliases)
    for text, position in facts:
        book.facts.append(
            Fact(
                entity=entity,
                chapter=chapter,
                text=text,
                position=position,
                source_excerpt=f"Beleg: {text}",
                kind="description",
            )
        )
    return entity


def _volume_one(book: Book, chapter: Chapter) -> None:
    liora = _entity(
        book,
        chapter,
        "Liora",
        aliases=(("die Kriegerin", 1),),
        facts=(("Liora wächst im Norden auf.", 0), ("Liora verlässt den Hof.", 3)),
    )
    hafen = _entity(book, chapter, "Hafen", type="place", facts=(("Der Hafen ist alt.", 1),))
    _entity(book, chapter, "Tomas", facts=(("Tomas ist Schmied.", 2),))
    book.relationships.append(
        Relationship(entity_a=liora, entity_b=hafen, label="floh über", position=2)
    )


def _volume_two(book: Book, chapter: Chapter) -> None:
    _entity(
        book,
        chapter,
        "Liora",
        aliases=(("Lia", 1),),
        facts=(("Liora kehrt zurück.", 1),),
    )
    _entity(
        book, chapter, "Tomas der Bäcker", aliases=(("Tomas", 0),), facts=(("Er backt Brot.", 0),)
    )
    _entity(
        book,
        chapter,
        "Tomas der Wirt",
        aliases=(("Tomas", 0),),
        facts=(("Er führt den Gasthof.", 0),),
    )
    _entity(book, chapter, "Liora", type="place", facts=(("Ein Dorf namens Liora.", 2),))


def _volume_three(book: Book, chapter: Chapter) -> None:
    lia = _entity(
        book,
        chapter,
        "Lia",
        aliases=(("die Königin", 4),),
        facts=(("Lia reist ab.", 0), ("Lia wird Königin.", 4)),
    )
    verraeter = _entity(book, chapter, "Verräter", 4, facts=(("Der Verräter wird erkannt.", 4),))
    book.relationships.append(
        Relationship(entity_a=lia, entity_b=verraeter, label="misstraut", position=4)
    )


def _volume_four(book: Book, chapter: Chapter) -> None:
    _entity(
        book,
        chapter,
        "Liora",
        aliases=(("Schattenfürstin", 0),),
        facts=(("Spoiler Band 4", 0),),
    )
    _entity(book, chapter, "Verbannter", facts=(("Spoiler Band 4: Verbannter", 0),))


@pytest.fixture
def series_books(client: TestClient) -> dict[int, str]:
    """A series whose volumes are stored out of order; volume 4 must never be visible."""
    with Session(client.app.state.test_engine) as session:
        series = Series(name="Die Saga")
        session.add(series)
        books = {
            3: _add_volume(session, series, 3, 6, _volume_three),
            1: _add_volume(session, series, 1, 4, _volume_one),
            4: _add_volume(session, series, 4, 3, _volume_four),
            2: _add_volume(session, series, 2, 3, _volume_two),
        }
        session.commit()
        return {volume: book.id for volume, book in books.items()}


def _lookup(client: TestClient, book_id: str, query: str, position: int) -> list[dict]:
    response = client.get(f"/books/{book_id}/lookup", params={"q": query, "position": position})
    assert response.status_code == 200, response.text
    return response.json()["matches"]


def test_linked_entry_shows_earlier_volumes_completely_and_current_book_by_position(
    client: TestClient, series_books: dict[int, str]
) -> None:
    book_id = series_books[3]

    early = _lookup(client, book_id, "Lia", 0)
    assert len(early) == 1
    match = early[0]
    assert match["entity"]["canonical_name"] == "Liora"
    assert match["entity"]["series_volume"] == 1
    assert [(fact["series_volume"], fact["text"]) for fact in match["facts"]] == [
        (1, "Liora wächst im Norden auf."),
        (1, "Liora verlässt den Hof."),
        (2, "Liora kehrt zurück."),
        (None, "Lia reist ab."),
    ]
    assert {fact["book_title"] for fact in match["facts"]} == {"Band 1", "Band 2", None}
    assert {fact["book_id"] for fact in match["facts"]} == {series_books[1], series_books[2], None}
    assert [(a["alias"], a["series_volume"]) for a in match["aliases"]] == [
        ("die Kriegerin", 1),
        ("Lia", 2),
    ]
    assert [r["label"] for r in match["relationships"]] == ["floh über"]
    assert match["relationships"][0]["series_volume"] == 1

    late = _lookup(client, book_id, "die Königin", 5)
    assert len(late) == 1
    assert "Lia wird Königin." in [fact["text"] for fact in late[0]["facts"]]
    assert [r["label"] for r in late[0]["relationships"]] == ["floh über", "misstraut"]


@pytest.mark.parametrize("position", range(6))
def test_no_later_volume_or_later_position_is_visible_at_any_position(
    client: TestClient, series_books: dict[int, str], position: int
) -> None:
    book_id = series_books[3]
    responses = [
        _lookup(client, book_id, query, position)
        for query in ("Liora", "Lia", "die Königin", "Schattenfürstin", "Verbannter", "Verräter")
    ]
    responses.append(client.get(f"/books/{book_id}/entities", params={"position": position}).json())
    text = json.dumps(responses, ensure_ascii=False)

    for spoiler in SPOILERS_OF_LATER_VOLUME:
        assert spoiler not in text
    if position < 4:
        assert "Lia wird Königin." not in text
        assert "die Königin" not in text
        assert "Verräter" not in text
    else:
        assert "Lia wird Königin." in text


def test_entity_list_links_entries_once_and_keeps_ambiguous_names_separate(
    client: TestClient, series_books: dict[int, str]
) -> None:
    entities = client.get(f"/books/{series_books[3]}/entities", params={"position": 3}).json()

    names = [(entity["canonical_name"], entity["type"]) for entity in entities]
    assert names.count(("Liora", "person")) == 1
    assert ("Lia", "person") not in names
    assert ("Liora", "place") in names
    assert {"Tomas", "Tomas der Bäcker", "Tomas der Wirt"} <= {name for name, _ in names}
    assert len([name for name, _ in names if name.startswith("Tomas")]) == 3
    assert ("Verräter", "person") not in names
    liora = next(e for e in entities if e["canonical_name"] == "Liora" and e["type"] == "person")
    assert [(a["alias"], a["series_volume"]) for a in liora["aliases"]] == [
        ("die Kriegerin", 1),
        ("Lia", 2),
    ]
    assert liora["series_volume"] == 1
    assert liora["book_title"] == "Band 1"


def test_entity_type_filter_applies_across_volumes(
    client: TestClient, series_books: dict[int, str]
) -> None:
    places = client.get(
        f"/books/{series_books[3]}/entities", params={"position": 5, "type": "place"}
    ).json()

    assert sorted(entity["canonical_name"] for entity in places) == ["Hafen", "Liora"]


def test_first_volume_sees_nothing_of_later_volumes(
    client: TestClient, series_books: dict[int, str]
) -> None:
    book_id = series_books[1]

    assert _lookup(client, book_id, "Lia", 3) == []
    entities = client.get(f"/books/{book_id}/entities", params={"position": 3}).json()
    assert {entity["canonical_name"] for entity in entities} == {"Liora", "Hafen", "Tomas"}
    assert all(entity["series_volume"] is None for entity in entities)
    liora = _lookup(client, book_id, "Liora", 0)[0]
    assert [fact["text"] for fact in liora["facts"]] == ["Liora wächst im Norden auf."]
    assert liora["aliases"] == []


def test_second_volume_only_sees_the_first(
    client: TestClient, series_books: dict[int, str]
) -> None:
    match = _lookup(client, series_books[2], "Liora", 0)
    liora = next(m for m in match if m["entity"]["type"] == "person")

    assert [(fact["series_volume"], fact["text"]) for fact in liora["facts"]] == [
        (1, "Liora wächst im Norden auf."),
        (1, "Liora verlässt den Hof."),
    ]
    assert "Lia reist ab." not in json.dumps(match, ensure_ascii=False)


def test_book_outside_the_series_is_unchanged(
    client: TestClient, series_books: dict[int, str]
) -> None:
    with Session(client.app.state.test_engine) as session:
        book = Book(title="Einzelband", source_hash="9" * 64, status="ready")
        chapter = Chapter(book=book, index=0, start_position=0, end_position=1)
        book.paragraphs.append(Paragraph(chapter=chapter, position=0, text="a"))
        book.paragraphs.append(Paragraph(chapter=chapter, position=1, text="b"))
        _entity(book, chapter, "Liora", facts=(("Eigene Liora.", 0),))
        session.add(book)
        session.commit()
        book_id = book.id

    matches = _lookup(client, book_id, "Liora", 1)

    assert len(matches) == 1
    assert [fact["text"] for fact in matches[0]["facts"]] == ["Eigene Liora."]
    assert matches[0]["facts"][0]["series_volume"] is None
    assert matches[0]["facts"][0]["book_id"] is None


def test_position_validation_concerns_the_current_book_only(
    client: TestClient, series_books: dict[int, str]
) -> None:
    response = client.get(f"/books/{series_books[2]}/entities", params={"position": 3})

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_reading_position"


def test_lookup_of_an_ambiguous_name_returns_every_entry_separately(
    client: TestClient, series_books: dict[int, str]
) -> None:
    matches = _lookup(client, series_books[3], "Tomas", 5)

    assert sorted(match["entity"]["canonical_name"] for match in matches) == [
        "Tomas",
        "Tomas der Bäcker",
        "Tomas der Wirt",
    ]
    assert all(len(match["facts"]) == 1 for match in matches)


def _get(client: TestClient, book_id: str, path: str, position: int):
    response = client.get(f"/books/{book_id}/{path}", params={"position": position})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("path", ["chapter-overview", "recap", "export"])
@pytest.mark.parametrize("position", range(6))
def test_other_reads_hide_later_volumes_and_later_positions(
    client: TestClient, series_books: dict[int, str], path: str, position: int
) -> None:
    text = json.dumps(_get(client, series_books[3], path, position), ensure_ascii=False)

    for spoiler in SPOILERS_OF_LATER_VOLUME:
        assert spoiler not in text
    if position < 4:
        assert "Lia wird Königin." not in text
        assert "die Königin" not in text
        assert "Verräter" not in text
    else:
        # The recap lists persons and events, not every fact.
        assert ("Verräter" if path == "recap" else "Lia wird Königin.") in text


def test_chapter_overview_lists_earlier_volumes_first_with_linked_entities(
    client: TestClient, series_books: dict[int, str]
) -> None:
    overview = _get(client, series_books[3], "chapter-overview", 0)

    assert [(c["series_volume"], c["book_title"]) for c in overview["chapters"]] == [
        (1, "Band 1"),
        (2, "Band 2"),
        (None, None),
    ]
    facts = [fact for chapter in overview["chapters"] for fact in chapter["facts"]]
    liora_facts = [f for f in facts if f["text"].startswith(("Liora", "Lia "))]
    assert {f["entity"]["id"] for f in liora_facts} == {liora_facts[0]["entity"]["id"]}
    assert liora_facts[0]["entity"]["canonical_name"] == "Liora"
    assert [f["series_volume"] for f in liora_facts] == [1, 1, 2, None]
    first_chapter = overview["chapters"][0]
    assert [r["label"] for r in first_chapter["relationships"]] == ["floh über"]
    assert first_chapter["relationships"][0]["series_volume"] == 1


def test_recap_lists_each_person_once_and_events_by_volume(
    client: TestClient, series_books: dict[int, str]
) -> None:
    recap = _get(client, series_books[3], "recap", 5)

    names = [person["canonical_name"] for person in recap["characters"]]
    assert names.count("Liora") == 1
    assert "Lia" not in names
    assert "Hafen" not in names
    assert recap["events"] == []


def test_export_names_the_volume_and_links_entities(
    client: TestClient, series_books: dict[int, str]
) -> None:
    export = _get(client, series_books[3], "export", 5)

    liora = next(
        e for e in export["entities"] if e["canonical_name"] == "Liora" and e["type"] == "person"
    )
    assert [(f["series_volume"], f["text"]) for f in liora["facts"]] == [
        (1, "Liora wächst im Norden auf."),
        (1, "Liora verlässt den Hof."),
        (2, "Liora kehrt zurück."),
        (None, "Lia reist ab."),
        (None, "Lia wird Königin."),
    ]
    assert liora["series_volume"] == 1
    assert [(r["label"], r["series_volume"]) for r in export["relationships"]] == [
        ("floh über", 1),
        ("misstraut", None),
    ]
    assert {e["canonical_name"] for e in export["entities"]}.isdisjoint({"Lia"})


def test_events_of_earlier_volumes_are_part_of_the_recap(
    client: TestClient, series_books: dict[int, str]
) -> None:
    with Session(client.app.state.test_engine) as session:
        book = session.get(Book, series_books[1])
        fact = book.facts[0]
        fact.kind = "event"
        session.commit()
        event_text = fact.text

    recap = _get(client, series_books[3], "recap", 0)

    assert [(e["text"], e["series_volume"]) for e in recap["events"]] == [(event_text, 1)]
    assert recap["events"][0]["entity"]["canonical_name"] == "Liora"
    assert _get(client, series_books[1], "recap", 3)["events"][0]["series_volume"] is None
