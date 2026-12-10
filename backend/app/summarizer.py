"""The per-chapter summarization call: previous summaries + new facts + chapter context ->
new summaries and the chapter summary."""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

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
from app.summary_schemas import (
    ChapterContext,
    ChapterSummaries,
    EntitySummaryInput,
    StorySummaryInput,
    validate_summary_references,
)

_SYSTEM_PROMPT_PATH = Path(__file__).parent / "prompts" / "summary_system.txt"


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


class ChapterSummarizer(Protocol):
    def summarize_with_usage(
        self,
        *,
        chapter_title: str | None,
        chapters: list[ChapterContext],
        entities: list[EntitySummaryInput],
        story: StorySummaryInput | None,
        write_chapter_summary: bool,
    ) -> SummaryResponse: ...


def load_summary_system_prompt() -> str:
    return _SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").strip()


def build_summary_input(
    *,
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
        "chapter_title": chapter_title,
        "chapters": [chapter.model_dump(mode="json") for chapter in chapters],
        "write_chapter_summary": write_chapter_summary,
        "entities": [entity.model_dump(mode="json") for entity in entities],
        "story": None if story is None else story.model_dump(mode="json"),
        "required_output_shape": {
            "entities": [{"entity_ref": "reference of a supplied entity", "summary": "string"}],
            "story_summary": "string, or null when no story is supplied",
            "chapter_summary": "string when write_chapter_summary is true, otherwise null",
        },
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
            model=self._settings.openai_summary_model or self._settings.openai_model,
            client=client,
            sleep=sleep,
        )

    def summarize_with_usage(
        self,
        *,
        chapter_title: str | None,
        chapters: list[ChapterContext],
        entities: list[EntitySummaryInput],
        story: StorySummaryInput | None,
        write_chapter_summary: bool,
    ) -> SummaryResponse:
        base_input: ResponseInputParam = [
            {"role": "system", "content": load_summary_system_prompt()},
            {
                "role": "user",
                "content": build_summary_input(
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
        text_format = json_schema_format(
            "chapter_summaries", ChapterSummaries.model_json_schema()
        )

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
                result = ChapterSummaries.model_validate_json(response.output_text)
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
            "OpenAI lieferte nach den erlaubten Versuchen keine gültige Zusammenfassung.",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        ) from last_error
