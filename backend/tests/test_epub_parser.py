from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from ebooklib import epub

from app.epub_parser import EpubParsingError, ParsedChapter, parse_epub


def build_epub() -> bytes:
    book = epub.EpubBook()
    book.set_identifier("synthetic-test-book")
    book.set_title("  Test   Buch ")
    book.set_language("de")
    book.add_author("Ada Beispiel")

    chapter_two = epub.EpubHtml(
        uid="chapter-two",
        file_name="Text/zwei.xhtml",
        title="Zweites Kapitel",
        content=(
            "<html><body><h1>Zweites Kapitel</h1>"
            "<p>Ein &amp; zwei.</p><p><span>Ein Satz</span> <em>mit Formatierung.</em></p>"
            "</body></html>"
        ),
    )
    empty_chapter = epub.EpubHtml(
        uid="empty-chapter",
        file_name="Text/leer.xhtml",
        title="Leeres Kapitel",
        content="<html><body><p> &nbsp; </p></body></html>",
    )
    chapter_one = epub.EpubHtml(
        uid="chapter-one",
        file_name="Text/eins.xhtml",
        title="Erstes Kapitel",
        content=(
            "<html><body><h1>Erstes Kapitel</h1>"
            "<div><p>Verschachtelter Absatz.</p></div>"
            "</body></html>"
        ),
    )
    for chapter in (chapter_one, empty_chapter, chapter_two):
        book.add_item(chapter)
    book.spine = ["chapter-two", "empty-chapter", "chapter-one"]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())

    output = BytesIO()
    epub.write_epub(output, book)
    return output.getvalue()


def rewrite_epub(content: bytes, replacements: dict[str, bytes]) -> bytes:
    output = BytesIO()
    with (
        ZipFile(BytesIO(content)) as source,
        ZipFile(
            output,
            mode="w",
            compression=ZIP_DEFLATED,
        ) as target,
    ):
        for item in source.infolist():
            target.writestr(
                item.filename,
                replacements.get(item.filename, source.read(item.filename)),
            )
    return output.getvalue()


def build_navigation_epub(
    *,
    navigation: bytes | None = None,
    ncx: bytes | None = None,
) -> bytes:
    chapter = b"""<?xml version="1.0" encoding="utf-8"?>
    <html xmlns="http://www.w3.org/1999/xhtml">
      <body>
        <h1>Dokumenttitel</h1>
        <p>Auftakt.</p>
        <h2><span id="first">Erster Abschnitt</span></h2>
        <p>Text eins.</p>
        <h2 id="second">Zweiter Abschnitt</h2>
        <p>Text zwei.</p>
      </body>
    </html>"""
    replacements = {"EPUB/Text/zwei.xhtml": chapter}
    if navigation is not None:
        replacements["EPUB/nav.xhtml"] = navigation
    if ncx is not None:
        replacements["EPUB/toc.ncx"] = ncx
    return rewrite_epub(build_epub(), replacements)


def add_encryption_metadata(content: bytes) -> bytes:
    output = BytesIO()
    with (
        ZipFile(BytesIO(content)) as source,
        ZipFile(
            output,
            mode="w",
            compression=ZIP_DEFLATED,
        ) as target,
    ):
        for item in source.infolist():
            target.writestr(item.filename, source.read(item.filename))
        target.writestr(
            "META-INF/encryption.xml",
            b"""<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
              <EncryptedData><EncryptionMethod Algorithm="urn:example:drm"/></EncryptedData>
            </encryption>""",
        )
    return output.getvalue()


def test_parser_follows_spine_and_assigns_contiguous_positions() -> None:
    parsed = parse_epub(build_epub())

    assert parsed.title == "Test Buch"
    assert parsed.author == "Ada Beispiel"
    assert parsed.language == "de"
    assert [chapter.title for chapter in parsed.chapters] == [
        "Zweites Kapitel",
        "Erstes Kapitel",
    ]
    assert [chapter.index for chapter in parsed.chapters] == [0, 1]
    assert [(chapter.start_position, chapter.end_position) for chapter in parsed.chapters] == [
        (0, 2),
        (3, 4),
    ]
    paragraphs = [
        (chapter.index, text) for chapter in parsed.chapters for text in chapter.paragraphs
    ]
    assert paragraphs == [
        (0, "Zweites Kapitel"),
        (0, "Ein & zwei."),
        (0, "Ein Satz mit Formatierung."),
        (1, "Erstes Kapitel"),
        (1, "Verschachtelter Absatz."),
    ]
    assert parsed.paragraph_count == 5


def test_parser_extracts_only_bounded_inline_formatting() -> None:
    parsed = parse_epub(build_epub())
    chapter = parsed.chapters[0]

    assert chapter.rich_text is not None
    assert chapter.rich_text[0] is None
    assert chapter.rich_text[1] is None
    assert chapter.rich_text[2] == [
        {"text": "Ein Satz "},
        {"text": "mit Formatierung.", "italic": True},
    ]


def test_parser_uses_nested_epub_navigation_and_splits_spine_documents() -> None:
    navigation = b"""<?xml version="1.0" encoding="utf-8"?>
    <html xmlns="http://www.w3.org/1999/xhtml"
          xmlns:epub="http://www.idpf.org/2007/ops">
      <body><nav epub:type="toc"><ol>
        <li><a href="Text/zwei.xhtml">Erster Teil</a><ol>
          <li><a href="Text/zwei.xhtml#first">Abschnitt Eins</a></li>
          <li><a href="Text/zwei.xhtml#second">Abschnitt Zwei</a></li>
        </ol></li>
        <li><a href="Text/eins.xhtml">Schluss</a></li>
      </ol></nav></body>
    </html>"""

    parsed = parse_epub(build_navigation_epub(navigation=navigation))

    assert [
        (chapter.title, chapter.start_position, chapter.end_position) for chapter in parsed.chapters
    ] == [
        ("Erster Teil", 0, 1),
        ("Abschnitt Eins", 2, 3),
        ("Abschnitt Zwei", 4, 5),
        ("Schluss", 6, 7),
    ]
    assert [paragraph for chapter in parsed.chapters for paragraph in chapter.paragraphs] == [
        "Dokumenttitel",
        "Auftakt.",
        "Erster Abschnitt",
        "Text eins.",
        "Zweiter Abschnitt",
        "Text zwei.",
        "Erstes Kapitel",
        "Verschachtelter Absatz.",
    ]


def test_parser_reads_epub2_ncx_when_epub3_navigation_is_unavailable() -> None:
    ncx = b"""<?xml version="1.0" encoding="utf-8"?>
    <ncx xmlns="http://www.daisy.org/z3986/2005/ncx/">
      <navMap>
        <navPoint><navLabel><text>Teil Eins</text></navLabel>
          <content src="Text/zwei.xhtml"/>
          <navPoint><navLabel><text>Kapitel Eins</text></navLabel>
            <content src="Text/zwei.xhtml#first"/>
          </navPoint>
        </navPoint>
      </navMap>
    </ncx>"""
    with ZipFile(BytesIO(build_epub())) as archive:
        package = archive.read("EPUB/content.opf").replace(b' properties="nav"', b"")
    content = build_navigation_epub(ncx=ncx)
    content = rewrite_epub(content, {"EPUB/content.opf": package})

    parsed = parse_epub(content)

    assert [
        (chapter.title, chapter.start_position, chapter.end_position) for chapter in parsed.chapters
    ] == [
        ("Teil Eins", 0, 1),
        ("Kapitel Eins", 2, 5),
        ("Erstes Kapitel", 6, 7),
    ]


def test_parser_falls_back_to_spine_when_navigation_target_is_unresolvable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    navigation = b"""<?xml version="1.0" encoding="utf-8"?>
    <html xmlns="http://www.w3.org/1999/xhtml"
          xmlns:epub="http://www.idpf.org/2007/ops">
      <body><nav epub:type="toc"><ol>
        <li><a href="Text/zwei.xhtml#missing">Nicht aufloesbar</a></li>
      </ol></nav></body>
    </html>"""

    messages = []
    monkeypatch.setattr(
        "app.epub_parser.logger.info",
        lambda message, *args: messages.append(message % args),
    )
    parsed = parse_epub(build_navigation_epub(navigation=navigation))

    assert [chapter.title for chapter in parsed.chapters] == [
        "Dokumenttitel",
        "Erstes Kapitel",
    ]
    assert any("unresolvable_fragment" in message for message in messages)


def test_parser_falls_back_to_spine_when_navigation_fragment_is_ambiguous(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    navigation = b"""<html xmlns:epub="http://www.idpf.org/2007/ops">
      <body><nav epub:type="toc"><ol>
        <li><a href="Text/zwei.xhtml#first">Abschnitt</a></li>
      </ol></nav></body>
    </html>"""
    content = build_navigation_epub(navigation=navigation)
    with ZipFile(BytesIO(content)) as archive:
        chapter = archive.read("EPUB/Text/zwei.xhtml").replace(
            b'id="second"',
            b'id="first"',
        )
    content = rewrite_epub(content, {"EPUB/Text/zwei.xhtml": chapter})

    messages = []
    monkeypatch.setattr(
        "app.epub_parser.logger.info",
        lambda message, *args: messages.append(message % args),
    )
    parsed = parse_epub(content)

    assert [chapter.title for chapter in parsed.chapters] == [
        "Dokumenttitel",
        "Erstes Kapitel",
    ]
    assert any("ambiguous_fragment" in message for message in messages)


def test_parser_names_documents_without_heading_after_the_navigation() -> None:
    navigation = b"""<?xml version="1.0"?>
    <html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
      <body><nav epub:type="toc"><ol>
        <li><a href="Text/leer.xhtml">Umschlag</a></li>
        <li><a href="Text/zwei.xhtml#part">1.1 Abschnitt</a></li>
        <li><a href="Text/zwei.xhtml">1. Kapitel v2.0</a></li>
        <li><a href="Text/eins.xhtml">Anderer Name</a></li>
      </ol></nav></body>
    </html>"""
    content = rewrite_epub(
        build_navigation_epub(navigation=navigation),
        {"EPUB/Text/zwei.xhtml": b"<html><body><p id='part'>Text.</p></body></html>"},
    )

    chapters = parse_epub(content).chapters

    assert [chapter.title for chapter in chapters] == ["1. Kapitel v2.0", "Erstes Kapitel"]


def test_parser_falls_back_to_spine_when_ncx_is_malformed() -> None:
    with ZipFile(BytesIO(build_epub())) as archive:
        package = archive.read("EPUB/content.opf").replace(b' properties="nav"', b"")
    content = build_navigation_epub(ncx=b"<ncx")
    content = rewrite_epub(content, {"EPUB/content.opf": package})

    parsed = parse_epub(content)

    assert [chapter.title for chapter in parsed.chapters] == [
        "Dokumenttitel",
        "Erstes Kapitel",
    ]


def test_parser_extracts_direct_text_and_breaks_in_reading_order() -> None:
    book = epub.EpubBook()
    book.set_identifier("line-break-book")
    book.set_title("Test")
    book.set_language("de")
    chapter = epub.EpubHtml(
        uid="chapter",
        file_name="chapter.xhtml",
        content=(
            "<html><body><h1>Überschrift</h1>"
            "Erster <i>formatierter</i> Satz.<br/><br/>"
            "Zweiter Satz.<br/>Dritter Satz."
            "<div>Vierter Satz.<br/>Fünfter Satz.</div>"
            "<p>Ein normaler Absatz.</p></body></html>"
        ),
    )
    book.add_item(chapter)
    book.spine = ["chapter"]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    output = BytesIO()
    epub.write_epub(output, book)

    parsed = parse_epub(output.getvalue())

    assert parsed.chapters[0].paragraphs == (
        "Überschrift",
        "Erster formatierter Satz.",
        "Zweiter Satz.",
        "Dritter Satz.",
        "Vierter Satz.",
        "Fünfter Satz.",
        "Ein normaler Absatz.",
    )
    assert (parsed.chapters[0].start_position, parsed.chapters[0].end_position) == (0, 6)


def parse_body(body: str) -> ParsedChapter:
    document = f'<html xmlns="http://www.w3.org/1999/xhtml"><body>{body}</body></html>'
    content = rewrite_epub(build_epub(), {"EPUB/Text/zwei.xhtml": document.encode()})
    return parse_epub(content).chapters[0]


def test_parser_keeps_line_breaks_and_indentation_of_a_code_listing() -> None:
    listing = "def greet(name):\n    if name:\n\n        print(name)\n\treturn None"

    chapter = parse_body(f"<p>Vorher.</p><pre>\n\n{listing}\n  \n</pre><p>Nach   her.</p>")

    assert chapter.paragraphs == ("Vorher.", listing, "Nach her.")
    assert (chapter.start_position, chapter.end_position) == (0, 2)
    assert chapter.rich_text == (None, [{"text": listing, "code": True}], None)


def test_parser_keeps_the_indentation_of_the_first_listing_line() -> None:
    chapter = parse_body("<pre>  \n    indented()\nouter()</pre>")

    assert chapter.paragraphs == ("    indented()\nouter()",)


def test_parser_keeps_inline_formatting_inside_a_code_listing() -> None:
    chapter = parse_body(
        "<pre><code>\n<b>for</b> x in y:<br/>    <i>use</i>(x)  <span>\n</span></code></pre>"
    )

    assert chapter.paragraphs == ("for x in y:\n    use(x)",)
    assert chapter.rich_text == (
        [
            {"text": "for", "bold": True, "code": True},
            {"text": " x in y:\n    ", "code": True},
            {"text": "use", "italic": True, "code": True},
            {"text": "(x)", "code": True},
        ],
    )


def test_parser_normalizes_windows_line_breaks_in_a_code_listing() -> None:
    chapter = parse_body("<pre>a:&#13;\n    b</pre>")

    assert chapter.paragraphs == ("a:\n    b",)


def test_parser_skips_a_code_listing_without_text() -> None:
    assert parse_body("<p>Text.</p><pre> \n  </pre>").paragraphs == ("Text.",)


@pytest.mark.parametrize("wrapper", ["<ol><li>{}</li></ol>", "<blockquote>{}</blockquote>"])
def test_parser_keeps_a_code_listing_nested_in_another_block(wrapper: str) -> None:
    nested = '<p>Schritt <b>eins</b>:</p><pre id="code">if a:\n    b()</pre><p>Fertig.</p>'

    chapter = parse_body(wrapper.format(nested))

    assert chapter.paragraphs == ("Schritt eins:", "if a:\n    b()", "Fertig.")
    assert chapter.rich_text is not None
    assert chapter.rich_text[0] == [
        {"text": "Schritt "},
        {"text": "eins", "bold": True},
        {"text": ":"},
    ]


def test_parser_keeps_formatted_text_around_a_nested_code_listing() -> None:
    chapter = parse_body(
        "<ol><li>Nutze <code>print</code>:<pre>a:\n    b</pre>und <b>f</b>oo.<br/>Ende.</li></ol>"
    )

    assert chapter.paragraphs == ("Nutze print:", "a:\n    b", "und foo. Ende.")
    assert chapter.rich_text == (
        [{"text": "Nutze "}, {"text": "print", "code": True}, {"text": ":"}],
        [{"text": "a:\n    b", "code": True}],
        [{"text": "und "}, {"text": "f", "bold": True}, {"text": "oo. Ende."}],
    )


def parse_styled_body(css: str, body: str) -> ParsedChapter:
    book = epub.EpubBook()
    book.set_identifier("styled-book")
    book.set_title("Buch")
    book.add_item(
        epub.EpubItem("css", "Styles/main.css", media_type="text/css", content=css.encode())
    )
    chapter = epub.EpubHtml(uid="one", file_name="Text/eins.xhtml", content="<p>x</p>")
    book.add_item(chapter)
    book.spine = ["one"]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    output = BytesIO()
    epub.write_epub(output, book)
    document = (
        '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Buch</title>'
        '<link rel="stylesheet" type="text/css" href="../Styles/main.css"/></head>'
        f"<body>{body}</body></html>"
    )
    return parse_epub(
        rewrite_epub(output.getvalue(), {"EPUB/Text/eins.xhtml": document.encode()})
    ).chapters[0]


INLINE_CODE = [{"text": "Nutze "}, {"text": "print()", "code": True}, {"text": "."}]


@pytest.mark.parametrize(
    ("css", "body"),
    [
        (
            ".c1 { font-family: 'Courier New', serif }",
            '<p>Nutze <span class="c1">print()</span>.</p>',
        ),
        ("p .c1 { font: 0.9em monospace }", '<p>Nutze <span class="c1">print()</span>.</p>'),
        (
            "/* x */ @import 'a.css'; @media all { .a, .c1 { font-family: UbuntuMono } }",
            '<p>Nutze <span class="c1">print()</span>.</p>',
        ),
        ("", '<p>Nutze <span style="font-family: Consolas">print()</span>.</p>'),
        ("", '<p>Nutze <span class="inline-code">print()</span>.</p>'),
        ("", "<p>Nutze <kbd>print()</kbd>.</p>"),
        ("", "<div>Nutze <code>print()</code>.</div>"),
    ],
)
def test_parser_marks_code_in_a_sentence(css: str, body: str) -> None:
    chapter = parse_styled_body(css, body)

    assert chapter.paragraphs == ("Nutze print().",)
    assert chapter.rich_text == (INLINE_CODE,)


@pytest.mark.parametrize(
    ("css", "body"),
    [
        (
            ".c { font-family: Courier }",
            '<p class="c">if a:<br/>\n&#160;&#160;<b>b</b>()<br/>\nc()</p>',
        ),
        (
            ".c { font-family: Courier }",
            '<p><span class="c">if a:<br/>&#160;&#160;<b>b</b>()</span><br/>'
            '<span class="c">c()</span></p>',
        ),
        (
            ".c { font-family: Courier; white-space: pre-wrap }",
            '<div class="c">if a:\n  <b>b</b>()\nc()\n</div>',
        ),
    ],
)
def test_parser_keeps_the_layout_of_a_styled_listing(css: str, body: str) -> None:
    chapter = parse_styled_body(css, f"<p>Vorher.</p>{body}<p>Nachher.</p>")

    assert chapter.paragraphs == ("Vorher.", "if a:\n  b()\nc()", "Nachher.")
    assert chapter.rich_text is not None
    assert chapter.rich_text[1] == [
        {"text": "if a:\n  ", "code": True},
        {"text": "b", "bold": True, "code": True},
        {"text": "()\nc()", "code": True},
    ]


LINE_CSS = """
p { margin: 0 }
.l0, .l1, .l2, .star, .gap { font-family: Courier; margin: 0 0 0 4.7% }
.l1 { text-indent: 4.4% }
.l2 { margin: 0 0 0 18%; text-indent: -4.5% }
.star { text-indent: 0.8% }
.gap { margin-top: 1.3em }
"""


def test_parser_joins_code_lines_set_as_paragraphs_into_one_listing() -> None:
    chapter = parse_styled_body(
        LINE_CSS,
        "<p>Vorher.</p>"
        '<p class="l0">/**</p>\n<p class="star">* Doku.</p>\n<p class="star">*/</p>'
        '<p class="l0">if a:</p><p class="l1">if <i>b</i>:</p>'
        '<p class="l2" id="line">c()</p><p class="gap">d()</p>'
        '<p class="l0">&#160;</p><p class="l0">&#160;&#160;e()</p>'
        "<p>Nachher.</p>",
    )

    listing = "/**\n * Doku.\n */\nif a:\n    if b:\n        c()\n\nd()\n\n  e()"
    assert chapter.paragraphs == ("Vorher.", listing, "Nachher.")
    assert chapter.rich_text is not None
    assert chapter.rich_text[1] == [
        {"text": listing[: listing.index("b:")], "code": True},
        {"text": "b", "italic": True, "code": True},
        {"text": listing[listing.index("b:") + 1 :], "code": True},
    ]


def test_parser_keeps_a_single_code_line_and_long_typewriter_text_as_paragraphs() -> None:
    letter = "Lieber Leser, " * 12
    chapter = parse_styled_body(
        LINE_CSS,
        f'<p class="l1">a()</p><p>Text.</p><p class="l0">{letter}</p><p class="l0">Gruß</p>',
    )

    assert chapter.paragraphs == ("a()", "Text.", letter.strip(), "Gruß")


@pytest.mark.parametrize(
    "css",
    [
        "body { font-family: Courier }",
        "p { font-family: Courier }",
        ".x { font-family: 'Monotype Corsiva' }",
        ".x { font-family: Courier } p.x { font-family: Georgia }",
        ".x::first-letter { font-family: Courier }",
    ],
)
def test_parser_does_not_take_the_book_font_for_code(css: str) -> None:
    document = parse_styled_body(css, '<p class="x">Text<br/>weiter.</p>')

    assert document.rich_text == (None,)
    assert document.paragraphs == ("Text weiter.",)


def test_parser_keeps_table_cells_apart_next_to_formatted_text() -> None:
    chapter = parse_body("<table><tr><td><b>Eins</b></td><td>Zwei</td></tr></table>")

    assert chapter.paragraphs == ("Eins Zwei",)


RISK_TABLE = """<p>Davor.</p><table id="t"><caption>Tabelle 1</caption>
<thead><tr><th>Alter</th><th>Betrag</th></tr></thead>
<tbody><tr><td><p>50 <b>Jahre</b></p></td><td><p>1 Mio.</p><p>Euro</p></td></tr>
<tr><td>60</td><td></td></tr></tbody></table><p>Danach.</p>"""


def test_parser_keeps_a_table_as_one_paragraph_with_rows() -> None:
    chapter = parse_body(RISK_TABLE)

    assert chapter.paragraphs == (
        "Davor.",
        "Tabelle 1",
        "Alter | Betrag\n50 Jahre | 1 Mio. Euro\n60 | ",
        "Danach.",
    )
    assert chapter.rich_text[2] == [
        {"text": "Alter", "row": 0, "column": 0, "header": True},
        {"text": "Betrag", "row": 0, "column": 1, "header": True},
        {"text": "50 ", "row": 1, "column": 0},
        {"text": "Jahre", "bold": True, "row": 1, "column": 0},
        {"text": "1 Mio. Euro", "row": 1, "column": 1},
        {"text": "60", "row": 2, "column": 0},
        {"text": "", "row": 2, "column": 1},
    ]


def test_parser_keeps_the_spans_of_table_cells() -> None:
    chapter = parse_body(
        "<table><tr><td colspan='2'>A</td><td rowspan='x'>B</td></tr>"
        "<tr><td>C</td><td>D</td></tr></table>"
    )

    assert chapter.rich_text[0][:2] == [
        {"text": "A", "row": 0, "column": 0, "colspan": 2},
        {"text": "B", "row": 0, "column": 1},
    ]


def test_table_text_repeats_a_cell_for_every_column_and_row_it_spans() -> None:
    chapter = parse_body(
        "<table><tr><td colspan='3'>Titel</td></tr>"
        "<tr><td rowspan='2'>Alter</td><td colspan='2'>Betrag</td></tr>"
        "<tr><td>brutto</td><td>netto</td></tr>"
        "<tr><td>50</td><td>2</td><td>1</td></tr></table>"
    )

    assert chapter.paragraphs == (
        "Titel\nAlter | Betrag | Betrag\nAlter | brutto | netto\n50 | 2 | 1",
    )


def test_parser_splits_a_long_table_and_repeats_its_header() -> None:
    row = f"<tr><td>{'x' * 2_500}</td><td>1</td></tr>"
    chapter = parse_body(f"<table><tr><th>Name</th><th>Wert</th></tr>{row * 5}</table>")

    assert [text.count("\n") for text in chapter.paragraphs] == [2, 2, 1]
    assert all(text.startswith("Name | Wert\n") for text in chapter.paragraphs)


@pytest.mark.parametrize(
    ("body", "paragraphs"),
    [
        (
            "<table><tr><td><p>Links.</p></td><td><p>Rechts.</p></td></tr></table>",
            ("Links.", "Rechts."),
        ),
        (
            "<table><tr><td><p>Eins.</p></td></tr><tr><td><p>Zwei.</p></td></tr></table>",
            ("Eins.", "Zwei."),
        ),
        (
            "<table><tr><td>1</td><td><pre>a()</pre></td></tr>"
            "<tr><td>2</td><td><pre>b()</pre></td></tr></table>",
            ("1", "a()", "2", "b()"),
        ),
    ],
)
def test_parser_reads_a_layout_table_as_text(body: str, paragraphs: tuple[str, ...]) -> None:
    assert parse_body(body).paragraphs == paragraphs


def test_parser_rejects_non_epub_and_empty_input() -> None:
    with pytest.raises(EpubParsingError, match="leer"):
        parse_epub(b"")

    with pytest.raises(EpubParsingError, match="kein gültiges, lesbares EPUB"):
        parse_epub(b"not a zip file")


def test_parser_enforces_upload_and_expanded_size_limits() -> None:
    content = build_epub()
    with pytest.raises(EpubParsingError, match="Upload-Größe"):
        parse_epub(content, max_upload_bytes=10)

    with pytest.raises(EpubParsingError, match="entpackte"):
        parse_epub(content, max_uncompressed_bytes=10)

    with pytest.raises(EpubParsingError, match="Archiveinträge"):
        parse_epub(content, max_archive_entries=1)


def test_parser_rejects_drm_encrypted_content() -> None:
    with pytest.raises(EpubParsingError, match="DRM-geschützt"):
        parse_epub(add_encryption_metadata(build_epub()))
