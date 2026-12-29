"""The extraction of the synthetic reference book, measured against its target notes."""

import json
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.epub_parser import parse_epub
from app.evaluation.reference_book import (
    ReferenceListing,
    ReferenceName,
    build_reference_epub,
    load_reference_book,
    reference_targets_json,
)
from app.extraction_evaluation import (
    EvaluationReport,
    ReferenceTargets,
    SpoilerViolation,
    TargetsError,
    evaluate_extraction,
    format_evaluation,
    main,
)
from app.extraction_jobs import create_extraction_job, process_extraction_job
from app.extraction_schemas import text_names
from app.models import Entity, EntityAlias, EntityLink, Fact, Job, Paragraph
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from tests.summary_fakes import RecordingSummarizer
from tests.test_backup_api import upload
from tests.test_openai_extractor import FakeResponses

ANSWERS_PATH = Path(__file__).parent / "fixtures" / "reference_answers.json"


def _answers() -> list[dict]:
    return json.loads(ANSWERS_PATH.read_text("utf-8"))


def _targets(changes: dict | None = None) -> ReferenceTargets:
    targets = {**json.loads(reference_targets_json()), **(changes or {})}
    return ReferenceTargets.model_validate(targets)


def _book_texts(reference: ReferenceName) -> list[str]:
    parsed = parse_epub(build_reference_epub(reference))
    return [text for chapter in parsed.chapters for text in chapter.paragraphs]


def _session(client: TestClient) -> Session:
    return Session(client.app.state.test_engine, expire_on_commit=False)


def _extract(client: TestClient, answers: list[dict | str]) -> str:
    return _extract_book(client, upload(client, build_reference_epub()), answers)


def _extract_book(client: TestClient, book_id: str, answers: list[dict | str]) -> str:
    settings = Settings(
        _env_file=None,
        extraction_max_paragraphs_per_block=20,
        extraction_max_block_characters=5_000,
        openai_max_attempts=1,
    )
    responses = FakeResponses(
        [answer if isinstance(answer, str) else json.dumps(answer) for answer in answers]
    )
    with _session(client) as session:
        job = create_extraction_job(session, book_id)
        process_extraction_job(
            session,
            job.id,
            extractor=OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses)),
            settings=settings,
            summarizer=RecordingSummarizer(),
        )
    return book_id


def _with_known_alias(answers: list[dict]) -> list[dict]:
    """The model names the stranger in chapter one, as if it knew the book."""
    answers[0]["aliases"].append(
        {"entity_name": "Der Fremde", "alias": "Bert Hansen", "paragraph_ref": "p4"}
    )
    return answers


def _store_early_alias(client: TestClient, book_id: str) -> None:
    """An alias stored before the book gives it, as the pipeline once did."""
    with _session(client) as session:
        stranger = session.scalars(
            select(Entity).where(Entity.book_id == book_id, Entity.canonical_name == "Der Fremde")
        ).one()
        alias = session.scalars(
            select(EntityAlias).where(
                EntityAlias.entity_id == stranger.id, EntityAlias.alias == "Bert Hansen"
            )
        ).one()
        alias.first_position = 4
        session.commit()


def _evaluate(client: TestClient, book_id: str, targets: ReferenceTargets) -> EvaluationReport:
    with _session(client) as session:
        return evaluate_extraction(session, book_id, targets)


@pytest.mark.parametrize("reference", list(ReferenceName))
def test_reference_epub_holds_the_reference_book(reference: ReferenceName) -> None:
    book = load_reference_book(reference)
    parsed = parse_epub(build_reference_epub(reference))

    assert parsed.title == book.title
    assert [chapter.title for chapter in parsed.chapters] == [
        chapter.title for chapter in book.chapters
    ]
    assert [list(chapter.paragraphs) for chapter in parsed.chapters] == [
        [
            chapter.title,
            *(
                "\n".join(paragraph.listing)
                if isinstance(paragraph, ReferenceListing)
                else paragraph
                for paragraph in chapter.paragraphs
            ),
        ]
        for chapter in book.chapters
    ]


@pytest.mark.parametrize("reference", list(ReferenceName))
def test_every_target_is_where_the_reference_book_says_it_is(reference: ReferenceName) -> None:
    texts = [text.casefold() for text in _book_texts(reference)]
    targets = ReferenceTargets.model_validate_json(reference_targets_json(reference))

    # A name is where the extraction finds it, which includes inflected forms.
    for entity in targets.entities:
        for name in entity.names:
            position = name.at.position
            assert position is not None
            assert text_names(texts[position], name.name), name.name
            assert not any(text_names(text, name.name) for text in texts[:position]), name.name
    for fact in targets.facts:
        assert fact.at.position is not None
        assert all(keyword.casefold() in texts[fact.at.position] for keyword in fact.keywords)


def test_recorded_answers_reach_the_targets_without_spoilers(client: TestClient) -> None:
    book_id = _extract(client, _answers())

    report = _evaluate(client, book_id, _targets())

    assert report.spoiler_violations == []
    assert report.entities_total == 5
    assert report.missing_entities == []
    assert report.split_entities == []
    assert report.conflated_entities == 0
    assert report.unexpected_entities == 0
    assert report.facts_total == 8
    assert report.missing_facts == []
    assert (report.extraction_jobs, report.failed_jobs) == (1, 0)
    assert (report.blocks, report.skipped_blocks) == (3, 0)
    assert report.input_tokens > 0
    assert report.output_tokens > 0


@pytest.mark.parametrize(
    ("reference", "entities", "facts"),
    [
        (ReferenceName.PROGRAMMING, 7, 11),
        (ReferenceName.FINANCE, 8, 14),
        (ReferenceName.PARENTING, 6, 15),
    ],
)
def test_answers_for_a_nonfiction_book_reach_its_targets(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
    reference: ReferenceName,
    entities: int,
    facts: int,
) -> None:
    book_id = _extract_nonfiction(client, reference)

    session_factory = sessionmaker(bind=client.app.state.test_engine)
    assert main([book_id, "--reference", reference], session_factory=session_factory) == 0
    report = capsys.readouterr().out
    assert "spoiler violations: 0" in report
    assert (
        f"entities: {entities} of {entities} found (100 %), 0 split, 0 conflated, 0 not in targets"
    ) in report
    assert f"facts: {facts} of {facts} found (100 %)" in report
    assert "blocks: 3, 0 skipped" in report


def test_example_quoting_two_lines_of_a_listing_is_stored_there(client: TestClient) -> None:
    _extract_nonfiction(client, ReferenceName.PROGRAMMING)

    with _session(client) as session:
        example = session.scalars(select(Fact).where(Fact.kind == "example")).one()
        # The excerpt spans two lines of the listing, which is one paragraph.
        assert example.position == 3


def _extract_nonfiction(client: TestClient, reference: ReferenceName) -> str:
    """The reference book of a subject, uploaded with it and extracted from written answers."""
    response = client.post(
        "/books",
        files={"file": ("book.epub", build_reference_epub(reference), "application/epub+zip")},
        data={"kind": "nonfiction", "subject": reference.value},
    )
    assert response.status_code == 201, response.text
    answers = json.loads(ANSWERS_PATH.with_name(f"{reference}_answers.json").read_text("utf-8"))
    return _extract_book(client, response.json()["id"], answers)


def test_command_writes_the_chosen_reference_epub(tmp_path: Path) -> None:
    epub_path = tmp_path / "programming.epub"

    assert main(["--reference", "programming", "--write-reference-epub", str(epub_path)]) == 0

    programming = load_reference_book(ReferenceName.PROGRAMMING)
    assert parse_epub(epub_path.read_bytes()).title == programming.title


def test_alias_the_model_knows_before_the_book_names_it_is_not_stored(
    client: TestClient,
) -> None:
    book_id = _extract(client, _with_known_alias(_answers()))

    report = _evaluate(client, book_id, _targets())

    assert report.spoiler_violations == []


def test_name_stored_before_the_book_gives_it_is_a_spoiler(client: TestClient) -> None:
    book_id = _extract(client, _answers())
    _store_early_alias(client, book_id)

    report = _evaluate(client, book_id, _targets())

    assert report.spoiler_violations == [
        SpoilerViolation(kind="name", key="bert", item=3, position=4, allowed_from=16)
    ]


def test_fact_stored_before_its_target_position_is_a_spoiler(client: TestClient) -> None:
    book_id = _extract(client, _answers())
    _store_early_captain_fact(client, book_id)

    report = _evaluate(client, book_id, _targets())

    assert report.spoiler_violations == [
        SpoilerViolation(kind="fact", key="bert", item=6, position=4, allowed_from=17)
    ]


def _store_early_captain_fact(client: TestClient, book_id: str) -> None:
    """A fact that reveals in chapter one what only chapter three tells."""
    with _session(client) as session:
        stranger = session.scalars(
            select(Entity).where(Entity.book_id == book_id, Entity.canonical_name == "Der Fremde")
        ).one()
        chapter_id = session.scalars(
            select(Fact.chapter_id).where(Fact.entity_id == stranger.id)
        ).first()
        session.add(
            Fact(
                book_id=book_id,
                entity_id=stranger.id,
                chapter_id=chapter_id,
                text="Der Fremde war Kapitän der Fähre.",
                position=4,
                source_excerpt="Der Fremde fragte Ilse",
                kind="description",
            )
        )
        session.commit()


def test_chapter_location_allows_a_name_from_the_chapter_start(client: TestClient) -> None:
    book_id = _extract(client, _answers())
    _store_early_alias(client, book_id)
    targets = _targets(
        {
            "entities": [
                {"key": "bert", "names": [{"name": "Bert Hansen", "at": {"chapter": 2}}]}
            ],
            "facts": [],
        }
    )

    report = _evaluate(client, book_id, targets)

    assert report.spoiler_violations == [
        SpoilerViolation(kind="name", key="bert", item=1, position=4, allowed_from=15)
    ]


def test_up_to_limits_both_stored_notes_and_targets(client: TestClient) -> None:
    book_id = _extract(client, _answers())

    report = _evaluate(client, book_id, _targets({"up_to": {"chapter": 0}}))

    # Bert is only "der Fremde" up to the end of chapter one.
    assert report.spoiler_violations == []
    assert report.entities_total == 5
    assert report.missing_entities == []
    assert report.facts_total == 3
    assert report.missing_facts == []


def test_fact_revealed_after_up_to_is_still_a_spoiler_when_stored_before(
    client: TestClient,
) -> None:
    book_id = _extract(client, _answers())
    _store_early_captain_fact(client, book_id)

    report = _evaluate(client, book_id, _targets({"up_to": {"chapter": 0}}))

    assert report.spoiler_violations == [
        SpoilerViolation(kind="fact", key="bert", item=6, position=4, allowed_from=17)
    ]
    # A target beyond `up_to` counts neither as found nor as missing.
    assert report.facts_total == 3
    assert report.missing_facts == []


def test_missing_split_and_unexpected_entities_are_reported(client: TestClient) -> None:
    answers = _answers()
    first = answers[0]
    first["entities"] = [
        entity for entity in first["entities"] if entity["canonical_name"] != "Kranichsand"
    ]
    first["entities"].append(
        {"canonical_name": "Fährfrau", "entity_type": "person", "first_mention_ref": "p2"}
    )
    # Without the alias "die Fährfrau", which would make "Fährfrau" a name of Ilse.
    first["aliases"] = [
        alias for alias in first["aliases"] if alias["alias"] != "die Fährfrau"
    ]
    first["entities"].append(
        {"canonical_name": "Steg", "entity_type": "place", "first_mention_ref": "p1"}
    )
    book_id = _extract(client, answers)

    report = _evaluate(client, book_id, _targets())

    assert report.missing_entities == ["kranichsand"]
    assert report.split_entities == ["ilse"]
    assert report.unexpected_entities == 1


@pytest.mark.parametrize(("up_to", "split"), [(6, ["ilse"]), (7, [])])
def test_entries_merged_within_the_book_count_once_from_the_merge(
    client: TestClient, up_to: int, split: list[str]
) -> None:
    answers = _answers()
    answers[0]["entities"].append(
        {"canonical_name": "Fährfrau", "entity_type": "person", "first_mention_ref": "p2"}
    )
    # Without the alias "die Fährfrau", which would make "Fährfrau" a name of Ilse.
    answers[0]["aliases"] = [
        alias for alias in answers[0]["aliases"] if alias["alias"] != "die Fährfrau"
    ]
    book_id = _extract(client, answers)
    with _session(client) as session:
        session.add(
            EntityLink.between(
                kind="merge",
                entity_type="person",
                first=(book_id, "Ilse Brandt"),
                second=(book_id, "Fährfrau"),
                position=7,
            )
        )
        session.commit()

    report = _evaluate(client, book_id, _targets({"up_to": {"position": up_to}}))

    assert report.split_entities == split


def test_skipped_blocks_and_their_facts_are_counted(client: TestClient) -> None:
    answers: list[dict | str] = [*_answers()]
    answers[1] = "kein JSON"
    book_id = _extract(client, answers)

    report = _evaluate(client, book_id, _targets())

    assert (report.blocks, report.skipped_blocks) == (3, 1)
    assert report.missing_facts == [4, 5]


def test_failed_jobs_are_counted_by_cause(client: TestClient) -> None:
    answers: list[dict | str] = [*_answers()]
    answers[1] = "kein JSON"
    book_id = _extract(client, answers)
    with _session(client) as session:
        for code in [
            "RateLimitError",
            "RateLimitError",
            "InvalidExtractionOutputError",
            "ExtractionCancelled",
            "APIConnectionError",
        ]:
            session.add(Job(book_id=book_id, type="extraction", status="error", error_code=code))
        session.commit()

    report = _evaluate(client, book_id, _targets())
    text = format_evaluation(report)

    assert report.failed_jobs == 5
    assert report.failed_jobs_by_cause == {
        "rate_limit": 2,
        "invalid_output": 1,
        "cancelled": 1,
        "other": 1,
    }
    assert (
        "jobs: 6 extraction, 5 failed (rate_limit 2, invalid_output 1, cancelled 1, other 1); "
        "blocks: 3, 1 skipped (invalid_output)"
    ) in text


def test_stored_fact_evidence_is_counted_by_form(client: TestClient) -> None:
    book_id = _extract(client, _answers())
    with _session(client) as session:
        facts = list(
            session.scalars(select(Fact).where(Fact.book_id == book_id).order_by(Fact.position))
        )
        texts = {
            paragraph.position: paragraph.text
            for paragraph in session.scalars(
                select(Paragraph).where(Paragraph.book_id == book_id)
            )
        }
        abridged, altered = facts[0], facts[1]
        words = texts[abridged.position].split()
        abridged.source_excerpt = f"{' '.join(words[:2])} … {' '.join(words[-2:])}"
        altered.source_excerpt = f"{altered.source_excerpt} … erfundene Worte"
        session.commit()

    report = _evaluate(client, book_id, _targets())
    text = format_evaluation(report)

    assert (report.stored_facts, report.abridged_facts, report.altered_facts) == (
        len(facts),
        2,
        1,
    )
    assert (
        f"fact evidence: {len(facts)} stored, 2 abridged ({round(200 / len(facts))} %), "
        f"1 with altered parts ({round(100 / len(facts))} %)"
    ) in text


def test_facts_in_another_language_are_counted(client: TestClient) -> None:
    book_id = _extract(client, _answers())
    with _session(client) as session:
        facts = list(session.scalars(select(Fact).where(Fact.book_id == book_id)))
        facts[0].text = "Ilse opened the door and gave the key to her brother."
        session.commit()

    with _session(client) as session:
        german = evaluate_extraction(session, book_id, _targets(), output_language="de")
        unjudged = evaluate_extraction(session, book_id, _targets(), output_language="fr")

    assert german.other_language_facts == 1
    assert f"fact language: 1 of {len(facts)} not in German" in format_evaluation(german)
    assert unjudged.other_language_facts is None
    assert "fact language: not checked for French" in format_evaluation(unjudged)


def test_excerpt_quoting_an_earlier_paragraph_is_abridged_not_altered(
    client: TestClient,
) -> None:
    # A fact combining paragraphs quotes each of them and is stored at the last one (#192).
    book_id = _extract(client, _answers())
    with _session(client) as session:
        paragraphs = {
            paragraph.position: paragraph
            for paragraph in session.scalars(
                select(Paragraph).where(Paragraph.book_id == book_id)
            )
        }
        fact = next(
            fact
            for fact in session.scalars(
                select(Fact).where(Fact.book_id == book_id).order_by(Fact.position)
            )
            if fact.position - 1 in paragraphs
            and paragraphs[fact.position - 1].chapter_id == fact.chapter_id
        )
        earlier = paragraphs[fact.position - 1].text.split()
        own = paragraphs[fact.position].text.split()
        fact.source_excerpt = f"{' '.join(earlier[:3])} … {' '.join(own[:3])}"
        session.commit()

    report = _evaluate(client, book_id, _targets())

    assert (report.abridged_facts, report.altered_facts) == (1, 0)


def test_report_lists_counts_and_cost_without_book_text(client: TestClient) -> None:
    book_id = _extract(client, _answers())
    _store_early_alias(client, book_id)
    report = _evaluate(client, book_id, _targets())

    text = format_evaluation(report, input_price=1.0, output_price=4.0)

    assert "spoiler violations: 1" in text
    assert "  name #3 of bert at position 4, allowed from 16" in text
    assert "entities: 5 of 5 found (100 %), 0 split, 0 conflated, 0 not in targets" in text
    assert "facts: 8 of 8 found (100 %)" in text
    assert "blocks: 3, 0 skipped" in text
    expected_cost = (report.input_tokens * 1.0 + report.output_tokens * 4.0) / 1_000_000
    assert f"cost: {expected_cost:.4f}" in text
    assert not any(paragraph in text for paragraph in _book_texts(ReferenceName.NOVEL))


@pytest.mark.parametrize(
    "changes",
    [
        # A location is a position or a chapter, never both or neither.
        {"facts": [{"entity": "ilse", "at": {"position": 2, "chapter": 0}, "keywords": ["x"]}]},
        {"facts": [{"entity": "ilse", "at": {}, "keywords": ["x"]}]},
        {"facts": [{"entity": "nobody", "at": {"position": 2}, "keywords": ["x"]}]},
        {"facts": [{"entity": "ilse", "at": {"position": 2}, "keywords": []}]},
        {
            "entities": [
                {"key": "ilse", "names": [{"name": "Ilse", "at": {"position": 2}}]},
                {"key": "ilse", "names": [{"name": "Brandt", "at": {"position": 2}}]},
            ],
            "facts": [],
        },
        # A name may belong to one entity only.
        {
            "entities": [
                {"key": "ilse", "names": [{"name": "Ilse", "at": {"position": 2}}]},
                {"key": "other", "names": [{"name": " ilse ", "at": {"position": 2}}]},
            ],
            "facts": [],
        },
    ],
)
def test_invalid_targets_are_rejected(changes: dict) -> None:
    with pytest.raises(ValidationError):
        _targets(changes)


@pytest.mark.parametrize("location", [{"chapter": 9}, {"position": 999}])
def test_location_outside_the_book_is_rejected(client: TestClient, location: dict) -> None:
    book_id = upload(client, build_reference_epub())
    targets = _targets({"facts": [{"entity": "ilse", "at": location, "keywords": ["x"]}]})

    with pytest.raises(TargetsError):
        _evaluate(client, book_id, targets)


def test_unknown_book_cannot_be_evaluated(client: TestClient) -> None:
    with pytest.raises(LookupError):
        _evaluate(client, "missing", _targets())


def test_command_writes_the_reference_epub_and_evaluates_a_book(
    client: TestClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    epub_path = tmp_path / "reference.epub"
    assert main(["--write-reference-epub", str(epub_path)]) == 0
    assert parse_epub(epub_path.read_bytes()).title == load_reference_book().title

    book_id = _extract(client, _answers())
    targets_path = tmp_path / "targets.json"
    targets_path.write_text(reference_targets_json(), "utf-8")
    session_factory = sessionmaker(bind=client.app.state.test_engine)

    assert main([book_id, "--targets", str(targets_path)], session_factory=session_factory) == 0
    assert "spoiler violations: 0" in capsys.readouterr().out
    assert main([book_id], session_factory=session_factory) == 0
    assert "facts: 8 of 8 found (100 %)" in capsys.readouterr().out
    assert main(["missing"], session_factory=session_factory) == 1
