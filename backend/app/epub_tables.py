"""Data tables of a book: one paragraph per table, with its rows kept apart.

The text has one line per row with `|` between the cells, for the model and for quotes; a cell
that spans columns or rows is repeated there, so that every line has the same columns. The
rich text holds one or more segments per cell with its row and column, for the reader.
"""

from collections.abc import Callable
from dataclasses import dataclass

from bs4 import Tag

CELL_SEPARATOR = " | "
# Well under the default size of an extraction block. A longer table becomes several
# paragraphs, each starting with the header rows so that its cells keep their meaning.
MAX_TABLE_CHARACTERS = 6_000
_MAX_SPAN = 100
# A table around any of these only arranges the page; its content is read as usual.
_LAYOUT_CONTENT = ["table", "pre", "h1", "h2", "h3", "h4", "h5", "h6"]

type Segment = dict[str, object]


@dataclass(frozen=True)
class _Cell:
    text: str
    segments: list[Segment]
    is_header: bool
    colspan: int
    rowspan: int

    @property
    def has_image(self) -> bool:
        return any("image" in segment for segment in self.segments)

    def placed_at(self, row: int, column: int) -> list[Segment]:
        place: Segment = {"row": row, "column": column}
        if self.is_header:
            place["header"] = True
        if self.colspan > 1:
            place["colspan"] = self.colspan
        if self.rowspan > 1:
            place["rowspan"] = self.rowspan
        return [{**segment, **place} for segment in self.segments]


type _Row = list[_Cell]


def is_data_table(table: Tag) -> bool:
    """Whether the table has at least two rows and two columns of text."""
    if table.find(_LAYOUT_CONTENT) is not None:
        return False
    rows = table.find_all("tr")
    return len(rows) > 1 and sum(len(row.find_all(["td", "th"])) > 1 for row in rows) > 1


def table_paragraphs(
    table: Tag, cell_segments: Callable[[Tag], list[Segment]]
) -> list[tuple[str, list[Segment]]]:
    """The text and rich text of each paragraph the table becomes."""
    rows = [row for row in (_cells(tr, cell_segments) for tr in table.find_all("tr")) if row]
    if not any(cell.text or cell.has_image for row in rows for cell in row):
        return []
    header_count = next(
        (index for index, row in enumerate(rows) if not all(cell.is_header for cell in row)), 0
    )
    header, body = rows[:header_count], rows[header_count:]
    return [_paragraph([*header, *part]) for part in _parts(body, _length(header))]


def _cells(row: Tag, cell_segments: Callable[[Tag], list[Segment]]) -> _Row:
    in_head = row.find_parent("thead") is not None
    cells = []
    for cell in row.find_all(["td", "th"]):
        segments = cell_segments(cell)
        cells.append(
            _Cell(
                text="".join(str(segment["text"]) for segment in segments),
                segments=segments or [{"text": ""}],
                is_header=in_head or cell.name == "th",
                colspan=_span(cell, "colspan"),
                rowspan=_span(cell, "rowspan"),
            )
        )
    return cells


def _span(cell: Tag, name: str) -> int:
    value = str(cell.get(name, "1")).strip()
    return min(max(int(value), 1), _MAX_SPAN) if value.isascii() and value.isdigit() else 1


def _parts(rows: list[_Row], header_length: int) -> list[list[_Row]]:
    parts: list[list[_Row]] = [[]]
    length = header_length
    for row in rows:
        if parts[-1] and length + _length([row]) > MAX_TABLE_CHARACTERS:
            parts.append([])
            length = header_length
        parts[-1].append(row)
        length += _length([row])
    return parts


def _length(rows: list[_Row]) -> int:
    return sum(len(line) + 1 for line in _lines(rows))


def _lines(rows: list[_Row]) -> list[str]:
    lines = []
    # Column -> text and number of further rows of a cell that reaches down into the next row.
    reaching_down: dict[int, tuple[str, int]] = {}
    for row in rows:
        # A title across the whole table names no column and is not repeated.
        own = [
            (cell.text, cell.rowspan - 1)
            for cell in row
            for _ in range(cell.colspan if len(row) > 1 else 1)
        ]
        columns: list[tuple[str, int]] = []
        while own or len(columns) in reaching_down:
            above = reaching_down.get(len(columns))
            columns.append(own.pop(0) if above is None else (above[0], above[1] - 1))
        reaching_down = {
            column: (text, further_rows)
            for column, (text, further_rows) in enumerate(columns)
            if further_rows > 0
        }
        lines.append(CELL_SEPARATOR.join(text for text, _ in columns))
    return lines


def _paragraph(rows: list[_Row]) -> tuple[str, list[Segment]]:
    segments = [
        segment
        for row_index, row in enumerate(rows)
        for column_index, cell in enumerate(row)
        for segment in cell.placed_at(row_index, column_index)
    ]
    return "\n".join(_lines(rows)), segments
