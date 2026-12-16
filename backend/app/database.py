"""SQLAlchemy database engine, session management, and initialization."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any, Tuple

from sqlalchemy import MetaData, create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.config import get_settings

# Explicit naming convention keeps SQLite/Alembic schema migrations deterministic.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base class for all ORM models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def build_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy engine for the target database URL."""
    url = database_url or get_settings().database_url
    connect_args: dict[str, Any] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    db_engine = create_engine(
        url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )

    if url.startswith("sqlite"):
        @event.listens_for(db_engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection: Any, _: Any) -> None:
            # SQLite disables foreign key enforcement per connection by default.
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return db_engine


engine: Engine = build_engine()
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
    class_=Session,
)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(target_engine: Engine | None = None) -> None:
    """Create database tables idempotently without inserting duplicate rows."""
    # Import ORM models so they are registered with Base.metadata before create_all.
    import backend.app.models  # noqa: F401

    active_engine = target_engine or engine
    _sync_legacy_sqlite_tables(active_engine)
    Base.metadata.create_all(bind=active_engine)


def _sync_legacy_sqlite_tables(active_engine: Engine) -> None:
    """Upgrade empty pre-Module-3/5 SQLite tables if created with older schema."""
    if not str(active_engine.url).startswith("sqlite"):
        return

    with active_engine.begin() as conn:
        for table_name, marker_col in (
            ("evidences", "evidence_id"),
            ("ambulances", "vehicle_id"),
            ("hospitals", "hospital_id"),
        ):
            table_exists = conn.execute(
                text(f"SELECT name FROM sqlite_master WHERE type='table' AND name='{table_name}'")
            ).scalar()
            if not table_exists:
                continue

            cols = {
                row[1]
                for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            }
            if marker_col in cols:
                continue

            row_count = conn.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar() or 0
            if row_count == 0:
                conn.execute(text(f"DROP TABLE {table_name}"))


def check_database_connection(target_engine: Engine | None = None) -> Tuple[bool, str | None]:
    """Verify database connectivity by executing a lightweight SELECT 1 query."""
    active_engine = target_engine or engine
    try:
        with active_engine.connect() as connection:
            result = connection.execute(text("SELECT 1"))
            value = result.scalar()
            if value == 1:
                return True, None
            return False, "Unexpected health probe response."
    except SQLAlchemyError as exc:
        return False, str(exc)
    except Exception as exc:  # pragma: no cover - defensive fallback
        return False, str(exc)
