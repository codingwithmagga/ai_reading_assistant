import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.extraction_schemas import ChapterParagraph, KnownEntity
from app.output_language import DEFAULT_OUTPUT_LANGUAGE, language_name
from app.schemas import BookKind, BookSubject

_PROMPTS_DIRECTORY = Path(__file__).parent / "prompts"
_CORE_PATH = _PROMPTS_DIRECTORY / "extraction" / "core.txt"
_SECOND_PASS_PATH = _PROMPTS_DIRECTORY / "extraction" / "second_pass.txt"
_OUTPUT_LANGUAGE_PATH = _PROMPTS_DIRECTORY / "extraction" / "output_language.txt"
_SLOT_PATTERN = re.compile(r"\{\{(\w+)\}\}")
_SECTION_HEADER_PATTERN = re.compile(r"^\[\[(\w+)\]\]\n", re.MULTILINE)


class UnsupportedBookKindError(Exception):
    """No extraction prompt exists for the book's kind yet."""

    code = "book_kind_not_supported"

    def __init__(self, kind: BookKind | str) -> None:
        super().__init__("Notizen für Sachbücher sind noch nicht verfügbar.")
        self.kind = str(kind)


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
    slots of the shared core prompt; `output_shape` is the `required_output_shape` hint
    of the chapter input.
    """

    section_name: str
    output_shape: Mapping[str, Any]


_FICTION_PROFILE = ExtractionProfile(
    section_name="fiction",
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

# A kind without a profile has no extraction prompt yet; adding one makes it extractable.
_PROFILES: Mapping[BookKind, ExtractionProfile] = {BookKind.FICTION: _FICTION_PROFILE}


def extraction_profile(kind: BookKind | str) -> ExtractionProfile:
    try:
        return _PROFILES[BookKind(kind)]
    except (KeyError, ValueError) as error:
        raise UnsupportedBookKindError(kind) from error


def require_extraction_supported(kind: BookKind | str) -> None:
    extraction_profile(kind)


def extraction_system_prompt(
    kind: BookKind | str,
    subject: BookSubject | str | None,
    *,
    output_language: str = DEFAULT_OUTPUT_LANGUAGE,
    second_pass: bool = False,
) -> str:
    """The system prompt of a book: the shared core with the kind's section in its slots.

    The `subject` is part of the signature so that callers already pass it; no kind with a
    subject section is supported yet. A second pass appends its own instruction. The output
    language comes last: named only in passing, smaller models sometimes wrote English (#193).
    """
    profile = extraction_profile(kind)
    sections = _read_sections(
        _PROMPTS_DIRECTORY / "extraction" / f"{profile.section_name}.txt"
    )
    core = _CORE_PATH.read_text(encoding="utf-8")
    slots = set(_SLOT_PATTERN.findall(core))
    if slots != set(sections):
        raise ValueError(
            f"Prompt section {profile.section_name!r} does not fill the slots of the core "
            "prompt exactly."
        )
    prompt = _SLOT_PATTERN.sub(lambda match: sections[match.group(1)], core).strip()
    parts = [prompt]
    if second_pass:
        parts.append(_SECOND_PASS_PATH.read_text(encoding="utf-8").strip())
    parts.append(
        _OUTPUT_LANGUAGE_PATH.read_text(encoding="utf-8")
        .strip()
        .replace("{{output_language}}", language_name(output_language))
    )
    return "\n\n".join(parts)


def _read_sections(path: Path) -> dict[str, str]:
    parts = _SECTION_HEADER_PATTERN.split(path.read_text(encoding="utf-8"))
    # split yields the text before the first header, then name and text alternating.
    return {name: text.strip() for name, text in zip(parts[1::2], parts[2::2], strict=True)}


def build_chapter_input(
    *,
    kind: BookKind | str,
    chapter_title: str | None,
    paragraphs: list[ChapterParagraph],
    known_entities: list[KnownEntity],
    output_language: str = DEFAULT_OUTPUT_LANGUAGE,
    second_pass: SecondPassContext | None = None,
) -> str:
    payload: dict[str, Any] = {
        "task": (
            "Extract entities, aliases, facts, and supported relationships."
            if second_pass is None
            else "Add the important facts of the paragraphs marked without_fact."
        ),
        "output_language": language_name(output_language),
        "chapter_title": chapter_title,
        "paragraphs": [
            {"text": paragraph.text, "without_fact": True}
            if second_pass is not None
            and paragraph.reference in second_pass.uncovered_references
            else {"text": paragraph.text}
            for paragraph in paragraphs
        ],
        "known_entities": [
            {
                "canonical_name": entity.canonical_name,
                "entity_type": entity.entity_type.value,
                "aliases": entity.aliases,
            }
            for entity in known_entities
        ],
        "required_output_shape": extraction_profile(kind).output_shape,
    }
    if second_pass is not None:
        payload["already_extracted_facts"] = [
            {"entity_name": fact.entity_name, "text": fact.text}
            for fact in second_pass.already_extracted_facts
        ]
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
