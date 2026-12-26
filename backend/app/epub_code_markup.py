"""Mark code that an EPUB shows only through its stylesheets.

Many publishers set code as `<span class="x">` or `<p class="y">` with a monospace
font instead of `code` and `pre`. This rewrites such markup to `code` and `pre`
before the text is extracted, so the extraction needs to know only those tags.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from bs4 import BeautifulSoup, NavigableString, Tag
from bs4.element import PreformattedString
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


@dataclass(frozen=True)
class _CodeStyle:
    """The two properties that matter; None where a rule does not set them."""

    monospace: bool | None = None
    keeps_layout: bool | None = None


@dataclass(frozen=True)
class CssRule:
    selector: str
    specificity: tuple[int, int, int, int]
    style: _CodeStyle


def parse_code_rules(css: str) -> tuple[CssRule, ...]:
    """Return the rules of a stylesheet that set a font or the white space."""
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

    for block in body.find_all(_LISTING_BLOCKS):
        if block.find(_BLOCKS) is not None or block.find_parent("pre") is not None:
            continue
        strings = [string for string in block.find_all(string=True) if string.strip()]
        if not strings or any(string.find_parent(list(CODE_TAGS)) is None for string in strings):
            continue
        keeps_layout = any(
            styles[id(parent)].keeps_layout
            for string in strings
            for parent in string.parents
            if id(parent) in styles and (parent is block or block in parent.parents)
        )
        if keeps_layout:
            block.name = "pre"
        elif block.find("br") is not None:
            _apply_line_breaks(block)
            block.name = "pre"


def _apply_line_breaks(block: Tag) -> None:
    """Keep only the line breaks and indentation that a browser would show."""
    for string in list(block.find_all(string=True)):
        if isinstance(string, PreformattedString):
            continue
        text = _SOURCE_WHITESPACE.sub(" ", string)
        if _starts_line(string):
            text = text.removeprefix(" ")
        string.replace_with(NavigableString(text.replace("\xa0", " ")))


def _starts_line(string: NavigableString) -> bool:
    previous = string.previous_element
    while isinstance(previous, Tag) and previous.name != "br":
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
    computed = {id(body): _CodeStyle(False, False)}
    for element in body.find_all(True):
        parent_style = computed[id(element.parent)]
        monospace, keeps_layout = parent_style.monospace, parent_style.keeps_layout
        if any(_CODE_CLASS.fullmatch(name) for name in element.get_attribute_list("class") if name):
            monospace = True
        own = declared.get(id(element), [])
        inline_style = element.get("style")
        if isinstance(inline_style, str):
            own = [*own, (_INLINE_STYLE_SPECIFICITY, _code_style(inline_style))]
        for _, style in sorted(own, key=lambda item: item[0]):
            monospace = monospace if style.monospace is None else style.monospace
            keeps_layout = keeps_layout if style.keeps_layout is None else style.keeps_layout
        computed[id(element)] = _CodeStyle(monospace, keeps_layout)
    return computed


def _code_style(declarations: str) -> _CodeStyle:
    monospace = keeps_layout = None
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
        elif name == "white-space":
            keeps_layout = value in {"pre", "pre-wrap", "break-spaces"}
    return _CodeStyle(monospace, keeps_layout)


def _specificity(selector: str) -> tuple[int, int, int, int]:
    return (
        0,
        selector.count("#"),
        len(re.findall(r"[.\[]|(?<!:):(?!:)", selector)),
        len(re.findall(r"(?:^|[\s>+~])[a-zA-Z]", selector)),
    )
