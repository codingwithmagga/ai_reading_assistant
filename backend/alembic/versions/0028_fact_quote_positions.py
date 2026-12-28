"""Move facts to the last paragraph they quote where a joined quote was split wrongly.

A quote such as "Ende.…Anfang" left a full stop on "Anfang", which then matched no paragraph, so
the fact was stored at an earlier paragraph and shown before its evidence.
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0028_fact_quote_positions"
down_revision: str | None = "0027_summary_paragraph_breaks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The rules of the extraction at this revision, frozen here.
_ELLIPSIS = re.compile(r"[\[(]?(?:[.…]*…[.…]*|\.{3,})[\])]?")

_facts = sa.table(
    "facts",
    *(
        sa.column(name)
        for name in (
            "id", "entity_id", "chapter_id", "position", "kind", "text", "source_excerpt"
        )
    ),
)
_paragraphs = sa.table(
    "paragraphs", sa.column("chapter_id"), sa.column("position"), sa.column("text")
)


def upgrade() -> None:
    connection = op.get_bind()
    abridged = connection.execute(
        sa.select(_facts)
        .where(
            sa.or_(
                _facts.c.source_excerpt.contains("…"), _facts.c.source_excerpt.contains("...")
            )
        )
        .order_by(_facts.c.chapter_id)
    ).all()
    chapter_id, texts = None, []
    for fact in abridged:
        if fact.chapter_id != chapter_id:
            chapter_id, texts = fact.chapter_id, _chapter_texts(connection, fact.chapter_id)
        position = _position_of_last_quote(fact.source_excerpt, texts)
        if position is not None and position > fact.position:
            _move(connection, fact, position)


def _chapter_texts(connection: sa.Connection, chapter_id: str) -> list[tuple[int, str]]:
    rows = connection.execute(
        sa.select(_paragraphs.c.position, _paragraphs.c.text)
        .where(_paragraphs.c.chapter_id == chapter_id)
        .order_by(_paragraphs.c.position)
    )
    return [(position, _normalized(text)) for position, text in rows]


def _position_of_last_quote(excerpt: str, texts: list[tuple[int, str]]) -> int | None:
    """Where every quoted part has appeared; parts the model altered appear nowhere."""
    if any(_normalized(excerpt) in text for _, text in texts):
        return None
    first_uses = [
        next((position for position, text in texts if part in text), None)
        for part in map(_normalized, _ELLIPSIS.split(excerpt))
        if part
    ]
    return max((position for position in first_uses if position is not None), default=None)


def _move(connection: sa.Connection, fact: sa.Row, position: int) -> None:
    same_fact_there = connection.scalar(
        sa.select(_facts.c.id).where(
            _facts.c.entity_id == fact.entity_id,
            _facts.c.position == position,
            _facts.c.kind == fact.kind,
            _facts.c.text == fact.text,
        )
    )
    if same_fact_there is not None:
        connection.execute(sa.delete(_facts).where(_facts.c.id == fact.id))
        return
    connection.execute(
        sa.update(_facts).where(_facts.c.id == fact.id).values(position=position)
    )


def _normalized(value: str) -> str:
    return " ".join(value.split()).casefold()


def downgrade() -> None:
    # The former positions showed facts too early; there is nothing to restore.
    pass
