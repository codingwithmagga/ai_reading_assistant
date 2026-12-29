"""Names the model gives in another grammatical form, and aliases that are no names."""

import json
from typing import cast

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.entity_resolution import persist_block_extraction
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.extraction_schemas import (
    ChapterExtraction,
    ChapterParagraph,
    KnownEntity,
    normalize_entity_name,
    normalize_extraction,
    text_names,
    validate_chapter_references,
)
from app.extraction_yield import DropReason, ExtractionYield
from app.models import Book, Chapter, Entity, EntityAlias, Fact, Paragraph
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from tests.summary_fakes import RecordingSummarizer
from tests.test_openai_extractor import FakeResponses


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Sie gingen in den Tropfenden Kessel.", "Tropfender Kessel"),
        ("Sie saßen im Tropfenden Kessel.", "Der Tropfende Kessel"),
        ("Das war Hagrids Hütte.", "Hagrid"),
        ("Er sprach mit dem Fremden.", "der Fremde"),
        ("Mr Dursleys Firma lief gut.", "Mr Dursley"),
        ("Steuerliche Risiken bedrohen jedes Vermögen.", "steuerliches Risiko"),
        ("Das Klumpenrisiko wächst.", "Klumpenrisiken"),
        ("Die Zinssätze sanken auf allen Konten.", "Zinssatz"),
        ("Die Zinssätze sanken auf allen Konten.", "Konto"),
        ("Mit Erträgen aus Portfolien", "Ertrag"),
        ("Mit Erträgen aus Portfolien", "Portfolio"),
    ],
)
def test_name_is_found_in_an_inflected_form(text: str, name: str) -> None:
    assert text_names(text, name)


@pytest.mark.parametrize(
    ("text", "name"),
    [
        # A single word after an article needs an article, or it is an ordinary adjective.
        ("Es war fremdes Land.", "der Fremde"),
        # Every word of the name must be there.
        ("Ein Kessel stand am Feuer.", "Tropfender Kessel"),
        ("Graue Türme ragten auf.", "Grauer Turm"),
        ("Politische Risiken drohen.", "steuerliches Risiko"),
        ("Die Otten kamen.", "Otto"),
    ],
)
def test_other_words_are_no_inflected_name(text: str, name: str) -> None:
    assert not text_names(text, name)


def test_inflected_names_start_where_the_block_names_them() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {"canonical_name": "Tropfender Kessel", "entity_type": "place"},
            ],
            "aliases": [
                {"entity_name": "Tropfender Kessel", "alias": "Kneipe", "paragraph_ref": "p0"}
            ],
            "facts": [],
            "relationships": [],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p0", text="Hagrid ging voran."),
        ChapterParagraph(reference="p1", text="Sie betraten den Tropfenden Kessel."),
        ChapterParagraph(reference="p2", text="Die Kneipe war düster."),
    ]

    repaired = validate_chapter_references(result, paragraphs)

    assert [entity.first_mention_ref for entity in repaired.entities] == ["p1"]


@pytest.mark.parametrize(
    "alias",
    [
        "Riesen namens Hagrid",
        "Rubeus Hagrid, Hüter der Schlüssel",
        "Im Schrank unter der Treppe",
        "der Mann mit dem langen grauen Bart",
    ],
)
def test_alias_that_is_no_name_is_dropped(alias: str) -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [{"canonical_name": "Hagrid", "entity_type": "person"}],
            "aliases": [
                {"entity_name": "Hagrid", "alias": alias},
                {"entity_name": "Hagrid", "alias": "Hüter der Schlüssel"},
            ],
            "facts": [],
            "relationships": [],
        }
    )
    item_yield = ExtractionYield()

    normalized = normalize_extraction(
        result, [ChapterParagraph(reference="p0", text="Hagrid.")], [], item_yield
    )

    assert [item.alias for item in normalized.aliases] == ["Hüter der Schlüssel"]
    assert item_yield.aliases.dropped == {DropReason.NOT_A_NAME: 1}


def _kept_aliases(
    alias: str, entity_type: str, names: list[str], item_yield: ExtractionYield
) -> list[str]:
    known = KnownEntity(canonical_name=names[0], entity_type=entity_type, aliases=names[1:])
    result = ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [{"entity_name": names[0], "alias": alias}],
            "facts": [],
            "relationships": [],
        }
    )
    paragraphs = [ChapterParagraph(reference="p0", text="Text.")]
    normalized = normalize_extraction(result, paragraphs, [known], item_yield)
    return [item.alias for item in normalized.aliases]


@pytest.mark.parametrize(
    ("alias", "entity_type", "names"),
    [
        ("die grimmige Frau Berger", "person", ["Frau Berger"]),
        ("Die alte, grimmige Frau Berger", "person", ["Frau Berger"]),
        ("die kleine alte Frau Berger", "person", ["Clara Berger"]),
        ("der freundliche Herr Berger", "person", ["Hausmeister", "Emil Berger"]),
        ("die alte von Trotta", "person", ["Anna von Trotta"]),
        ("the grumpy Mr Berg", "person", ["Mr Berg"]),
        ("die lauten Bergers", "group", ["Die Bergers"]),
    ],
)
def test_adjective_before_a_known_name_is_no_alias(
    alias: str, entity_type: str, names: list[str]
) -> None:
    item_yield = ExtractionYield()

    assert _kept_aliases(alias, entity_type, names, item_yield) == []
    assert item_yield.aliases.dropped == {DropReason.NOT_A_NAME: 1}


@pytest.mark.parametrize(
    ("alias", "entity_type", "names"),
    [
        ("die von Trotta", "person", ["Anna von Trotta"]),
        ("the de Winters", "group", ["Winters"]),
        ("Anna van der Berg", "person", ["Anna"]),
        ("die Grimmige Berger", "person", ["Frau Berger"]),
        ("the Grumpy Berg", "person", ["Mr Berg"]),
        ("Frau Berger", "person", ["Clara Berger"]),
        ("die Bergers", "group", ["Familie Berger"]),
        # "Lord" alone does not say whose title it is.
        ("der dunkle Lord", "person", ["Lord Brom"]),
        ("die fremde Wanderin", "person", ["Clara Berger"]),
        ("die alte Wanderin", "person", ["Clara Berger", "die fremde Wanderin"]),
        ("uncle Emil", "person", ["Emil Berg"]),
        ("die kognitive Last", "term", ["Last"]),
    ],
)
def test_name_with_a_particle_or_a_capitalized_adjective_stays_an_alias(
    alias: str, entity_type: str, names: list[str]
) -> None:
    assert _kept_aliases(alias, entity_type, names, ExtractionYield()) == [alias]


def test_adjective_before_a_name_the_same_answer_gives_is_no_alias() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [{"canonical_name": "Clara Berger", "entity_type": "person"}],
            "aliases": [
                {"entity_name": "Clara Berger", "alias": "die flinke Lerche"},
                {"entity_name": "Clara Berger", "alias": "Lerche"},
            ],
            "facts": [],
            "relationships": [],
        }
    )

    normalized = normalize_extraction(result, [ChapterParagraph(reference="p0", text="Text.")], [])

    assert [item.alias for item in normalized.aliases] == ["Lerche"]


def test_extraction_stores_an_inflected_name_at_its_paragraph(session: Session) -> None:
    book = Book(title="Winkelgasse", source_hash="f" * 64, status="parsed")
    chapter = Chapter(book=book, index=0, start_position=0, end_position=1, title="Eins")
    for position, text in enumerate(
        ["Hagrid ging voran.", "Sie betraten den Tropfenden Kessel, eine düstere Kneipe."]
    ):
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    session.add(book)
    session.commit()
    answer = {
        "entities": [{"canonical_name": "Der Tropfende Kessel", "entity_type": "place"}],
        "aliases": [{"entity_name": "Der Tropfende Kessel", "alias": "Kneipe"}],
        "facts": [],
        "relationships": [],
    }
    settings = Settings(_env_file=None, openai_max_attempts=1)
    job = create_extraction_job(session, book.id)

    process_extraction_job(
        session,
        job.id,
        extractor=OpenAIChapterExtractor(
            settings, client=cast(ResponsesAPI, FakeResponses([json.dumps(answer)]))
        ),
        settings=settings,
        summarizer=RecordingSummarizer(),
    )

    entity = session.scalars(select(Entity)).one()
    assert (entity.canonical_name, entity.first_position) == ("Der Tropfende Kessel", 1)
    assert [alias.alias for alias in session.scalars(select(EntityAlias))] == ["Kneipe"]


@pytest.mark.parametrize(
    ("first", "second"),
    [("Die Dursleys", "Dursleys"), ("der Küchenkamin", "die Küchenkamin"), ("The Ferry", "ferry")],
)
def test_leading_definite_article_is_no_part_of_a_names_identity(first: str, second: str) -> None:
    assert normalize_entity_name(first) == normalize_entity_name(second)


def test_article_alone_stays_a_name() -> None:
    assert normalize_entity_name("Die") == "die"


def test_names_with_an_indefinite_article_are_no_names() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {"canonical_name": "ein Wald", "entity_type": "place"},
                {"canonical_name": "Eine Hängebrücke", "entity_type": "place"},
                {"canonical_name": "Kobold", "entity_type": "concept"},
                {"canonical_name": "der Küchenkamin", "entity_type": "object"},
                {"canonical_name": "die Küchenkamin", "entity_type": "object"},
            ],
            "aliases": [{"entity_name": "Kobold", "alias": "ein Kobold"}],
            "facts": [],
            "relationships": [],
        }
    )
    item_yield = ExtractionYield()

    normalized = normalize_extraction(
        result, [ChapterParagraph(reference="p0", text="Text.")], [], item_yield
    )

    assert [entity.canonical_name for entity in normalized.entities] == [
        "Kobold",
        "der Küchenkamin",
    ]
    assert normalized.aliases == []
    assert item_yield.entities.dropped == {DropReason.NOT_A_NAME: 2, DropReason.DUPLICATE: 1}
    assert item_yield.aliases.dropped == {DropReason.NOT_A_NAME: 1}


def test_name_with_an_article_resolves_to_the_known_entity() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [{"canonical_name": "die Dursleys", "entity_type": "group"}],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "die Dursleys",
                    "text": "Die Dursleys fahren weg.",
                    "source_excerpt": "Die Dursleys fahren weg.",
                    "kind": "event",
                }
            ],
            "relationships": [],
        }
    )

    normalized = normalize_extraction(
        result,
        [ChapterParagraph(reference="p0", text="Die Dursleys fahren weg.")],
        [KnownEntity(canonical_name="Dursleys", entity_type="group")],
    )

    assert normalized.entities == []
    assert [fact.entity_name for fact in normalized.facts] == ["Dursleys"]


@pytest.mark.parametrize(
    ("entity_type", "expected_entities", "expected_fact_owner"),
    [("place", [], "Goldener Hirsch"), ("object", ["Goldenen Hirsch"], "Goldenen Hirsch")],
)
def test_inflected_name_resolves_to_the_known_entity_of_its_type(
    entity_type: str, expected_entities: list[str], expected_fact_owner: str
) -> None:
    fact = "Sie saßen lange im Goldenen Hirsch."
    result = ChapterExtraction.model_validate(
        {
            "entities": [{"canonical_name": "Goldenen Hirsch", "entity_type": entity_type}],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "Goldenen Hirsch",
                    "text": fact,
                    "source_excerpt": fact,
                    "kind": "event",
                }
            ],
            "relationships": [],
        }
    )

    normalized = normalize_extraction(
        result,
        [ChapterParagraph(reference="p0", text=fact)],
        [KnownEntity(canonical_name="Goldener Hirsch", entity_type="place")],
    )

    assert [entity.canonical_name for entity in normalized.entities] == expected_entities
    assert [item.entity_name for item in normalized.facts] == [expected_fact_owner]


INN_TEXTS = [
    "Der Goldene Hirsch war voll.",
    "Sie saßen lange im Goldenen Hirsch.",
]


def _inn_book(session: Session, texts: list[str]) -> Book:
    book = Book(title="Gasthaus", source_hash="d" * 64, status="parsed")
    chapter = Chapter(
        book=book, index=0, start_position=0, end_position=len(texts) - 1, title="Eins"
    )
    for position, text in enumerate(texts):
        book.paragraphs.append(Paragraph(chapter=chapter, position=position, text=text))
    session.add(book)
    session.commit()
    return book


def _extract_paragraph_by_paragraph(session: Session, book: Book, answers: list[dict]) -> None:
    settings = Settings(
        _env_file=None, extraction_max_paragraphs_per_block=1, openai_max_attempts=1
    )
    job = create_extraction_job(session, book.id)
    process_extraction_job(
        session,
        job.id,
        extractor=OpenAIChapterExtractor(
            settings,
            client=cast(ResponsesAPI, FakeResponses([json.dumps(answer) for answer in answers])),
        ),
        settings=settings,
        summarizer=RecordingSummarizer(),
    )


def _entity_answer(name: str, entity_type: str, fact: str | None = None) -> dict:
    facts = (
        [{"entity_name": name, "text": fact, "source_excerpt": fact, "kind": "event"}]
        if fact
        else []
    )
    return {
        "entities": [{"canonical_name": name, "entity_type": entity_type}],
        "aliases": [],
        "facts": facts,
        "relationships": [],
    }


def test_inflected_name_of_a_stored_entry_is_that_entry(session: Session) -> None:
    book = _inn_book(session, INN_TEXTS)

    _extract_paragraph_by_paragraph(
        session,
        book,
        [
            _entity_answer("Goldener Hirsch", "place"),
            _entity_answer("Goldenen Hirsch", "place", "Sie saßen lange im Goldenen Hirsch."),
        ],
    )

    entity = session.scalars(select(Entity)).one()
    assert (entity.canonical_name, entity.first_position) == ("Goldener Hirsch", 0)
    assert session.scalars(select(EntityAlias)).all() == []
    assert [fact.entity_id for fact in session.scalars(select(Fact))] == [entity.id]


def test_inflected_name_of_another_type_stays_its_own_entry(session: Session) -> None:
    book = _inn_book(session, INN_TEXTS)

    _extract_paragraph_by_paragraph(
        session,
        book,
        [_entity_answer("Goldener Hirsch", "place"), _entity_answer("Goldenen Hirsch", "object")],
    )

    assert sorted(
        (entity.canonical_name, entity.type) for entity in session.scalars(select(Entity))
    ) == [("Goldenen Hirsch", "object"), ("Goldener Hirsch", "place")]


def test_inflected_name_matching_two_stored_entries_merges_neither(session: Session) -> None:
    # Two stored names of one stem can come from an earlier run or a restore.
    book = _inn_book(session, ["Goldener Hirsch.", "Goldenes Hirsch.", *INN_TEXTS[1:]])
    for position, name in enumerate(["Goldener Hirsch", "Goldenes Hirsch"]):
        session.add(
            Entity(book_id=book.id, type="place", canonical_name=name, first_position=position)
        )
    session.commit()

    persist_block_extraction(
        session,
        book=book,
        chapter=book.chapters[0],
        paragraphs=[book.paragraphs[2]],
        extraction=ChapterExtraction.model_validate(_entity_answer("Goldenen Hirsch", "place")),
    )

    assert sorted(entity.canonical_name for entity in session.scalars(select(Entity))) == [
        "Goldenen Hirsch",
        "Goldener Hirsch",
        "Goldenes Hirsch",
    ]


def test_short_words_are_compared_only_as_written(session: Session) -> None:
    book = _inn_book(session, ["Ein Bär lief vorbei.", "Dann kamen die Bären."])

    _extract_paragraph_by_paragraph(
        session,
        book,
        [_entity_answer("Bär", "concept"), _entity_answer("Bären", "concept")],
    )

    assert sorted(entity.canonical_name for entity in session.scalars(select(Entity))) == [
        "Bär",
        "Bären",
    ]


@pytest.mark.parametrize(("kind", "positions"), [("nonfiction", [1]), ("fiction", [])])
def test_fact_before_the_name_of_its_entry_waits_for_it_in_nonfiction(
    session: Session, kind: str, positions: list[int]
) -> None:
    nonfiction = kind == "nonfiction"
    book = Book(
        title="Sparen",
        source_hash="f" * 64,
        status="parsed",
        kind=kind,
        subject="finance" if nonfiction else None,
    )
    chapter = Chapter(book=book, index=0, start_position=0, end_position=1, title="Eins")
    paragraphs = [
        Paragraph(book=book, chapter=chapter, position=position, text=text)
        for position, text in enumerate(
            ["Es zeigt, wie viel nach Schulden bleibt.", "Das nennt man Nettovermögen."]
        )
    ]
    session.add_all([book, *paragraphs])
    session.commit()
    extraction = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": "Nettovermögen",
                    "entity_type": "term" if nonfiction else "concept",
                }
            ],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "Nettovermögen",
                    "text": "Das Nettovermögen zeigt, wie viel nach Schulden bleibt.",
                    "source_excerpt": "wie viel nach Schulden bleibt",
                    "kind": "description",
                }
            ],
            "relationships": [],
        }
    )

    persist_block_extraction(
        session, book=book, chapter=chapter, paragraphs=paragraphs, extraction=extraction
    )

    assert list(session.scalars(select(Fact.position))) == positions
