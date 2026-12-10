import json
from pathlib import Path

from app.extraction_schemas import ChapterParagraph, KnownEntity

_SYSTEM_PROMPT_PATH = Path(__file__).parent / "prompts" / "extraction_system.txt"
DEFAULT_OUTPUT_LANGUAGE = "de"


def load_extraction_system_prompt() -> str:
    return _SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").strip()


def build_chapter_input(
    *,
    chapter_title: str | None,
    paragraphs: list[ChapterParagraph],
    known_entities: list[KnownEntity],
    output_language: str = DEFAULT_OUTPUT_LANGUAGE,
) -> str:
    payload = {
        "task": "Extract entities, aliases, facts, and supported relationships.",
        "output_language": output_language,
        "chapter_title": chapter_title,
        "paragraphs": [
            {"text": paragraph.text} for paragraph in paragraphs
        ],
        "known_entities": [
            {
                "canonical_name": entity.canonical_name,
                "entity_type": entity.entity_type.value,
                "aliases": entity.aliases,
            }
            for entity in known_entities
        ],
        "required_output_shape": {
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
                    "source_excerpt": "verbatim excerpt of at most 200 characters",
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
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
