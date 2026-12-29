import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.extraction_jobs import (
    ExtractionBookNotReadyError,
    ExtractionJobAlreadyActiveError,
    create_extraction_job,
)
from app.extraction_reset import DiscardedRange, discard_extraction_range
from app.models import (
    Book,
    Chapter,
    Entity,
    EntityAlias,
    ExtractionCheckpoint,
    Fact,
    Job,
    Paragraph,
    Relationship,
)
from tests.test_extraction_jobs import FakeExtractor, _create_parsed_book, _run


def _count(session: Session, model: type) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def _add_notes(session: Session, book: Book) -> dict[str, Entity]:
    """Add notes on top of the extraction output: Marta (ch. 0) and Hans (ch. 1)."""
    chapters = {chapter.index: chapter for chapter in book.chapters}
    marta = session.scalar(select(Entity).where(Entity.canonical_name == "Marta"))
    assert marta is not None
    hans = Entity(book_id=book.id, type="person", canonical_name="Hans", first_position=3)
    session.add(hans)
    session.flush()
    session.add_all(
        [
            Fact(
                book_id=book.id,
                entity_id=marta.id,
                text="Early",
                position=0,
                chapter_id=chapters[0].id,
                source_excerpt="Marta",
                kind="event",
            ),
            Fact(
                book_id=book.id,
                entity_id=marta.id,
                text="Late",
                position=3,
                chapter_id=chapters[1].id,
                source_excerpt="Marta",
                kind="event",
            ),
            Fact(
                book_id=book.id,
                entity_id=hans.id,
                text="Hans",
                position=3,
                chapter_id=chapters[1].id,
                source_excerpt="Hans",
                kind="event",
            ),
            Relationship(
                book_id=book.id,
                entity_a_id=marta.id,
                entity_b_id=hans.id,
                label="kennt",
                position=3,
            ),
        ]
    )
    session.commit()
    return {"marta": marta, "hans": hans}


def _extract(session: Session, book: Book, start: int, end: int | None) -> Job:
    job = create_extraction_job(session, book.id, min_chapter_index=start, max_chapter_index=end)
    return _run(session, job, FakeExtractor())


def test_discarding_full_range_removes_notes_jobs_and_checkpoints_but_keeps_text(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    book.current_position = 2
    _extract(session, book, 0, None)
    _add_notes(session, book)

    discarded = discard_extraction_range(
        session, book.id, min_chapter_index=0, max_chapter_index=None
    )

    assert discarded == DiscardedRange(0, None)
    for model in (Entity, EntityAlias, Fact, Relationship, Job, ExtractionCheckpoint):
        assert _count(session, model) == 0
    assert _count(session, Paragraph) == 4
    assert _count(session, Chapter) == 2
    session.refresh(book)
    assert (book.status, book.current_position) == ("parsed", 2)


def test_discarding_partial_range_keeps_notes_and_jobs_of_other_chapters(
    session: Session,
) -> None:
    book = _create_parsed_book(session)
    first_job = _extract(session, book, 0, 0)
    second_job = _extract(session, book, 1, 1)
    entities = _add_notes(session, book)

    discarded = discard_extraction_range(session, book.id, min_chapter_index=1, max_chapter_index=1)

    assert discarded == DiscardedRange(1, 1)
    assert session.get(Job, second_job.id) is None
    assert session.get(Job, first_job.id) is not None
    assert session.scalar(select(func.count()).where(ExtractionCheckpoint.job_id == first_job.id))
    assert session.get(Entity, entities["hans"].id) is None
    assert session.get(Entity, entities["marta"].id) is not None
    assert [fact.text for fact in session.scalars(select(Fact))] == ["Early"]
    assert _count(session, Relationship) == 0


def test_discarded_range_grows_to_cover_overlapping_jobs(session: Session) -> None:
    book = _create_parsed_book(session)
    _extract(session, book, 0, None)
    _add_notes(session, book)

    discarded = discard_extraction_range(session, book.id, min_chapter_index=1, max_chapter_index=1)

    assert discarded == DiscardedRange(0, None)
    assert _count(session, Fact) == 0
    assert _count(session, Job) == 0


def test_entity_with_notes_outside_the_range_is_kept(session: Session) -> None:
    book = _create_parsed_book(session)
    _extract(session, book, 0, 0)
    _extract(session, book, 1, 1)
    marta = _add_notes(session, book)["marta"]
    marta.first_position = 0

    discard_extraction_range(session, book.id, min_chapter_index=0, max_chapter_index=0)

    assert session.get(Entity, marta.id) is not None
    assert [fact.text for fact in session.scalars(select(Fact).order_by(Fact.text))] == [
        "Hans",
        "Late",
    ]


def test_discarding_is_refused_while_a_job_is_pending(session: Session) -> None:
    book = _create_parsed_book(session)
    _extract(session, book, 0, 0)
    _add_notes(session, book)
    create_extraction_job(session, book.id, min_chapter_index=1, max_chapter_index=1)

    with pytest.raises(ExtractionJobAlreadyActiveError):
        discard_extraction_range(session, book.id, min_chapter_index=0, max_chapter_index=0)

    assert _count(session, Fact) == 3
    assert _count(session, Job) == 2


def test_discarding_rejects_an_invalid_range_without_deleting(session: Session) -> None:
    book = _create_parsed_book(session)
    _extract(session, book, 0, None)

    with pytest.raises(ExtractionBookNotReadyError):
        discard_extraction_range(session, book.id, min_chapter_index=1, max_chapter_index=0)
    with pytest.raises(ExtractionBookNotReadyError):
        discard_extraction_range(session, book.id, min_chapter_index=0, max_chapter_index=5)

    assert _count(session, Job) == 1


def test_discarding_leaves_other_books_untouched(session: Session) -> None:
    book = _create_parsed_book(session)
    other = Book(title="Anderes", source_hash="f" * 64, status="parsed")
    chapter = Chapter(book=other, index=0, start_position=0, end_position=0, title="Eins")
    other.paragraphs.append(Paragraph(chapter=chapter, position=0, text="Marta schläft."))
    session.add(other)
    session.commit()
    _extract(session, book, 0, None)
    _extract(session, other, 0, None)

    discard_extraction_range(session, book.id, min_chapter_index=0, max_chapter_index=None)

    assert session.scalar(select(func.count()).where(Entity.book_id == other.id)) == 1
    assert session.scalar(select(func.count()).where(Job.book_id == other.id)) == 1
