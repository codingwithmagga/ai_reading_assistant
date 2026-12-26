"""Mark code that an EPUB shows only through its stylesheets.

Many publishers set code as `<span class="x">` or `<p class="y">` with a monospace
font instead of `code` and `pre`. This rewrites such markup to `code` and `pre`
before the text is extracted, so the extraction needs to know only those tags.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, fields, replace

from bs4 import BeautifulSoup, NavigableString, Tag
from bs4.element import PageElement, PreformattedString
from soupsieve import SelectorSyntaxError

CODE_TAGS = frozenset({"code", "tt", "kbd", "samp"})

_LISTING_BLOCKS = ["p", "div", "li", "blockquote"]
_BLOCKS = [*_LISTING_BLOCKS, "pre", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol"]
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_CSS_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_MONOSPACE_FONT = re.compile(
    r"mono(?!type)|courier|consolas|menlo|monaco|typewriter|inconsolata|lucida ?console|code"
)
_CODE_CLASS = re.compile(
    r"(?:inline|source)?[-_]?code[-_]?(?:block|line|listing|inline)?|program[-_]?listing",
    re.IGNORECASE,
)
_SOURCE_WHITESPACE = re.compile(r"[ \t\r\n]+")
_INLINE_STYLE_SPECIFICITY = (1, 0, 0, 0)
_LENGTH = re.compile(r"(-?\d*\.?\d+)(em|rem|%|px|pt)?")
# Only the ratio between indents matters, so rough values are enough; "%" assumes a
# line of 40em.
_EM_PER_UNIT = {"em": 1.0, "rem": 1.0, "%": 0.4, "px": 1 / 16, "pt": 1 / 12, None: 0.0}
_SPACES_PER_INDENT = 4
_MIN_INDENT_EM = 0.9
_DEFAULT_INDENT_EM = 2.0
_MIN_BLANK_LINE_EM = 0.5
# Longer lines are typewriter prose, such as a letter in a novel, which must wrap.
_MAX_LISTING_LINE_LENGTH = 120


@dataclass(frozen=True)
class _CodeStyle:
    """The properties that matter, lengths in em; None where a rule does not set them."""

    monospace: bool | None = None
    keeps_layout: bool | None = None
    text_indent: float | None = None
    margin_left: float | None = None
    margin_top: float | None = None

    def overridden_by(self, other: "_CodeStyle") -> "_CodeStyle":
        changes = {
            field.name: value
            for field in fields(other)
            if (value := getattr(other, field.name)) is not None
        }
        return replace(self, **changes)

    def inherited(self) -> "_CodeStyle":
        return replace(self, margin_left=None, margin_top=None)


@dataclass(frozen=True)
class CssRule:
    selector: str
    specificity: tuple[int, int, int, int]
    style: _CodeStyle


def parse_code_rules(css: str) -> tuple[CssRule, ...]:
    """Return the rules of a stylesheet that set a font, white space, or an indent."""
    rules = []
    for selectors, declarations in _CSS_RULE.findall(_CSS_COMMENT.sub("", css)):
        style = _code_style(declarations)
        if style == _CodeStyle():
            continue
        # Statements such as @import or @charset can stand before the selector.
        for selector in selectors.rsplit(";", 1)[-1].split(","):
            selector = selector.strip()
            if not selector or selector.startswith("@"):
                continue
            if style.monospace and not re.search(r"[.#\[]", selector):
                # A monospace font for all paragraphs is the look of the book, not code.
                continue
            rules.append(CssRule(selector, _specificity(selector), style))
    return tuple(rules)


def mark_styled_code(soup: BeautifulSoup, rules: Iterable[CssRule]) -> None:
    """Rewrite text shown as code to `code`, and listings with line breaks to `pre`."""
    body = soup.body or soup
    styles = _computed_styles(soup, body, rules)

    for string in list(body.find_all(string=True)):
        if isinstance(string, PreformattedString) or string.parent is None:
            continue
        if string.find_parent([*CODE_TAGS, "pre", "script", "style"]) is None and (
            styles[id(string.parent)].monospace
        ):
            string.wrap(soup.new_tag("code"))

    _join_code_lines(soup, body, styles)
    for block in body.find_all(_LISTING_BLOCKS):
        if not _is_code_block(block):
            continue
        if any(styles[id(parent)].keeps_layout for parent in _text_parents(block)):
            block.name = "pre"
        elif block.find("br") is not None:
            _apply_line_breaks(block)
            block.name = "pre"


def _is_code_block(block: Tag) -> bool:
    """Whether a block holds nothing but code and is not part of a listing already."""
    if block.find(_BLOCKS) is not None or block.find_parent("pre") is not None:
        return False
    strings = _visible_strings(block)
    return bool(strings) and all(
        string.find_parent(list(CODE_TAGS)) is not None for string in strings
    )


def _visible_strings(block: Tag) -> list[NavigableString]:
    return [string for string in block.find_all(string=True) if string.strip()]


def _text_parents(block: Tag) -> Iterable[Tag]:
    """Yield the block and its elements around text, without the added code tags."""
    yield block
    for string in _visible_strings(block):
        for parent in string.parents:
            if parent is block:
                break
            if parent.name not in CODE_TAGS:
                yield parent


def _join_code_lines(soup: BeautifulSoup, body: Tag, styles: dict[int, _CodeStyle]) -> None:
    """Turn neighboring code paragraphs, one per line of a listing, into one `pre`."""
    listings = []
    seen: set[int] = set()
    for block in body.find_all(["p", "div"]):
        if id(block) in seen or not _is_code_line(block, styles):
            continue
        lines = [block]
        # Empty paragraphs count only between code lines, not after the last one.
        blank_lines: list[Tag] = []
        for sibling in block.next_siblings:
            if _is_code_line(sibling, styles):
                lines.extend([*blank_lines, sibling])
                blank_lines = []
            elif isinstance(sibling, Tag) and _is_blank_paragraph(sibling):
                blank_lines.append(sibling)
            elif isinstance(sibling, Tag) or sibling.strip():
                break
        seen.update(id(line) for line in lines)
        if len(lines) > 1 and all(
            len(line.get_text().strip()) <= _MAX_LISTING_LINE_LENGTH for line in lines
        ):
            listings.append(lines)

    indent_em = _indent_width(listings, styles)
    for lines in listings:
        _join_lines(soup, lines, styles, indent_em)


def _is_code_line(node: PageElement, styles: dict[int, _CodeStyle]) -> bool:
    return (
        isinstance(node, Tag)
        and node.name in {"p", "div"}
        and node.find("img") is None
        and _is_code_block(node)
        and not any(styles[id(parent)].keeps_layout for parent in _text_parents(node))
    )


def _is_blank_paragraph(element: Tag) -> bool:
    return element.name == "p" and not element.get_text().strip() and element.find("img") is None


def _line_start(line: Tag, styles: dict[int, _CodeStyle]) -> float:
    style = styles[id(line)]
    return (style.margin_left or 0.0) + (style.text_indent or 0.0)


def _indent_width(listings: list[list[Tag]], styles: dict[int, _CodeStyle]) -> float:
    """Return the most common step between lines, taken as one level of indentation."""
    steps = Counter(
        round(abs(_line_start(line, styles) - _line_start(previous, styles)), 1)
        for lines in listings
        for previous, line in zip(lines, lines[1:], strict=False)
    )
    levels = {step: count for step, count in steps.items() if step >= _MIN_INDENT_EM}
    return max(levels, key=lambda step: levels[step], default=_DEFAULT_INDENT_EM)


def _join_lines(
    soup: BeautifulSoup, lines: list[Tag], styles: dict[int, _CodeStyle], indent_em: float
) -> None:
    left_edge = min(_line_start(line, styles) for line in lines if line.get_text().strip())
    usual_gap = min(styles[id(line)].margin_top or 0.0 for line in lines[1:])
    listing = soup.new_tag("pre")
    lines[0].insert_before(listing)
    for index, line in enumerate(lines):
        style = styles[id(line)]
        if index:
            has_gap = (style.margin_top or 0.0) - usual_gap >= _MIN_BLANK_LINE_EM
            listing.append("\n\n" if has_gap else "\n")
        if line.get_text().strip():
            indent = (_line_start(line, styles) - left_edge) / indent_em
            listing.append(" " * round(indent * _SPACES_PER_INDENT))
            _apply_line_breaks(line)
        else:
            for string in list(line.find_all(string=True)):
                string.extract()
        # The element stays inside the listing, so links to its id still work.
        line.name = "span"
        listing.append(line.extract())


def _apply_line_breaks(block: Tag) -> None:
    """Keep only the line breaks and indentation that a browser would show."""
    for string in list(block.find_all(string=True)):
        if isinstance(string, PreformattedString):
            continue
        text = _SOURCE_WHITESPACE.sub(" ", string)
        if _starts_line(string, block):
            text = text.removeprefix(" ")
        string.replace_with(NavigableString(text.replace("\xa0", " ")))


def _starts_line(string: NavigableString, block: Tag) -> bool:
    previous = string.previous_element
    while isinstance(previous, Tag) and previous.name != "br" and previous is not block:
        previous = previous.previous_element
    return isinstance(previous, Tag)


def _computed_styles(
    soup: BeautifulSoup, body: Tag, rules: Iterable[CssRule]
) -> dict[int, _CodeStyle]:
    """Return the style of every element in the body, by object id."""
    declared: dict[int, list[tuple[tuple[int, int, int, int], _CodeStyle]]] = {}
    for rule in rules:
        try:
            elements = soup.select(rule.selector)
        except (SelectorSyntaxError, NotImplementedError):
            # For example ::first-letter, which never styles a whole element.
            continue
        for element in elements:
            declared.setdefault(id(element), []).append((rule.specificity, rule.style))

    # The body's own font is the look of the book, so nothing is inherited from it.
    computed = {id(body): _CodeStyle(monospace=False, keeps_layout=False)}
    for element in body.find_all(True):
        computed_style = computed[id(element.parent)].inherited()
        if any(_CODE_CLASS.fullmatch(name) for name in element.get_attribute_list("class") if name):
            computed_style = replace(computed_style, monospace=True)
        own = declared.get(id(element), [])
        inline_style = element.get("style")
        if isinstance(inline_style, str):
            own = [*own, (_INLINE_STYLE_SPECIFICITY, _code_style(inline_style))]
        for _, style in sorted(own, key=lambda item: item[0]):
            computed_style = computed_style.overridden_by(style)
        computed[id(element)] = computed_style
    return computed


def _code_style(declarations: str) -> _CodeStyle:
    style = _CodeStyle()
    for declaration in declarations.split(";"):
        name, _, value = declaration.partition(":")
        name = name.strip().lower()
        value = value.replace("!important", "").strip().lower()
        if not value or value == "inherit":
            continue
        if name in {"font", "font-family"}:
            families = value.split(",")
            monospace = _MONOSPACE_FONT.search(families[0]) is not None or any(
                family.strip() == "monospace" for family in families
            )
            style = replace(style, monospace=monospace)
        elif name == "white-space":
            style = replace(style, keeps_layout=value in {"pre", "pre-wrap", "break-spaces"})
        elif name == "text-indent":
            style = replace(style, text_indent=_length_in_em(value))
        elif name == "margin-left":
            style = replace(style, margin_left=_length_in_em(value))
        elif name == "margin-top":
            style = replace(style, margin_top=_length_in_em(value))
        elif name == "margin":
            sides = [_length_in_em(side) for side in value.split()]
            # One to four values: top, right, bottom, left; a missing left equals the right.
            left = sides[3] if len(sides) == 4 else sides[1] if len(sides) > 1 else sides[0]
            style = replace(style, margin_top=sides[0], margin_left=left)
    return style


def _length_in_em(value: str) -> float | None:
    length = _LENGTH.fullmatch(value)
    return float(length[1]) * _EM_PER_UNIT[length[2]] if length else None


def _specificity(selector: str) -> tuple[int, int, int, int]:
    return (
        0,
        selector.count("#"),
        len(re.findall(r"[.\[]|(?<!:):(?!:)", selector)),
        len(re.findall(r"(?:^|[\s>+~])[a-zA-Z]", selector)),
    )
