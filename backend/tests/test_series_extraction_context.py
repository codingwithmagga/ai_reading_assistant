import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.entity_resolution import known_entities_at_position, persist_block_extraction
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.extraction_schemas import (
    AliasExtraction,
    ChapterExtraction,
    EntityExtraction,
    FactExtraction,
    KnownEntity,
)
from app.models import (
    Book,
    Chapter,
    Entity,
    EntityAlias,
    EntityLink,
    Fact,
    Paragraph,
    Series,
    SeriesVolume,
)
from tests.summary_fakes import RecordingSummarizer
from tests.test_extraction_jobs import QueuedExtractor, _settings


def _book(
    session: Session,
    title: str,
    texts: list[str],
    *,
    series: Series | None = None,
    volume: int | None = None,
    status: str = "parsed",
) -> Book:
    book = Book(title=title, source_hash=(title * 64)[:64].encode().hex()[:64], status=status)
    chapter = Chapter(
        book=book, index=0, start_position=0, end_position=len(texts) - 1, title="Kapitel"
    )
    for position, text in enumerate(texts):
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    if series is not None:
        book.series_membership = SeriesVolume(series=series, volume=volume)
    session.add(book)
    session.flush()
    return book


def _entity(
    book: Book,
    name: str,
    *,
    type: str = "person",
    aliases: tuple[str, ...] = (),
    first_position: int = 0,
    facts: int = 0,
) -> Entity:
    entity = Entity(book_id=book.id, type=type, canonical_name=name, first_position=first_position)
    entity.aliases.extend(EntityAlias(alias=alias, first_position=0) for alias in aliases)
    for index in range(facts):
        book.facts.append(
            Fact(
                entity=entity,
                chapter=book.chapters[0],
                text=f"{name} {index}",
                position=0,
                source_excerpt=name,
                kind="description",
            )
        )
    book.entities.append(entity)
    return entity


@pytest.fixture
def saga(session: Session) -> dict[str, Book]:
    """Volumes 1 to 3 plus a book outside the series; created out of order."""
    series = Series(name="Saga")
    session.add(series)
    third = _book(session, "drei", ["Das dritte Buch."], series=series, volume=3)
    first = _book(session, "eins", ["Das erste Buch."], series=series, volume=1)
    second = _book(
        session,
        "zwei",
        ["Liora kehrt zurück.", "Mara wartet.", "Lia winkt zum Ende."],
        series=series,
        volume=2,
    )
    other = _book(session, "fremd", ["Ein anderes Buch."])
    _entity(first, "Liora", aliases=("die Kriegerin",), facts=2)
    _entity(first, "Hafen", type="place")
    _entity(third, "Spoiler", aliases=("Schattenfürstin",))
    _entity(other, "Unbeteiligte")
    session.commit()
    return {"first": first, "second": second, "third": third, "other": other}


def _names(known: list[KnownEntity]) -> set[str]:
    return {entity.canonical_name for entity in known}


def test_context_offers_only_entities_of_earlier_volumes(
    session: Session, saga: dict[str, Book]
) -> None:
    second = known_entities_at_position(session, saga["second"].id, -1)
    first = known_entities_at_position(session, saga["first"].id, -1)

    assert _names(second) == {"Liora", "Hafen"}
    assert next(e for e in second if e.canonical_name == "Liora").aliases == ["die Kriegerin"]
    assert "Spoiler" not in _names(second)
    assert "Unbeteiligte" not in _names(second)
    assert first == []
    assert known_entities_at_position(session, saga["other"].id, -1) == []
    assert "Spoiler" not in {
        name
        for volume in ("first", "second", "other")
        for name in _names(known_entities_at_position(session, saga[volume].id, 5))
    }


def test_context_counts_the_current_book_only_up_to_the_position(
    session: Session, saga: dict[str, Book]
) -> None:
    _entity(saga["second"], "Mara", first_position=1)
    session.commit()

    assert "Mara" not in _names(known_entities_at_position(session, saga["second"].id, 0))
    assert "Mara" in _names(known_entities_at_position(session, saga["second"].id, 1))


def test_context_follows_manual_merge_and_split(
    session: Session, saga: dict[str, Book]
) -> None:
    _entity(saga["second"], "Liora", first_position=0)
    _entity(saga["second"], "Die Fremde", first_position=0)
    session.add_all(
        [
            EntityLink.between(
                kind="split",
                entity_type="person",
                first=(saga["first"].id, "Liora"),
                second=(saga["second"].id, "Liora"),
            ),
            EntityLink.between(
                kind="merge",
                entity_type="place",
                first=(saga["first"].id, "Hafen"),
                second=(saga["second"].id, "Die Fremde"),
            ),
            EntityLink.between(
                kind="merge",
                entity_type="person",
                first=(saga["first"].id, "Liora"),
                second=(saga["second"].id, "Die Fremde"),
            ),
        ]
    )
    session.commit()

    known = known_entities_at_position(session, saga["second"].id, 1)

    by_name = {entity.canonical_name: entity for entity in known}
    # The split keeps both "Liora" apart; the merge joins volume 1's Liora with the
    # stranger of volume 2. A merge of different types has no effect.
    assert [entity.canonical_name for entity in known].count("Liora") == 1
    assert "Liora" in by_name["Die Fremde"].aliases
    assert "Hafen" in by_name


def test_linked_entities_form_one_entry_named_after_the_current_book(
    session: Session, saga: dict[str, Book]
) -> None:
    _entity(saga["second"], "die Kriegerin", aliases=("Lia",), first_position=0)
    session.commit()

    known = known_entities_at_position(session, saga["second"].id, 1)

    linked = [e for e in known if e.canonical_name in {"Liora", "die Kriegerin"}]
    assert [e.canonical_name for e in linked] == ["die Kriegerin"]
    assert set(linked[0].aliases) == {"Liora", "Lia"}


def test_limits_apply_to_the_combined_list_and_mentions_rank_first(
    session: Session, saga: dict[str, Book]
) -> None:
    for name in ("Anna", "Berta", "Clara"):
        _entity(saga["first"], name, facts=0)
    _entity(saga["second"], "Dora", first_position=0)
    session.commit()

    known = known_entities_at_position(
        session,
        saga["second"].id,
        1,
        block_text="Dora sprach mit Clara.",
        entity_limit=3,
        main_entity_limit=1,
    )

    # Liora has the most facts (main), the other two slots go to the mentioned names.
    assert len(known) == 3
    assert _names(known) == {"Liora", "Dora", "Clara"}


def test_persistence_creates_an_earlier_entity_in_this_book_at_its_first_use(
    session: Session, saga: dict[str, Book]
) -> None:
    second = saga["second"]
    known = known_entities_at_position(session, second.id, -1)
    paragraphs = sorted(second.paragraphs, key=lambda paragraph: paragraph.position)
    extraction = ChapterExtraction(
        entities=[],
        aliases=[AliasExtraction(entity_name="Liora", alias="Lia", paragraph_ref="p0")],
        facts=[
            FactExtraction(
                entity_name="Liora",
                text="Liora wartet.",
                paragraph_ref="p1",
                source_excerpt="Mara wartet.",
                kind="event",
            ),
            FactExtraction(
                entity_name="die Kriegerin",
                text="Liora ist zurück.",
                paragraph_ref="p0",
                source_excerpt="Liora kehrt zurück.",
                kind="event",
            ),
        ],
        relationships=[],
    )

    persist_block_extraction(
        session,
        book=second,
        chapter=second.chapters[0],
        paragraphs=paragraphs,
        extraction=extraction,
        known_entities=known,
    )

    entities = list(session.scalars(select(Entity).where(Entity.book_id == second.id)))
    assert [(e.canonical_name, e.first_position) for e in entities] == [("Liora", 0)]
    assert sorted(
        f.position for f in session.scalars(select(Fact).where(Fact.book_id == second.id))
    ) == [0, 1]
    assert [a.alias for a in entities[0].aliases] == ["Lia"]


def test_persistence_ignores_names_that_were_not_offered(
    session: Session, saga: dict[str, Book]
) -> None:
    second = saga["second"]
    paragraphs = sorted(second.paragraphs, key=lambda paragraph: paragraph.position)
    extraction = ChapterExtraction(
        entities=[],
        aliases=[],
        facts=[
            FactExtraction(
                entity_name="Spoiler",
                text="Spoiler lauert.",
                paragraph_ref="p0",
                source_excerpt="Liora kehrt zurück.",
                kind="event",
            )
        ],
        relationships=[],
    )

    persist_block_extraction(
        session,
        book=second,
        chapter=second.chapters[0],
        paragraphs=paragraphs,
        extraction=extraction,
        known_entities=known_entities_at_position(session, second.id, -1),
    )

    assert session.scalars(select(Entity).where(Entity.book_id == second.id)).first() is None


def test_extraction_job_gives_earlier_volumes_as_context_and_stores_in_this_book(
    session: Session, saga: dict[str, Book]
) -> None:
    second = saga["second"]
    extractor = QueuedExtractor(
        [
            ChapterExtraction(
                entities=[],
                aliases=[],
                facts=[
                    FactExtraction(
                        entity_name="Liora",
                        text="Liora kehrt heim.",
                        paragraph_ref="p0",
                        source_excerpt="Liora kehrt zurück.",
                        kind="event",
                    )
                ],
                relationships=[],
            ),
            ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[]),
        ]
    )
    job = create_extraction_job(session, second.id)

    completed = process_extraction_job(
        session,
        job.id,
        extractor=extractor,
        settings=_settings(),
        summarizer=RecordingSummarizer(),
    )

    assert completed.status == "completed"
    offered = extractor.calls[0]["known_entities"]
    assert _names(offered) == {"Liora", "Hafen"}
    liora = session.scalars(
        select(Entity).where(Entity.book_id == second.id, Entity.canonical_name == "Liora")
    ).one()
    assert liora.first_position == 0
    assert [f.text for f in session.scalars(select(Fact).where(Fact.entity_id == liora.id))] == [
        "Liora kehrt heim."
    ]
    # The earlier volume keeps its own notes untouched.
    assert len(session.scalars(select(Fact).where(Fact.book_id == saga["first"].id)).all()) == 2
    # The second block is offered the entity created by the first.
    assert "Liora" in _names(extractor.calls[1]["known_entities"])


def test_persistence_lowers_the_first_position_of_an_entity_left_by_an_earlier_run(
    session: Session,
) -> None:
    book = _book(session, "wiederholt", ["Ruhe.", "Man reist nach Angland."])
    _entity(book, "Angland", type="place", first_position=506)
    session.commit()
    paragraphs = sorted(book.paragraphs, key=lambda paragraph: paragraph.position)

    persist_block_extraction(
        session,
        book=book,
        chapter=book.chapters[0],
        paragraphs=paragraphs,
        extraction=ChapterExtraction(
            entities=[
                EntityExtraction(
                    canonical_name="Angland", entity_type="place", first_mention_ref="p1"
                )
            ],
            aliases=[],
            facts=[],
            relationships=[],
        ),
    )

    entities = list(session.scalars(select(Entity).where(Entity.book_id == book.id)))
    assert [(e.canonical_name, e.first_position) for e in entities] == [("Angland", 1)]


def test_persistence_keeps_the_stored_type_when_the_model_names_another_one(
    session: Session,
) -> None:
    book = _book(session, "typ", ["Man reist nach Angland.", "Angland ist kalt."])
    _entity(book, "Angland", type="place")
    session.commit()
    paragraphs = sorted(book.paragraphs, key=lambda paragraph: paragraph.position)

    persist_block_extraction(
        session,
        book=book,
        chapter=book.chapters[0],
        paragraphs=paragraphs,
        extraction=ChapterExtraction(
            entities=[
                EntityExtraction(
                    canonical_name="Angland", entity_type="person", first_mention_ref="p0"
                )
            ],
            aliases=[],
            facts=[],
            relationships=[],
        ),
    )

    entities = list(session.scalars(select(Entity).where(Entity.book_id == book.id)))
    assert [(e.canonical_name, e.type) for e in entities] == [("Angland", "place")]
