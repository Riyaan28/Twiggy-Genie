"""Async SQLAlchemy engine and session factory using psycopg v3 (DD-02)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def create_engine_from_url(database_url: str) -> AsyncEngine:
    """Create an async SQLAlchemy engine configured for psycopg v3."""
    return create_async_engine(
        database_url,
        pool_size=5,
        max_overflow=2,
        pool_pre_ping=True,
        pool_recycle=300,
        hide_parameters=True,
        connect_args={"prepare_threshold": None},
        future=True,
    )


def get_engine(settings: Settings | None = None) -> AsyncEngine:
    """Return the singleton async engine."""
    global _engine
    if _engine is None:
        cfg = settings if settings is not None else get_settings()
        _engine = create_engine_from_url(cfg.database_url)
    return _engine


def get_session_factory(settings: Settings | None = None) -> async_sessionmaker[AsyncSession]:
    """Return the singleton async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(settings),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def dispose_engine() -> None:
    """Dispose the global async engine on shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None
