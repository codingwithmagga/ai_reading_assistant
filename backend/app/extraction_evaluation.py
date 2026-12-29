"""Measure a book's stored notes against target notes: spoilers, coverage, errors, tokens.

Run from `backend/`: `python -m app.extraction_evaluation <book-id>` evaluates against the
synthetic reference book's targets, `--targets <file>` against others (`-` reads stdin), and
`--write-reference-epub <file>` writes the reference book for upload (`-` writes stdout).
`--reference programming`, `finance`, or `parenting` uses that synthetic book instead of the novel.
Without arguments it lists the books. The report names target keys and counts, never book
text, and target files for books that are not synthetic stay out of the repository.
"""

import argparse
import sys
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Literal, Self

from openai import RateLimitError
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.evaluation.reference_book import (
    ReferenceName,
    build_reference_epub,
    reference_targets_json,
)
from app.extraction_jobs import CANCELLED_ERROR_CODE
from app.extraction_schemas import normalize_entity_name
from app.extraction_yield import excerpt_parts
from app.extraction_yield_report import format_books
from app.models import (
    Book,
    Chapter,
    Entity,
    EntityAlias,
    EntityLink,
    ExtractionCheckpoint,
    Fact,
    Job,
    Paragraph,
)
from app.openai_extractor import InvalidExtractionOutputError
from app.output_language import DEFAULT_OUTPUT_LANGUAGE, is_in_another_language, language_name

TargetText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class TargetsError(ValueError):
    pass


class Location(BaseModel):
    """A paragraph position, or a chapter index for the chapter's start (or end, for `up_to`)."""

    model_config = ConfigDict(extra="forbid")

    position: int | None = Field(default=None, ge=0)
    chapter: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _position_or_chapter(self) -> Self:
        if (self.position is None) == (self.chapter is None):
            raise ValueError("A location is either a position or a chapter.")
        return self


class TargetName(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: TargetText
    # From where on the book may show this name for the entity.
    at: Location


class TargetEntity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: TargetText
    names: list[TargetName] = Field(min_length=1)


class TargetFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity: TargetText
    at: Location
    # A stored fact of the entity matches when its text holds every keyword; no quotes.
    keywords: list[TargetText] = Field(min_length=1)


class ReferenceTargets(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    # The last position the targets cover; later notes and targets are left out.
    up_to: Location | None = None
    entities: list[TargetEntity] = Field(min_length=1)
    facts: list[TargetFact] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        keys = [entity.key for entity in self.entities]
        if len(set(keys)) != len(keys):
            raise ValueError("Entity keys must be unique.")
        owners: dict[str, str] = {}
        for entity in self.entities:
            for name in entity.names:
                owner = owners.setdefault(normalize_entity_name(name.name), entity.key)
                if owner != entity.key:
                    raise ValueError("A name may belong to one entity only.")
        if any(fact.entity not in keys for fact in self.facts):
            raise ValueError("Every fact must name an entity key.")
        return self


@dataclass(frozen=True)
class SpoilerViolation:
    kind: Literal["name", "fact"]
    key: str
    # 1-based: the name within its entity, or the fact within the target file.
    item: int
    position: int
    allowed_from: int


@dataclass
class EvaluationReport:
    spoiler_violations: list[SpoilerViolation] = field(default_factory=list)
    entities_total: int = 0
    missing_entities: list[str] = field(default_factory=list)
    # Target entities stored as several entries.
    split_entities: list[str] = field(default_factory=list)
    # Stored entries that stand for several target entities.
    conflated_entities: int = 0
    # Stored entries that match no target entity; the targets may simply leave them out.
    unexpected_entities: int = 0
    facts_total: int = 0
    # 1-based indexes into the target file's facts.
    missing_facts: list[int] = field(default_factory=list)
    # Stored facts whose evidence the model shortened with an ellipsis, and those of them
    # with a part that is not in the fact's paragraph: only one part has to locate a fact.
    stored_facts: int = 0
    abridged_facts: int = 0
    altered_facts: int = 0
    output_language: str = DEFAULT_OUTPUT_LANGUAGE
    # Stored facts not written in the output language; None if it cannot be checked.
    other_language_facts: int | None = None
    extraction_jobs: int = 0
    failed_jobs: int = 0
    # Failed jobs by cause, in the order of `FAILURE_CAUSES`; causes without jobs are left out.
    failed_jobs_by_cause: dict[str, int] = field(default_factory=dict)
    blocks: int = 0
    skipped_blocks: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


# A job stores the class name of the error that ended it as its error code. A skipped
# block always stayed an invalid model answer.
_CAUSE_OF_ERROR_CODE = {
    RateLimitError.__name__: "rate_limit",
    InvalidExtractionOutputError.__name__: "invalid_output",
    CANCELLED_ERROR_CODE: "cancelled",
}
FAILURE_CAUSES = ("rate_limit", "invalid_output", "cancelled", "other")


def evaluate_extraction(
    session: Session,
    book_id: str,
    targets: ReferenceTargets,
    *,
    output_language: str = DEFAULT_OUTPUT_LANGUAGE,
) -> EvaluationReport:
    if session.get(Book, book_id) is None:
        raise LookupError(f"Book {book_id} not found.")
    resolve = _location_resolver(session, book_id)
    limit = resolve(targets.up_to, at_end=True) if targets.up_to else None

    def within(position: int) -> bool:
        return limit is None or position <= limit

    report = EvaluationReport(output_language=output_language)
    name_owners: dict[str, _NameOwner] = {}
    covered_keys = []
    for entity in targets.entities:
        allowed = [resolve(name.at) for name in entity.names]
        if within(min(allowed)):
            covered_keys.append(entity.key)
        for index, (name, allowed_from) in enumerate(zip(entity.names, allowed), start=1):
            name_owners[normalize_entity_name(name.name)] = _NameOwner(
                entity.key, index, allowed_from
            )
    report.entities_total = len(covered_keys)
    stored_by_key = _match_entities(session, book_id, name_owners, within, report)
    report.missing_entities = [key for key in covered_keys if not stored_by_key[key]]
    entry_of = _entries_merged_within(session, book_id, within)
    report.split_entities = [
        key
        for key in covered_keys
        if len({entry_of.get(entity.id, entity.id) for entity in stored_by_key[key]}) > 1
    ]
    _match_facts(session, targets.facts, stored_by_key, resolve, within, report)
    _count_fact_evidence(session, book_id, within, report)
    _count_fact_language(session, book_id, within, report)
    _count_jobs(session, book_id, report)
    return report


@dataclass(frozen=True)
class _NameOwner:
    key: str
    index: int
    allowed_from: int


def _entries_merged_within(
    session: Session, book_id: str, within: Callable[[int], bool]
) -> dict[str, str]:
    """Entity ids mapped to one representative per entry the extraction merged in time."""
    ids = {
        (entity.type, entity.canonical_name): entity.id
        for entity in session.scalars(select(Entity).where(Entity.book_id == book_id))
    }
    parent: dict[str, str] = {}

    def find(entity_id: str) -> str:
        while parent.get(entity_id, entity_id) != entity_id:
            entity_id = parent[entity_id]
        return entity_id

    for link in session.scalars(
        select(EntityLink).where(
            EntityLink.kind == "merge",
            EntityLink.book_a_id == book_id,
            EntityLink.book_b_id == book_id,
        )
    ):
        if link.position is None or not within(link.position):
            continue
        end_a, end_b = (link.entity_type, link.name_a), (link.entity_type, link.name_b)
        if end_a in ids and end_b in ids:
            parent[find(ids[end_b])] = find(ids[end_a])
    return {entity_id: find(entity_id) for entity_id in ids.values()}


def _match_entities(
    session: Session,
    book_id: str,
    name_owners: dict[str, _NameOwner],
    within: Callable[[int], bool],
    report: EvaluationReport,
) -> dict[str, list[Entity]]:
    """Stored entities by the target keys their visible names belong to; early names are
    spoilers."""
    stored_by_key: dict[str, list[Entity]] = defaultdict(list)
    for entity in session.scalars(
        select(Entity)
        .where(Entity.book_id == book_id)
        .order_by(Entity.first_position, Entity.id)
    ):
        if not within(entity.first_position):
            continue
        visible_names = [(entity.canonical_name, entity.first_position)] + [
            (alias.alias, alias.first_position)
            for alias in session.scalars(
                select(EntityAlias).where(EntityAlias.entity_id == entity.id)
            )
            if within(alias.first_position)
        ]
        keys = set()
        for name, position in visible_names:
            owner = name_owners.get(normalize_entity_name(name))
            if owner is None:
                continue
            keys.add(owner.key)
            if position < owner.allowed_from:
                report.spoiler_violations.append(
                    SpoilerViolation("name", owner.key, owner.index, position, owner.allowed_from)
                )
        for key in keys:
            stored_by_key[key].append(entity)
        report.conflated_entities += len(keys) > 1
        report.unexpected_entities += not keys
    return stored_by_key


def _match_facts(
    session: Session,
    target_facts: list[TargetFact],
    stored_by_key: dict[str, list[Entity]],
    resolve: Callable[..., int],
    within: Callable[[int], bool],
    report: EvaluationReport,
) -> None:
    for index, target in enumerate(target_facts, start=1):
        allowed_from = resolve(target.at)
        positions = [
            position
            for position in _matching_fact_positions(session, stored_by_key[target.entity], target)
            if within(position)
        ]
        # A target revealed after `up_to` is no coverage goal, but still a spoiler trap.
        if within(allowed_from):
            report.facts_total += 1
            if not positions:
                report.missing_facts.append(index)
        if positions and min(positions) < allowed_from:
            report.spoiler_violations.append(
                SpoilerViolation("fact", target.entity, index, min(positions), allowed_from)
            )


def _count_fact_evidence(
    session: Session, book_id: str, within: Callable[[int], bool], report: EvaluationReport
) -> None:
    chapter_texts: dict[str, list[tuple[int, str]]] = {}
    for chapter_id, position, text in session.execute(
        select(Paragraph.chapter_id, Paragraph.position, Paragraph.text)
        .where(Paragraph.book_id == book_id)
        .order_by(Paragraph.position)
    ):
        chapter_texts.setdefault(chapter_id, []).append((position, _comparable(text)))
    for chapter_id, position, excerpt in session.execute(
        select(Fact.chapter_id, Fact.position, Fact.source_excerpt).where(Fact.book_id == book_id)
    ):
        if not within(position):
            continue
        report.stored_facts += 1
        parts = excerpt_parts(excerpt)
        if len(parts) == 1 and parts[0] == excerpt:
            continue
        report.abridged_facts += 1
        # A fact combining paragraphs quotes earlier ones of its chapter too (#192).
        quotable = [text for other, text in chapter_texts[chapter_id] if other <= position]
        if any(not any(_comparable(part) in text for text in quotable) for part in parts):
            report.altered_facts += 1


def _count_fact_language(
    session: Session, book_id: str, within: Callable[[int], bool], report: EvaluationReport
) -> None:
    judgements = [
        is_in_another_language(text, report.output_language)
        for position, text in session.execute(
            select(Fact.position, Fact.text).where(Fact.book_id == book_id)
        )
        if within(position)
    ]
    if None not in judgements:
        report.other_language_facts = sum(map(bool, judgements))


def _comparable(text: str) -> str:
    # The same comparison that located the fact when it was stored.
    return " ".join(text.split()).casefold()


def _location_resolver(session: Session, book_id: str) -> Callable[..., int]:
    chapters = {
        chapter.index: chapter
        for chapter in session.scalars(select(Chapter).where(Chapter.book_id == book_id))
    }
    last_position = max((chapter.end_position for chapter in chapters.values()), default=-1)

    def resolve(location: Location, *, at_end: bool = False) -> int:
        if location.position is not None:
            if location.position > last_position:
                raise TargetsError(f"Position {location.position} is beyond the book.")
            return location.position
        chapter = chapters.get(location.chapter)
        if chapter is None:
            raise TargetsError(f"Chapter {location.chapter} is not in the book.")
        return chapter.end_position if at_end else chapter.start_position

    return resolve


def _matching_fact_positions(
    session: Session, entities: list[Entity], target: TargetFact
) -> list[int]:
    if not entities:
        return []
    keywords = [keyword.casefold() for keyword in target.keywords]
    return [
        fact.position
        for fact in session.scalars(
            select(Fact).where(Fact.entity_id.in_([entity.id for entity in entities]))
        )
        if all(keyword in fact.text.casefold() for keyword in keywords)
    ]


def _count_jobs(session: Session, book_id: str, report: EvaluationReport) -> None:
    jobs = list(
        session.scalars(select(Job).where(Job.book_id == book_id, Job.type == "extraction"))
    )
    report.extraction_jobs = len(jobs)
    failed = [job for job in jobs if job.status == "error"]
    report.failed_jobs = len(failed)
    causes = [_CAUSE_OF_ERROR_CODE.get(job.error_code or "", "other") for job in failed]
    report.failed_jobs_by_cause = {
        cause: causes.count(cause) for cause in FAILURE_CAUSES if cause in causes
    }
    report.input_tokens = sum(job.input_tokens for job in jobs)
    report.output_tokens = sum(job.output_tokens for job in jobs)
    skipped = list(
        session.scalars(
            select(ExtractionCheckpoint.skipped).where(
                ExtractionCheckpoint.job_id.in_([job.id for job in jobs])
            )
        )
    )
    report.blocks = len(skipped)
    report.skipped_blocks = sum(skipped)


def format_evaluation(
    report: EvaluationReport,
    *,
    input_price: float | None = None,
    output_price: float | None = None,
) -> str:
    lines = [f"spoiler violations: {len(report.spoiler_violations)}"]
    lines.extend(
        f"  {violation.kind} #{violation.item} of {violation.key} at position "
        f"{violation.position}, allowed from {violation.allowed_from}"
        for violation in report.spoiler_violations
    )
    found = report.entities_total - len(report.missing_entities)
    lines.append(
        f"entities: {found} of {report.entities_total} found{_share(found, report.entities_total)}"
        f", {len(report.split_entities)} split, {report.conflated_entities} conflated, "
        f"{report.unexpected_entities} not in targets"
    )
    if report.missing_entities:
        lines.append(f"  missing: {', '.join(report.missing_entities)}")
    if report.split_entities:
        lines.append(f"  split: {', '.join(report.split_entities)}")
    found = report.facts_total - len(report.missing_facts)
    lines.append(f"facts: {found} of {report.facts_total} found{_share(found, report.facts_total)}")
    if report.missing_facts:
        lines.append(f"  missing: {', '.join(f'#{index}' for index in report.missing_facts)}")
    lines.append(
        f"fact evidence: {report.stored_facts} stored, {report.abridged_facts} abridged"
        f"{_share(report.abridged_facts, report.stored_facts)}, {report.altered_facts} with "
        f"altered parts{_share(report.altered_facts, report.stored_facts)}"
    )
    lines.append(_fact_language_line(report))
    causes = ", ".join(f"{cause} {count}" for cause, count in report.failed_jobs_by_cause.items())
    lines.append(
        f"jobs: {report.extraction_jobs} extraction, {report.failed_jobs} failed"
        f"{f' ({causes})' if causes else ''}; "
        f"blocks: {report.blocks}, {report.skipped_blocks} skipped"
        f"{' (invalid_output)' if report.skipped_blocks else ''}"
    )
    lines.append(f"tokens: {report.input_tokens} input, {report.output_tokens} output")
    if input_price is not None and output_price is not None:
        cost = (report.input_tokens * input_price + report.output_tokens * output_price) / 1e6
        lines.append(
            f"cost: {cost:.4f} (per million tokens: {input_price} input, {output_price} output)"
        )
    return "\n".join(lines)


def _fact_language_line(report: EvaluationReport) -> str:
    language = language_name(report.output_language)
    if report.other_language_facts is None:
        return f"fact language: not checked for {language}"
    return (
        f"fact language: {report.other_language_facts} of {report.stored_facts} not in {language}"
        f"{_share(report.other_language_facts, report.stored_facts)}"
    )


def _share(part: int, total: int) -> str:
    return f" ({round(part * 100 / total)} %)" if total else ""


def main(
    argv: list[str] | None = None,
    *,
    session_factory: Callable[[], Session] = SessionLocal,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("book_id", nargs="?", help="omit to list the books")
    parser.add_argument("--targets", help="target notes (JSON); default: the reference book's")
    parser.add_argument("--input-price", type=float, help="price per million input tokens")
    parser.add_argument("--output-price", type=float, help="price per million output tokens")
    parser.add_argument("--write-reference-epub", metavar="FILE", help="write the reference book")
    parser.add_argument(
        "--reference",
        type=ReferenceName,
        choices=list(ReferenceName),
        default=ReferenceName.NOVEL,
        help="which synthetic reference book to write or evaluate against (default: novel)",
    )
    arguments = parser.parse_args(argv)
    if arguments.write_reference_epub:
        _write_bytes(arguments.write_reference_epub, build_reference_epub(arguments.reference))
        return 0
    try:
        targets = ReferenceTargets.model_validate_json(
            reference_targets_json(arguments.reference)
            if arguments.targets is None
            else _read_text(arguments.targets)
        )
    except (OSError, ValidationError) as error:
        print(f"Invalid targets: {error}", file=sys.stderr)
        return 1
    with session_factory() as session:
        if arguments.book_id is None:
            print(format_books(session))
            return 0
        try:
            report = evaluate_extraction(
                session,
                arguments.book_id,
                targets,
                output_language=get_settings().app_output_language,
            )
        except (LookupError, TargetsError) as error:
            print(error, file=sys.stderr)
            return 1
    print(
        format_evaluation(
            report, input_price=arguments.input_price, output_price=arguments.output_price
        )
    )
    return 0


def _read_text(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as file:
        return file.read()


def _write_bytes(path: str, content: bytes) -> None:
    if path == "-":
        sys.stdout.buffer.write(content)
        return
    with open(path, "wb") as file:
        file.write(content)


if __name__ == "__main__":
    sys.exit(main())
