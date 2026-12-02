"""
Scans repository — database access layer for the `scans` table.
"""
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import ScanRow, FindingRow

logger = logging.getLogger("logpilot.db.scans")


async def create(
    db: AsyncSession,
    *,
    scan_id: str,
    project_id: Optional[str],
    scanner_version: str,
    target_path: str,
) -> ScanRow:
    """
    Create a new scan record in RUNNING state.

    We persist the scan at creation time (before it completes) so that
    if the server restarts mid-scan, the record exists in the database
    with a 'running' status. Monitoring tools can detect these stuck scans.
    """
    scan = ScanRow(
        id=scan_id,
        project_id=project_id,
        status="running",
        scanner_version=scanner_version,
        target_path=target_path,
    )
    db.add(scan)
    await db.flush()
    return scan


async def mark_completed(
    db: AsyncSession,
    *,
    scan_id: str,
    summary: Dict[str, Any],
    errors: List[str],
    warnings: List[str],
    duration_ms: float,
) -> Optional[ScanRow]:
    """
    Update a scan record to COMPLETED status with its final summary.

    This is called after the scanner finishes and all findings have been
    saved. Using a separate update (rather than creating completed scans
    atomically) lets us track partial failures.
    """
    scan = await get_by_id(db, scan_id)
    if not scan:
        logger.warning("Attempted to complete non-existent scan: %s", scan_id)
        return None

    scan.status = "completed"
    scan.completed_at = datetime.now(timezone.utc)
    scan.duration_ms = duration_ms
    scan.summary = summary
    scan.errors = errors
    scan.warnings = warnings

    await db.flush()
    return scan


async def mark_failed(
    db: AsyncSession,
    *,
    scan_id: str,
    error_message: str,
) -> Optional[ScanRow]:
    """Mark a scan as failed with an error message."""
    scan = await get_by_id(db, scan_id)
    if not scan:
        return None

    scan.status = "failed"
    scan.completed_at = datetime.now(timezone.utc)
    scan.errors = [error_message]
    await db.flush()
    return scan


async def get_by_id(db: AsyncSession, scan_id: str) -> Optional[ScanRow]:
    """Fetch a scan by ID. Does NOT eagerly load findings."""
    result = await db.execute(
        select(ScanRow).where(ScanRow.id == scan_id)
    )
    return result.scalar_one_or_none()


async def get_with_findings(db: AsyncSession, scan_id: str) -> Optional[ScanRow]:
    """
    Fetch a scan WITH all its findings in a single SQL query.

    This uses `selectinload` — a SQLAlchemy technique that loads related
    objects in one extra query instead of N+1 individual queries.

    N+1 problem (what we're avoiding):
    - Getting 1 scan then 100 separate queries for each finding = 101 queries
    - Using selectinload: 1 query for scan + 1 query for all findings = 2 queries
    """
    result = await db.execute(
        select(ScanRow)
        .where(ScanRow.id == scan_id)
        .options(selectinload(ScanRow.findings))
    )
    return result.scalar_one_or_none()


async def list_for_project(
    db: AsyncSession,
    project_id: str,
    *,
    status_filter: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> List[ScanRow]:
    """
    List scans for a project with optional status filter and pagination.

    status_filter can be: 'running', 'completed', or 'failed'.
    Ordered by most recent first.
    """
    query = select(ScanRow).where(ScanRow.project_id == project_id)

    if status_filter:
        query = query.where(ScanRow.status == status_filter)

    query = query.order_by(ScanRow.started_at.desc()).limit(limit).offset(offset)

    result = await db.execute(query)
    return list(result.scalars().all())


async def count_for_project(
    db: AsyncSession,
    project_id: str,
    *,
    status_filter: Optional[str] = None,
) -> int:
    """Count total scans for pagination metadata."""
    query = select(func.count()).select_from(ScanRow).where(ScanRow.project_id == project_id)
    if status_filter:
        query = query.where(ScanRow.status == status_filter)
    result = await db.execute(query)
    return result.scalar_one()


async def list_recent(
    db: AsyncSession,
    *,
    limit: int = 10,
    offset: int = 0,
) -> List[ScanRow]:
    """List most recent scans across all projects."""
    result = await db.execute(
        select(ScanRow)
        .order_by(ScanRow.started_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all())


async def count_recent(db: AsyncSession) -> int:
    """Total count of all scans across all projects."""
    result = await db.execute(select(func.count()).select_from(ScanRow))
    return result.scalar_one()
