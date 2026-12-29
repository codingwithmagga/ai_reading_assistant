import json

import pytest
from pydantic import ValidationError

from app.extraction_prompt import build_chapter_input, extraction_system_prompt
from app.extraction_schemas import (
    ChapterExtraction,
    ChapterParagraph,
    EntityType,
    KnownEntity,
    normalize_extraction,
    validate_chapter_references,
    validate_entity_references,
)
from app.extraction_yield import DropReason, ExtractionYield
from app.schemas import BookKind


def test_chapter_extraction_accepts_supported_data() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": "Marta",
                    "entity_type": "person",
                    "first_mention_ref": "p0",
                }
            ],
            "aliases": [
                {
                    "entity_name": "Marta",
                    "alias": "die Wirtin",
                    "paragraph_ref": "p0",
                }
            ],
            "facts": [
                {
                    "entity_name": "Marta",
                    "text": "Marta ist Wirtin.",
                    "paragraph_ref": "p0",
                    "source_excerpt": "Marta ist Wirtin.",
                    "kind": "description",
                }
            ],
            "relationships": [],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p0", text="Marta ist Wirtin. Alle nennen sie die Wirtin.")
    ]

    assert validate_chapter_references(result, paragraphs) == result


def test_reference_validation_repairs_wrong_fact_reference_from_source_text() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "Marta",
                    "text": "Marta hat die Wahrheit erfahren.",
                    "paragraph_ref": "p3",
                    "source_excerpt": "Marta erfuhr die Wahrheit.",
                    "kind": "event",
                }
            ],
            "relationships": [],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p3", text="Marta wartete."),
        ChapterParagraph(reference="p13", text="Marta erfuhr die Wahrheit."),
    ]

    repaired = validate_chapter_references(result, paragraphs)

    assert repaired.facts[0].paragraph_ref == "p13"


def test_reference_validation_repairs_unknown_references_within_the_block() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": "Marta",
                    "entity_type": "person",
                    "first_mention_ref": "p99",
                }
            ],
            "aliases": [
                {
                    "entity_name": "Marta",
                    "alias": "die Wirtin",
                    "paragraph_ref": "p98",
                }
            ],
            "facts": [],
            "relationships": [],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p0", text="Der Raum war leer."),
        ChapterParagraph(reference="p1", text="Die Wirtin Marta trat ein."),
    ]

    repaired = validate_chapter_references(result, paragraphs)

    assert repaired.entities[0].first_mention_ref == "p1"
    assert repaired.aliases[0].paragraph_ref == "p1"


def test_reference_validation_uses_later_relationship_endpoint() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [],
            "facts": [],
            "relationships": [
                {
                    "entity_a_name": "Dudley",
                    "entity_b_name": "Harry",
                    "label": "Bekannt",
                    "paragraph_ref": "p3",
                }
            ],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p3", text="Dudley spielte."),
        ChapterParagraph(reference="p12", text="Harry wurde erwähnt."),
    ]

    repaired = validate_chapter_references(result, paragraphs)

    assert repaired.relationships[0].paragraph_ref == "p12"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "entities": [
                {"canonical_name": "Marta", "entity_type": "animal", "first_mention_ref": "p0"}
            ]
        },
        {"entities": [{"canonical_name": " ", "entity_type": "person", "first_mention_ref": "p0"}]},
        {
            "entities": [
                {
                    "canonical_name": "Marta",
                    "entity_type": "person",
                    "first_mention_ref": "p0",
                    "position": 42,
                }
            ]
        },
        {
            "entities": [
                {"canonical_name": "Marta", "entity_type": "person", "first_mention_ref": "p0"}
            ],
            "position": 42,
        },
        {
            "facts": [
                {
                    "entity_name": "Marta",
                    "text": "Fakt",
                    "paragraph_ref": "p0",
                    "source_excerpt": "x" * 201,
                    "kind": "description",
                }
            ]
        },
        {
            "facts": [
                {
                    "entity_name": "Marta",
                    "text": "Fakt",
                    "paragraph_ref": "p0",
                    "source_excerpt": "Beleg",
                    "kind": "unknown",
                }
            ]
        },
        {
            "entities": [
                {
                    "canonical_name": "Marta",
                    "entity_type": "person",
                    "first_mention_ref": "chapter-1",
                }
            ]
        },
    ],
)
def test_chapter_extraction_rejects_invalid_or_unexpected_fields(payload: dict) -> None:
    with pytest.raises(ValidationError):
        ChapterExtraction.model_validate(payload)


def test_normalization_merges_duplicate_entity_names_keeping_the_earliest_mention() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {"canonical_name": "Marta", "entity_type": "person", "first_mention_ref": "p1"},
                {"canonical_name": "marta", "entity_type": "group", "first_mention_ref": "p0"},
                {"canonical_name": "Dorf", "entity_type": "place", "first_mention_ref": "p0"},
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )

    normalized = normalize_extraction(
        result, [ChapterParagraph(reference="p0", text="marta im Dorf")], []
    )

    assert [(e.canonical_name, e.entity_type.value) for e in normalized.entities] == [
        ("marta", "group"),
        ("Dorf", "place"),
    ]


def test_reference_validation_repairs_unknown_entity_reference() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {"canonical_name": "Marta", "entity_type": "person", "first_mention_ref": "p2"}
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )

    repaired = validate_chapter_references(
        result,
        [ChapterParagraph(reference="p0", text="Marta kommt herein.")],
    )

    assert repaired.entities[0].first_mention_ref == "p0"


def test_entity_named_in_several_paragraphs_starts_at_the_first_of_them() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {"canonical_name": "Marta", "entity_type": "person", "first_mention_ref": "p2"}
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p0", text="Der Raum war leer."),
        ChapterParagraph(reference="p1", text="Marta trat ein."),
        ChapterParagraph(reference="p2", text="Marta setzte sich."),
    ]

    repaired = validate_chapter_references(result, paragraphs)

    assert [entity.first_mention_ref for entity in repaired.entities] == ["p1"]


@pytest.mark.parametrize("excerpt", ["if name:\n        print(name)", "if name: print(name)"])
def test_excerpt_of_a_code_listing_locates_its_paragraph(excerpt: str) -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "greet",
                    "text": "greet gibt den Namen aus.",
                    "paragraph_ref": "p0",
                    "source_excerpt": excerpt,
                    "kind": "description",
                }
            ],
            "relationships": [],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p0", text="Ein Beispiel:"),
        ChapterParagraph(
            reference="p1", text="def greet(name):\n    if name:\n        print(name)"
        ),
    ]

    repaired = validate_chapter_references(result, paragraphs)

    assert [fact.paragraph_ref for fact in repaired.facts] == ["p1"]


@pytest.mark.parametrize("ellipsis", ["…", "...", " … "])
def test_excerpt_shortened_with_an_ellipsis_locates_its_paragraph(ellipsis: str) -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "Marta",
                    "text": "Marta bringt Suppe.",
                    "paragraph_ref": "p0",
                    "source_excerpt": f"Marta trägt{ellipsis}die heiße Suppe herein.",
                    "kind": "event",
                }
            ],
            "relationships": [],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p0", text="Der Raum war leer."),
        ChapterParagraph(
            reference="p1", text="Marta trägt mit beiden Händen die heiße Suppe herein."
        ),
    ]

    repaired = validate_chapter_references(result, paragraphs)

    assert [fact.paragraph_ref for fact in repaired.facts] == ["p1"]


def test_alias_the_block_does_not_name_is_dropped_even_if_its_owner_is_named() -> None:
    # The model may know a later name of the owner, from the book itself or elsewhere.
    result = ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [
                {"entity_name": "der Fremde", "alias": "Bert Hansen", "paragraph_ref": "p1"}
            ],
            "facts": [],
            "relationships": [],
        }
    )
    item_yield = ExtractionYield()

    repaired = validate_chapter_references(
        result,
        [
            ChapterParagraph(reference="p0", text="Ein Schiff legt an."),
            ChapterParagraph(reference="p1", text="Der Fremde fragt nach dem Weg."),
        ],
        item_yield,
    )

    assert repaired.aliases == []
    assert item_yield.aliases.dropped == {DropReason.EVIDENCE_MISSING: 1}


def test_alias_named_in_several_paragraphs_starts_at_the_first_of_them() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [{"entity_name": "Marta", "alias": "die Wirtin", "paragraph_ref": "p2"}],
            "facts": [],
            "relationships": [],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p0", text="Marta kommt herein."),
        ChapterParagraph(reference="p1", text="Die Wirtin lacht."),
        ChapterParagraph(reference="p2", text="Die Wirtin schenkt ein."),
    ]

    repaired = validate_chapter_references(result, paragraphs)

    assert [alias.paragraph_ref for alias in repaired.aliases] == ["p1"]


def test_reference_validation_accepts_non_verbatim_excerpt() -> None:
    result = ChapterExtraction.model_validate(
        {
            "facts": [
                {
                    "entity_name": "Marta",
                    "text": "Marta ist Wirtin.",
                    "paragraph_ref": "p0",
                    "source_excerpt": "Marta ist Königin.",
                    "kind": "description",
                }
            ],
            "entities": [],
            "aliases": [],
            "relationships": [],
        }
    )

    repaired = validate_chapter_references(
        result,
        [ChapterParagraph(reference="p0", text="Marta ist Wirtin.")],
    )

    assert repaired.facts[0].source_excerpt == "Marta ist Königin."


def test_reference_validation_preserves_ellipsis_excerpt() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "Albus Dumbledore",
                    "text": "Albus Dumbledore ist am Ligusterweg erschienen.",
                    "paragraph_ref": "p18",
                    "source_excerpt": (
                        "An der Ecke erschien ein Mann, so jäh und lautlos..."
                        "Der Name dieses Mannes war Albus Dumbledore."
                    ),
                    "kind": "event",
                }
            ],
            "relationships": [],
        }
    )
    paragraphs = [
        ChapterParagraph(
            reference="p18",
            text=(
                "An der Ecke, die sie beobachtet hatte, erschien ein Mann, "
                "so jäh und lautlos, als wäre er geradewegs aus dem Boden gewachsen. "
                "Der Name dieses Mannes war Albus Dumbledore."
            ),
        )
    ]

    repaired = validate_chapter_references(result, paragraphs)

    assert repaired.facts[0].source_excerpt == (
        "An der Ecke erschien ein Mann, so jäh und lautlos..."
        "Der Name dieses Mannes war Albus Dumbledore."
    )


def test_future_relationship_reference_is_not_accepted_or_shifted() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": "Harry",
                    "entity_type": "person",
                    "first_mention_ref": "p12",
                }
            ],
            "aliases": [],
            "facts": [],
            "relationships": [
                {
                    "entity_a_name": "Dudley",
                    "entity_b_name": "Harry",
                    "label": "Bekannt",
                    "paragraph_ref": "p3",
                }
            ],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p3", text="Dudley war anwesend."),
        ChapterParagraph(reference="p12", text="Harry wurde erwähnt."),
    ]

    with pytest.raises(ValueError, match=r"relationships\[0\].*not known.*do not move"):
        validate_entity_references(result, paragraphs, [])


def test_reference_validation_rejects_duplicate_input_references() -> None:
    with pytest.raises(ValueError, match="eindeutig"):
        validate_chapter_references(
            ChapterExtraction(entities=[], aliases=[], facts=[], relationships=[]),
            [
                ChapterParagraph(reference="p0", text="Absatz eins."),
                ChapterParagraph(reference="p0", text="Absatz zwei."),
            ],
        )


def test_chapter_input_only_contains_local_references_and_supplied_text() -> None:
    request = build_chapter_input(
        kind=BookKind.FICTION,
        subject=None,
        chapter_title="Kapitel 1",
        paragraphs=[ChapterParagraph(reference="p0", text="Marta kommt herein.")],
        known_entities=[KnownEntity(canonical_name="Marta", entity_type=EntityType.PERSON)],
    )
    payload = json.loads(request)

    assert payload["paragraphs"] == [{"text": "Marta kommt herein."}]
    assert payload["known_entities"] == [
        {"canonical_name": "Marta", "entity_type": "person", "aliases": []}
    ]
    assert "position" not in request
    assert "global_position" not in request
    assert "p1" not in request


def test_system_prompt_forbids_later_chapters_and_global_positions() -> None:
    prompt = extraction_system_prompt(BookKind.FICTION, None)

    assert "later chapters" in prompt
    assert "global positions" in prompt


def test_system_prompt_requires_self_contained_facts_with_context() -> None:
    prompt = extraction_system_prompt(BookKind.FICTION, None)

    assert "understandable on its own" in prompt
    assert "Never leave a pronoun" in prompt
    assert "cause or trigger" in prompt
    assert "record it for each relevant" in prompt
    assert "concise" not in prompt


def test_system_prompt_limits_relationships_to_lasting_bonds() -> None:
    prompt = extraction_system_prompt(BookKind.FICTION, None)

    assert "lasting bond" in prompt
    assert "teacher of" in prompt
    assert "at most three words" in prompt
    assert "never an action or event" in prompt


def test_chapter_input_describes_relationship_label_as_short_bond() -> None:
    request = build_chapter_input(
        kind=BookKind.FICTION,
        subject=None,
        chapter_title=None,
        paragraphs=[ChapterParagraph(reference="p0", text="Marta kommt herein.")],
        known_entities=[],
    )
    payload = json.loads(request)

    label_hint = payload["required_output_shape"]["relationships"][0]["label"]
    assert "lasting bond" in label_hint
    assert "at most three words" in label_hint


def test_extraction_asks_for_a_narration_of_the_block() -> None:
    request = build_chapter_input(
        kind=BookKind.FICTION,
        subject=None,
        chapter_title=None,
        paragraphs=[ChapterParagraph(reference="p0", text="Marta kommt herein.")],
        known_entities=[],
    )

    assert "narration" in json.loads(request)["required_output_shape"]["block_summary"]
    prompt = extraction_system_prompt(BookKind.FICTION, None)
    assert "In block_summary, narrate" in prompt
    assert "supplied paragraphs only" in prompt


def test_entity_references_follow_supplied_order_and_alias_positions() -> None:
    paragraphs = [
        ChapterParagraph(reference="p10", text="Nora appears."),
        ChapterParagraph(reference="p2", text="Nora is called N."),
    ]
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {"canonical_name": "Nora", "entity_type": "person", "first_mention_ref": "p10"}
            ],
            "aliases": [{"entity_name": "Nora", "alias": "N", "paragraph_ref": "p2"}],
            "facts": [
                {
                    "entity_name": "N",
                    "text": "Known.",
                    "paragraph_ref": "p2",
                    "source_excerpt": "Nora",
                    "kind": "description",
                }
            ],
            "relationships": [],
        }
    )
    validate_chapter_references(result, paragraphs)
    assert validate_entity_references(result, paragraphs, []) == result
    result.facts[0].paragraph_ref = "p10"
    with pytest.raises(ValueError, match=r"facts\[0\]"):
        validate_entity_references(result, paragraphs, [])


def test_known_alias_is_available_from_start_and_ambiguity_is_rejected() -> None:
    paragraphs = [ChapterParagraph(reference="p0", text="First paragraph.")]
    result = ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "N",
                    "text": "A fact",
                    "paragraph_ref": "p0",
                    "source_excerpt": "First",
                    "kind": "description",
                }
            ],
            "relationships": [],
        }
    )
    known = [KnownEntity(canonical_name="Nora", entity_type="person", aliases=["N"])]
    assert validate_entity_references(result, paragraphs, known) == result
    known.append(KnownEntity(canonical_name="N", entity_type="person"))
    with pytest.raises(ValueError, match="ambiguous"):
        validate_entity_references(result, paragraphs, known)


def test_normalize_extraction_uses_known_canonical_names_and_types() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": "Harry Potter",
                    "entity_type": "person",
                    "first_mention_ref": "p0",
                },
                {
                    "canonical_name": "Rubeus Hagrid",
                    "entity_type": "person",
                    "first_mention_ref": "p14",
                },
            ],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "Harry",
                    "text": "Harry lebt bei den Dursleys.",
                    "paragraph_ref": "p3",
                    "source_excerpt": "Harry",
                    "kind": "description",
                }
            ],
            "relationships": [],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p3", text="Harry kommt zu seiner Tante."),
        ChapterParagraph(reference="p14", text="Hagrid brachte das Kind."),
    ]
    known = [
        KnownEntity(
            canonical_name="HARRY POTTER",
            entity_type=EntityType.CONCEPT,
            aliases=["Harry"],
        ),
        KnownEntity(
            canonical_name="Rubeus Hagrid",
            entity_type=EntityType.PERSON,
        ),
    ]

    normalized = normalize_extraction(result, paragraphs, known)

    assert normalized.entities == []
    assert normalized.facts[0].entity_name == "HARRY POTTER"
    assert normalized.facts[0].paragraph_ref == "p3"


def test_normalize_extraction_does_not_match_shared_single_word() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": "Frau Keller",
                    "entity_type": "person",
                    "first_mention_ref": "p0",
                }
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )
    known = [
        KnownEntity(canonical_name="Marta Keller", entity_type=EntityType.PERSON),
    ]

    normalized = normalize_extraction(
        result,
        [ChapterParagraph(reference="p0", text="Frau Keller betrat das Haus.")],
        known,
    )

    assert [entity.canonical_name for entity in normalized.entities] == ["Frau Keller"]
    assert normalized.entities[0].entity_type == EntityType.PERSON


def test_normalize_extraction_keeps_different_people_with_shared_surname() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": "Frau Keller",
                    "entity_type": "person",
                    "first_mention_ref": "p0",
                }
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )
    known = [
        KnownEntity(canonical_name="Marta Keller", entity_type=EntityType.PERSON),
        KnownEntity(canonical_name="Lea Keller", entity_type=EntityType.PERSON),
    ]

    normalized = normalize_extraction(
        result,
        [ChapterParagraph(reference="p0", text="Frau Keller trat ein.")],
        known,
    )

    assert [entity.canonical_name for entity in normalized.entities] == ["Frau Keller"]


def test_normalize_extraction_resolves_only_exact_alias() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": "Marta",
                    "entity_type": "person",
                    "first_mention_ref": "p0",
                }
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )
    known = [
        KnownEntity(
            canonical_name="Marta Keller",
            entity_type=EntityType.PERSON,
            aliases=["Marta"],
        )
    ]

    normalized = normalize_extraction(
        result,
        [ChapterParagraph(reference="p0", text="Marta trat ein.")],
        known,
    )

    assert normalized.entities == []


def test_normalize_extraction_drops_cross_type_alias_merge() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": "Marta Keller",
                    "entity_type": "person",
                    "first_mention_ref": "p0",
                },
                {
                    "canonical_name": "Haus Keller",
                    "entity_type": "place",
                    "first_mention_ref": "p0",
                },
            ],
            "aliases": [
                {
                    "entity_name": "Marta Keller",
                    "alias": "Haus Keller",
                    "paragraph_ref": "p0",
                }
            ],
            "facts": [],
            "relationships": [],
        }
    )
    known = [
        KnownEntity(canonical_name="Marta Keller", entity_type=EntityType.PERSON),
        KnownEntity(canonical_name="Haus Keller", entity_type=EntityType.PLACE),
    ]

    normalized = normalize_extraction(
        result,
        [ChapterParagraph(reference="p0", text="Marta Keller steht vor dem Haus Keller.")],
        known,
    )

    assert normalized.entities == []
    assert normalized.aliases == []


def test_normalize_extraction_keeps_ambiguous_exact_name_unresolved() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": "N",
                    "entity_type": "person",
                    "first_mention_ref": "p0",
                }
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )
    known = [
        KnownEntity(canonical_name="Nora", entity_type=EntityType.PERSON, aliases=["N"]),
        KnownEntity(canonical_name="N", entity_type=EntityType.PLACE),
    ]

    normalized = normalize_extraction(
        result,
        [ChapterParagraph(reference="p0", text="N erschien.")],
        known,
    )

    assert len(normalized.entities) == 1
    assert normalized.entities[0].canonical_name == "N"
    assert normalized.entities[0].entity_type == EntityType.PERSON


def test_normalize_extraction_drops_unresolved_relationships_and_aliases() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [
                {
                    "entity_name": "Unknown Person",
                    "alias": "Mystery",
                    "paragraph_ref": "p0",
                }
            ],
            "facts": [],
            "relationships": [
                {
                    "entity_a_name": "Unknown Person",
                    "entity_b_name": "Unknown Place",
                    "label": "bekannt",
                    "paragraph_ref": "p0",
                }
            ],
        }
    )
    paragraphs = [ChapterParagraph(reference="p0", text="Die Geschichte beginnt.")]

    normalized = normalize_extraction(result, paragraphs, [])

    assert normalized.aliases == []
    assert normalized.relationships == []


@pytest.mark.parametrize(
    ("canonical_name", "alias_name"),
    [
        ("Mrs Dursley", "Tante Petunia"),
        ("Mr Dursley", "Onkel Vernon"),
    ],
)
def test_normalize_extraction_merges_alias_shadowing_another_entity(
    canonical_name: str,
    alias_name: str,
) -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": canonical_name,
                    "entity_type": "person",
                    "first_mention_ref": "p0",
                },
                {
                    "canonical_name": alias_name,
                    "entity_type": "person",
                    "first_mention_ref": "p0",
                },
            ],
            "aliases": [
                {
                    "entity_name": canonical_name,
                    "alias": alias_name,
                    "paragraph_ref": "p0",
                }
            ],
            "facts": [
                {
                    "entity_name": alias_name,
                    "text": "Sie wohnt bei den Dursleys.",
                    "paragraph_ref": "p0",
                    "source_excerpt": canonical_name,
                    "kind": "description",
                }
            ],
            "relationships": [
                {
                    "entity_a_name": "Dudley",
                    "entity_b_name": alias_name,
                    "label": "Sohn",
                    "paragraph_ref": "p0",
                }
            ],
        }
    )
    known = [
        KnownEntity(
            canonical_name=canonical_name,
            entity_type=EntityType.PERSON,
        ),
        KnownEntity(
            canonical_name=alias_name,
            entity_type=EntityType.PERSON,
        ),
    ]

    normalized = normalize_extraction(
        result,
        [ChapterParagraph(reference="p0", text=f"{canonical_name} und {alias_name}.")],
        known,
    )

    assert normalized.entities == []
    assert len(normalized.aliases) == 1
    assert normalized.aliases[0].entity_name == canonical_name
    assert normalized.aliases[0].alias == alias_name
    assert len(normalized.facts) == 1
    assert normalized.facts[0].entity_name == canonical_name


def test_multiple_entity_type_conflicts_are_reported_together() -> None:
    paragraphs = [ChapterParagraph(reference="p0", text="Nora and Marta appear.")]
    result = ChapterExtraction.model_validate(
        {
            "entities": [
                {
                    "canonical_name": "Nora",
                    "entity_type": "place",
                    "first_mention_ref": "p0",
                },
                {
                    "canonical_name": "Marta",
                    "entity_type": "group",
                    "first_mention_ref": "p0",
                },
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )
    known = [
        KnownEntity(canonical_name="Nora", entity_type=EntityType.PERSON),
        KnownEntity(canonical_name="Marta", entity_type=EntityType.PERSON),
    ]

    with pytest.raises(ValueError) as caught:
        validate_entity_references(result, paragraphs, known)

    message = str(caught.value)
    assert "entities[0].entity_type" in message
    assert "existing type: person" in message
    assert "received type: place" in message
    assert "entities[1].entity_type" in message
    assert "received type: group" in message


def test_reference_validation_rejects_conflicting_alias_owner_and_type() -> None:
    paragraphs = [ChapterParagraph(reference="p0", text="Two people.")]
    known = [
        KnownEntity(canonical_name="Nora", entity_type="person"),
        KnownEntity(canonical_name="Marta", entity_type="person"),
    ]
    conflict = ChapterExtraction.model_validate(
        {
            "entities": [],
            "facts": [],
            "relationships": [],
            "aliases": [{"entity_name": "Nora", "alias": "Marta", "paragraph_ref": "p0"}],
        }
    )
    with pytest.raises(ValueError, match="different entity"):
        validate_entity_references(conflict, paragraphs, known)
    conflict = ChapterExtraction.model_validate(
        {
            "entities": [
                {"canonical_name": "Nora", "entity_type": "place", "first_mention_ref": "p0"}
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )
    with pytest.raises(ValueError, match="existing type: person"):
        validate_entity_references(conflict, paragraphs, known)


@pytest.mark.parametrize(
    ("model_name", "stored_name"),
    [
        ("Tante Petunia.", "Tante Petunia"),
        ("Tante Petunia,", "Tante Petunia"),
        ("Tante Petunia;", "Tante Petunia"),
        ("Tante Petunia:", "Tante Petunia"),
        ("Tante Petunia!", "Tante Petunia"),
        ("Tante Petunia?", "Tante Petunia"),
        ("Tante Petunia…", "Tante Petunia"),
        ("Tante Petunia...", "Tante Petunia"),
        ("Tante Petunia.«", "Tante Petunia"),
        ("Tante Petunia!“", "Tante Petunia"),
        ('Tante Petunia."', "Tante Petunia"),
        ("Tante Petunia?» ", "Tante Petunia"),
        ("Tante Petunia", "Tante Petunia"),
        ("Mr H.", "Mr H."),
        ("J.", "J."),
        ("Hans P.,", "Hans P."),
        ("Martin Luther King Jr.", "Martin Luther King Jr."),
        ("Karl Sr.", "Karl Sr."),
        ("Firma u.a.", "Firma u.a."),
        ("Jens'", "Jens'"),
        ("»Der Graue«", "»Der Graue«"),
        ("Was?!", "Was"),
    ],
)
def test_model_names_lose_trailing_sentence_punctuation(model_name: str, stored_name: str) -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [{"canonical_name": model_name, "entity_type": "person"}],
            "aliases": [{"entity_name": model_name, "alias": model_name}],
            "facts": [
                {
                    "entity_name": model_name,
                    "text": "Sie lächelt.",
                    "source_excerpt": "Sie lächelt.",
                    "kind": "event",
                }
            ],
            "relationships": [
                {"entity_a_name": model_name, "entity_b_name": model_name, "label": "Nichte."}
            ],
        }
    )

    assert result.entities[0].canonical_name == stored_name
    assert result.aliases[0].entity_name == stored_name
    assert result.aliases[0].alias == stored_name
    assert result.facts[0].entity_name == stored_name
    assert result.relationships[0].entity_a_name == stored_name
    assert result.relationships[0].entity_b_name == stored_name
    assert result.relationships[0].label == "Nichte."
    assert result.facts[0].text == "Sie lächelt."


@pytest.mark.parametrize("model_name", [".", "?!", "«", " … "])
def test_model_name_of_only_punctuation_is_rejected(model_name: str) -> None:
    with pytest.raises(ValidationError):
        ChapterExtraction.model_validate(
            {
                "entities": [],
                "aliases": [{"entity_name": "Petunia", "alias": model_name}],
                "facts": [],
                "relationships": [],
            }
        )


def test_alias_with_trailing_period_merges_with_known_alias() -> None:
    result = ChapterExtraction.model_validate(
        {
            "entities": [],
            "aliases": [
                {"entity_name": "Petunia.", "alias": "Tante Petunia.", "paragraph_ref": "p0"}
            ],
            "facts": [
                {
                    "entity_name": "Tante Petunia.",
                    "text": "Tante Petunia ruft nach dem Jungen.",
                    "paragraph_ref": "p0",
                    "source_excerpt": "rief Tante Petunia",
                    "kind": "event",
                }
            ],
            "relationships": [],
        }
    )
    paragraphs = [
        ChapterParagraph(reference="p0", text="»Steh auf!«, rief Tante Petunia."),
    ]
    known = [
        KnownEntity(
            canonical_name="Petunia",
            entity_type=EntityType.PERSON,
            aliases=["Tante Petunia"],
        )
    ]

    normalized = validate_chapter_references(
        normalize_extraction(result, paragraphs, known), paragraphs
    )

    assert [(alias.entity_name, alias.alias) for alias in normalized.aliases] == [
        ("Petunia", "Tante Petunia")
    ]
    assert normalized.facts[0].entity_name == "Petunia"


def test_system_prompt_links_known_entities_only_from_the_paragraphs() -> None:
    prompt = extraction_system_prompt(BookKind.FICTION, None)

    assert "two known entities are the same one" in prompt
    assert "only when\nthe paragraphs themselves show it" in prompt


def test_system_prompt_keeps_aliases_to_names_and_quoted_material_apart() -> None:
    prompt = extraction_system_prompt(BookKind.FICTION, None)

    assert "never a description, a phrase, or a place expression" in prompt
    assert "new name, return that\nname as an alias" in prompt
    assert "authors. Never\nattach their names or facts to a character" in prompt
    assert "Not an\n  unnamed room" in prompt
    assert "a ring, a letter" not in prompt
    assert "record it for both" in prompt


def test_system_prompt_keeps_descriptions_out_of_entities() -> None:
    prompt = extraction_system_prompt(BookKind.FICTION, None)

    assert 'A description such as "an old man"' in prompt
