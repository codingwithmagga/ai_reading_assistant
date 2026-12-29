from collections.abc import Generator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.config import get_settings
from app.database import create_database_engine, get_session
from app.main import app
from app.models import Base

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def no_model_access(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Keep a developer's real key and Claude sign-in out of tests, so no test reaches a model."""
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "")
    monkeypatch.setenv("CLAUDE_EXECUTABLE", "no-claude-in-tests")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def no_automatic_backups(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep test databases out of a developer's real backup folder."""
    monkeypatch.setenv("BACKUP_DIR", "")


@pytest.fixture(autouse=True)
def single_extraction_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fake extractors queue one answer per block; second-pass tests turn the pass on."""
    monkeypatch.setenv("EXTRACTION_SECOND_PASS", "false")


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    database_path = (tmp_path / "books.db").as_posix()
    database_url = f"sqlite:///{database_path}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "head")

    engine = create_database_engine(database_url)
    app.state.test_engine = engine
    test_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_session() -> Generator[Session, None, None]:
        with test_session() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    del app.state.test_engine
    engine.dispose()
    get_settings.cache_clear()


@pytest.fixture
def session() -> Generator[Session, None, None]:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db_session:
        yield db_session
    engine.dispose()
