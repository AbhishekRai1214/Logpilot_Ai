"""
Projects repository — database access layer for the `projects` table.

All functions take an `AsyncSession` as their first argument.
The session is provided by the FastAPI `get_db` dependency and
guarantees all operations in a single request share the same transaction.
"""
import logging
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.db.models import ProjectRow

logger = logging.getLogger("logpilot.db.projects")


async def create(
    db: AsyncSession,
    *,
    display_name: str,
    allowed_root: str,
    description: Optional[str] = None,
) -> ProjectRow:
    """
    Create a new project and persist it.

    Raises IntegrityError if a project with the same display_name already exists.
    The caller should catch this and return an appropriate HTTP 409 response.
    """
    project = ProjectRow(
        display_name=display_name,
        allowed_root=allowed_root,
        description=description,
    )
    db.add(project)
    try:
        await db.flush()  # Write to DB inside the transaction but don't commit yet
    except IntegrityError as exc:
        await db.rollback()
        raise exc
    await db.refresh(project)  # Reload generated defaults (id, created_at, etc.)
    return project


async def get_by_id(db: AsyncSession, project_id: str) -> Optional[ProjectRow]:
    """Fetch a single project by its UUID. Returns None if not found."""
    result = await db.execute(
        select(ProjectRow).where(ProjectRow.id == project_id)
    )
    return result.scalar_one_or_none()


async def get_by_name(db: AsyncSession, display_name: str) -> Optional[ProjectRow]:
    """Fetch a project by its unique display name."""
    result = await db.execute(
        select(ProjectRow).where(ProjectRow.display_name == display_name)
    )
    return result.scalar_one_or_none()


async def list_all(
    db: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
) -> List[ProjectRow]:
    """
    List all projects, ordered by most recently created first.

    `limit` and `offset` implement pagination:
    - Page 1: offset=0, limit=20
    - Page 2: offset=20, limit=20
    """
    result = await db.execute(
        select(ProjectRow)
        .order_by(ProjectRow.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all())


async def count_all(db: AsyncSession) -> int:
    """Returns the total number of projects (used for pagination metadata)."""
    result = await db.execute(select(func.count()).select_from(ProjectRow))
    return result.scalar_one()


async def get_or_create_default(db: AsyncSession, allowed_root: str) -> ProjectRow:
    """
    Returns the default project (named 'Default Project'), creating it if it
    doesn't exist. Used when a scan is triggered without specifying a project.

    This is an "upsert" pattern — Get-or-Create — common in databases.
    """
    existing = await get_by_name(db, "Default Project")
    if existing:
        return existing

    logger.info("Creating default project for allowed_root: %s", allowed_root)
    return await create(
        db,
        display_name="Default Project",
        allowed_root=str(allowed_root),
        description="Automatically created default project for local development.",
    )
