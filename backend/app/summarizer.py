"""The per-chapter summarization call: previous summaries + new facts + chapter context ->
new summaries and the chapter summary."""

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from openai.types.responses import ResponseInputParam
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.openai_client import (
    ResponsesAPI,
    RetryingResponsesClient,
    correction_message,
    json_schema_format,
    validation_feedback,
)
from app.prompt_composition import compose_prompt
from app.schemas import BookKind
from app.summary_schemas import (
    MAX_KEY_POINTS,
    ChapterContext,
    ChapterSummaries,
    EntitySummaryInput,
    NonfictionChapterSummaries,
    StorySummaryInput,
    validate_summary_references,
)

_PROMPTS_DIRECTORY = Path(__file__).parent / "prompts" / "summary"


@dataclass(frozen=True)
class SummaryProfile:
    """What differs between the kinds of book in the summary call.

    `section_name` names the file `prompts/summary/<section_name>.txt` that fills the slots
    of the shared core prompt; `output_model` is the schema of the answer, and
    `output_shape` its `required_output_shape` hint.
    """

    section_name: str
    output_model: type[ChapterSummaries]
    output_shape: Mapping[str, Any]


_FICTION_OUTPUT_SHAPE: Mapping[str, Any] = {
    "entities": [{"entity_ref": "reference of a supplied entity", "summary": "string"}],
    "story_summary": "string, or null when no story is supplied",
    "chapter_summary": "string when write_chapter_summary is true, otherwise null",
}
_PROFILES: Mapping[BookKind, SummaryProfile] = {
    BookKind.FICTION: SummaryProfile(
        section_name="fiction",
        output_model=ChapterSummaries,
        output_shape=_FICTION_OUTPUT_SHAPE,
    ),
    BookKind.NONFICTION: SummaryProfile(
        section_name="nonfiction",
        output_model=NonfictionChapterSummaries,
        output_shape={
            **_FICTION_OUTPUT_SHAPE,
            "key_points": (
                f"list of at most {MAX_KEY_POINTS} strings when write_chapter_summary is "
                "true, otherwise null"
            ),
        },
    ),
}


class InvalidSummaryOutputError(ValueError):
    def __init__(self, message: str, *, input_tokens: int = 0, output_tokens: int = 0) -> None:
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


@dataclass(frozen=True)
class SummaryResponse:
    summaries: ChapterSummaries
    input_tokens: int
    output_tokens: int

    @property
    def key_points(self) -> list[str] | None:
        """The chapter's key takeaways; None for a novel or without a chapter summary."""
        if isinstance(self.summaries, NonfictionChapterSummaries):
            return self.summaries.key_points
        return None


class ChapterSummarizer(Protocol):
    def summarize_with_usage(
        self,
        *,
        kind: BookKind,
        author: str | None,
        chapter_title: str | None,
        chapters: list[ChapterContext],
        entities: list[EntitySummaryInput],
        story: StorySummaryInput | None,
        write_chapter_summary: bool,
    ) -> SummaryResponse: ...


def summary_system_prompt(kind: BookKind, *, with_images: bool = False) -> str:
    """The shared core prompt with the kind's section in its slots.

    The rules for images follow only if an entity has any; other prompts stay unchanged.
    """
    section_name = _PROFILES[kind].section_name
    prompt = compose_prompt(
        _PROMPTS_DIRECTORY / "core.txt", _PROMPTS_DIRECTORY / f"{section_name}.txt"
    )
    if not with_images:
        return prompt
    images = (_PROMPTS_DIRECTORY / "images.txt").read_text(encoding="utf-8").strip()
    return f"{prompt}\n\n{images}"


def _entity_payload(entity: EntitySummaryInput) -> dict[str, Any]:
    payload = entity.model_dump(mode="json")
    if not entity.images:
        del payload["images"]
    for fact in payload["new_facts"]:
        if fact["image_ref"] is None:
            del fact["image_ref"]
    return payload


def build_summary_input(
    *,
    kind: BookKind,
    author: str | None,
    chapter_title: str | None,
    chapters: list[ChapterContext],
    entities: list[EntitySummaryInput],
    story: StorySummaryInput | None,
    write_chapter_summary: bool,
    output_language: str,
    max_words: int,
) -> str:
    payload = {
        "task": "Update the running summaries with the new facts of this chapter.",
        "output_language": output_language,
        "max_words": max_words,
        **({"book_author": author} if author and kind == BookKind.NONFICTION else {}),
        "chapter_title": chapter_title,
        "chapters": [chapter.model_dump(mode="json") for chapter in chapters],
        "write_chapter_summary": write_chapter_summary,
        "entities": [_entity_payload(entity) for entity in entities],
        "story": None if story is None else story.model_dump(mode="json"),
        "required_output_shape": _PROFILES[kind].output_shape,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


class OpenAIChapterSummarizer:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        client: ResponsesAPI | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._settings = settings or get_settings()
        self._responses = RetryingResponsesClient(
            self._settings,
            model=self._settings.summary_model,
            client=client,
            sleep=sleep,
        )

    def summarize_with_usage(
        self,
        *,
        kind: BookKind,
        author: str | None,
        chapter_title: str | None,
        chapters: list[ChapterContext],
        entities: list[EntitySummaryInput],
        story: StorySummaryInput | None,
        write_chapter_summary: bool,
    ) -> SummaryResponse:
        base_input: ResponseInputParam = [
            {
                "role": "system",
                "content": summary_system_prompt(
                    kind, with_images=any(entity.images for entity in entities)
                ),
            },
            {
                "role": "user",
                "content": build_summary_input(
                    kind=kind,
                    author=author,
                    chapter_title=chapter_title,
                    chapters=chapters,
                    entities=entities,
                    story=story,
                    write_chapter_summary=write_chapter_summary,
                    output_language=self._settings.app_output_language,
                    max_words=self._settings.summary_max_words,
                ),
            },
        ]
        output_model = _PROFILES[kind].output_model
        text_format = json_schema_format("chapter_summaries", output_model.model_json_schema())

        feedback: str | None = None
        last_error: ValueError | None = None
        input_tokens = 0
        output_tokens = 0
        for _ in range(self._settings.openai_max_attempts):
            response_input = list(base_input)
            if feedback is not None:
                response_input.append(correction_message(feedback))
            response = self._responses.create(input=response_input, text=text_format)
            if response.usage is not None:
                input_tokens += response.usage.input_tokens
                output_tokens += response.usage.output_tokens
            try:
                result = output_model.model_validate_json(response.output_text)
                result = validate_summary_references(
                    result, entities, story, write_chapter_summary
                )
                return SummaryResponse(result, input_tokens, output_tokens)
            except ValidationError as error:
                last_error = error
                feedback = validation_feedback(error)
            except ValueError as error:
                last_error = error
                feedback = str(error)

        raise InvalidSummaryOutputError(
            "Das KI-Modell lieferte nach den erlaubten Versuchen keine gültige Zusammenfassung.",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        ) from last_error
