"""Images that notes point to.

The model never sees an image. It gets a short reference such as "B1" for each paragraph that
shows one, valid only within its request; notes store the position of that paragraph, so that
an image follows the reading position like every other note.
"""

from collections.abc import Mapping, Sequence

from app.models import Paragraph

# Within a sentence or a table an image is usually an icon, an initial, or a symbol. Only one
# that is larger than that in both directions, or of unknown size, is an illustration.
_MIN_SIZE_WITHIN_TEXT = 100
_SHOWN_KEYS = ("text", "image_id", "width", "height", "caption", "bold", "italic", "underline",
               "strike", "code", "sub", "sup")  # fmt: skip


def image_references(paragraphs: Sequence[Paragraph]) -> dict[str, int]:
    """The reference of each paragraph that shows an image, and its position."""
    positions = [
        paragraph.position for paragraph in paragraphs if image_segments(paragraph.rich_text)
    ]
    return {f"B{number}": position for number, position in enumerate(positions, start=1)}


def image_segments(
    rich_text: Sequence[Mapping[str, object]] | None,
) -> list[dict[str, object]]:
    """A paragraph's images with their caption, without other text and table cells.

    Empty if the paragraph shows no image a note could be about.
    """
    segments = rich_text or []
    has_text = any(
        str(segment["text"]).strip()
        for segment in segments
        if not segment.get("image_id") and not segment.get("caption")
    )
    images = [
        segment
        for segment in segments
        if segment.get("image_id") and not (has_text and _is_small(segment))
    ]
    if not images:
        return []
    captions = [segment for segment in segments if segment.get("caption")]
    return [
        {key: segment[key] for key in _SHOWN_KEYS if key in segment}
        for segment in (*images, *captions)
    ]


def _is_small(segment: Mapping[str, object]) -> bool:
    return any(
        isinstance(size, int) and size < _MIN_SIZE_WITHIN_TEXT
        for size in (segment.get("width"), segment.get("height"))
    )
