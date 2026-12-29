"""Images that notes point to.

The model never sees an image. It gets a short reference such as "B1" for each paragraph that
shows one, valid only within its request; notes store the position of that paragraph, so that
an image follows the reading position like every other note.
"""

import re
from collections.abc import Collection, Iterable, Mapping, Sequence

from app.models import Paragraph

# Within a sentence or a table an image is usually an icon, an initial, or a symbol. Only one
# that is larger than that in both directions, or of unknown size, is an illustration.
_MIN_SIZE_WITHIN_TEXT = 100
_SHOWN_KEYS = ("text", "image_id", "width", "height", "caption", "bold", "italic", "underline",
               "strike", "code", "sub", "sup")  # fmt: skip

# What a summary writes where an image belongs. The model's near misses match too, so that a
# misspelled marker is removed instead of shown as text.
_MARKER = re.compile(
    r"\[\[?\s*(?:Bild|Image)\s*:\s*(?P<reference>[^\[\]]*?)\s*\]\]?", re.IGNORECASE
)
_STORED_MARKER = re.compile(r"\[\[Bild:(?P<reference>[0-9]{1,9})\]\]")

# "Abbildung 5 : ..." or "Figure 1-2. ...". The sign after the number tells a caption from a
# sentence about the image such as "Abbildung 5 zeigt ..." or "Abbildung 5 – 7 zeigen ...".
_CAPTION = re.compile(
    r"\s*(?:Abbildung|Abb\.|Figure|Fig\.)\s*[0-9]+(?:[.-][0-9]+)*+[a-z]?+\s*[:.–—-]\s*(?![0-9])\S",
    re.IGNORECASE,
)
_MAX_CAPTION_CHARACTERS = 500


def image_marker(reference: str | int) -> str:
    return f"[[Bild:{reference}]]"


def replace_image_markers(text: str, references: Mapping[str, str]) -> str:
    """Give each marker its new reference; remove a repeated marker and one without any."""
    return _replace(_MARKER, text, references)


def marked_image_positions(text: str) -> set[int]:
    """The positions of the images a stored summary shows."""
    return {int(position) for position in _STORED_MARKER.findall(text)}


def keep_image_markers(text: str, positions: Collection[int]) -> str:
    """A stored summary with only the markers of images at these positions."""
    return _replace(_STORED_MARKER, text, {str(position): str(position) for position in positions})


def _replace(marker: re.Pattern[str], text: str, references: Mapping[str, str]) -> str:
    kept: set[str] = set()

    def replacement(match: re.Match[str]) -> str:
        reference = references.get(match.group("reference"))
        if reference is None or reference in kept:
            return ""
        kept.add(reference)
        return match.group("space") + image_marker(reference)

    replaced = re.sub(
        rf"(?P<space>[ \t]*){marker.pattern}", replacement, text, flags=marker.flags
    )
    if replaced == text:
        return text
    # A removed marker can leave an empty paragraph or a space at the start of a line.
    replaced = re.sub(r"\n[ \t]*\n\s*", "\n\n", replaced)
    return re.sub(r"^[ \t]+", "", replaced, flags=re.MULTILINE).strip()


def image_references(paragraphs: Sequence[Paragraph]) -> dict[str, int]:
    """The reference of each paragraph that shows an image, and its position."""
    return number_images(
        paragraph.position for paragraph in paragraphs if image_segments(paragraph.rich_text)
    )


def number_images(positions: Iterable[int]) -> dict[str, int]:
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


def with_caption_below(
    segments: list[dict[str, object]], below: Paragraph | None
) -> list[dict[str, object]]:
    """The segments of an image and the caption the book prints as the next paragraph.

    `below` must lie in the image's chapter and within the reading position.
    """
    if below is None or any(segment.get("caption") for segment in segments):
        return segments
    if not is_image_caption(below):
        return segments
    return [
        *segments,
        *(
            {**{key: segment[key] for key in _SHOWN_KEYS if key in segment}, "caption": True}
            for segment in below.rich_text or [{"text": below.text}]
        ),
    ]


def is_image_caption(paragraph: Paragraph) -> bool:
    """Whether a paragraph is nothing but the numbered caption of an image."""
    return (
        len(paragraph.text) <= _MAX_CAPTION_CHARACTERS
        and _CAPTION.match(paragraph.text) is not None
        and not any(
            segment.get("image_id") or segment.get("row") is not None
            for segment in paragraph.rich_text or []
        )
    )


def _is_small(segment: Mapping[str, object]) -> bool:
    return any(
        isinstance(size, int) and size < _MIN_SIZE_WITHIN_TEXT
        for size in (segment.get("width"), segment.get("height"))
    )
