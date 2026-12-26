"""Async SQLite database engine, session factory, and schema initialization."""

from collections.abc import AsyncGenerator

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base declarative class for all SQLite ORM models."""


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    """Return or initialize the async SQLAlchemy engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.resolved_database_url,
            echo=False,
            future=True,
        )

        if settings.resolved_database_url.startswith("sqlite"):
            is_serverless = settings.is_serverless

            @event.listens_for(_engine.sync_engine, "connect")
            def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                if not is_serverless:
                    cursor.execute("PRAGMA journal_mode=WAL")
                cursor.close()

    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return or initialize the async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


async def _ensure_owner_columns(conn) -> None:
    """Idempotently migrate owner_id and vector_namespace columns on existing SQLite tables."""
    for table in ("conversations", "documents"):
        result = await conn.execute(text(f"PRAGMA table_info({table})"))
        columns = {row[1] for row in result.fetchall()}
        if columns and "owner_id" not in columns:
            await conn.execute(
                text(
                    f"ALTER TABLE {table} "
                    "ADD COLUMN owner_id VARCHAR(120) NOT NULL DEFAULT 'local-default'"
                )
            )
            await conn.execute(
                text(f"CREATE INDEX IF NOT EXISTS ix_{table}_owner_id ON {table} (owner_id)")
            )
        if table == "documents" and "pinecone_namespace" in columns and "vector_namespace" not in columns:
            await conn.execute(
                text("ALTER TABLE documents RENAME COLUMN pinecone_namespace TO vector_namespace")
            )


async def init_db() -> None:
    """Ensure SQLite tables and required columns exist."""
    from app.models import conversation, document  # noqa: F401

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if get_settings().resolved_database_url.startswith("sqlite"):
            await _ensure_owner_columns(conn)


async def check_db_health() -> bool:
    """Execute a lightweight query to verify SQLite connectivity."""
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    async with get_session_factory()() as session:
        yield session


async def close_db() -> None:
    """Dispose the database engine cleanly on shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None
