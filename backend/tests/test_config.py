from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import PROJECT_ROOT, Settings


def test_settings_parse_database_and_epub_limits_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:////tmp/books.db")
    monkeypatch.setenv("UPLOAD_TEMP_DIR", "/tmp/custom-uploads")
    monkeypatch.setenv("EPUB_MAX_UPLOAD_MB", "12")
    monkeypatch.setenv("EPUB_MAX_UNCOMPRESSED_MB", "80")
    monkeypatch.setenv("EPUB_MAX_ARCHIVE_ENTRIES", "1200")

    settings = Settings(_env_file=None)

    assert settings.database_url == "sqlite:////tmp/books.db"
    assert settings.upload_temp_dir == Path("/tmp/custom-uploads")
    assert settings.epub_max_upload_mb == 12
    assert settings.epub_max_upload_bytes == 12 * 1024 * 1024
    assert settings.epub_max_uncompressed_bytes == 80 * 1024 * 1024
    assert settings.epub_max_archive_entries == 1200


def test_settings_resolve_relative_sqlite_path_from_project_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./backend/data/test.db")

    settings = Settings(_env_file=None)

    assert settings.database_url == (
        f"sqlite:///{(PROJECT_ROOT / 'backend/data/test.db').resolve().as_posix()}"
    )


def test_settings_parse_openai_configuration_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-secret")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-test")
    monkeypatch.setenv("OPENAI_SUMMARY_MODEL", "gpt-strong")
    monkeypatch.setenv("OPENAI_MAX_ATTEMPTS", "4")
    monkeypatch.setenv("OPENAI_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("OPENAI_RATE_LIMIT_ATTEMPTS", "4")
    monkeypatch.setenv("OPENAI_RATE_LIMIT_INITIAL_WAIT_SECONDS", "3")
    monkeypatch.setenv("OPENAI_RATE_LIMIT_MAX_WAIT_SECONDS", "10")
    monkeypatch.setenv("EXTRACTION_MAX_PARAGRAPHS_PER_BLOCK", "10")
    monkeypatch.setenv("EXTRACTION_MAX_BLOCK_CHARACTERS", "10000")
    monkeypatch.setenv("APP_OUTPUT_LANGUAGE", "en")

    settings = Settings(_env_file=None)

    assert settings.openai_api_key is not None
    assert settings.openai_api_key.get_secret_value() == "test-secret"
    assert settings.openai_model == "gpt-test"
    assert settings.openai_summary_model == "gpt-strong"
    assert settings.openai_max_attempts == 4
    assert settings.openai_timeout_seconds == 45
    assert settings.rate_limit_waits() == [3, 6, 10]
    assert settings.extraction_max_paragraphs_per_block == 10
    assert settings.extraction_max_block_characters == 10000
    assert settings.app_output_language == "en"


@pytest.mark.parametrize("value", ["", "  "])
def test_settings_treat_an_empty_summary_model_as_unset(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("OPENAI_SUMMARY_MODEL", value)

    assert Settings(_env_file=None).openai_summary_model is None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("EPUB_MAX_UPLOAD_MB", "0"),
        ("EPUB_MAX_UPLOAD_MB", "501"),
        ("EPUB_MAX_UNCOMPRESSED_MB", "-1"),
        ("EPUB_MAX_ARCHIVE_ENTRIES", "0"),
        ("OPENAI_MAX_ATTEMPTS", "0"),
        ("OPENAI_RATE_LIMIT_ATTEMPTS", "0"),
        ("OPENAI_MAX_ATTEMPTS", "6"),
        ("OPENAI_TIMEOUT_SECONDS", "0"),
        ("EXTRACTION_MAX_PARAGRAPHS_PER_BLOCK", "0"),
        ("EXTRACTION_MAX_BLOCK_CHARACTERS", "499"),
        ("APP_OUTPUT_LANGUAGE", " "),
        ("OPENAI_MODEL", " "),
    ],
)
def test_settings_reject_out_of_range_epub_limits(
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    value: str,
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
