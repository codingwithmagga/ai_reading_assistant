import logging
from collections.abc import Iterator
from contextlib import contextmanager
from logging.handlers import TimedRotatingFileHandler

from app.config import Settings

LOG_FILE_NAME = "backend.log"
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
# Uvicorn's own logger does not propagate to the root logger; its access logger
# stays out of the file because the container health check calls it every few seconds.
UVICORN_LOGGER_NAME = "uvicorn"


@contextmanager
def configure_logging(settings: Settings) -> Iterator[None]:
    """Route application logs to the console and, with a log directory, to daily files.

    The file starts anew at midnight; files older than the retention period are deleted.
    """
    root = logging.getLogger()
    uvicorn_logger = logging.getLogger(UVICORN_LOGGER_NAME)
    previous_level = root.level
    formatter = logging.Formatter(LOG_FORMAT)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)
    file_handler = _file_handler(settings, formatter)
    if file_handler is not None:
        root.addHandler(file_handler)
        uvicorn_logger.addHandler(file_handler)
    root.setLevel(settings.log_level)
    try:
        yield
    finally:
        root.setLevel(previous_level)
        root.removeHandler(console_handler)
        if file_handler is not None:
            root.removeHandler(file_handler)
            uvicorn_logger.removeHandler(file_handler)
            file_handler.close()


def _file_handler(
    settings: Settings, formatter: logging.Formatter
) -> TimedRotatingFileHandler | None:
    if settings.log_dir is None:
        return None
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    handler = TimedRotatingFileHandler(
        settings.log_dir / LOG_FILE_NAME,
        when="midnight",
        backupCount=settings.log_retention_days,
        encoding="utf-8",
    )
    handler.setFormatter(formatter)
    return handler
