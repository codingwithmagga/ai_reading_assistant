import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from openai.types.responses import ResponseInputParam
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.extraction_prompt import SecondPassContext, build_chapter_input, extraction_system_prompt
from app.extraction_schemas import (
    BOOK_KIND_CONTEXT_KEY,
    ChapterExtraction,
    ChapterParagraph,
    KnownEntity,
    chapter_extraction_json_schema,
    normalize_extraction,
    validate_chapter_references,
)
from app.extraction_yield import ExtractionYield, ItemKind
from app.openai_client import (
    ExtractionConfigurationError,
    ResponsesAPI,
    RetryingResponsesClient,
    correction_message,
    json_schema_format,
    validation_feedback,
)
from app.output_language import is_in_another_language, language_name
from app.schemas import BookKind, BookSubject

__all__ = [
    "ExtractionConfigurationError",
    "ExtractionResponse",
    "InvalidExtractionOutputError",
    "OpenAIChapterExtractor",
    "ResponsesAPI",
]

logger = logging.getLogger(__name__)

FOREIGN_FACTS_KEPT = "Kept extraction facts that are not in the output language."
EMPTY_ANSWER_KEPT = "Kept an extraction answer without any facts for a long block."

# A block with this much text rarely has nothing worth a note; title pages are shorter.
_MIN_CHARACTERS_EXPECTING_FACTS = 400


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
    # Items the model answered with, and those already dropped before storing. Without
    # it, the extraction counts as the whole answer.
    item_yield: ExtractionYield | None = None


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
            self._settings, model=self._settings.extraction_model, client=client, sleep=sleep
        )

    def extract(
        self,
        *,
        kind: BookKind,
        subject: BookSubject | None,
        chapter_title: str | None,
        paragraphs: list[ChapterParagraph],
        known_entities: list[KnownEntity],
    ) -> ChapterExtraction:
        return self.extract_with_usage(
            kind=kind,
            subject=subject,
            chapter_title=chapter_title,
            paragraphs=paragraphs,
            known_entities=known_entities,
        ).extraction

    def extract_with_usage(
        self,
        *,
        kind: BookKind,
        subject: BookSubject | None,
        chapter_title: str | None,
        paragraphs: list[ChapterParagraph],
        known_entities: list[KnownEntity],
        second_pass: SecondPassContext | None = None,
        preceding_paragraphs: Sequence[str] = (),
    ) -> ExtractionResponse:
        """Extract a block; with `second_pass` it is the block's second pass.

        `preceding_paragraphs` is the text right before the block. The model only reads it:
        references and evidence are resolved against `paragraphs` alone.
        """
        system_prompt = extraction_system_prompt(
            kind,
            subject,
            output_language=self._settings.app_output_language,
            second_pass=second_pass is not None,
        )
        user_input = build_chapter_input(
            kind=kind,
            subject=subject,
            chapter_title=chapter_title,
            paragraphs=paragraphs,
            known_entities=known_entities,
            output_language=self._settings.app_output_language,
            second_pass=second_pass,
            preceding_paragraphs=preceding_paragraphs,
        )
        base_input: ResponseInputParam = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_input},
        ]
        text_format = json_schema_format(
            "chapter_extraction", chapter_extraction_json_schema(kind)
        )

        feedback: str | None = None
        last_error: ValidationError | ValueError | None = None
        input_tokens = 0
        output_tokens = 0
        # A valid but doubtful answer: better than no notes if the retry fails too.
        doubtful_answer: tuple[ChapterExtraction, ExtractionYield] | None = None
        doubts: set[str] = set()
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
                result = ChapterExtraction.model_validate_json(
                    response.output_text, context={BOOK_KIND_CONTEXT_KEY: kind}
                )
                item_yield = received_items(result)
                result = normalize_extraction(result, paragraphs, known_entities, item_yield)
                result = validate_chapter_references(result, paragraphs, item_yield)
            except ValidationError as error:
                last_error = error
                feedback = validation_feedback(error)
            except ValueError as error:
                last_error = error
                feedback = str(error)
            else:
                doubt = self._doubt(
                    result, item_yield, kind, paragraphs, is_second_pass=second_pass is not None
                )
                # Each kind of doubt is worth one more request.
                if doubt is not None and doubt not in doubts:
                    doubts.add(doubt)
                    doubtful_answer = (result, item_yield)
                    feedback = self._doubt_feedback(doubt)
                    continue
                if doubt is not None:
                    logger.warning(doubt)
                return ExtractionResponse(
                    extraction=result,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    item_yield=item_yield,
                )

        if doubtful_answer is not None:
            for doubt in sorted(doubts):
                logger.warning(doubt)
            result, item_yield = doubtful_answer
            return ExtractionResponse(
                extraction=result,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                item_yield=item_yield,
            )
        raise InvalidExtractionOutputError(
            "Das KI-Modell lieferte nach den erlaubten Versuchen keine gültige Kapitel-Extraktion.",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        ) from last_error

    def _doubt(
        self,
        extraction: ChapterExtraction,
        item_yield: ExtractionYield,
        kind: BookKind,
        paragraphs: list[ChapterParagraph],
        *,
        is_second_pass: bool,
    ) -> str | None:
        """Why a valid answer is asked for again, as the log message if it is kept."""
        # A second pass may well find nothing new.
        if (
            not is_second_pass
            and item_yield.facts.received == 0
            and sum(len(paragraph.text) for paragraph in paragraphs)
            >= _MIN_CHARACTERS_EXPECTING_FACTS
        ):
            return EMPTY_ANSWER_KEPT
        # Novel facts are not checked for their language; only non-fiction ones are.
        if kind is BookKind.NONFICTION and has_mostly_foreign_facts(
            extraction, self._settings.app_output_language
        ):
            return FOREIGN_FACTS_KEPT
        return None

    def _doubt_feedback(self, doubt: str) -> str:
        if doubt == EMPTY_ANSWER_KEPT:
            return (
                "The answer has no facts. Read all paragraphs again and return their "
                "important facts. Leave facts empty only if the text really has none."
            )
        language = language_name(self._settings.app_output_language)
        return (
            "The facts are not written in the output language. Write every fact "
            f"text, relationship label, and block_summary in {language}."
        )


def has_mostly_foreign_facts(extraction: ChapterExtraction, output_language: str) -> bool:
    """Whether more than half of the facts read as another language than the requested one."""
    foreign = sum(
        is_in_another_language(fact.text, output_language) is True for fact in extraction.facts
    )
    return foreign * 2 > len(extraction.facts)


def received_items(extraction: ChapterExtraction) -> ExtractionYield:
    """Counts of an answer before any item of it was kept or dropped."""
    item_yield = ExtractionYield()
    for kind in ItemKind:
        item_yield.receive(kind, len(getattr(extraction, kind.value)))
    return item_yield
