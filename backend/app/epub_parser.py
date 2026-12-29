import logging
import posixpath
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from copy import copy
from dataclasses import dataclass
from io import BytesIO
from urllib.parse import unquote, urlsplit
from zipfile import BadZipFile, ZipFile

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from bs4.element import PageElement
from ebooklib import ITEM_DOCUMENT, ITEM_STYLE, epub
from ebooklib.exceptions import EpubException

from app.epub_code_markup import CODE_TAGS, CssRule, mark_styled_code, parse_code_rules
from app.epub_images import (
    IMAGE_MEDIA_TYPES,
    ParsedImage,
    book_images,
    image_segment,
    is_book_image,
    mark_images,
)
from app.epub_tables import is_data_table, table_paragraphs

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 250 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 5_000
_FONT_OBFUSCATION_ALGORITHMS = {
    "http://www.idpf.org/2008/embedding",
    "http://ns.adobe.com/pdf/enc#RC",
}
_BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "li"}
# These start and end a paragraph for the text directly in them.
_SECTION_TAGS = {"div", "figure", "figcaption"}
# Text in these tags belongs to the sentence around it.
_INLINE_TAGS = CODE_TAGS | {
    "a", "abbr", "b", "big", "cite", "del", "dfn", "em", "font", "i", "img", "ins", "mark", "q",
    "s", "small", "span", "strike", "strong", "sub", "sup", "u", "var",
}  # fmt: skip
_WHITESPACE = re.compile(r"\s+")
_LEADING_BLANK_LINES = re.compile(r"\A(?:[^\S\n]*\n)+")


class EpubParsingError(ValueError):
    """Raised when an EPUB cannot be safely parsed."""


@dataclass(frozen=True)
class ParsedChapter:
    index: int
    title: str | None
    start_position: int
    end_position: int
    paragraphs: tuple[str, ...]
    rich_text: tuple[list[dict[str, object]] | None, ...] | None = None


@dataclass(frozen=True)
class ParsedBook:
    title: str
    author: str | None
    language: str | None
    chapters: tuple[ParsedChapter, ...]
    # Only those the paragraphs show; a segment names its image by path.
    images: tuple[ParsedImage, ...] = ()

    @property
    def paragraph_count(self) -> int:
        return sum(len(chapter.paragraphs) for chapter in self.chapters)


@dataclass(frozen=True)
class _NavigationEntry:
    href: str
    title: str


@dataclass(frozen=True)
class _NavigationCandidate:
    source: str
    path: str
    package_directory: str
    entries: tuple[_NavigationEntry, ...]


@dataclass(frozen=True)
class _SpineDocument:
    path: str
    title: str
    paragraphs: tuple[str, ...]
    anchors: dict[str, tuple[int, ...]]
    rich_text: tuple[list[dict[str, object]] | None, ...] | None = None


def parse_epub(
    content: bytes,
    *,
    max_upload_bytes: int = MAX_UPLOAD_BYTES,
    max_uncompressed_bytes: int = MAX_UNCOMPRESSED_BYTES,
    max_archive_entries: int = MAX_ARCHIVE_ENTRIES,
) -> ParsedBook:
    if not content:
        raise EpubParsingError("Die EPUB-Datei ist leer.")
    if len(content) > max_upload_bytes:
        raise EpubParsingError("Die EPUB-Datei überschreitet die erlaubte Upload-Größe.")

    navigation_candidates: tuple[_NavigationCandidate, ...] = ()
    navigation_failure = "navigation_missing"
    try:
        with ZipFile(BytesIO(content)) as archive:
            _validate_archive(
                archive,
                max_uncompressed_bytes=max_uncompressed_bytes,
                max_archive_entries=max_archive_entries,
            )
            package_data = archive.read("META-INF/container.xml")
            package_root = ET.fromstring(package_data)
            encryption_info = archive.read("META-INF/encryption.xml") if (
                "META-INF/encryption.xml" in archive.namelist()
            ) else None
            _reject_drm_encryption(encryption_info)
            navigation_candidates, navigation_failure = _read_navigation_candidates(
                archive,
                package_root,
            )
    except EpubParsingError:
        raise
    except (BadZipFile, KeyError, ET.ParseError, OSError, RuntimeError) as error:
        raise EpubParsingError("Die Datei ist kein gültiges, lesbares EPUB.") from error

    if not package_root.tag.endswith("container"):
        raise EpubParsingError("Die EPUB-Datei enthält keine gültige Container-Beschreibung.")

    try:
        book = epub.read_epub(BytesIO(content), options={"ignore_ncx": True})
    except (
        BadZipFile,
        EpubException,
        KeyError,
        ET.ParseError,
        OSError,
        RuntimeError,
        ValueError,
    ) as error:
        raise EpubParsingError("Die EPUB-Datei konnte nicht gelesen werden.") from error

    title = _metadata_value(book, "title") or "Unbekannter Titel"
    author_values = book.get_metadata("DC", "creator")
    author = _bounded_metadata(", ".join(value for value, _ in author_values), 500)
    language = _metadata_value(book, "language")

    spine_documents: list[_SpineDocument] = []
    document_titles = _document_titles(navigation_candidates)
    stylesheets = {
        posixpath.normpath(unquote(item.get_name())): parse_code_rules(
            item.get_content().decode("utf-8", errors="replace")
        )
        for item in book.get_items_of_type(ITEM_STYLE)
    }
    images = {
        path: ParsedImage(path, item.media_type, item.get_content())
        for item in book.get_items()
        if item.media_type in IMAGE_MEDIA_TYPES and item.get_content()
        for path in [posixpath.normpath(unquote(item.get_name()))]
    }

    for idref, _linear in book.spine:
        item = book.get_item_with_id(idref)
        if item is None or item.get_type() != ITEM_DOCUMENT:
            continue

        soup = BeautifulSoup(item.content, "lxml")
        mark_styled_code(soup, _document_rules(soup, item.get_name(), stylesheets))
        _mark_document_images(soup, item.get_name(), images)
        body = soup.body or soup
        paragraphs, rich_text, anchors = _extract_paragraphs_and_anchors(body, images)
        if not paragraphs:
            continue

        document_path = posixpath.normpath(unquote(item.get_name()))
        title_text = (
            _heading_title(body)
            or document_titles.get(document_path)
            or posixpath.splitext(posixpath.basename(document_path))[0]
        )
        spine_documents.append(
            _SpineDocument(
                path=document_path,
                title=_bounded_metadata(title_text, 500) or "",
                paragraphs=tuple(paragraphs),
                anchors={name: tuple(positions) for name, positions in anchors.items()},
                rich_text=tuple(rich_text),
            )
        )

    if not spine_documents:
        raise EpubParsingError("Die EPUB-Datei enthält keine lesbaren Kapitel.")

    parsed_chapters: list[ParsedChapter] | None = None
    last_navigation_failure = navigation_failure
    for candidate in navigation_candidates:
        parsed_chapters, last_navigation_failure = _chapters_from_navigation(
            spine_documents,
            candidate,
        )
        if parsed_chapters is not None:
            logger.info("EPUB navigation applied (source=%s)", candidate.source)
            break
    if parsed_chapters is None:
        logger.info(
            "EPUB navigation unavailable; using spine-based chapter parsing (reason=%s)",
            last_navigation_failure,
        )
        parsed_chapters = _chapters_from_spine(spine_documents)

    return ParsedBook(
        title=_bounded_metadata(title, 500) or "Unbekannter Titel",
        author=author,
        language=_bounded_metadata(language, 32),
        chapters=tuple(parsed_chapters),
        images=_shown_images(parsed_chapters, images),
    )


def _mark_document_images(
    soup: BeautifulSoup, document_name: str, images: Mapping[str, ParsedImage]
) -> None:
    def resolve_path(source: str) -> str | None:
        reference = _resolve_epub_reference(unquote(document_name), source)
        return reference[0] if reference is not None else None

    mark_images(soup, images, resolve_path)


def _shown_images(
    chapters: list[ParsedChapter], images: Mapping[str, ParsedImage]
) -> tuple[ParsedImage, ...]:
    shown = {
        segment["image"]
        for chapter in chapters
        for segments in chapter.rich_text or ()
        for segment in segments or ()
        if "image" in segment
    }
    return tuple(image for path, image in images.items() if path in shown)


def _document_rules(
    soup: BeautifulSoup, document_name: str, stylesheets: dict[str, tuple[CssRule, ...]]
) -> list[CssRule]:
    """Return the code-related CSS rules of a document in the order they apply."""
    rules: list[CssRule] = []
    for element in soup.find_all(["link", "style"]):
        if element.name == "style":
            rules.extend(parse_code_rules(element.string or ""))
            continue
        reference = _resolve_epub_reference(unquote(document_name), str(element.get("href", "")))
        if reference is not None:
            rules.extend(stylesheets.get(reference[0], ()))
    return rules


def _read_navigation_candidates(
    archive: ZipFile,
    container_root: ET.Element,
) -> tuple[tuple[_NavigationCandidate, ...], str]:
    rootfile = next(
        (
            element
            for element in container_root.iter()
            if _local_name(element.tag) == "rootfile"
        ),
        None,
    )
    package_path = (
        _normalize_archive_path(rootfile.attrib.get("full-path", ""))
        if rootfile is not None
        else None
    )
    if package_path is None:
        return (), "package_path_unresolvable"
    try:
        package_root = ET.fromstring(archive.read(package_path))
    except (BadZipFile, KeyError, ET.ParseError, OSError, RuntimeError):
        return (), "package_unreadable"
    if _local_name(package_root.tag) != "package":
        return (), "package_invalid"

    manifest: dict[str, tuple[str, str, set[str]]] = {}
    manifest_paths: set[str] = set()
    for element in package_root.iter():
        if _local_name(element.tag) != "item":
            continue
        item_id = element.attrib.get("id")
        href = element.attrib.get("href")
        if not item_id or not href:
            continue
        path = _resolve_epub_reference(package_path, href)
        if path is None:
            continue
        if item_id in manifest or path[0] in manifest_paths:
            return (), "manifest_reference_ambiguous"
        manifest_paths.add(path[0])
        manifest[item_id] = (
            path[0],
            element.attrib.get("media-type", ""),
            set(element.attrib.get("properties", "").split()),
        )

    candidates: list[_NavigationCandidate] = []
    failure = "navigation_missing"
    for path, _media_type, properties in manifest.values():
        if "nav" not in properties:
            continue
        try:
            entries = _epub3_navigation_entries(archive.read(path))
        except (BadZipFile, ET.ParseError, KeyError, OSError, RuntimeError):
            entries = None
        if entries:
            candidates.append(
                _NavigationCandidate(
                    "epub3",
                    path,
                    posixpath.dirname(package_path),
                    tuple(entries),
                )
            )
        else:
            failure = "epub3_navigation_empty_or_invalid"

    toc_id = next(
        (
            element.attrib.get("toc")
            for element in package_root.iter()
            if _local_name(element.tag) == "spine"
        ),
        None,
    )
    ncx_path = manifest.get(toc_id, (None, "", set()))[0] if toc_id else None
    if ncx_path is None:
        ncx_path = next(
            (
                path
                for path, media_type, _properties in manifest.values()
                if media_type == "application/x-dtbncx+xml"
            ),
            None,
        )
    if ncx_path is not None:
        try:
            entries = _ncx_navigation_entries(archive.read(ncx_path))
        except (BadZipFile, ET.ParseError, KeyError, OSError, RuntimeError):
            entries = None
        if entries:
            candidates.append(
                _NavigationCandidate(
                    "ncx",
                    ncx_path,
                    posixpath.dirname(package_path),
                    tuple(entries),
                )
            )
        elif not candidates:
            failure = "ncx_navigation_empty_or_invalid"

    return tuple(candidates), failure


def _epub3_navigation_entries(content: bytes) -> list[_NavigationEntry] | None:
    root = ET.fromstring(content)
    toc = next(
        (
            element
            for element in root.iter()
            if _local_name(element.tag) == "nav"
            and "toc" in element.attrib.get(
                "{http://www.idpf.org/2007/ops}type",
                "",
            ).split()
        ),
        None,
    )
    if toc is None:
        return None

    entries = []
    for link in toc.iter():
        if _local_name(link.tag) != "a":
            continue
        href = link.attrib.get("href", "").strip()
        title = _normalize_text(" ".join(link.itertext()))
        if not href or not title:
            return None
        entries.append(_NavigationEntry(href=href, title=title))
    return entries or None


def _ncx_navigation_entries(content: bytes) -> list[_NavigationEntry] | None:
    root = ET.fromstring(content)
    if _local_name(root.tag) != "ncx":
        return None
    entries = []
    for nav_point in root.iter():
        if _local_name(nav_point.tag) != "navPoint":
            continue
        content_element = next(
            (
                child
                for child in nav_point
                if _local_name(child.tag) == "content"
            ),
            None,
        )
        label = next(
            (
                child
                for child in nav_point
                if _local_name(child.tag) == "navLabel"
            ),
            None,
        )
        href = content_element.attrib.get("src", "").strip() if content_element is not None else ""
        title = _normalize_text(" ".join(label.itertext())) if label is not None else ""
        if not href or not title:
            return None
        entries.append(_NavigationEntry(href=href, title=title))
    return entries or None


def _chapters_from_navigation(
    spine_documents: list[_SpineDocument],
    candidate: _NavigationCandidate,
) -> tuple[list[ParsedChapter] | None, str]:
    documents_by_path: dict[str, list[int]] = {}
    for index, document in enumerate(spine_documents):
        document_path = posixpath.normpath(
            posixpath.join(candidate.package_directory, document.path)
        )
        documents_by_path.setdefault(document_path, []).append(index)

    targets: list[tuple[int, int, str, bool]] = []
    for entry in candidate.entries:
        reference = _resolve_epub_reference(candidate.path, entry.href)
        if reference is None:
            return None, "unresolvable_target"
        path, fragment = reference
        matching_documents = documents_by_path.get(path, [])
        if len(matching_documents) != 1:
            return None, "unresolvable_target"
        document_index = matching_documents[0]
        document = spine_documents[document_index]
        if fragment:
            positions = document.anchors.get(fragment)
            if not positions:
                return None, "unresolvable_fragment"
            if len(positions) != 1:
                return None, "ambiguous_fragment"
            paragraph_index = positions[0]
        else:
            paragraph_index = 0
        if paragraph_index >= len(document.paragraphs):
            return None, "empty_target_section"
        if targets and (document_index, paragraph_index) < targets[-1][:2]:
            return None, "navigation_out_of_order"
        targets.append((document_index, paragraph_index, entry.title, bool(fragment)))

    targets_by_document: dict[int, list[tuple[int, str, bool]]] = {}
    for document_index, paragraph_index, title, has_fragment in targets:
        document_targets = targets_by_document.setdefault(document_index, [])
        if document_targets and document_targets[-1][0] == paragraph_index:
            previous_index, _previous_title, previous_has_fragment = document_targets[-1]
            if has_fragment and not previous_has_fragment:
                document_targets[-1] = (previous_index, title, has_fragment)
            continue
        document_targets.append((paragraph_index, title, has_fragment))

    chapters: list[ParsedChapter] = []
    next_position = 0
    for document_index, document in enumerate(spine_documents):
        document_targets = targets_by_document.get(document_index)
        sections: list[tuple[int, int, str]] = []
        if not document_targets:
            sections.append((0, len(document.paragraphs), document.title))
        else:
            if document_targets[0][0] > 0:
                sections.append((0, document_targets[0][0], document.title))
            for index, (start, title, _has_fragment) in enumerate(document_targets):
                end = (
                    document_targets[index + 1][0]
                    if index + 1 < len(document_targets)
                    else len(document.paragraphs)
                )
                if end > start:
                    sections.append((start, end, title))

        for start, end, title in sections:
            paragraphs = document.paragraphs[start:end]
            if not paragraphs:
                continue
            chapter_end = next_position + len(paragraphs) - 1
            chapters.append(
                ParsedChapter(
                    index=len(chapters),
                    title=_bounded_metadata(title, 500),
                    start_position=next_position,
                    end_position=chapter_end,
                    paragraphs=paragraphs,
                    rich_text=document.rich_text[start:end]
                    if document.rich_text is not None
                    else None,
                )
            )
            next_position = chapter_end + 1
    return (chapters, "") if chapters else (None, "navigation_has_no_sections")


def _document_titles(candidates: tuple[_NavigationCandidate, ...]) -> dict[str, str]:
    """Return the navigation titles that point to whole documents, by spine path.

    They name documents without a heading, also when the navigation cannot split the
    book, for example because it lists a cover without text.
    """
    titles: dict[str, str] = {}
    for candidate in candidates:
        for entry in candidate.entries:
            reference = _resolve_epub_reference(candidate.path, entry.href)
            if reference is not None and not reference[1]:
                path = posixpath.relpath(reference[0], candidate.package_directory or ".")
                titles.setdefault(path, entry.title)
    return titles


def _chapters_from_spine(spine_documents: list[_SpineDocument]) -> list[ParsedChapter]:
    chapters = []
    next_position = 0
    for document in spine_documents:
        chapter_end = next_position + len(document.paragraphs) - 1
        chapters.append(
            ParsedChapter(
                index=len(chapters),
                title=document.title,
                start_position=next_position,
                end_position=chapter_end,
                paragraphs=document.paragraphs,
                rich_text=document.rich_text,
            )
        )
        next_position = chapter_end + 1
    return chapters


def _resolve_epub_reference(base_path: str, href: str) -> tuple[str, str] | None:
    try:
        reference = urlsplit(href.strip())
    except ValueError:
        return None
    if reference.scheme or reference.netloc or reference.path.startswith("/"):
        return None
    relative_path = unquote(reference.path)
    target_path = (
        posixpath.normpath(posixpath.join(posixpath.dirname(base_path), relative_path))
        if relative_path
        else base_path
    )
    if target_path in {"", ".", ".."} or target_path.startswith("../"):
        return None
    return target_path, unquote(reference.fragment)


def _normalize_archive_path(path: str) -> str | None:
    if not path or path.startswith("/"):
        return None
    normalized = posixpath.normpath(unquote(path))
    if normalized in {"", ".", ".."} or normalized.startswith("../"):
        return None
    return normalized


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _validate_archive(
    archive: ZipFile,
    *,
    max_uncompressed_bytes: int,
    max_archive_entries: int,
) -> None:
    entries = archive.infolist()
    if len(entries) > max_archive_entries:
        raise EpubParsingError("Die EPUB-Datei enthält zu viele Archiveinträge.")
    if sum(entry.file_size for entry in entries) > max_uncompressed_bytes:
        raise EpubParsingError("Die entpackte EPUB-Datei überschreitet die erlaubte Größe.")
    if any(entry.flag_bits & 0x1 for entry in entries):
        raise EpubParsingError(
            "Verschlüsselte oder DRM-geschützte EPUB-Dateien werden nicht unterstützt."
        )
    if "mimetype" not in archive.namelist() or "META-INF/container.xml" not in archive.namelist():
        raise EpubParsingError("Die Datei hat nicht die erforderliche EPUB-Struktur.")
    if archive.read("mimetype").decode("ascii", errors="replace").strip() != "application/epub+zip":
        raise EpubParsingError("Die Datei ist kein gültiges EPUB.")


def _reject_drm_encryption(encryption_data: bytes | None) -> None:
    if encryption_data is None:
        return

    try:
        root = ET.fromstring(encryption_data)
    except ET.ParseError as error:
        raise EpubParsingError("Die EPUB-Verschlüsselungsinformationen sind ungültig.") from error

    for encrypted_data in root.iter():
        if encrypted_data.tag.endswith("EncryptionMethod"):
            algorithm = encrypted_data.attrib.get("Algorithm", "")
            if algorithm not in _FONT_OBFUSCATION_ALGORITHMS:
                raise EpubParsingError(
                    "Verschlüsselte oder DRM-geschützte EPUB-Dateien werden nicht unterstützt."
                )


def _metadata_value(book: epub.EpubBook, name: str) -> str | None:
    values = book.get_metadata("DC", name)
    if not values:
        return None
    return _bounded_metadata(values[0][0], 500)


def _bounded_metadata(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    normalized = _WHITESPACE.sub(" ", value).strip()
    return normalized[:limit] or None


def _extract_paragraphs_and_anchors(
    body: Tag | BeautifulSoup,
    images: Mapping[str, ParsedImage],
) -> tuple[list[str], list[list[dict[str, object]] | None], dict[str, list[int]]]:
    paragraphs: list[str] = []
    rich_text: list[list[dict[str, object]] | None] = []
    anchors: dict[str, list[int]] = {}
    # Text outside of block tags is collected here until its paragraph ends.
    inline_run = Tag(name="p")

    def flush() -> None:
        nonlocal inline_run
        finished_run, inline_run = inline_run, Tag(name="p")
        if finished_run.contents:
            add_paragraph(finished_run)

    def record_anchors(element: Tag, paragraph_index: int | None = None) -> None:
        index = len(paragraphs) if paragraph_index is None else paragraph_index
        names = [element.get("id")]
        if element.name == "a":
            names.append(element.get("name"))
        for name in names:
            if isinstance(name, str) and name:
                anchors.setdefault(name, []).append(index)

    def add_paragraph(element: Tag) -> None:
        paragraph_index = len(paragraphs)
        record_anchors(element)
        for descendant in element.find_all(True):
            record_anchors(descendant, paragraph_index)
        inline_segments = _extract_inline_segments(element, images)
        if inline_segments is not None:
            text = _joined_text(inline_segments)
            if element.name != "pre":
                text = _normalize_text(text)
        else:
            text = _normalize_text(element.get_text(" ", strip=True))
        # An image counts without any text, so that it is shown at its own position.
        if text or any("image" in segment for segment in inline_segments or ()):
            paragraphs.append(text)
            rich_text.append(inline_segments)

    def add_figure(figure: Tag, caption: Tag) -> None:
        paragraph_index = len(paragraphs)
        record_anchors(figure)
        for descendant in figure.find_all(True):
            record_anchors(descendant, paragraph_index)
        shown = [image_segment(image, images) for image in book_images(figure)]
        caption_segments = _extract_block_segments(caption, images)
        caption_text = _normalize_text(_joined_text(caption_segments))
        # An alt text often repeats the caption.
        alt_texts = [alt for image in shown if (alt := str(image["text"])) not in caption_text]
        paragraphs.append("\n".join([*alt_texts, caption_text]))
        rich_text.append([*shown, *({**segment, "caption": True} for segment in caption_segments)])

    def add_table(table: Tag) -> None:
        caption = table.find("caption")
        if caption is not None:
            add_paragraph(caption)
        paragraph_index = len(paragraphs)
        record_anchors(table)
        for descendant in table.find_all(True):
            if caption is None or caption not in (descendant, *descendant.parents):
                record_anchors(descendant, paragraph_index)
        for text, segments in table_paragraphs(
            table, lambda cell: _extract_block_segments(cell, images)
        ):
            paragraphs.append(text)
            rich_text.append(segments)

    def visit(element: Tag | NavigableString) -> None:
        if isinstance(element, Comment):
            return
        if isinstance(element, NavigableString):
            inline_run.append(copy(element))
            return
        if element.name in {"script", "style"}:
            return
        if element.name == "br":
            flush()
            record_anchors(element)
            return
        if element.name == "table" and is_data_table(element):
            flush()
            add_table(element)
            return
        if element.name == "figure" and (caption := _image_caption(element)) is not None:
            flush()
            add_figure(element, caption)
            return
        # A listing inside a list item or quote needs its own paragraph to keep its layout.
        if element.name in _BLOCK_TAGS:
            flush()
            if element.name == "pre" or element.find("pre") is None:
                add_paragraph(element)
            else:
                record_anchors(element)
                visit_around_listings(element)
            return
        if element.name in _INLINE_TAGS and all(
            descendant.name in _INLINE_TAGS for descendant in element.find_all(True)
        ):
            inline_run.append(copy(element))
            return
        if element.name in _SECTION_TAGS:
            flush()
        elif element.name not in _INLINE_TAGS:
            inline_run.append(" ")
        record_anchors(element)
        for child in element.children:
            if isinstance(child, (Tag, NavigableString)):
                visit(child)
        if element.name in _SECTION_TAGS:
            flush()
        elif element.name not in _INLINE_TAGS:
            inline_run.append(" ")

    def visit_around_listings(element: Tag) -> None:
        """Visit a block that holds a listing; text beside it forms own paragraphs."""
        for child in element.children:
            if _is_inline(child):
                inline_run.append(copy(child))
                continue
            flush()
            visit(child)
        flush()

    visit(body)
    flush()
    return paragraphs, rich_text, anchors


def _is_inline(node: PageElement) -> bool:
    if not isinstance(node, Tag):
        return True
    block_tags = _BLOCK_TAGS | _SECTION_TAGS
    return node.name not in block_tags and node.find(list(block_tags)) is None


def _image_caption(figure: Tag) -> Tag | None:
    """The caption of a figure that holds nothing else but images, which become one paragraph."""
    caption = figure.find("figcaption")
    if caption is None or not caption.get_text(strip=True) or book_images(caption):
        return None
    has_other_text = any(
        string.strip() and not isinstance(string, Comment) and caption not in string.parents
        for string in figure.find_all(string=True)
    )
    return caption if book_images(figure) and not has_other_text else None


def _joined_text(segments: list[dict[str, object]]) -> str:
    """The plain text of the segments; the alt texts of neighboring images stay apart."""
    text = ""
    for index, segment in enumerate(segments):
        if index and "image" in segment and "image" in segments[index - 1]:
            text += " "
        text += str(segment["text"])
    return text


def _extract_block_segments(
    cell: Tag, images: Mapping[str, ParsedImage]
) -> list[dict[str, object]]:
    """The segments of a table cell or caption; formatting is kept when it is one run of text."""
    blocks = cell.find_all([*_BLOCK_TAGS, "div", "br"])
    if len(blocks) <= 1 and all(block.name != "br" for block in blocks):
        segments = _extract_inline_segments(cell, images)
        if segments is not None:
            return segments
    text = _normalize_text(cell.get_text(" ", strip=True) if blocks else cell.get_text())
    shown = [image_segment(image, images) for image in book_images(cell)]
    return [*([{"text": text}] if text else []), *shown]


def _extract_inline_segments(
    element: Tag, images: Mapping[str, ParsedImage]
) -> list[dict[str, object]] | None:
    """Return the formatted segments, or None for text without formatting.

    Every segment of a `pre` block is marked as code and keeps its line breaks and
    indentation; the reader recognizes a listing by that.
    """
    segments: list[dict[str, object]] = []
    is_listing = element.name == "pre"

    def style_for(tag_name: str) -> dict[str, bool]:
        styles: dict[str, bool] = {}
        if tag_name in {"b", "strong"}:
            styles["bold"] = True
        if tag_name in {"i", "em"}:
            styles["italic"] = True
        if tag_name == "u":
            styles["underline"] = True
        if tag_name in {"s", "del", "strike"}:
            styles["strike"] = True
        if tag_name in CODE_TAGS:
            styles["code"] = True
        if tag_name == "sub":
            styles["sub"] = True
        if tag_name == "sup":
            styles["sup"] = True
        return styles

    def visit(node: Tag | NavigableString, styles: dict[str, bool]) -> None:
        if isinstance(node, Comment):
            return
        if isinstance(node, NavigableString):
            text = (
                str(node).replace("\r\n", "\n")
                if is_listing
                else _WHITESPACE.sub(" ", str(node))
            )
            if text:
                append_segment(text, styles)
            return
        if is_book_image(node):
            segments.append({**image_segment(node, images), **styles})
            return
        if node.name in {"script", "style", "img", "svg", "iframe", "object", "form"}:
            return
        if node.name == "br":
            append_segment("\n" if is_listing else " ", styles)
            return

        next_styles = styles | style_for(node.name)
        for child in node.children:
            if isinstance(child, (Tag, NavigableString)):
                visit(child, next_styles)

    def append_segment(text: str, styles: dict[str, bool]) -> None:
        segment = {"text": text, **styles}
        if segments:
            previous = segments[-1]
            previous_styles = {
                key: value
                for key, value in previous.items()
                if key != "text"
            }
            if previous_styles == styles:
                previous["text"] = f"{previous['text']}{text}"
                return
        segments.append(segment)

    visit(element, {"code": True} if is_listing else {})
    if is_listing:
        return _trim_listing(segments) or None
    if not segments:
        return None

    normalized: list[dict[str, object]] = []
    any_formatting = False
    for segment in segments:
        text = _WHITESPACE.sub(" ", str(segment["text"]))
        if not text and "image" not in segment:
            continue
        rich_segment: dict[str, object] = {"text": text}
        for key in ("bold", "italic", "underline", "strike", "code", "sub", "sup"):
            if segment.get(key) is True:
                rich_segment[key] = True
                any_formatting = True
        for key in ("image", "width", "height"):
            if key in segment:
                rich_segment[key] = segment[key]
        normalized.append(rich_segment)

    if normalized:
        normalized[0]["text"] = str(normalized[0]["text"]).lstrip()
        normalized[-1]["text"] = str(normalized[-1]["text"]).rstrip()
        normalized = [
            segment
            for segment in normalized
            if str(segment["text"]) or "image" in segment
        ]

    has_image = any("image" in segment for segment in normalized)
    return normalized if any_formatting or has_image else None


def _trim_listing(segments: list[dict[str, object]]) -> list[dict[str, object]]:
    """Drop blank lines around a listing but keep the indentation of its first line."""
    text = "".join(str(segment["text"]) for segment in segments)
    leading = _LEADING_BLANK_LINES.match(text)
    start = leading.end() if leading else 0
    end = len(text.rstrip())

    trimmed: list[dict[str, object]] = []
    offset = 0
    for segment in segments:
        segment_text = str(segment["text"])
        kept = segment_text[max(start - offset, 0) : max(end - offset, 0)]
        offset += len(segment_text)
        if kept or "image" in segment:
            trimmed.append(segment | {"text": kept})
    return trimmed


def _normalize_text(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip()


def _heading_title(body: Tag | BeautifulSoup) -> str | None:
    heading = body.find(["h1", "h2", "h3", "title"])
    return _normalize_text(heading.get_text(" ", strip=True)) or None if heading else None
