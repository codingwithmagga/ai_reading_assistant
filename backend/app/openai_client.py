"""Structured model requests shared by extraction, summarization, and the check.

Requests have the shape of the OpenAI Responses API; `AI_PROVIDER` selects who answers them.
"""

import logging
import time
from collections.abc import Callable, Mapping
from typing import Protocol

from openai import APIConnectionError, OpenAI, RateLimitError
from openai.types.responses import ResponseFormatTextJSONSchemaConfigParam, ResponseInputParam
from pydantic import ValidationError

from app.claude_client import ClaudeConnectionError, ClaudeResponsesAdapter
from app.config import Settings
from app.provider_errors import ExtractionConfigurationError

logger = logging.getLogger(__name__)


class ResponseUsage(Protocol):
    input_tokens: int
    output_tokens: int


class ResponseWithText(Protocol):
    output_text: str
    usage: ResponseUsage | None


class ResponsesAPI(Protocol):
    def create(
        self,
        *,
        model: str,
        input: ResponseInputParam,
        text: ResponseFormatTextJSONSchemaConfigParam,
        store: bool,
    ) -> ResponseWithText: ...


class _OpenAIResponsesAdapter:
    def __init__(self, api_key: str, timeout_seconds: float) -> None:
        self._client = OpenAI(api_key=api_key, timeout=timeout_seconds)

    def create(
        self,
        *,
        model: str,
        input: ResponseInputParam,
        text: ResponseFormatTextJSONSchemaConfigParam,
        store: bool,
    ) -> ResponseWithText:
        return self._client.responses.create(
            model=model,
            input=input,
            text={"format": text},
            store=store,
        )


class RetryingResponsesClient:
    """Creates responses and retries rate limits and connection errors, each with its own
    budget. The provider's client is built on first use, so a missing key fails a job, not
    the application start."""

    def __init__(
        self,
        settings: Settings,
        *,
        model: str,
        client: ResponsesAPI | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._settings = settings
        self._model = model
        self._client = client
        self._sleep = sleep

    def create(
        self,
        *,
        input: ResponseInputParam,
        text: ResponseFormatTextJSONSchemaConfigParam,
    ) -> ResponseWithText:
        rate_limit_waits = iter(self._settings.rate_limit_waits())
        connection_waits = iter(self._settings.connection_waits())
        while True:
            try:
                return self._get_client().create(
                    model=self._model, input=input, text=text, store=False
                )
            except RateLimitError:
                wait_seconds = next(rate_limit_waits, None)
                if wait_seconds is None:
                    raise
                logger.warning("OpenAI rate limit reached; retrying in %s seconds.", wait_seconds)
            except (APIConnectionError, ClaudeConnectionError) as error:
                wait_seconds = next(connection_waits, None)
                if wait_seconds is None:
                    raise
                logger.warning(
                    "Model request failed (%s); retrying in %s seconds.",
                    type(error).__name__,
                    wait_seconds,
                )
            self._sleep(wait_seconds)

    def _get_client(self) -> ResponsesAPI:
        if self._client is not None:
            return self._client
        if self._settings.ai_provider == "claude":
            token = self._settings.claude_code_oauth_token
            self._client = ClaudeResponsesAdapter(
                executable=self._settings.claude_executable,
                oauth_token=token.get_secret_value().strip() if token else None,
                effort=self._settings.claude_reasoning_effort,
                timeout_seconds=self._settings.request_timeout_seconds,
            )
        else:
            self._client = self._create_openai_client()
        return self._client

    def _create_openai_client(self) -> ResponsesAPI:
        api_key = self._settings.openai_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            raise ExtractionConfigurationError(
                "OPENAI_API_KEY muss für die Kapitel-Extraktion konfiguriert sein."
            )

        return _OpenAIResponsesAdapter(
            api_key=api_key.get_secret_value(),
            timeout_seconds=self._settings.request_timeout_seconds,
        )


def json_schema_format(
    name: str, schema: Mapping[str, object]
) -> ResponseFormatTextJSONSchemaConfigParam:
    return {
        "type": "json_schema",
        "name": name,
        "strict": True,
        "schema": strict_json_schema(schema),
    }


def correction_message(validation_feedback: str) -> dict[str, str]:
    return {
        "role": "user",
        "content": (
            "Your previous output was invalid. Correct it using these "
            "validation errors and return only the requested JSON:\n"
            f"{validation_feedback}"
        ),
    }


def validation_feedback(error: ValidationError) -> str:
    issues = []
    for issue in error.errors(include_input=False, include_context=False):
        location = ".".join(str(part) for part in issue["loc"]) or "Ausgabe"
        issues.append(f"{location}: {issue['msg']}")
    return "\n".join(issues)


def strict_json_schema(schema: Mapping[str, object]) -> dict[str, object]:
    normalized = {key: value for key, value in schema.items() if key != "default"}
    properties = normalized.get("properties")
    if normalized.get("type") == "object" and isinstance(properties, dict):
        normalized["required"] = list(properties)
    for key, value in tuple(normalized.items()):
        if isinstance(value, dict):
            normalized[key] = strict_json_schema(value)
        elif isinstance(value, list):
            normalized[key] = [
                strict_json_schema(item) if isinstance(item, dict) else item for item in value
            ]
    return normalized
