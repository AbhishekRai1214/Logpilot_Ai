"""Validation runs repository — database access for the `validation_runs` table."""
import logging
from typing import List, Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ValidationRunRow

logger = logging.getLogger("logpilot.db.validations")

MAX_STORED_OUTPUT_BYTES = 16 * 1024  # 16 KB limit per stream in the database


def _bound_for_storage(text: Optional[str]) -> Optional[str]:
    """
    Enforce a hard 16KB storage limit on stdout/stderr.
    This is a secondary safeguard — the runner already bounds output at capture time.
    """
    if not text:
        return text
    encoded = text.encode("utf-8")
    if len(encoded) <= MAX_STORED_OUTPUT_BYTES:
        return text
    return encoded[:MAX_STORED_OUTPUT_BYTES].decode("utf-8", errors="ignore") + "\n...[db truncated]"


async def save(
    db: AsyncSession,
    *,
    validation_id: str,
    patch_id: str,
    status: str,
    duration_ms: Optional[float],
    exit_code: Optional[int],
    stdout: Optional[str],
    stderr: Optional[str],
    test_summary: Optional[dict],
    timeout_seconds: float,
    sandbox_available: bool,
    error_message: Optional[str],
) -> ValidationRunRow:
    """
    Persist a validation run result.
    Uses merge() so retried runs update the existing record rather than
    creating duplicates.
    """
    row = ValidationRunRow(
        id=validation_id,
        patch_id=patch_id,
        status=status,
        duration_ms=duration_ms,
        exit_code=exit_code,
        stdout=_bound_for_storage(stdout),
        stderr=_bound_for_storage(stderr),
        test_summary=test_summary,
        timeout_seconds=timeout_seconds,
        sandbox_available=sandbox_available,
        error_message=error_message,
    )
    await db.merge(row)
    await db.flush()
    logger.info("Saved validation run %s with status=%s", validation_id, status)
    return row


async def get_by_id(db: AsyncSession, validation_id: str) -> Optional[ValidationRunRow]:
    """Fetch a validation run by its ID."""
    result = await db.execute(
        select(ValidationRunRow).where(ValidationRunRow.id == validation_id)
    )
    return result.scalar_one_or_none()


async def list_for_patch(
    db: AsyncSession,
    patch_id: str,
    *,
    limit: int = 10,
    offset: int = 0,
) -> List[ValidationRunRow]:
    """List validation runs for a patch, most recent first."""
    result = await db.execute(
        select(ValidationRunRow)
        .where(ValidationRunRow.patch_id == patch_id)
        .order_by(ValidationRunRow.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all())
