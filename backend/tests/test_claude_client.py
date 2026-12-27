"""Claude answers through a stand-in for the Claude Code program."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.claude_client import (
    ClaudeAuthenticationError,
    ClaudeConnectionError,
    ClaudeError,
)
from app.config import Settings
from app.extraction_schemas import ChapterParagraph
from app.openai_client import RetryingResponsesClient, json_schema_format
from app.openai_extractor import OpenAIChapterExtractor
from app.provider_errors import ExtractionConfigurationError, UsageLimitError
from app.schemas import BookKind

INPUT = [
    {"role": "system", "content": "Extract."},
    {"role": "user", "content": "Geheimer Buchtext"},
    {"role": "user", "content": "Try again."},
]
FORMAT = json_schema_format("answer", {"type": "object", "properties": {}})
RESET = 1_798_409_400
REJECTED = {
    "type": "rate_limit_event",
    "rate_limit_info": {"status": "rejected", "resetsAt": RESET, "rateLimitType": "five_hour"},
}
USAGE = {
    "input_tokens": 2,
    "cache_creation_input_tokens": 30,
    "cache_read_input_tokens": 400,
    "output_tokens": 7,
}


def _result(**changes: object) -> dict[str, object]:
    return {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "",
        "usage": USAGE,
        **changes,
    }


def _failure(status: int | None, message: str = "", **changes: object) -> dict[str, object]:
    return _result(is_error=True, api_error_status=status, result=message, **changes)


class FakeClaude:
    """A program that records its call and prints the given events, one list per run."""

    def __init__(self, directory: Path, *runs: list[dict[str, object]], seconds: float = 0):
        self._directory = directory
        (directory / "runs.json").write_text(json.dumps(runs), "utf-8")
        self.path = directory / "claude"
        self.path.write_text(
            f"""#!{sys.executable}
import json, os, pathlib, sys, time
home = pathlib.Path({str(directory)!r})
number = len(list(home.glob("call-*.json")))
call = {{"arguments": sys.argv[1:], "input": sys.stdin.read(), "environment": dict(os.environ),
        "files": os.listdir()}}
(home / f"call-{{number}}.json").write_text(json.dumps(call))
time.sleep({seconds})
print("a notice that is no event")
for event in json.loads((home / "runs.json").read_text())[number]:
    print(json.dumps(event))
""",
            "utf-8",
        )
        self.path.chmod(0o755)

    def calls(self) -> list[dict]:
        return [
            json.loads(path.read_text("utf-8"))
            for path in sorted(self._directory.glob("call-*.json"))
        ]


def _settings(executable: Path | str, **changes: object) -> Settings:
    return Settings(
        _env_file=None,
        **{
            "ai_provider": "claude",
            "claude_executable": str(executable),
            "claude_code_oauth_token": "plan-token",
            "openai_connection_attempts": 1,
            **changes,
        },
    )


def _create(settings: Settings, waits: list[float] | None = None):
    client = RetryingResponsesClient(
        settings,
        model=settings.extraction_model,
        sleep=(waits if waits is not None else []).append,
    )
    return client.create(input=INPUT, text=FORMAT)


def test_claude_is_the_default_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AI_PROVIDER")

    settings = Settings(_env_file=None)

    assert settings.ai_provider == "claude"
    assert settings.extraction_model == settings.summary_model == "claude-sonnet-5-6"
    assert settings.claude_reasoning_effort == "high"


def test_each_provider_uses_its_own_models_and_timeout() -> None:
    models = {
        "claude_model": "sonnet",
        "claude_summary_model": "opus",
        "claude_timeout_seconds": 200,
        "openai_model": "gpt",
        "openai_summary_model": "",
        "openai_timeout_seconds": 20,
    }
    claude = Settings(_env_file=None, ai_provider="claude", **models)
    openai = Settings(_env_file=None, ai_provider="openai", **models)

    assert (claude.extraction_model, claude.summary_model) == ("sonnet", "opus")
    assert claude.request_timeout_seconds == 200
    assert (openai.extraction_model, openai.summary_model) == ("gpt", "gpt")
    assert openai.request_timeout_seconds == 20


def test_answer_and_all_input_tokens_are_returned(tmp_path: Path) -> None:
    claude = FakeClaude(tmp_path, [_result(structured_output={"name": "Käthe"})])

    response = _create(_settings(claude.path))

    assert json.loads(response.output_text) == {"name": "Käthe"}
    assert response.usage is not None
    assert (response.usage.input_tokens, response.usage.output_tokens) == (432, 7)


def test_program_runs_without_tools_project_files_or_stored_session(tmp_path: Path) -> None:
    claude = FakeClaude(tmp_path, [_result(structured_output={})])

    _create(_settings(claude.path, claude_model="sonnet", claude_reasoning_effort="medium"))

    (call,) = claude.calls()
    arguments = call["arguments"]
    options = dict(zip(arguments, arguments[1:], strict=False))
    assert options["--model"] == "sonnet"
    assert options["--effort"] == "medium"
    assert options["--system-prompt"] == "Extract."
    assert options["--tools"] == ""
    assert json.loads(options["--json-schema"]) == FORMAT["schema"]
    assert {"--safe-mode", "--strict-mcp-config", "--no-session-persistence"} <= set(arguments)
    assert call["files"] == []


def test_book_text_is_sent_on_stdin_only(tmp_path: Path) -> None:
    claude = FakeClaude(tmp_path, [_result(structured_output={})])

    _create(_settings(claude.path))

    (call,) = claude.calls()
    assert call["input"] == "Geheimer Buchtext\n\nTry again."
    assert not any("Geheimer Buchtext" in argument for argument in call["arguments"])


def test_program_gets_the_plan_token_but_no_api_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "would-be-billed")
    monkeypatch.setenv("OPENAI_API_KEY", "other-secret")
    claude = FakeClaude(tmp_path, [_result(structured_output={})])

    _create(_settings(claude.path))

    environment = claude.calls()[0]["environment"]
    assert environment["CLAUDE_CODE_OAUTH_TOKEN"] == "plan-token"
    assert not {"ANTHROPIC_API_KEY", "OPENAI_API_KEY"} & set(environment)


@pytest.mark.parametrize("token", [None, "", " "])
def test_without_a_token_the_local_sign_in_is_used(tmp_path: Path, token: str | None) -> None:
    claude = FakeClaude(tmp_path, [_result(structured_output={})])

    _create(_settings(claude.path, claude_code_oauth_token=token))

    assert "CLAUDE_CODE_OAUTH_TOKEN" not in claude.calls()[0]["environment"]


@pytest.mark.parametrize(
    ("events", "resets_at"),
    [
        ([REJECTED, _failure(429)], datetime.fromtimestamp(RESET, UTC)),
        ([_failure(429, "You've hit your session limit · resets 3:45pm")], None),
    ],
)
def test_reached_plan_limit_is_reported_with_its_reset(
    tmp_path: Path, events: list[dict[str, object]], resets_at: datetime | None
) -> None:
    claude = FakeClaude(tmp_path, events)

    with pytest.raises(UsageLimitError) as raised:
        _create(_settings(claude.path, openai_connection_attempts=3))

    assert raised.value.resets_at == resets_at
    assert len(claude.calls()) == 1


def test_an_answer_counts_even_when_a_limit_is_near(tmp_path: Path) -> None:
    allowed = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed_warning"}}
    claude = FakeClaude(tmp_path, [allowed, _result(structured_output={"a": 1})])

    assert json.loads(_create(_settings(claude.path)).output_text) == {"a": 1}


@pytest.mark.parametrize(
    ("event", "error_type"),
    [
        (_failure(None, api_error="no_credential"), ExtractionConfigurationError),
        (_failure(401), ClaudeAuthenticationError),
        (_failure(403), ClaudeAuthenticationError),
        (_failure(400), ClaudeError),
        (_failure(429, "Request rejected (429)"), ClaudeConnectionError),
        (_failure(529), ClaudeConnectionError),
        (_failure(None), ClaudeConnectionError),
    ],
)
def test_failures_keep_their_cause(
    tmp_path: Path, event: dict[str, object], error_type: type[Exception]
) -> None:
    claude = FakeClaude(tmp_path, [event])

    with pytest.raises(error_type) as raised:
        _create(_settings(claude.path))

    assert type(raised.value) is error_type


def test_connection_errors_are_retried_after_a_wait(tmp_path: Path) -> None:
    claude = FakeClaude(tmp_path, [_failure(529)], [], [_result(structured_output={"a": 1})])
    waits: list[float] = []

    response = _create(
        _settings(
            claude.path,
            openai_connection_attempts=3,
            openai_connection_initial_wait_seconds=2,
        ),
        waits,
    )

    assert json.loads(response.output_text) == {"a": 1}
    assert waits == [2, 4]


def test_timeout_is_a_connection_error_without_book_text(tmp_path: Path) -> None:
    claude = FakeClaude(tmp_path, [], seconds=5)

    with pytest.raises(ClaudeConnectionError) as raised:
        _create(_settings(claude.path, claude_timeout_seconds=0.2))

    assert str(raised.value) == "Claude request timed out."
    assert raised.value.__suppress_context__


def test_missing_program_is_a_configuration_error() -> None:
    with pytest.raises(ExtractionConfigurationError, match="nicht gefunden"):
        _create(_settings("no-such-claude"))


@pytest.mark.parametrize(
    "event", [_result(), _failure(None, subtype="error_max_structured_output_retries")]
)
def test_answer_without_structured_output_is_an_invalid_answer(
    tmp_path: Path, event: dict[str, object]
) -> None:
    valid = {"entities": [], "aliases": [], "facts": [], "relationships": []}
    claude = FakeClaude(tmp_path, [event], [_result(structured_output=valid)])

    response = OpenAIChapterExtractor(_settings(claude.path)).extract_with_usage(
        kind=BookKind.FICTION,
        subject=None,
        chapter_title=None,
        paragraphs=[ChapterParagraph(reference="p0", text="Kurz.")],
        known_entities=[],
    )

    assert response.output_tokens == 14
    assert "previous output was invalid" in claude.calls()[1]["input"]
