"""The synthetic reference books, as data and as EPUBs to upload like any other book."""

import json
from enum import StrEnum
from importlib import resources
from io import BytesIO

from ebooklib import epub
from pydantic import BaseModel, ConfigDict, Field


class ReferenceName(StrEnum):
    NOVEL = "novel"
    PROGRAMMING = "programming"
    FINANCE = "finance"
    PARENTING = "parenting"


_FILES = {
    ReferenceName.NOVEL: ("reference_book.json", "reference_targets.json"),
    ReferenceName.PROGRAMMING: ("programming_book.json", "programming_targets.json"),
    ReferenceName.FINANCE: ("finance_book.json", "finance_targets.json"),
    ReferenceName.PARENTING: ("parenting_book.json", "parenting_targets.json"),
}


class ReferenceListing(BaseModel):
    """A code listing, line by line; it becomes one `pre` paragraph."""

    model_config = ConfigDict(extra="forbid")

    listing: list[str] = Field(min_length=1)


class ReferenceChapter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    paragraphs: list[str | ReferenceListing] = Field(min_length=1)


class ReferenceBook(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identifier: str = Field(min_length=1)
    title: str = Field(min_length=1)
    author: str = Field(min_length=1)
    language: str = Field(min_length=2)
    chapters: list[ReferenceChapter] = Field(min_length=1)


def load_reference_book(name: ReferenceName = ReferenceName.NOVEL) -> ReferenceBook:
    book_file, _ = _FILES[name]
    return ReferenceBook.model_validate(json.loads(_read(book_file)))


def reference_targets_json(name: ReferenceName = ReferenceName.NOVEL) -> str:
    _, targets_file = _FILES[name]
    return _read(targets_file)


def _read(file_name: str) -> str:
    return resources.files(__package__).joinpath(file_name).read_text("utf-8")


def build_reference_epub(name: ReferenceName = ReferenceName.NOVEL) -> bytes:
    """One document per chapter, each starting with its title as a heading."""
    book = load_reference_book(name)
    document = epub.EpubBook()
    document.set_identifier(book.identifier)
    document.set_title(book.title)
    document.set_language(book.language)
    document.add_author(book.author)
    chapters = []
    for index, chapter in enumerate(book.chapters, start=1):
        body = "".join(_block(paragraph) for paragraph in chapter.paragraphs)
        item = epub.EpubHtml(
            uid=f"chapter-{index}",
            file_name=f"Text/kapitel-{index}.xhtml",
            title=chapter.title,
            lang=book.language,
            content=f"<html><body><h1>{_escaped(chapter.title)}</h1>{body}</body></html>",
        )
        document.add_item(item)
        chapters.append(item)
    document.toc = chapters
    document.spine = chapters
    document.add_item(epub.EpubNcx())
    document.add_item(epub.EpubNav())
    output = BytesIO()
    epub.write_epub(output, document)
    return output.getvalue()


def _block(paragraph: str | ReferenceListing) -> str:
    if isinstance(paragraph, ReferenceListing):
        return f"<pre>{_escaped("\n".join(paragraph.listing))}</pre>"
    return f"<p>{_escaped(paragraph)}</p>"


def _escaped(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
