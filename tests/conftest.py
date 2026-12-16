"""Pytest fixtures for CrashCare AI foundation tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database import Base, get_db, init_db
from backend.app.main import app
from backend.app.services.security import ingestion_rate_limiter


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> Generator[None, None, None]:
    """Ensure rate limiter state never bleeds between tests."""
    ingestion_rate_limiter.reset()
    yield
    ingestion_rate_limiter.reset()


@pytest.fixture()
def temp_db_engine(tmp_path: Path) -> Generator[Engine, None, None]:
    """Create an isolated temporary SQLite database engine for each test."""
    db_file = tmp_path / "test_crashcare.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    init_db(target_engine=test_engine)
    try:
        yield test_engine
    finally:
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


@pytest.fixture()
def db_session(temp_db_engine: Engine) -> Generator[Session, None, None]:
    """Provide a SQLAlchemy session bound to the temporary SQLite engine."""
    testing_session_local = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=temp_db_engine,
        expire_on_commit=False,
    )
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(
    temp_db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated temporary SQLite DB."""
    testing_session_local = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=temp_db_engine,
        expire_on_commit=False,
    )

    def _override_get_db() -> Generator[Session, None, None]:
        db = testing_session_local()
        try:
            yield db
        finally:
            db.close()

    # Ensure /health probes the isolated test engine rather than workspace DB.
    monkeypatch.setattr("backend.app.main.engine", temp_db_engine, raising=False)
    monkeypatch.setattr(
        "backend.app.main.check_database_connection",
        lambda target_engine=None: _probe(target_engine or temp_db_engine),
    )

    from backend.app.database import check_database_connection as real_probe

    def _probe(engine_override: Engine) -> tuple[bool, str | None]:
        return real_probe(target_engine=engine_override)

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
