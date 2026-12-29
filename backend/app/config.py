from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, StringConstraints, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]

ModelName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
OptionalModelName = (
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    database_url: str = "sqlite:///./backend/data/reading_assistant.db"
    # Who answers extraction, summary, and check requests.
    ai_provider: Literal["claude", "openai"] = "claude"
    # From `claude setup-token`; unset uses the sign-in of the local Claude Code program.
    claude_code_oauth_token: SecretStr | None = None
    claude_model: ModelName = "claude-sonnet-5-6"
    claude_summary_model: OptionalModelName = None
    # Below "high", Sonnet left whole blocks without facts.
    claude_reasoning_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    claude_timeout_seconds: float = Field(default=300, gt=0, le=1_800)
    claude_executable: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1)
    ] = "claude"
    openai_api_key: SecretStr | None = None
    openai_model: ModelName = "gpt-6-luna"
    # Summaries read only stored facts, so a stronger model costs few tokens here.
    openai_summary_model: OptionalModelName = None
    # The attempts per invalid answer and the connection attempts apply to both providers.
    openai_max_attempts: int = Field(default=3, ge=1, le=5)
    openai_timeout_seconds: float = Field(default=60, gt=0, le=300)
    openai_rate_limit_attempts: int = Field(default=5, ge=1, le=10)
    openai_rate_limit_initial_wait_seconds: float = Field(default=5, ge=0, le=60)
    openai_rate_limit_max_wait_seconds: float = Field(default=60, ge=0, le=300)
    openai_connection_attempts: int = Field(default=3, ge=1, le=5)
    openai_connection_initial_wait_seconds: float = Field(default=5, ge=0, le=60)
    extraction_max_paragraphs_per_block: int = Field(default=20, ge=1, le=200)
    extraction_max_block_characters: int = Field(default=10_000, ge=500, le=100_000)
    # A second request per block fills paragraphs the first one left without a fact.
    extraction_second_pass: bool = True
    # Paragraphs of the chapter sent before a block, for understanding only; 0 sends none.
    extraction_preceding_paragraphs: int = Field(default=5, ge=0, le=20)
    extraction_context_entity_limit: int = Field(default=30, ge=1, le=500)
    extraction_context_main_entity_limit: int = Field(default=8, ge=1, le=100)
    summary_max_words: int = Field(default=400, ge=50, le=2_000)
    summary_entity_limit: int = Field(default=20, ge=1, le=200)
    app_output_language: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=20)
    ] = "de"
    upload_temp_dir: Path = Path("/tmp/reading-assistant-uploads")
    epub_max_upload_mb: int = Field(default=50, ge=1, le=500)
    epub_max_uncompressed_mb: int = Field(default=250, ge=1, le=2_000)
    epub_max_archive_entries: int = Field(default=5_000, ge=1, le=50_000)
    # Unset keeps logs on the console only; Compose points it into the data volume.
    log_dir: Path | None = None
    log_retention_days: int = Field(default=14, ge=1, le=365)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # Unset turns automatic backups off; the directory should lie on another disk.
    backup_dir: Path | None = None
    backup_interval_hours: int = Field(default=24, ge=1, le=8_760)
    backup_keep: int = Field(default=14, ge=1, le=1_000)

    @property
    def extraction_model(self) -> str:
        return self.claude_model if self.ai_provider == "claude" else self.openai_model

    @property
    def summary_model(self) -> str:
        summary_model = (
            self.claude_summary_model
            if self.ai_provider == "claude"
            else self.openai_summary_model
        )
        return summary_model or self.extraction_model

    @property
    def request_timeout_seconds(self) -> float:
        if self.ai_provider == "claude":
            return self.claude_timeout_seconds
        return self.openai_timeout_seconds

    def rate_limit_waits(self) -> list[float]:
        """Waits between rate-limited attempts: doubling, capped at the maximum."""
        return [
            min(
                self.openai_rate_limit_initial_wait_seconds * 2**retry,
                self.openai_rate_limit_max_wait_seconds,
            )
            for retry in range(self.openai_rate_limit_attempts - 1)
        ]

    def connection_waits(self) -> list[float]:
        """Waits between attempts after connection errors or timeouts: doubling."""
        return [
            self.openai_connection_initial_wait_seconds * 2**retry
            for retry in range(self.openai_connection_attempts - 1)
        ]

    @field_validator("openai_summary_model", "claude_summary_model")
    @classmethod
    def empty_summary_model_means_unset(cls, model: str | None) -> str | None:
        return model or None

    @field_validator("log_dir", "backup_dir", mode="before")
    @classmethod
    def empty_directory_means_unset(cls, directory: object) -> object:
        return directory or None

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, database_url: str) -> str:
        if database_url.startswith("sqlite:////"):
            return database_url
        if database_url.startswith("sqlite:///"):
            relative_path = database_url.removeprefix("sqlite:///")
            absolute_path = (PROJECT_ROOT / relative_path).resolve()
            return f"sqlite:///{absolute_path.as_posix()}"
        return database_url

    @property
    def epub_max_upload_bytes(self) -> int:
        return self.epub_max_upload_mb * 1024 * 1024

    @property
    def epub_max_uncompressed_bytes(self) -> int:
        return self.epub_max_uncompressed_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
