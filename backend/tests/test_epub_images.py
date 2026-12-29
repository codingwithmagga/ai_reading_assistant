from io import BytesIO

import pytest
from ebooklib import epub

from app.epub_images import image_size
from app.epub_parser import ParsedBook, parse_epub
from tests.api_helpers import TEST_PNG
from tests.test_epub_parser import rewrite_epub

SVG = b'<svg xmlns="http://www.w3.org/2000/svg"/>'
MAP = {"image": "Images/karte 1.png", "width": 3, "height": 2}


def parse_with_images(body: str) -> ParsedBook:
    """Parse one document in `Text/` next to three images and a file of another type."""
    book = epub.EpubBook()
    book.set_identifier("images")
    book.set_title("Bilder")
    chapter = epub.EpubHtml(uid="one", file_name="Text/eins.xhtml", content="<p>x</p>")
    book.add_item(chapter)
    for uid, name, media_type, content in (
        ("map", "Images/karte 1.png", "image/png", TEST_PNG),
        ("plan", "Images/plan.svg", "image/svg+xml", SVG),
        ("unused", "Images/unbenutzt.png", "image/png", TEST_PNG),
        ("script", "Images/script.js", "text/javascript", b"alert(1)"),
    ):
        book.add_item(
            epub.EpubItem(uid=uid, file_name=name, media_type=media_type, content=content)
        )
    book.spine = ["one"]
    book.add_item(epub.EpubNcx())
    output = BytesIO()
    epub.write_epub(output, book)
    document = (
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:xlink="http://www.w3.org/1999/xlink">'
        f"<body>{body}</body></html>"
    )
    return parse_epub(rewrite_epub(output.getvalue(), {"EPUB/Text/eins.xhtml": document.encode()}))


@pytest.mark.parametrize(
    "image",
    [
        '<p><img src="../Images/karte%201.png" alt="Karte des Tals"/></p>',
        '<div><img src="../Images/karte%201.png" alt="Karte des Tals"/></div>',
        '<figure><img src="../Images/karte%201.png" alt="Karte des Tals"/></figure>',
        '<svg viewBox="0 0 3 2"><title>Karte des Tals</title>'
        '<image width="3" height="2" xlink:href="../Images/karte%201.png"/></svg>',
    ],
)
def test_an_image_is_its_own_paragraph_with_its_alt_text(image: str) -> None:
    book = parse_with_images(f"<div><p>Davor.</p>{image}<p>Danach.</p></div>")

    chapter = book.chapters[0]
    assert chapter.paragraphs == ("Davor.", "Karte des Tals", "Danach.")
    assert (chapter.start_position, chapter.end_position) == (0, 2)
    assert chapter.rich_text == (None, [{"text": "Karte des Tals", **MAP}], None)
    assert [(image.path, image.media_type, image.content) for image in book.images] == [
        ("Images/karte 1.png", "image/png", TEST_PNG)
    ]


def test_figure_and_caption_form_one_paragraph() -> None:
    chapter = parse_with_images(
        '<figure id="f"><img src="../Images/karte%201.png" alt="Ein Tal"/>'
        "<figcaption><p>Abb. 1: <em>Das Tal</em></p></figcaption></figure>"
    ).chapters[0]

    assert chapter.paragraphs == ("Ein Tal\nAbb. 1: Das Tal",)
    assert chapter.rich_text[0] == [
        {"text": "Ein Tal", **MAP},
        {"text": "Abb. 1: ", "caption": True},
        {"text": "Das Tal", "italic": True, "caption": True},
    ]


def test_figure_with_more_than_images_keeps_all_its_text() -> None:
    chapter = parse_with_images(
        '<figure><img src="../Images/karte%201.png"/><p>Legende.</p>'
        "<figcaption>Abb. 1</figcaption></figure>"
    ).chapters[0]

    assert chapter.paragraphs == ("", "Legende.", "Abb. 1")


@pytest.mark.parametrize("alt", ["", "image", "Bild 12", "karte.png"])
def test_an_image_without_a_meaningful_alt_text_has_no_text(alt: str) -> None:
    chapter = parse_with_images(
        f'<p>Davor.</p><p><img src="../Images/karte%201.png" alt="{alt}"/></p>'
    ).chapters[0]

    assert chapter.paragraphs == ("Davor.", "")
    assert chapter.rich_text[1] == [{"text": "", **MAP}]


def test_an_image_within_a_sentence_stays_at_its_place() -> None:
    chapter = parse_with_images(
        '<p><img src="../Images/karte%201.png" alt="M"/>arta <b>ging</b>.</p>'
    ).chapters[0]

    assert chapter.paragraphs == ("Marta ging.",)
    assert chapter.rich_text[0] == [
        {"text": "M", **MAP},
        {"text": "arta "},
        {"text": "ging", "bold": True},
        {"text": "."},
    ]


def test_images_stay_in_listings_and_table_cells() -> None:
    image = '<img src="../Images/karte%201.png"/>'
    chapter = parse_with_images(
        f"<pre>a()\nb() {image}</pre><table><tr><td>{image}</td><td>A</td></tr>"
        f"<tr><td><p>B</p><p>C</p>{image}</td><td>D</td></tr></table>"
    ).chapters[0]

    assert chapter.paragraphs == ("a()\nb()", " | A\nB C | D")
    assert chapter.rich_text[0][-1] == {"text": "", "code": True, **MAP}
    assert chapter.rich_text[1] == [
        {"text": "", "row": 0, "column": 0, **MAP},
        {"text": "A", "row": 0, "column": 1},
        {"text": "B C", "row": 1, "column": 0},
        {"text": "", "row": 1, "column": 0, **MAP},
        {"text": "D", "row": 1, "column": 1},
    ]


@pytest.mark.parametrize(
    "source",
    [
        "../Images/script.js",
        "../Images/fehlt.png",
        "../../../etc/passwd",
        "https://example.com/bild.png",
        "data:image/png;base64,AAAA",
        "",
    ],
)
def test_only_images_of_the_manifest_are_kept(source: str) -> None:
    book = parse_with_images(
        f'<p>Text.</p><p><img src="{source}" alt="Fremd" data-book-image="x"/></p>'
    )

    assert book.chapters[0].paragraphs == ("Text.",)
    assert book.images == ()


def test_a_repeated_image_is_kept_once() -> None:
    book = parse_with_images('<p><img src="../Images/plan.svg"/></p>' * 2)

    assert [image.path for image in book.images] == ["Images/plan.svg"]
    assert book.chapters[0].rich_text == ([{"text": "", "image": "Images/plan.svg"}],) * 2


@pytest.mark.parametrize(
    ("content", "size"),
    [
        (TEST_PNG, (3, 2)),
        (b"GIF89a\x05\x00\x04\x01", (5, 260)),
        # An APP0 segment comes before the frame header with height and width.
        (b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc2\x00\x0b\x08\x00\x07\x01\x00\x03", (256, 7)),
        (b"\xff\xd8\xff\xe0\x00\x04ab", None),
        (b"\x89PNG\r\n\x1a\n", None),
        (SVG, None),
        (b"", None),
    ],
)
def test_image_size(content: bytes, size: tuple[int, int] | None) -> None:
    assert image_size(content) == size
