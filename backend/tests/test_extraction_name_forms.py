"""Names the model gives in another grammatical form, and aliases that are no names."""

import json
from typing import cast

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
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
from app.models import Book, Chapter, Entity, EntityAlias, Paragraph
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
def test_leading_definite_article_is_no_part_of_a_names_identity(
    first: str, second: str
) -> None:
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
