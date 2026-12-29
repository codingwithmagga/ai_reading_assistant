"""Check a book's stored facts and name assignments with a model and print the doubtful ones.

Run from `backend/`: `python -m app.extraction_check <book-id>`; without a book id it lists the
books with their ids. It sends one request per extracted block, changes no data, and prints
stored notes, so keep its output private like the book itself.
"""

import argparse
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from openai import OpenAIError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.claude_client import ClaudeError
from app.database import SessionLocal
from app.extraction_checker import (
    CheckBlock,
    CheckedFact,
    CheckedName,
    FactDoubt,
    InvalidCheckOutputError,
    KnownNames,
    NameDoubt,
    OpenAIExtractionChecker,
)
from app.extraction_yield_report import format_books
from app.models import (
    Book,
    Chapter,
    Entity,
    EntityAlias,
    ExtractionCheckpoint,
    Fact,
    Job,
    Paragraph,
)
from app.provider_errors import ExtractionConfigurationError, UsageLimitError

# Enough to tell who an entity was before a name was assigned to it.
_EARLIER_FACTS_PER_NAME = 3


@dataclass(frozen=True)
class DoubtfulFactReport:
    position: int
    entity_name: str
    text: str
    reason: FactDoubt


@dataclass(frozen=True)
class DoubtfulNameReport:
    position: int
    alias: str
    entity_name: str
    reason: NameDoubt


@dataclass
class CheckReport:
    total_blocks: int
    checked_blocks: int = 0
    # Blocks whose answer stayed invalid after all attempts; their items count as unchecked.
    failed_blocks: int = 0
    checked_facts: int = 0
    checked_names: int = 0
    doubtful_facts: list[DoubtfulFactReport] = field(default_factory=list)
    doubtful_names: list[DoubtfulNameReport] = field(default_factory=list)
    # Reported numbers that belong to no supplied item.
    unknown_numbers: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    # Set when the provider failed and the remaining blocks were not checked.
    aborted_by: Exception | None = None


def load_check_blocks(session: Session, book_id: str) -> list[CheckBlock]:
    """The extracted blocks that have a fact or a new name, in reading order.

    A block holds nothing from after its last paragraph. A name is checked once, in the block
    where it was assigned: only there does the text show whether it is right.
    """
    if session.get(Book, book_id) is None:
        raise LookupError(f"Book {book_id} not found.")
    checkpoints = session.scalars(
        select(ExtractionCheckpoint)
        .join(Job, Job.id == ExtractionCheckpoint.job_id)
        .where(Job.book_id == book_id)
        .order_by(ExtractionCheckpoint.first_paragraph_position)
    ).all()
    if not checkpoints:
        raise LookupError(f"Book {book_id} has no extracted blocks.")
    chapter_titles = {
        row.index: row.title
        for row in session.scalars(select(Chapter).where(Chapter.book_id == book_id))
    }
    paragraphs = session.execute(
        select(Paragraph.position, Paragraph.text)
        .where(Paragraph.book_id == book_id)
        .order_by(Paragraph.position)
    ).all()
    facts = session.execute(
        select(Fact.position, Fact.text, Fact.entity_id, Entity.canonical_name)
        .join(Entity, Entity.id == Fact.entity_id)
        .where(Fact.book_id == book_id)
        .order_by(Fact.position, Fact.id)
    ).all()
    aliases = session.execute(
        select(
            EntityAlias.first_position,
            EntityAlias.alias,
            EntityAlias.entity_id,
            Entity.canonical_name,
        )
        .join(Entity, Entity.id == EntityAlias.entity_id)
        .where(Entity.book_id == book_id)
        .order_by(EntityAlias.first_position, EntityAlias.alias)
    ).all()

    blocks = []
    for checkpoint in checkpoints:
        first = checkpoint.first_paragraph_position
        last = first + checkpoint.paragraph_count - 1
        block_facts = [row for row in facts if first <= row.position <= last]
        names = tuple(
            CheckedName(
                position=row.first_position,
                alias=row.alias,
                entity_name=row.canonical_name,
                earlier_facts=tuple(
                    fact.text
                    for fact in facts
                    if fact.entity_id == row.entity_id and fact.position < first
                )[:_EARLIER_FACTS_PER_NAME],
            )
            for row in aliases
            if first <= row.first_position <= last
        )
        if not block_facts and not names:
            continue
        blocks.append(
            CheckBlock(
                chapter_title=chapter_titles.get(checkpoint.chapter_index),
                paragraphs=tuple(
                    row.text for row in paragraphs if first <= row.position <= last and row.text
                ),
                facts=tuple(
                    CheckedFact(
                        position=row.position, entity_name=row.canonical_name, text=row.text
                    )
                    for row in block_facts
                ),
                names=names,
                known_names=tuple(
                    KnownNames(
                        entity_name=entity_name,
                        aliases=tuple(
                            row.alias
                            for row in aliases
                            if row.entity_id == entity_id and row.first_position <= last
                        ),
                    )
                    for entity_id, entity_name in {
                        row.entity_id: row.canonical_name for row in block_facts
                    }.items()
                ),
            )
        )
    return blocks


def check_blocks(
    blocks: Sequence[CheckBlock],
    checker: OpenAIExtractionChecker,
    *,
    on_progress: Callable[[int, int], None] | None = None,
) -> CheckReport:
    """Judge every block; when the provider fails, the report keeps what was already checked."""
    report = CheckReport(total_blocks=len(blocks))
    for number, block in enumerate(blocks, start=1):
        if on_progress is not None:
            on_progress(number, len(blocks))
        try:
            response = checker.check(block)
        except InvalidCheckOutputError as error:
            report.failed_blocks += 1
            report.input_tokens += error.input_tokens
            report.output_tokens += error.output_tokens
            continue
        except (
            OpenAIError,
            ClaudeError,
            UsageLimitError,
            ExtractionConfigurationError,
        ) as error:
            report.aborted_by = error
            break
        report.checked_blocks += 1
        report.checked_facts += len(block.facts)
        report.checked_names += len(block.names)
        report.input_tokens += response.input_tokens
        report.output_tokens += response.output_tokens

        fact_doubts, unknown_facts = _known_doubts(
            ((item.number, item.reason) for item in response.answer.doubtful_facts),
            len(block.facts),
        )
        name_doubts, unknown_names = _known_doubts(
            ((item.number, item.reason) for item in response.answer.doubtful_names),
            len(block.names),
        )
        report.unknown_numbers += unknown_facts + unknown_names
        for index, reason in fact_doubts.items():
            fact = block.facts[index - 1]
            report.doubtful_facts.append(
                DoubtfulFactReport(fact.position, fact.entity_name, fact.text, reason)
            )
        for index, name_reason in name_doubts.items():
            name = block.names[index - 1]
            report.doubtful_names.append(
                DoubtfulNameReport(name.position, name.alias, name.entity_name, name_reason)
            )
    return report


def _known_doubts[Reason: StrEnum](
    doubts: Iterable[tuple[int, Reason]], item_count: int
) -> tuple[dict[int, Reason], int]:
    """The first reason per supplied number, in item order, and how many numbers are unknown."""
    known: dict[int, Reason] = {}
    unknown = 0
    for number, reason in doubts:
        if 1 <= number <= item_count:
            known.setdefault(number, reason)
        else:
            unknown += 1
    return dict(sorted(known.items())), unknown


def format_check_report(report: CheckReport) -> str:
    lines = [
        *_count_lines("facts", report.doubtful_facts, report.checked_facts),
        *_count_lines("names", report.doubtful_names, report.checked_names),
        f"blocks: {report.checked_blocks} of {report.total_blocks} checked, "
        f"{report.failed_blocks} failed",
        f"unknown numbers: {report.unknown_numbers}",
        f"tokens: {report.input_tokens} input, {report.output_tokens} output",
    ]
    if report.doubtful_facts:
        lines += ["", "doubtful facts (position | reason | entity | fact):"]
        lines += [
            f"{item.position} | {item.reason} | {item.entity_name} | {item.text}"
            for item in report.doubtful_facts
        ]
    if report.doubtful_names:
        lines += ["", "doubtful names (position | reason | name -> entity):"]
        lines += [
            f"{item.position} | {item.reason} | {item.alias} -> {item.entity_name}"
            for item in report.doubtful_names
        ]
    return "\n".join(lines)


def _count_lines(
    label: str, doubtful: Sequence[DoubtfulFactReport | DoubtfulNameReport], checked: int
) -> list[str]:
    share = f" ({round(len(doubtful) * 100 / checked)} %)" if checked else ""
    reasons = Counter(item.reason.value for item in doubtful)
    return [
        f"{label}: {len(doubtful)} of {checked} doubtful{share}",
        *(f"  {reason}: {count}" for reason, count in reasons.most_common()),
    ]


def main(
    argv: list[str] | None = None,
    *,
    session_factory: Callable[[], Session] = SessionLocal,
    checker: OpenAIExtractionChecker | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("book_id", nargs="?", help="omit to list the books")
    parser.add_argument("--model", help="model for this run; default: the extraction model")
    arguments = parser.parse_args(argv)
    with session_factory() as session:
        if arguments.book_id is None:
            print(format_books(session))
            return 0
        try:
            blocks = load_check_blocks(session, arguments.book_id)
        except LookupError as error:
            print(error, file=sys.stderr)
            return 1
    report = check_blocks(
        blocks,
        checker or OpenAIExtractionChecker(model=arguments.model),
        on_progress=lambda number, total: print(f"block {number} of {total}", file=sys.stderr),
    )
    print(format_check_report(report))
    if report.aborted_by is not None:
        cause = report.aborted_by
        print(f"Stopped early: {type(cause).__name__}: {cause}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
