import logging
from collections.abc import Generator
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.logging_setup import configure_logging


@pytest.fixture
def restore_root_logger() -> Generator[None, None, None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    for handler in root.handlers:
        if handler not in handlers:
            handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)


def _fresh_logger(name: str) -> logging.Logger:
    """A logger no earlier test created: in-process migrations disable existing loggers."""
    return logging.getLogger(f"app.log_setup_check.{name}")


def _file_handlers() -> list[TimedRotatingFileHandler]:
    return [
        handler
        for handler in logging.getLogger().handlers
        if isinstance(handler, TimedRotatingFileHandler)
    ]


@pytest.mark.usefixtures("restore_root_logger")
def test_logs_are_written_to_a_daily_file_kept_for_the_retention_period(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    settings = Settings(_env_file=None, log_dir=log_dir, log_retention_days=14)

    with configure_logging(settings):
        _fresh_logger("file").info("Extraction started for %s", "book-1")
        [handler] = _file_handlers()
        handler.flush()

        assert handler.when == "MIDNIGHT"
        assert handler.backupCount == 14
        content = (log_dir / "backend.log").read_text(encoding="utf-8")
        assert "INFO app.log_setup_check.file: Extraction started for book-1" in content


@pytest.mark.usefixtures("restore_root_logger")
def test_info_messages_are_shown_on_the_console_without_a_log_directory(
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = Settings(_env_file=None, log_dir=None)

    with configure_logging(settings):
        logger = _fresh_logger("console")
        logger.info("EPUB navigation applied")
        logger.debug("hidden detail")

        assert _file_handlers() == []
    console = capsys.readouterr().err
    assert "INFO app.log_setup_check.console: EPUB navigation applied" in console
    assert "hidden detail" not in console


@pytest.mark.usefixtures("restore_root_logger")
def test_uvicorn_messages_reach_the_log_file(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, log_dir=tmp_path)
    uvicorn_logger = logging.getLogger("uvicorn.error")
    uvicorn_logger.setLevel(logging.INFO)

    with configure_logging(settings):
        uvicorn_logger.error("Exception in ASGI application")
        for handler in _file_handlers():
            handler.flush()

        content = (tmp_path / "backend.log").read_text(encoding="utf-8")
        assert "ERROR uvicorn.error: Exception in ASGI application" in content


@pytest.mark.usefixtures("restore_root_logger")
def test_leaving_the_configuration_removes_its_handlers(tmp_path: Path) -> None:
    root = logging.getLogger()
    handlers_before = list(root.handlers)
    uvicorn_handlers_before = list(logging.getLogger("uvicorn").handlers)

    with configure_logging(Settings(_env_file=None, log_dir=tmp_path)):
        assert len(root.handlers) > len(handlers_before)

    assert root.handlers == handlers_before
    assert logging.getLogger("uvicorn").handlers == uvicorn_handlers_before


@pytest.fixture
def client_with_log_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> tuple[TestClient, Path]:
    log_dir = tmp_path / "app-logs"
    monkeypatch.setenv("LOG_DIR", str(log_dir))
    return request.getfixturevalue("client"), log_dir


@pytest.mark.usefixtures("restore_root_logger")
def test_running_application_writes_its_log_file(
    client_with_log_dir: tuple[TestClient, Path],
) -> None:
    client, log_dir = client_with_log_dir

    assert client.get("/health").status_code == 200
    _fresh_logger("application").warning("Upload rejected")
    for handler in _file_handlers():
        handler.flush()

    content = (log_dir / "backend.log").read_text(encoding="utf-8")
    assert "WARNING app.log_setup_check.application: Upload rejected" in content


def test_log_settings_have_safe_defaults_and_limits() -> None:
    settings = Settings(_env_file=None)

    assert settings.log_dir is None
    assert settings.log_retention_days == 14
    assert settings.log_level == "INFO"
    assert Settings(_env_file=None, log_dir="").log_dir is None
    with pytest.raises(ValueError):
        Settings(_env_file=None, log_retention_days=0)
    with pytest.raises(ValueError):
        Settings(_env_file=None, log_level="VERBOSE")
