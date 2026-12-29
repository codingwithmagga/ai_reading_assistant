import json
from typing import cast

import httpx
import pytest
from openai import APIConnectionError, APITimeoutError, RateLimitError

from app.config import Settings
from app.extraction_prompt import SecondPassContext
from app.extraction_schemas import ChapterParagraph, EntityType, KnownEntity
from app.openai_extractor import (
    ExtractionConfigurationError,
    InvalidExtractionOutputError,
    OpenAIChapterExtractor,
    ResponsesAPI,
)
from app.schemas import BookKind, BookSubject

VALID_OUTPUT = json.dumps(
    {
        "entities": [
            {
                "canonical_name": "Marta",
                "entity_type": "person",
                "first_mention_ref": "p0",
            }
        ],
        "aliases": [],
        "facts": [],
        "relationships": [],
    }
)


class FakeResponse:
    def __init__(self, output_text: str, *, input_tokens: int = 0, output_tokens: int = 0) -> None:
        self.output_text = output_text
        self.usage = FakeUsage(input_tokens, output_tokens)


class FakeUsage:
    def __init__(self, input_tokens: int, output_tokens: int) -> None:
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


class FakeResponses:
    def __init__(self, outputs: list[str]) -> None:
        self.outputs = iter(outputs)
        self.requests: list[dict[str, object]] = []

    def create(self, **kwargs: object) -> FakeResponse:
        self.requests.append(kwargs)
        return FakeResponse(next(self.outputs), input_tokens=12, output_tokens=5)


def _extractor(
    responses: FakeResponses,
    *,
    max_attempts: int = 3,
) -> OpenAIChapterExtractor:
    settings = Settings(
        _env_file=None,
        openai_model="gpt-test",
        openai_summary_model="gpt-strong",
        openai_max_attempts=max_attempts,
        app_output_language="de",
    )
    return OpenAIChapterExtractor(settings, client=cast(ResponsesAPI, responses))


def _extract(extractor: OpenAIChapterExtractor):
    return extractor.extract(
        kind=BookKind.FICTION,
        subject=None,
        chapter_title="Kapitel 1",
        paragraphs=[ChapterParagraph(reference="p0", text="Marta kommt herein.")],
        known_entities=[KnownEntity(canonical_name="Marta", entity_type="person")],
    )


def test_openai_responses_request_uses_strict_schema_and_only_supplied_text() -> None:
    responses = FakeResponses([VALID_OUTPUT])

    result = _extract(_extractor(responses))

    assert result.entities == []
    request = responses.requests[0]
    assert request["model"] == "gpt-test"
    assert request["store"] is False
    assert request["input"][1]["content"].find("Marta kommt herein.") >= 0
    user_payload = json.loads(request["input"][1]["content"])
    assert user_payload["output_language"] == "German"
    assert user_payload["paragraphs"] == [{"text": "Marta kommt herein."}]
    text_format = request["text"]
    assert text_format["type"] == "json_schema"
    assert text_format["strict"] is True
    output_schema = text_format["schema"]
    assert output_schema["required"] == [
        "entities",
        "aliases",
        "facts",
        "relationships",
        "block_summary",
    ]
    assert output_schema["additionalProperties"] is False
    assert "first_mention_ref" in output_schema["$defs"]["EntityExtraction"]["properties"]


def test_block_summary_survives_normalization() -> None:
    answer = json.loads(VALID_OUTPUT) | {"block_summary": "Marta betritt die Schenke."}
    responses = FakeResponses([json.dumps(answer)])

    result = _extract(_extractor(responses))

    assert result.block_summary == "Marta betritt die Schenke."


def test_unknown_model_reference_is_repaired_instead_of_retried() -> None:
    invalid_output = json.dumps(
        {
            "entities": [
                {
                    "canonical_name": "Marta",
                    "entity_type": "person",
                    "first_mention_ref": "p99",
                }
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )
    responses = FakeResponses([invalid_output])

    result = _extract(_extractor(responses))

    assert result.entities == []
    assert len(responses.requests) == 1


def test_known_entity_errors_are_normalized_without_a_retry() -> None:
    invalid_output = json.dumps(
        {
            "entities": [
                {
                    "canonical_name": "Nora",
                    "entity_type": "place",
                    "first_mention_ref": "p0",
                },
                {
                    "canonical_name": "Marta",
                    "entity_type": "group",
                    "first_mention_ref": "p0",
                },
            ],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "Unknown",
                    "text": "A fact",
                    "paragraph_ref": "p0",
                    "source_excerpt": "Marta",
                    "kind": "description",
                }
            ],
            "relationships": [],
        }
    )
    responses = FakeResponses([invalid_output, VALID_OUTPUT])

    extractor = OpenAIChapterExtractor(
        Settings(
            _env_file=None,
            openai_model="gpt-test",
            openai_max_attempts=3,
            openai_api_key="test-key",
            app_output_language="de",
        ),
        client=cast(ResponsesAPI, responses),
    )
    extractor.extract(
        kind=BookKind.FICTION,
        subject=None,
        chapter_title="Kapitel 1",
        paragraphs=[ChapterParagraph(reference="p0", text="Nora and Marta appear.")],
        known_entities=[
            KnownEntity(canonical_name="Nora", entity_type=EntityType.PERSON),
            KnownEntity(canonical_name="Marta", entity_type=EntityType.PERSON),
        ],
    )

    assert len(responses.requests) == 1


def test_invalid_output_fails_after_configured_attempts() -> None:
    responses = FakeResponses(["{}", "{}"])

    with pytest.raises(InvalidExtractionOutputError):
        _extract(_extractor(responses, max_attempts=2))

    assert len(responses.requests) == 2


def test_extraction_response_usage_does_not_add_repair_retry() -> None:
    invalid_output = json.dumps(
        {
            "entities": [
                {
                    "canonical_name": "Marta",
                    "entity_type": "person",
                    "first_mention_ref": "p99",
                }
            ],
            "aliases": [],
            "facts": [],
            "relationships": [],
        }
    )
    responses = FakeResponses([invalid_output, VALID_OUTPUT])
    extractor = _extractor(responses)

    result = extractor.extract_with_usage(
        kind=BookKind.FICTION,
        subject=None,
        chapter_title="Kapitel 1",
        paragraphs=[ChapterParagraph(reference="p0", text="Marta kommt herein.")],
        known_entities=[],
    )

    assert result.input_tokens == 12
    assert result.output_tokens == 5


def test_missing_api_key_is_an_explicit_configuration_error() -> None:
    extractor = OpenAIChapterExtractor(Settings(_env_file=None, openai_api_key=None))

    with pytest.raises(ExtractionConfigurationError, match="OPENAI_API_KEY"):
        _extract(extractor)


def test_configured_api_key_and_timeout_are_used_by_openai_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = FakeResponses([VALID_OUTPUT])
    client_options: dict[str, object] = {}

    class FakeOpenAI:
        def __init__(self, *, api_key: str, timeout: float) -> None:
            client_options.update(api_key=api_key, timeout=timeout)
            self.responses = responses

    monkeypatch.setattr("app.openai_client.OpenAI", FakeOpenAI)
    settings = Settings(
        _env_file=None,
        openai_api_key="test-key",
        openai_timeout_seconds=42,
    )

    _extract(OpenAIChapterExtractor(settings))

    assert client_options == {"api_key": "test-key", "timeout": 42}
    assert responses.requests[0]["text"]["format"]["type"] == "json_schema"


def test_validation_feedback_does_not_include_invalid_input_values() -> None:
    responses = FakeResponses(
        [
            json.dumps(
                {
                    "entities": [
                        {
                            "canonical_name": "PRIVATE TEXT",
                            "entity_type": "invalid",
                            "first_mention_ref": "p0",
                        }
                    ]
                }
            ),
            VALID_OUTPUT,
        ]
    )

    _extract(_extractor(responses))

    feedback = responses.requests[1]["input"][2]["content"]
    assert "PRIVATE TEXT" not in feedback


@pytest.mark.parametrize("kind", ["fact", "alias", "relationship"])
def test_unknown_entity_references_are_dropped_without_retries(kind: str) -> None:
    invalid = {
        "entities": [],
        "aliases": [],
        "facts": [],
        "relationships": [],
    }
    if kind == "fact":
        invalid["facts"] = [
            {
                "entity_name": "UNKNOWN PRIVATE NAME",
                "text": "A fact",
                "paragraph_ref": "p0",
                "source_excerpt": "Marta",
                "kind": "description",
            }
        ]
    elif kind == "alias":
        invalid["aliases"] = [
            {"entity_name": "UNKNOWN PRIVATE NAME", "alias": "X", "paragraph_ref": "p0"}
        ]
    else:
        invalid["relationships"] = [
            {
                "entity_a_name": "Marta",
                "entity_b_name": "UNKNOWN PRIVATE NAME",
                "label": "knows",
                "paragraph_ref": "p0",
            }
        ]
    responses = FakeResponses([json.dumps(invalid)])

    result = _extract(_extractor(responses))

    assert len(responses.requests) == 1
    assert result.facts == []
    assert result.aliases == []
    assert result.relationships == []


def test_missing_reference_fields_are_not_retried() -> None:
    invalid = {
        "entities": [
            {"canonical_name": "Nora", "entity_type": "person", "first_mention_ref": "p1"}
        ],
        "aliases": [],
        "facts": [
            {
                "entity_name": "Nora",
                "text": "A fact",
                "paragraph_ref": "p0",
                "source_excerpt": "Marta",
                "kind": "description",
            }
        ],
        "relationships": [],
    }
    responses = FakeResponses([json.dumps(invalid)])
    result = _extractor(responses).extract_with_usage(
        kind=BookKind.FICTION,
        subject=None,
        chapter_title=None,
        paragraphs=[
            ChapterParagraph(reference="p0", text="Marta kommt herein."),
            ChapterParagraph(reference="p1", text="Nora kommt herein."),
        ],
        known_entities=[],
    )
    assert len(responses.requests) == 1
    assert (result.input_tokens, result.output_tokens) == (12, 5)


def test_unknown_entity_reference_is_dropped() -> None:
    invalid = json.dumps(
        {
            "entities": [],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "Unknown",
                    "text": "A fact",
                    "paragraph_ref": "p0",
                    "source_excerpt": "Marta",
                    "kind": "description",
                }
            ],
            "relationships": [],
        }
    )
    responses = FakeResponses([invalid])
    result = _extract(_extractor(responses, max_attempts=2))
    assert result.facts == []
    assert len(responses.requests) == 1


def _rate_limit_error() -> RateLimitError:
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    return RateLimitError("rate limited", response=httpx.Response(429, request=request), body=None)


class RateLimitedResponses:
    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.calls = 0

    def create(self, **kwargs: object) -> FakeResponse:
        self.calls += 1
        if self.calls <= self.failures:
            raise _rate_limit_error()
        return FakeResponse(VALID_OUTPUT, input_tokens=12, output_tokens=5)


def _rate_limited_extractor(
    responses: RateLimitedResponses, sleeps: list[float], *, attempts: int = 4
) -> OpenAIChapterExtractor:
    settings = Settings(
        _env_file=None,
        openai_rate_limit_attempts=attempts,
        openai_rate_limit_initial_wait_seconds=2,
        openai_rate_limit_max_wait_seconds=5,
    )
    return OpenAIChapterExtractor(
        settings, client=cast(ResponsesAPI, responses), sleep=sleeps.append
    )


def test_rate_limit_is_retried_with_growing_capped_waits() -> None:
    responses = RateLimitedResponses(failures=3)
    sleeps: list[float] = []

    result = _extract(_rate_limited_extractor(responses, sleeps))

    assert result.entities == []
    assert responses.calls == 4
    assert sleeps == [2, 4, 5]


def test_rate_limit_error_is_raised_after_the_configured_attempts() -> None:
    responses = RateLimitedResponses(failures=10)
    sleeps: list[float] = []

    with pytest.raises(RateLimitError):
        _extract(_rate_limited_extractor(responses, sleeps, attempts=3))

    assert responses.calls == 3
    assert sleeps == [2, 4]


def test_rate_limit_attempts_do_not_consume_validation_attempts() -> None:
    responses = RateLimitedResponses(failures=2)

    _extract(_rate_limited_extractor(responses, [], attempts=3))

    assert responses.calls == 3


def _request() -> httpx.Request:
    return httpx.Request("POST", "https://api.openai.com/v1/responses")


class FlakyResponses:
    """Raises the given errors one after another, then answers."""

    def __init__(self, errors: list[Exception]) -> None:
        self.errors = errors
        self.calls = 0

    def create(self, **kwargs: object) -> FakeResponse:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return FakeResponse(VALID_OUTPUT, input_tokens=12, output_tokens=5)


def _connection_extractor(
    responses: FlakyResponses, sleeps: list[float], *, attempts: int = 3
) -> OpenAIChapterExtractor:
    settings = Settings(
        _env_file=None,
        openai_connection_attempts=attempts,
        openai_connection_initial_wait_seconds=2,
    )
    return OpenAIChapterExtractor(
        settings, client=cast(ResponsesAPI, responses), sleep=sleeps.append
    )


def test_connection_errors_and_timeouts_are_retried_with_doubling_waits() -> None:
    responses = FlakyResponses(
        [APIConnectionError(request=_request()), APITimeoutError(request=_request())]
    )
    sleeps: list[float] = []

    result = _extract(_connection_extractor(responses, sleeps))

    assert result.entities == []
    assert responses.calls == 3
    assert sleeps == [2, 4]


@pytest.mark.parametrize("error_type", [APIConnectionError, APITimeoutError])
def test_connection_error_keeps_its_class_after_the_configured_attempts(
    error_type: type[APIConnectionError],
) -> None:
    responses = FlakyResponses([error_type(request=_request()) for _ in range(10)])
    sleeps: list[float] = []

    with pytest.raises(error_type):
        _extract(_connection_extractor(responses, sleeps, attempts=2))

    assert responses.calls == 2
    assert sleeps == [2]


def test_connection_and_rate_limit_retries_have_separate_budgets() -> None:
    responses = FlakyResponses(
        [
            APIConnectionError(request=_request()),
            _rate_limit_error(),
            APIConnectionError(request=_request()),
        ]
    )
    sleeps: list[float] = []
    settings = Settings(
        _env_file=None,
        openai_connection_attempts=3,
        openai_connection_initial_wait_seconds=2,
        openai_rate_limit_attempts=2,
        openai_rate_limit_initial_wait_seconds=7,
    )
    extractor = OpenAIChapterExtractor(
        settings, client=cast(ResponsesAPI, responses), sleep=sleeps.append
    )

    _extract(extractor)

    assert responses.calls == 4
    assert sleeps == [2, 7, 4]


def test_connection_retries_do_not_consume_validation_attempts() -> None:
    responses = FlakyResponses([APIConnectionError(request=_request())])

    _extract(_connection_extractor(responses, []))

    assert responses.calls == 2


ENGLISH_FACT = "The author recommends that the module hides what it knows."
GERMAN_FACT = "Der Autor empfiehlt, dass das Modul sein Wissen nicht zeigt."


def _module_answer(*texts: str, kind: BookKind = BookKind.NONFICTION) -> str:
    return json.dumps(
        {
            "entities": [],
            "aliases": [],
            "facts": [
                {
                    "entity_name": "module",
                    "text": text,
                    "paragraph_ref": "p0",
                    "source_excerpt": "hides what it knows",
                    "kind": "claim" if kind is BookKind.NONFICTION else "description",
                }
                for text in texts
            ],
            "relationships": [],
        }
    )


def _extract_module(
    extractor: OpenAIChapterExtractor,
    kind: BookKind = BookKind.NONFICTION,
    second_pass: SecondPassContext | None = None,
):
    nonfiction = kind is BookKind.NONFICTION
    return extractor.extract_with_usage(
        kind=kind,
        subject=BookSubject.PROGRAMMING if nonfiction else None,
        chapter_title="Modules",
        paragraphs=[ChapterParagraph(reference="p0", text="A module hides what it knows.")],
        known_entities=[
            KnownEntity(
                canonical_name="module",
                entity_type=EntityType.TERM if nonfiction else EntityType.PERSON,
            )
        ],
        second_pass=second_pass,
    )


@pytest.mark.parametrize("kind", list(BookKind))
def test_facts_in_the_wrong_language_are_requested_again(kind: BookKind) -> None:
    responses = FakeResponses(
        [_module_answer(ENGLISH_FACT, kind=kind), _module_answer(GERMAN_FACT, kind=kind)]
    )

    result = _extract_module(_extractor(responses), kind)

    assert [fact.text for fact in result.extraction.facts] == [GERMAN_FACT]
    assert len(responses.requests) == 2
    assert "in German" in responses.requests[1]["input"][-1]["content"]
    assert (result.input_tokens, result.output_tokens) == (24, 10)


@pytest.mark.parametrize(
    ("outputs", "max_attempts"),
    [
        ([_module_answer(ENGLISH_FACT)], 1),
        ([_module_answer(ENGLISH_FACT)] * 2, 3),
        ([_module_answer(ENGLISH_FACT), "{}", "{}"], 3),
    ],
    ids=["no attempt left", "foreign again", "invalid afterwards"],
)
def test_foreign_facts_are_kept_when_asking_again_does_not_help(
    outputs: list[str],
    max_attempts: int,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Migrations run by other tests disable existing loggers.
    monkeypatch.setattr("app.openai_extractor.logger.disabled", False)
    responses = FakeResponses(outputs)

    result = _extract_module(_extractor(responses, max_attempts=max_attempts))

    assert [fact.text for fact in result.extraction.facts] == [ENGLISH_FACT]
    assert len(responses.requests) == len(outputs)
    assert result.input_tokens == 12 * len(outputs)
    assert "not in the output language" in caplog.text


def test_a_single_foreign_fact_is_not_worth_another_request() -> None:
    responses = FakeResponses([_module_answer(ENGLISH_FACT, GERMAN_FACT)])

    _extract_module(_extractor(responses))

    assert len(responses.requests) == 1


def test_a_novel_keeps_its_foreign_facts_when_asking_again_does_not_help() -> None:
    answer = _module_answer(ENGLISH_FACT, kind=BookKind.FICTION)
    responses = FakeResponses([answer, answer])

    result = _extract_module(_extractor(responses), BookKind.FICTION)

    assert [fact.text for fact in result.extraction.facts] == [ENGLISH_FACT]
    assert len(responses.requests) == 2


def test_a_novel_answer_in_the_output_language_is_not_requested_again() -> None:
    responses = FakeResponses([_module_answer(GERMAN_FACT, kind=BookKind.FICTION)])

    _extract_module(_extractor(responses), BookKind.FICTION)

    assert len(responses.requests) == 1


def test_a_second_pass_in_the_wrong_language_is_requested_again() -> None:
    kind = BookKind.FICTION
    responses = FakeResponses(
        [_module_answer(ENGLISH_FACT, kind=kind), _module_answer(GERMAN_FACT, kind=kind)]
    )

    result = _extract_module(
        _extractor(responses),
        kind,
        second_pass=SecondPassContext(
            already_extracted_facts=[], uncovered_references=frozenset({"p0"})
        ),
    )

    assert [fact.text for fact in result.extraction.facts] == [GERMAN_FACT]
    assert len(responses.requests) == 2
