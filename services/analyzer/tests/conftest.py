"""
Shared pytest fixtures for database-backed tests.

This conftest.py provides a temporary in-memory SQLite database for every test.
Each test gets a fresh, isolated database that is created and destroyed automatically.

Beginner note — What is conftest.py?
──────────────────────────────────────
conftest.py is a special pytest file. Any fixtures defined here are automatically
available to ALL test files in the same directory and its subdirectories —
no import needed. Think of it as shared infrastructure for your tests.

Beginner note — What is a "fixture"?
─────────────────────────────────────
A fixture is a function that sets up something your test needs (like a database
or a temporary directory) and cleans it up after the test finishes. You use it
by adding its name as a parameter to your test function:

    async def test_something(db_session):
        # db_session is already set up and ready to use
        ...

Beginner note — Why in-memory SQLite?
──────────────────────────────────────
SQLite supports an ":memory:" mode where the entire database exists in RAM
and vanishes when the connection closes. This means:
- Tests are fast (no disk I/O)
- Tests are isolated (each test gets a pristine database)
- No cleanup needed (memory is freed automatically)
- No test data ever touches your real database
"""
import asyncio
from typing import AsyncGenerator

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.db.models import Base


# ─────────────────────────────────────────────────────────────────────────────
# pytest-anyio configuration
# ─────────────────────────────────────────────────────────────────────────────

# This tells pytest-anyio to use asyncio as the backend for all async tests.
pytest_plugins = ("anyio",)


@pytest.fixture(scope="session")
def anyio_backend():
    """Use asyncio for all async test functions."""
    return "asyncio"


# ─────────────────────────────────────────────────────────────────────────────
# Database fixtures
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Provides a fresh in-memory SQLite database session for each test.

    What happens:
    1. Creates a new in-memory SQLite database
    2. Creates all tables (projects, scans, findings, etc.)
    3. Yields the session to your test
    4. Rolls back any changes (cleanup)
    5. Drops all tables
    6. Closes the connection

    The `check_same_thread=False` argument is required for async SQLite.
    """
    # Create a new in-memory engine for this test
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
    )

    # Create all tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Create a session factory
    SessionLocal = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )

    # Provide a session to the test
    async with SessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()

    # Drop all tables and dispose the engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()
