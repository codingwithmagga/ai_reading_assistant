"""The per-block call that judges stored facts and name assignments against their paragraphs.

The model answers only with numbers of supplied items and a reason from a fixed list, so it
cannot add or change a note.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from openai.types.responses import ResponseInputParam
from pydantic import Field, ValidationError

from app.config import Settings, get_settings
from app.extraction_schemas import StrictModel
from app.openai_client import (
    ResponsesAPI,
    RetryingResponsesClient,
    correction_message,
    json_schema_format,
    validation_feedback,
)

_SYSTEM_PROMPT_PATH = Path(__file__).parent / "prompts" / "extraction_check_system.txt"


class FactDoubt(StrEnum):
    WRONG_PERSON = "wrong_person"
    WRONG_CONTENT = "wrong_content"
    NOT_SUPPORTED = "not_supported"


class NameDoubt(StrEnum):
    WRONG_ALIAS = "wrong_alias"
    NOT_A_NAME = "not_a_name"


class DoubtfulFact(StrictModel):
    number: int
    reason: FactDoubt


class DoubtfulName(StrictModel):
    number: int
    reason: NameDoubt


class CheckAnswer(StrictModel):
    doubtful_facts: list[DoubtfulFact] = Field(max_length=500)
    doubtful_names: list[DoubtfulName] = Field(max_length=500)


@dataclass(frozen=True)
class CheckedFact:
    position: int
    entity_name: str
    text: str


@dataclass(frozen=True)
class CheckedName:
    """An alias assigned to an entity in the block, with facts known about it before."""

    position: int
    alias: str
    entity_name: str
    earlier_facts: tuple[str, ...]


@dataclass(frozen=True)
class KnownNames:
    entity_name: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class CheckBlock:
    chapter_title: str | None
    first_position: int
    paragraphs: tuple[str, ...]
    facts: tuple[CheckedFact, ...]
    names: tuple[CheckedName, ...]
    known_names: tuple[KnownNames, ...]


@dataclass(frozen=True)
class CheckResponse:
    answer: CheckAnswer
    input_tokens: int
    output_tokens: int


class InvalidCheckOutputError(ValueError):
    def __init__(self, message: str, *, input_tokens: int, output_tokens: int) -> None:
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


def build_check_input(block: CheckBlock) -> str:
    """The request of a block; facts and names are numbered from 1 in their order."""
    payload = {
        "task": "Report the numbers of doubtful facts and names.",
        "chapter_title": block.chapter_title,
        "paragraphs": [
            {"number": number, "text": text}
            for number, text in enumerate(block.paragraphs, start=1)
        ],
        "known_names": [
            {"entity_name": known.entity_name, "aliases": list(known.aliases)}
            for known in block.known_names
        ],
        "facts": [
            {
                "number": number,
                "paragraph": fact.position - block.first_position + 1,
                "entity_name": fact.entity_name,
                "text": fact.text,
            }
            for number, fact in enumerate(block.facts, start=1)
        ],
        "names": [
            {
                "number": number,
                "alias": name.alias,
                "entity_name": name.entity_name,
                "earlier_facts": list(name.earlier_facts),
            }
            for number, name in enumerate(block.names, start=1)
        ],
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


class OpenAIExtractionChecker:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        model: str | None = None,
        client: ResponsesAPI | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._settings = settings or get_settings()
        self._responses = RetryingResponsesClient(
            self._settings,
            model=model or self._settings.openai_model,
            client=client,
            sleep=sleep,
        )

    def check(self, block: CheckBlock) -> CheckResponse:
        base_input: ResponseInputParam = [
            {"role": "system", "content": _SYSTEM_PROMPT_PATH.read_text("utf-8").strip()},
            {"role": "user", "content": build_check_input(block)},
        ]
        text_format = json_schema_format("extraction_check", CheckAnswer.model_json_schema())

        last_error: ValidationError | None = None
        input_tokens = 0
        output_tokens = 0
        for _ in range(self._settings.openai_max_attempts):
            response_input = list(base_input)
            if last_error is not None:
                response_input.append(correction_message(validation_feedback(last_error)))
            response = self._responses.create(input=response_input, text=text_format)
            if response.usage is not None:
                input_tokens += response.usage.input_tokens
                output_tokens += response.usage.output_tokens
            try:
                answer = CheckAnswer.model_validate_json(response.output_text)
            except ValidationError as error:
                last_error = error
                continue
            return CheckResponse(answer, input_tokens, output_tokens)

        raise InvalidCheckOutputError(
            "OpenAI returned no valid check result within the allowed attempts.",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        ) from last_error
