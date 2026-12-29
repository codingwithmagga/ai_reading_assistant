import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.extraction_schemas import ChapterParagraph, KnownEntity
from app.output_language import DEFAULT_OUTPUT_LANGUAGE, language_name
from app.prompt_composition import fill_slots, read_sections, require_exact_slots
from app.schemas import BookKind, BookSubject

_PROMPTS_DIRECTORY = Path(__file__).parent / "prompts"
_SUBJECTS_DIRECTORY = _PROMPTS_DIRECTORY / "subjects"
_CORE_PATH = _PROMPTS_DIRECTORY / "extraction" / "core.txt"
_SECOND_PASS_PATH = _PROMPTS_DIRECTORY / "extraction" / "second_pass.txt"
_IMAGES_PATH = _PROMPTS_DIRECTORY / "extraction" / "images.txt"
_OUTPUT_LANGUAGE_PATH = _PROMPTS_DIRECTORY / "extraction" / "output_language.txt"


class UnsupportedBookKindError(Exception):
    """No extraction prompt exists for the book's kind or subject yet."""

    code = "book_kind_not_supported"

    def __init__(self, kind: BookKind | str, subject: BookSubject | str | None) -> None:
        super().__init__("Notizen für dieses Fachgebiet sind noch nicht verfügbar.")
        self.kind = str(kind)
        self.subject = None if subject is None else str(subject)


@dataclass(frozen=True)
class ExtractedFact:
    """A fact already stored for a block, shown to its second pass."""

    entity_name: str
    text: str


@dataclass(frozen=True)
class SecondPassContext:
    """What the first pass stored for a block, and which paragraphs it left without a fact."""

    already_extracted_facts: list[ExtractedFact]
    uncovered_references: frozenset[str]


@dataclass(frozen=True)
class ExtractionProfile:
    """What differs between the kinds of book in the extraction prompt.

    `section_name` names the file `prompts/extraction/<section_name>.txt` that fills the
    slots of the shared core and second-pass prompts; `output_shape` is the
    `required_output_shape` hint of the chapter input. `subjects` are the supported values of
    `Book.subject`; each has a section `prompts/subjects/<subject>.txt`, and `None` stands for
    a book without a subject.
    """

    section_name: str
    output_shape: Mapping[str, Any]
    subjects: frozenset[BookSubject | None]


_FICTION_PROFILE = ExtractionProfile(
    section_name="fiction",
    subjects=frozenset({None}),
    output_shape={
        "entities": [
            {
                "canonical_name": "string",
                "entity_type": "person|place|group|object|concept",
            }
        ],
        "aliases": [
            {
                "entity_name": "canonical name",
                "alias": "string",
                "reveals_name": "true only if alias is the revealed proper name",
            }
        ],
        "facts": [
            {
                "entity_name": "canonical name",
                "text": (
                    "self-contained, supported fact in one or two sentences, naming the "
                    "people involved and the cause, place, or outcome when stated"
                ),
                "source_excerpt": (
                    "verbatim excerpt of at most 200 characters; quotes from several "
                    "paragraphs joined by …"
                ),
                "kind": "description|relationship|event|motivation",
            }
        ],
        "relationships": [
            {
                "entity_a_name": "canonical name",
                "entity_b_name": "canonical name",
                "label": (
                    "lasting bond from entity_a to entity_b in at most three words, "
                    "such as uncle of, friend of, teacher of"
                ),
            }
        ],
        "block_summary": (
            "short narration of what happens in the supplied paragraphs, or null when "
            "they contain no story"
        ),
    },
)

_NONFICTION_PROFILE = ExtractionProfile(
    section_name="nonfiction",
    subjects=frozenset(
        {BookSubject.PROGRAMMING, BookSubject.FINANCE, BookSubject.PARENTING}
    ),
    output_shape={
        "entities": [
            {
                "canonical_name": "string",
                "entity_type": "person|place|group|term|tool|work",
            }
        ],
        "aliases": [
            {
                "entity_name": "canonical name",
                "alias": "string",
                "reveals_name": "true only if alias is the revealed proper name",
            }
        ],
        "facts": [
            {
                "entity_name": "canonical name",
                "text": (
                    "self-contained, supported fact in one or two sentences, naming the "
                    "condition, reason, or limit when stated; the author's opinions as the "
                    "author's"
                ),
                "source_excerpt": (
                    "verbatim excerpt of at most 200 characters; quotes from several "
                    "paragraphs joined by …"
                ),
                "kind": "description|relationship|event|definition|example|claim",
            }
        ],
        "relationships": [
            {
                "entity_a_name": "canonical name",
                "entity_b_name": "canonical name",
                "label": (
                    "lasting connection from entity_a to entity_b in at most three words, "
                    "such as part of, kind of, cause of, consequence of, alternative to"
                ),
            }
        ],
        "block_summary": (
            "short account of what the supplied paragraphs explain or argue, or null when "
            "they explain nothing"
        ),
    },
)

_PROFILES: Mapping[BookKind, ExtractionProfile] = {
    BookKind.FICTION: _FICTION_PROFILE,
    BookKind.NONFICTION: _NONFICTION_PROFILE,
}


_IMAGE_OUTPUT_SHAPE = {
    "image_ref": "image_ref of the supplied image that illustrates the fact, otherwise null"
}


def extraction_profile(
    kind: BookKind | str, subject: BookSubject | str | None
) -> ExtractionProfile:
    """The profile of a book; a subject whose section does not exist yet is refused."""
    try:
        profile = _PROFILES[BookKind(kind)]
        supported = (None if subject is None else BookSubject(subject)) in profile.subjects
    except (KeyError, ValueError) as error:
        raise UnsupportedBookKindError(kind, subject) from error
    if not supported:
        raise UnsupportedBookKindError(kind, subject)
    return profile


def require_extraction_supported(
    kind: BookKind | str, subject: BookSubject | str | None
) -> None:
    extraction_profile(kind, subject)


def extraction_system_prompt(
    kind: BookKind | str,
    subject: BookSubject | str | None,
    *,
    output_language: str = DEFAULT_OUTPUT_LANGUAGE,
    second_pass: bool = False,
    with_images: bool = False,
) -> str:
    """The system prompt of a book: the shared core with the kind's section in its slots.

    The section of the `subject` follows, then the rules for images. Only a block that has any
    gets them, so the prompt of every other block does not change. A second pass appends its
    own instruction, worded for the kind as well. The output language comes last: named only
    in passing, smaller models sometimes wrote English (#193).
    """
    profile = extraction_profile(kind, subject)
    sections = read_sections(_PROMPTS_DIRECTORY / "extraction" / f"{profile.section_name}.txt")
    core = _CORE_PATH.read_text(encoding="utf-8")
    second_pass_template = _SECOND_PASS_PATH.read_text(encoding="utf-8")
    require_exact_slots([core, second_pass_template], sections, section_name=profile.section_name)
    parts = [fill_slots(core, sections)]
    if subject is not None:
        subject_path = _SUBJECTS_DIRECTORY / f"{BookSubject(subject).value}.txt"
        parts.append(subject_path.read_text(encoding="utf-8").strip())
    if with_images:
        parts.append(_IMAGES_PATH.read_text(encoding="utf-8").strip())
    if second_pass:
        parts.append(fill_slots(second_pass_template, sections))
    parts.append(
        _OUTPUT_LANGUAGE_PATH.read_text(encoding="utf-8")
        .strip()
        .replace("{{output_language}}", language_name(output_language))
    )
    return "\n\n".join(parts)


def has_images(paragraphs: Sequence[ChapterParagraph]) -> bool:
    return any(paragraph.image_ref for paragraph in paragraphs)


def build_chapter_input(
    *,
    kind: BookKind | str,
    subject: BookSubject | str | None,
    chapter_title: str | None,
    paragraphs: list[ChapterParagraph],
    known_entities: list[KnownEntity],
    output_language: str = DEFAULT_OUTPUT_LANGUAGE,
    second_pass: SecondPassContext | None = None,
    preceding_paragraphs: Sequence[str] = (),
    author: str | None = None,
) -> str:
    """The user message of a block. `author` lets notes on non-fiction name one or several
    authors alike in every block; novels do not mention their author."""
    output_shape = extraction_profile(kind, subject).output_shape
    if has_images(paragraphs):
        output_shape = {
            **output_shape,
            "facts": [{**fact, **_IMAGE_OUTPUT_SHAPE} for fact in output_shape["facts"]],
        }
    payload: dict[str, Any] = {
        "task": (
            "Extract entities, aliases, facts, and supported relationships."
            if second_pass is None
            else "Add the important facts of the paragraphs marked without_fact."
        ),
        "output_language": language_name(output_language),
        **({"book_author": author} if author and kind == BookKind.NONFICTION else {}),
        "chapter_title": chapter_title,
        **({"preceding_paragraphs": list(preceding_paragraphs)} if preceding_paragraphs else {}),
        "paragraphs": [
            {
                "text": paragraph.text,
                **({"image_ref": paragraph.image_ref} if paragraph.image_ref else {}),
                **(
                    {"without_fact": True}
                    if second_pass is not None
                    and paragraph.reference in second_pass.uncovered_references
                    else {}
                ),
            }
            for paragraph in paragraphs
        ],
        "known_entities": [
            {
                "canonical_name": entity.canonical_name,
                "entity_type": entity.entity_type.value,
                "aliases": entity.aliases,
                **({"definitions": entity.definitions} if entity.definitions else {}),
            }
            for entity in known_entities
        ],
        "required_output_shape": output_shape,
    }
    if second_pass is not None:
        payload["already_extracted_facts"] = [
            {"entity_name": fact.entity_name, "text": fact.text}
            for fact in second_pass.already_extracted_facts
        ]
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
