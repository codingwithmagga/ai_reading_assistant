"""Sum the item counts of a book's extraction checkpoints and print them.

Run from `backend/`: `python -m app.extraction_yield_report <book-id>`; without a book id it
lists the books with their ids. The report holds counts only, never book text.
"""

import argparse
import sys
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.extraction_yield import DropReason, EvidenceMiss, ExtractionYield
from app.models import Book, ExtractionCheckpoint, Job


@dataclass(frozen=True)
class BookYield:
    item_yield: ExtractionYield
    counted_blocks: int
    # Blocks stored before counting existed; their items are missing from `item_yield`.
    uncounted_blocks: int
    skipped_blocks: int
    # Items of the second passes (`EXTRACTION_SECOND_PASS`), counted apart from the first.
    second_pass_yield: ExtractionYield
    second_pass_blocks: int
    second_pass_skipped_blocks: int


def book_extraction_yield(session: Session, book_id: str) -> BookYield:
    if session.get(Book, book_id) is None:
        raise LookupError(f"Book {book_id} not found.")
    checkpoints = session.scalars(
        select(ExtractionCheckpoint)
        .join(Job, Job.id == ExtractionCheckpoint.job_id)
        .where(Job.book_id == book_id)
    )
    total = ExtractionYield()
    second_total = ExtractionYield()
    counted = uncounted = skipped = second_counted = second_skipped = 0
    for checkpoint in checkpoints:
        if checkpoint.second_pass_skipped:
            second_skipped += 1
        elif checkpoint.second_pass_item_yield_json is not None:
            second_total = second_total + ExtractionYield.model_validate_json(
                checkpoint.second_pass_item_yield_json
            )
            second_counted += 1
        if checkpoint.skipped:
            skipped += 1
        elif checkpoint.item_yield_json is None:
            uncounted += 1
        else:
            total = total + ExtractionYield.model_validate_json(checkpoint.item_yield_json)
            counted += 1
    return BookYield(
        item_yield=total,
        counted_blocks=counted,
        uncounted_blocks=uncounted,
        skipped_blocks=skipped,
        second_pass_yield=second_total,
        second_pass_blocks=second_counted,
        second_pass_skipped_blocks=second_skipped,
    )


def format_book_yield(book_yield: BookYield) -> str:
    lines = _item_lines(book_yield.item_yield)
    lines.append(
        f"blocks: {book_yield.counted_blocks} counted, "
        f"{book_yield.uncounted_blocks} without counts, {book_yield.skipped_blocks} skipped"
    )
    if book_yield.second_pass_blocks or book_yield.second_pass_skipped_blocks:
        lines.append(
            f"second pass: {book_yield.second_pass_blocks} counted, "
            f"{book_yield.second_pass_skipped_blocks} failed"
        )
        lines.extend(f"  {line}" for line in _item_lines(book_yield.second_pass_yield))
    return "\n".join(lines)


def _item_lines(item_yield: ExtractionYield) -> list[str]:
    lines = []
    for kind, counts in item_yield.kinds().items():
        share = f" ({round(counts.kept * 100 / counts.received)} %)" if counts.received else ""
        lines.append(
            f"{kind.value}: received {counts.received}, kept {counts.kept}{share}, "
            f"dropped {counts.dropped_total}"
        )
        for reason, count in sorted(counts.dropped.items(), key=lambda item: -item[1]):
            lines.append(f"  {reason.value}: {count}")
            if reason is DropReason.EVIDENCE_MISSING:
                lines.extend(_miss_lines(counts.evidence_missing, count))
    return lines


def _miss_lines(misses: dict[EvidenceMiss, int], missing: int) -> list[str]:
    lines = [f"    {miss.value}: {misses[miss]}" for miss in EvidenceMiss if misses.get(miss)]
    unclassified = missing - sum(misses.values())
    if unclassified:
        lines.append(f"    unclassified: {unclassified}")
    return lines


def format_books(session: Session) -> str:
    books = session.execute(select(Book.id, Book.title).order_by(Book.title, Book.id))
    return "\n".join(f"{book_id}  {title}" for book_id, title in books)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("book_id", nargs="?", help="omit to list the books")
    arguments = parser.parse_args(argv)
    with SessionLocal() as session:
        if arguments.book_id is None:
            print(format_books(session))
            return 0
        try:
            book_yield = book_extraction_yield(session, arguments.book_id)
        except LookupError as error:
            print(error, file=sys.stderr)
            return 1
    print(format_book_yield(book_yield))
    return 0


if __name__ == "__main__":
    sys.exit(main())
