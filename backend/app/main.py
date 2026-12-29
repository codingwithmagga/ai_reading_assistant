import asyncio
import logging
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.automatic_backup import AutomaticBackups
from app.automatic_backup import router as automatic_backup_router
from app.backup import router as backup_router
from app.book_queries import router as book_queries_router
from app.books import router as books_router
from app.books import run_extraction_queue_background
from app.config import get_settings
from app.database import SessionLocal
from app.database import engine as database_engine
from app.entity_links import router as entity_links_router
from app.extraction_jobs import recover_interrupted_extraction_jobs
from app.logging_setup import configure_logging
from app.series import router as series_router

logger = logging.getLogger(__name__)

_WAITING_JOBS_CHECK_SECONDS = 60
_BACKUP_CHECK_SECONDS = 60


async def _continue_waiting_jobs(bind: Engine | None) -> None:
    """Run the queue regularly, so jobs continue once the provider's usage limit resets."""
    while True:
        await asyncio.sleep(_WAITING_JOBS_CHECK_SECONDS)
        try:
            await asyncio.to_thread(run_extraction_queue_background, bind)
        except SQLAlchemyError:
            # A locked database must not end the checks for good.
            logger.exception("Checking for waiting extraction jobs failed.")


async def _run_automatic_backups(backups: AutomaticBackups) -> None:
    while True:
        await asyncio.to_thread(backups.run_if_due)
        await asyncio.sleep(_BACKUP_CHECK_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    with configure_logging(settings):
        upload_temp_dir = settings.upload_temp_dir
        upload_temp_dir.mkdir(parents=True, exist_ok=True)
        previous_temp_dir = tempfile.tempdir
        tempfile.tempdir = str(upload_temp_dir)
        recovery_tasks: set[asyncio.Task[None]] = set()
        app.state.extraction_recovery_tasks = recovery_tasks
        test_engine = getattr(app.state, "test_engine", None)
        startup_session_factory = (
            sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
            if test_engine is not None
            else SessionLocal
        )
        with startup_session_factory() as session:
            interrupted_jobs = recover_interrupted_extraction_jobs(session)
        if interrupted_jobs:
            task = asyncio.create_task(
                asyncio.to_thread(
                    run_extraction_queue_background,
                    test_engine,
                )
            )
            recovery_tasks.add(task)
            task.add_done_callback(recovery_tasks.discard)
        waiting_jobs_task = asyncio.create_task(_continue_waiting_jobs(test_engine))
        recovery_tasks.add(waiting_jobs_task)
        automatic_backups = AutomaticBackups(
            engine=test_engine if test_engine is not None else database_engine,
            directory=settings.backup_dir,
            interval=timedelta(hours=settings.backup_interval_hours),
            keep=settings.backup_keep,
        )
        app.state.automatic_backups = automatic_backups
        if automatic_backups.enabled:
            recovery_tasks.add(asyncio.create_task(_run_automatic_backups(automatic_backups)))
        try:
            yield
        finally:
            for task in list(recovery_tasks):
                task.cancel()
            if recovery_tasks:
                await asyncio.gather(*recovery_tasks, return_exceptions=True)
            tempfile.tempdir = previous_temp_dir


app = FastAPI(
    title="Spoilerfreier Lesebegleiter",
    lifespan=lifespan,
    root_path="/api",
)
app.include_router(backup_router)
app.include_router(automatic_backup_router)
app.include_router(books_router)
app.include_router(book_queries_router)
app.include_router(series_router)
app.include_router(entity_links_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
