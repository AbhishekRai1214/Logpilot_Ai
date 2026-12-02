"""
Database engine and session factory for LogPilot AI.

Beginner note — What is an "engine"?
──────────────────────────────────────
An "engine" is SQLAlchemy's connection to the database. It holds
the database URL (e.g. sqlite:///logpilot.db) and manages a pool
of connections so the app doesn't open a new connection for every
single request.

What is a "session"?
──────────────────────
A session is a single unit of work against the database. You open
a session, read or write data, then commit (save) or rollback (undo).
Think of it like a shopping cart — you add items (changes), then
check out (commit), or empty the cart (rollback) if something fails.

We use `async_sessionmaker` because FastAPI is async — it handles many
requests at the same time. Normal sync database calls would freeze the
server while waiting for the database. Async calls let the server keep
handling other requests while waiting.
"""
import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

logger = logging.getLogger("logpilot.db.engine")

# ─────────────────────────────────────────────────────────────
# Engine creation
# ─────────────────────────────────────────────────────────────
# The engine is a module-level singleton — created once when the
# application starts and reused for every request.

def _make_engine() -> AsyncEngine:
    """
    Creates the SQLAlchemy async engine from the configured DATABASE_URL.

    SQLite notes (local dev):
    - `check_same_thread=False` is required for async SQLite; aiosqlite
      handles thread-safety internally.
    - `pool_pre_ping=True` tests the connection before using it, which
      prevents "connection closed" errors after idle periods.

    PostgreSQL notes (production):
    - asyncpg is used automatically when the URL starts with
      postgresql+asyncpg://
    - pool_size and max_overflow control concurrent connections.
    """
    url = settings.DATABASE_URL

    # SQLite-specific connection arguments
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    engine = create_async_engine(
        url,
        echo=settings.DEBUG,          # Logs SQL queries in development — set False in prod
        pool_pre_ping=True,            # Validates connections before use
        connect_args=connect_args,
    )
    logger.info("Database engine created: %s", url.split("@")[-1])  # Don't log credentials
    return engine


# Module-level singleton engine and session factory
engine: AsyncEngine = _make_engine()

# `async_sessionmaker` is a factory that creates AsyncSession objects.
# expire_on_commit=False means objects returned from a committed transaction
# don't expire immediately — useful so you can still read their attributes
# after the session closes.
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


# ─────────────────────────────────────────────────────────────
# FastAPI dependency: get_db
# ─────────────────────────────────────────────────────────────
# This is a FastAPI "dependency" — a function you inject into route
# handlers with `Depends(get_db)`. It opens a session, yields it
# to your route, then always closes it when the request finishes.
#
# The `try/finally` pattern guarantees the session is closed even
# if your route handler raises an exception.

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that provides a database session per request.

    Usage in a route:
        @router.get("/items")
        async def list_items(db: AsyncSession = Depends(get_db)):
            result = await db.execute(select(ItemRow))
            return result.scalars().all()
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@asynccontextmanager
async def get_db_context() -> AsyncGenerator[AsyncSession, None]:
    """
    Context manager variant for use in non-request contexts (startup, tests, services).

    Usage:
        async with get_db_context() as db:
            await repo.save(db, entity)
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def create_all_tables() -> None:
    """
    Creates all tables if they don't exist.
    Used for local development and testing only.
    In production, use Alembic migrations instead.
    """
    # Import models here to ensure their table definitions are registered
    # on the metadata before we try to create them.
    from app.db import models  # noqa: F401 — side-effect import registers ORM tables

    async with engine.begin() as conn:
        from app.db.models import Base
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables created (or already exist).")


async def dispose_engine() -> None:
    """Cleanly close all database connections. Called on application shutdown."""
    await engine.dispose()
    logger.info("Database engine disposed.")
