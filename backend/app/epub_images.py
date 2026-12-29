"""Images of a book: which ones its text shows, and what stands for them in a paragraph.

Images shown through `img` or an SVG `image` are rewritten to one `img` form before the text is
extracted, so the extraction needs to know only that tag. An image becomes a rich-text segment
whose text is its alt text; the bytes are kept apart, once per file.
"""

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from bs4 import BeautifulSoup, Tag

IMAGE_MEDIA_TYPES = frozenset(
    {"image/jpeg", "image/png", "image/gif", "image/webp", "image/svg+xml"}
)
_PATH_ATTRIBUTE = "data-book-image"
_WHITESPACE = re.compile(r"\s+")
# Written by conversion tools; it says nothing about the image.
_MEANINGLESS_ALT = re.compile(
    r"(?:image|images|img|picture|bild)[ _-]?\d*|\S+\.(?:jpe?g|png|gif|webp|svg)", re.IGNORECASE
)
_JPEG_SIZE_MARKERS = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
_JPEG_MARKERS_WITHOUT_LENGTH = frozenset({0x01, *range(0xD0, 0xD9)})


@dataclass(frozen=True)
class ParsedImage:
    path: str
    media_type: str
    content: bytes


def mark_images(
    soup: BeautifulSoup,
    images: Mapping[str, ParsedImage],
    resolve_path: Callable[[str], str | None],
) -> None:
    """Point every `img` that shows an image of the book to it, also those inside an SVG."""
    for svg in soup.find_all(lambda tag: _local_name(tag) == "svg"):
        drawn = svg.find_all(lambda tag: _local_name(tag) == "image")
        if drawn:
            _replace_svg(soup, svg, drawn)
    for element in soup.find_all("img"):
        del element[_PATH_ATTRIBUTE]
        path = resolve_path(str(element.get("src", "")))
        if path is not None and path in images:
            element[_PATH_ATTRIBUTE] = path


def _replace_svg(soup: BeautifulSoup, svg: Tag, drawn: Iterable[Tag]) -> None:
    title = svg.find("title")
    label = str(svg.get("aria-label") or (title.get_text() if title is not None else ""))
    replacements = []
    for image in drawn:
        source = image.get("xlink:href") or image.get("href") or ""
        attributes = {"src": str(source), "alt": label}
        if image.get("id"):
            attributes["id"] = str(image["id"])
        replacements.append(soup.new_tag("img", attrs=attributes))
    # The element itself stays, so links to its id still work.
    svg.clear()
    svg.name = "span"
    svg.extend(replacements)


def _local_name(tag: Tag) -> str:
    return tag.name.rsplit(":", 1)[-1]


def is_book_image(element: Tag) -> bool:
    return element.name == "img" and element.has_attr(_PATH_ATTRIBUTE)


def book_images(element: Tag) -> list[Tag]:
    return element.find_all(is_book_image)


def image_segment(element: Tag, images: Mapping[str, ParsedImage]) -> dict[str, object]:
    path = str(element[_PATH_ATTRIBUTE])
    alt = _WHITESPACE.sub(" ", str(element.get("alt", ""))).strip()
    segment: dict[str, object] = {
        "text": "" if _MEANINGLESS_ALT.fullmatch(alt) else alt,
        "image": path,
    }
    size = image_size(images[path].content)
    if size is not None:
        segment["width"], segment["height"] = size
    return segment


def image_size(content: bytes) -> tuple[int, int] | None:
    """Width and height of a PNG, GIF, or JPEG, so that the reader can reserve its space."""
    size = None
    if content.startswith(b"\x89PNG\r\n\x1a\n") and len(content) >= 24:
        size = _number(content[16:20]), _number(content[20:24])
    elif content.startswith((b"GIF87a", b"GIF89a")) and len(content) >= 10:
        size = int.from_bytes(content[6:8], "little"), int.from_bytes(content[8:10], "little")
    elif content.startswith(b"\xff\xd8"):
        size = _jpeg_size(content)
    return size if size is not None and all(size) else None


def _jpeg_size(content: bytes) -> tuple[int, int] | None:
    offset = 2
    while offset + 9 <= len(content) and content[offset] == 0xFF:
        marker = content[offset + 1]
        if marker == 0xFF:
            offset += 1
        elif marker in _JPEG_MARKERS_WITHOUT_LENGTH:
            offset += 2
        elif marker in _JPEG_SIZE_MARKERS:
            height, width = content[offset + 5 : offset + 7], content[offset + 7 : offset + 9]
            return _number(width), _number(height)
        else:
            offset += 2 + _number(content[offset + 2 : offset + 4])
    return None


def _number(data: bytes) -> int:
    return int.from_bytes(data, "big")
