"""Patches repository — database access for the `patches` table."""
import logging
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import PatchRow

logger = logging.getLogger("logpilot.db.patches")


async def save(
    db: AsyncSession,
    *,
    patch_id: str,
    finding_id: str,
    file_path: str,
    diff: str,
    explanation: str,
    original_snippet: str,
    patched_snippet: str,
    original_file_hash: str,
    status: str,
    provider: str,
    is_mock: bool,
) -> PatchRow:
    """
    Persist a newly proposed patch.
    Uses merge() to be idempotent — safe to call multiple times with the
    same patch_id without creating duplicates.
    """
    row = PatchRow(
        id=patch_id,
        finding_id=finding_id,
        file_path=file_path,
        diff=diff,
        explanation=explanation,
        original_snippet=original_snippet,
        patched_snippet=patched_snippet,
        original_file_hash=original_file_hash,
        status=status,
        provider=provider,
        is_mock=is_mock,
    )
    await db.merge(row)
    await db.flush()
    logger.info("Saved patch %s with status=%s", patch_id, status)
    return row


async def update_status(
    db: AsyncSession,
    patch_id: str,
    *,
    new_status: str,
) -> Optional[PatchRow]:
    """
    Update the lifecycle status of a patch.
    Returns None if the patch doesn't exist (caller should return 404).
    """
    row = await get_by_id(db, patch_id)
    if not row:
        logger.warning("update_status: patch not found: %s", patch_id)
        return None

    row.status = new_status
    row.reviewed_at = datetime.now(timezone.utc)
    await db.flush()
    return row


async def get_by_id(db: AsyncSession, patch_id: str) -> Optional[PatchRow]:
    """Fetch a patch by its ID."""
    result = await db.execute(
        select(PatchRow).where(PatchRow.id == patch_id)
    )
    return result.scalar_one_or_none()


async def list_for_finding(
    db: AsyncSession,
    finding_id: str,
    *,
    limit: int = 10,
    offset: int = 0,
) -> List[PatchRow]:
    """List all patches for a finding, most recent first."""
    result = await db.execute(
        select(PatchRow)
        .where(PatchRow.finding_id == finding_id)
        .order_by(PatchRow.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all())
