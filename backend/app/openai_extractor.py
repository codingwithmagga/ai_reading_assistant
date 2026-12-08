import time
from collections.abc import Callable
from dataclasses import dataclass

from openai.types.responses import ResponseInputParam
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.extraction_prompt import (
    build_chapter_input,
    load_extraction_system_prompt,
)
from app.extraction_schemas import (
    ChapterExtraction,
    ChapterParagraph,
    KnownEntity,
    normalize_extraction,
    validate_chapter_references,
)
from app.openai_client import (
    ExtractionConfigurationError,
    ResponsesAPI,
    RetryingResponsesClient,
    correction_message,
    json_schema_format,
    validation_feedback,
)

__all__ = [
    "ExtractionConfigurationError",
    "ExtractionResponse",
    "InvalidExtractionOutputError",
    "OpenAIChapterExtractor",
    "ResponsesAPI",
]


class InvalidExtractionOutputError(ValueError):
    def __init__(
        self,
        message: str,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> None:
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


@dataclass(frozen=True)
class ExtractionResponse:
    extraction: ChapterExtraction
    input_tokens: int
    output_tokens: int


class OpenAIChapterExtractor:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        client: ResponsesAPI | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._settings = settings or get_settings()
        self._responses = RetryingResponsesClient(
            self._settings, model=self._settings.openai_model, client=client, sleep=sleep
        )

    def extract(
        self,
        *,
        chapter_title: str | None,
        paragraphs: list[ChapterParagraph],
        known_entities: list[KnownEntity],
    ) -> ChapterExtraction:
        return self.extract_with_usage(
            chapter_title=chapter_title,
            paragraphs=paragraphs,
            known_entities=known_entities,
        ).extraction

    def extract_with_usage(
        self,
        *,
        chapter_title: str | None,
        paragraphs: list[ChapterParagraph],
        known_entities: list[KnownEntity],
    ) -> ExtractionResponse:
        user_input = build_chapter_input(
            chapter_title=chapter_title,
            paragraphs=paragraphs,
            known_entities=known_entities,
            output_language=self._settings.app_output_language,
        )
        base_input: ResponseInputParam = [
            {"role": "system", "content": load_extraction_system_prompt()},
            {"role": "user", "content": user_input},
        ]
        text_format = json_schema_format(
            "chapter_extraction", ChapterExtraction.model_json_schema()
        )

        feedback: str | None = None
        last_error: ValidationError | ValueError | None = None
        input_tokens = 0
        output_tokens = 0
        for _ in range(self._settings.openai_max_attempts):
            response_input = list(base_input)
            if feedback is not None:
                response_input.append(correction_message(feedback))

            response = self._responses.create(input=response_input, text=text_format)
            usage = response.usage
            if usage is not None:
                input_tokens += usage.input_tokens
                output_tokens += usage.output_tokens
            try:
                result = ChapterExtraction.model_validate_json(response.output_text)
                result = normalize_extraction(result, paragraphs, known_entities)
                result = validate_chapter_references(result, paragraphs)
                return ExtractionResponse(
                    extraction=result,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )
            except ValidationError as error:
                last_error = error
                feedback = validation_feedback(error)
            except ValueError as error:
                last_error = error
                feedback = str(error)

        raise InvalidExtractionOutputError(
            "OpenAI lieferte nach den erlaubten Versuchen keine gültige Kapitel-Extraktion.",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        ) from last_error
