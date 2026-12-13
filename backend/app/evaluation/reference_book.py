"""The synthetic reference book, as data and as an EPUB to upload like any other book."""

import json
from importlib import resources
from io import BytesIO

from ebooklib import epub
from pydantic import BaseModel, ConfigDict, Field


class ReferenceChapter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    paragraphs: list[str] = Field(min_length=1)


class ReferenceBook(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identifier: str = Field(min_length=1)
    title: str = Field(min_length=1)
    author: str = Field(min_length=1)
    language: str = Field(min_length=2)
    chapters: list[ReferenceChapter] = Field(min_length=1)


def load_reference_book() -> ReferenceBook:
    content = resources.files(__package__).joinpath("reference_book.json").read_text("utf-8")
    return ReferenceBook.model_validate(json.loads(content))


def reference_targets_json() -> str:
    return resources.files(__package__).joinpath("reference_targets.json").read_text("utf-8")


def build_reference_epub(book: ReferenceBook | None = None) -> bytes:
    """One document per chapter, each starting with its title as a heading."""
    book = book or load_reference_book()
    document = epub.EpubBook()
    document.set_identifier(book.identifier)
    document.set_title(book.title)
    document.set_language(book.language)
    document.add_author(book.author)
    chapters = []
    for index, chapter in enumerate(book.chapters, start=1):
        body = "".join(f"<p>{_escaped(text)}</p>" for text in chapter.paragraphs)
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


def _escaped(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
