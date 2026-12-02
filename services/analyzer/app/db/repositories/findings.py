"""
Findings repository — database access for the `findings` table.
"""
import logging
from typing import List, Optional

from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import FindingRow

logger = logging.getLogger("logpilot.db.findings")


async def upsert_many(
    db: AsyncSession,
    scan_id: str,
    findings_data: List[dict],
) -> List[FindingRow]:
    """
    Insert or update all findings for a scan in a single transaction.

    "Upsert" = Update if exists, Insert if it doesn't.
    We use the finding's deterministic ID (e.g. 'f-lp001-calculator.py-13')
    as the primary key, so re-running a scan on the same file doesn't create
    duplicate findings.

    Why delete-then-insert? SQLite and asyncpg both support ON CONFLICT
    but the syntax differs. Delete-then-insert is simpler and correct
    for our use case (findings are always re-derived from the scan).
    """
    if not findings_data:
        return []

    rows = []
    for fd in findings_data:
        # Bound evidence field — never store more than 4KB per finding
        evidence = fd.get("evidence", "") or ""
        if len(evidence.encode("utf-8")) > 4096:
            evidence = evidence.encode("utf-8")[:4096].decode("utf-8", errors="ignore")
            evidence += "\n... [truncated]"

        row = FindingRow(
            id=fd["id"],
            scan_id=scan_id,
            rule_id=fd.get("rule_id", ""),
            category=fd.get("category", ""),
            severity=fd.get("severity", "medium"),
            confidence=fd.get("confidence", "medium"),
            title=fd.get("title", ""),
            description=fd.get("description"),
            remediation=fd.get("remediation"),
            file_path=fd.get("file_path", ""),
            line_start=fd.get("line_start"),
            line_end=fd.get("line_end"),
            column=fd.get("column"),
            evidence=evidence,
            has_logging=fd.get("has_logging", False),
        )
        rows.append(row)

    # Use merge() which does INSERT or UPDATE based on primary key
    for row in rows:
        await db.merge(row)

    await db.flush()
    logger.info("Upserted %d findings for scan %s", len(rows), scan_id)
    return rows


async def get_by_id(db: AsyncSession, finding_id: str) -> Optional[FindingRow]:
    """Fetch a single finding by its ID."""
    result = await db.execute(
        select(FindingRow).where(FindingRow.id == finding_id)
    )
    return result.scalar_one_or_none()


async def list_for_scan(
    db: AsyncSession,
    scan_id: str,
    *,
    severity_filter: Optional[str] = None,
    rule_filter: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
) -> List[FindingRow]:
    """
    List findings for a scan with optional filters and pagination.

    severity_filter: 'CRITICAL', 'HIGH', 'MEDIUM', or 'LOW'
    rule_filter: 'LP001', 'LP002', etc.
    """
    query = select(FindingRow).where(FindingRow.scan_id == scan_id)

    if severity_filter:
        query = query.where(FindingRow.severity == severity_filter.upper())

    if rule_filter:
        query = query.where(FindingRow.rule_id == rule_filter.upper())

    query = query.order_by(FindingRow.line_start).limit(limit).offset(offset)

    result = await db.execute(query)
    return list(result.scalars().all())


async def count_for_scan(
    db: AsyncSession,
    scan_id: str,
    *,
    severity_filter: Optional[str] = None,
) -> int:
    """Count findings for pagination metadata."""
    query = (
        select(func.count())
        .select_from(FindingRow)
        .where(FindingRow.scan_id == scan_id)
    )
    if severity_filter:
        query = query.where(FindingRow.severity == severity_filter.upper())
    result = await db.execute(query)
    return result.scalar_one()


async def get_with_diagnoses_and_patches(
    db: AsyncSession, finding_id: str
) -> Optional[FindingRow]:
    """
    Fetch a finding with its diagnoses and patches eagerly loaded.
    Avoids N+1 queries when building a detailed finding response.
    """
    result = await db.execute(
        select(FindingRow)
        .where(FindingRow.id == finding_id)
        .options(
            selectinload(FindingRow.diagnoses),
            selectinload(FindingRow.patches),
        )
    )
    return result.scalar_one_or_none()
