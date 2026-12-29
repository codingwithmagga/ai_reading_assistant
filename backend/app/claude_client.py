"""Claude access through the Claude Code program, billed to the owner's Claude plan.

Each request is one `claude -p` run. The program gets no tools, no project files, and no
session on disk: it only answers with JSON that matches the supplied schema.
"""

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from openai.types.responses import ResponseFormatTextJSONSchemaConfigParam, ResponseInputParam

from app.provider_errors import ExtractionConfigurationError, UsageLimitError

# The only variables the program inherits: an ANTHROPIC_API_KEY would be billed to the API
# instead of the plan, and the app's other secrets are none of its business.
_INHERITED_VARIABLES = ("HOME", "PATH", "LANG", "TMPDIR")
# The caller has its own budget for connection errors.
_PROGRAM_RETRIES = "2"
_AUTHENTICATION_STATUSES = {401, 403}
_RETRYABLE_STATUSES = {408, 429}


class ClaudeError(RuntimeError):
    """Claude refused the request; the message holds no book text."""


class ClaudeAuthenticationError(ClaudeError):
    pass


class ClaudeConnectionError(ClaudeError):
    """A timeout, an overload, or a lost connection: worth another attempt."""


@dataclass(frozen=True)
class ClaudeUsage:
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class ClaudeResponse:
    output_text: str
    usage: ClaudeUsage | None


class ClaudeResponsesAdapter:
    """Answers the app's structured requests with `claude -p`."""

    def __init__(
        self, *, executable: str, oauth_token: str | None, effort: str, timeout_seconds: float
    ) -> None:
        self._executable = executable
        self._oauth_token = oauth_token
        self._effort = effort
        self._timeout_seconds = timeout_seconds

    def create(
        self,
        *,
        model: str,
        input: ResponseInputParam,
        text: ResponseFormatTextJSONSchemaConfigParam,
        store: bool,
    ) -> ClaudeResponse:
        messages: list[Any] = list(input)
        system_prompt = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        user_input = "\n\n".join(m["content"] for m in messages if m["role"] != "system")
        command = [
            self._executable,
            "--print",
            "--model",
            model,
            "--effort",
            self._effort,
            "--system-prompt",
            system_prompt,
            "--json-schema",
            json.dumps(text["schema"]),
            "--output-format",
            "stream-json",
            "--verbose",
            "--tools",
            "",
            "--safe-mode",
            "--strict-mcp-config",
        ]
        if not store:
            command.append("--no-session-persistence")
        try:
            # The book text goes through stdin, because arguments are visible in process lists.
            with tempfile.TemporaryDirectory(prefix="claude-") as empty_directory:
                completed = subprocess.run(
                    command,
                    input=user_input,
                    capture_output=True,
                    encoding="utf-8",
                    env=self._environment(),
                    cwd=empty_directory,
                    timeout=self._timeout_seconds,
                    check=False,
                )
        except FileNotFoundError as error:
            raise ExtractionConfigurationError(
                f"Das Programm „{self._executable}“ (Claude Code) wurde nicht gefunden."
            ) from error
        except subprocess.TimeoutExpired:
            # Its message would hold the command with the whole prompt.
            raise ClaudeConnectionError("Claude request timed out.") from None
        return _read_response(completed.stdout, completed.returncode)

    def _environment(self) -> dict[str, str]:
        environment = {
            name: os.environ[name] for name in _INHERITED_VARIABLES if name in os.environ
        }
        environment["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
        environment["CLAUDE_CODE_MAX_RETRIES"] = _PROGRAM_RETRIES
        if self._oauth_token:
            environment["CLAUDE_CODE_OAUTH_TOKEN"] = self._oauth_token
        return environment


def _read_response(output: str, exit_code: int) -> ClaudeResponse:
    result: dict[str, Any] | None = None
    limit: dict[str, Any] | None = None
    for event in _events(output):
        if event.get("type") == "result":
            result = event
        elif event.get("type") == "rate_limit_event":
            info = event.get("rate_limit_info")
            if isinstance(info, dict) and info.get("status") == "rejected":
                limit = info
    if result is None:
        raise ClaudeConnectionError(f"Claude ended without a result (exit code {exit_code}).")

    usage = _usage(result)
    if str(result.get("subtype", "")).startswith("error_"):
        # The program gave up on an answer that fits the schema: an invalid model answer.
        return ClaudeResponse("", usage)
    if result.get("is_error"):
        raise _request_error(result, limit)
    structured_output = result.get("structured_output")
    if structured_output is None:
        return ClaudeResponse("", usage)
    return ClaudeResponse(json.dumps(structured_output, ensure_ascii=False), usage)


def _events(output: str) -> list[dict[str, Any]]:
    events = []
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            # The program may print notices between the events.
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def _usage(result: dict[str, Any]) -> ClaudeUsage | None:
    usage = result.get("usage")
    if not isinstance(usage, dict):
        return None
    return ClaudeUsage(
        # Cached input is reported apart from the other input.
        input_tokens=sum(
            usage.get(key) or 0
            for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        ),
        output_tokens=usage.get("output_tokens") or 0,
    )


def _request_error(result: dict[str, Any], limit: dict[str, Any] | None) -> Exception:
    status = result.get("api_error_status")
    message = str(result.get("result") or "")
    if limit is not None or "hit your" in message:
        resets_at = limit.get("resetsAt") if limit else None
        return UsageLimitError(
            "Das Nutzungslimit des Claude-Abos ist erreicht.",
            resets_at=(
                datetime.fromtimestamp(resets_at, UTC)
                if isinstance(resets_at, int | float)
                else None
            ),
        )
    if result.get("api_error") == "no_credential":
        return ExtractionConfigurationError(
            "CLAUDE_CODE_OAUTH_TOKEN muss für die Kapitel-Extraktion konfiguriert sein."
        )
    if status in _AUTHENTICATION_STATUSES:
        return ClaudeAuthenticationError(f"Claude refused the sign-in (status {status}).")
    if status is None or status in _RETRYABLE_STATUSES or status >= 500:
        return ClaudeConnectionError(f"Claude request failed (status {status}).")
    return ClaudeError(f"Claude request failed (status {status}).")
