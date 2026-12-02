"""
Scan History API — read-only endpoints for browsing persisted scan data.

These endpoints let the frontend render the scan history page, showing
real stored data that survived server restarts.
"""
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_db
from app.db.repositories import scans as scan_repo
from app.db.repositories import findings as finding_repo
from app.db.models import ScanRow, FindingRow

logger = logging.getLogger("logpilot.api.history")

router = APIRouter(prefix="/history", tags=["Scan History"])


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic response schemas
# ─────────────────────────────────────────────────────────────────────────────

class ScanSummaryResponse(BaseModel):
    scan_id: str
    project_id: Optional[str]
    status: str
    scanner_version: str
    target_path: str
    started_at: str
    completed_at: Optional[str]
    duration_ms: Optional[float]
    summary: Optional[Dict[str, Any]]
    finding_count: int


class ScanListResponse(BaseModel):
    scans: List[ScanSummaryResponse]
    total: int
    limit: int
    offset: int


class FindingSummaryResponse(BaseModel):
    id: str
    rule_id: str
    severity: str
    confidence: str
    title: str
    file_path: str
    line_start: Optional[int]
    line_end: Optional[int]
    has_logging: bool


class ScanDetailResponse(BaseModel):
    scan_id: str
    project_id: Optional[str]
    status: str
    scanner_version: str
    target_path: str
    started_at: str
    completed_at: Optional[str]
    duration_ms: Optional[float]
    summary: Optional[Dict[str, Any]]
    errors: List[str]
    warnings: List[str]
    findings: List[FindingSummaryResponse]


def _serialize_scan_summary(row: ScanRow) -> ScanSummaryResponse:
    # Count findings from the summary dict if available
    finding_count = 0
    if row.summary:
        finding_count = row.summary.get("total_findings", 0)

    return ScanSummaryResponse(
        scan_id=row.id,
        project_id=row.project_id,
        status=row.status,
        scanner_version=row.scanner_version,
        target_path=row.target_path,
        started_at=row.started_at.isoformat(),
        completed_at=row.completed_at.isoformat() if row.completed_at else None,
        duration_ms=row.duration_ms,
        summary=row.summary,
        finding_count=finding_count,
    )


def _serialize_finding(row: FindingRow) -> FindingSummaryResponse:
    return FindingSummaryResponse(
        id=row.id,
        rule_id=row.rule_id,
        severity=row.severity,
        confidence=row.confidence,
        title=row.title,
        file_path=row.file_path,
        line_start=row.line_start,
        line_end=row.line_end,
        has_logging=row.has_logging,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/scans", response_model=ScanListResponse)
async def list_recent_scans(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
) -> ScanListResponse:
    """
    List the most recent scans across all projects.
    Supports optional status filter: 'running', 'completed', or 'failed'.
    """
    rows = await scan_repo.list_recent(db, limit=limit, offset=offset)
    total = await scan_repo.count_recent(db)
    return ScanListResponse(
        scans=[_serialize_scan_summary(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/scans/{scan_id}", response_model=ScanDetailResponse)
async def get_scan_detail(
    scan_id: str,
    db: AsyncSession = Depends(get_db),
) -> ScanDetailResponse:
    """
    Fetch a scan with all its findings.
    This lets the frontend reopen a previous scan report.
    """
    row = await scan_repo.get_with_findings(db, scan_id)
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scan not found: {scan_id}",
        )

    return ScanDetailResponse(
        scan_id=row.id,
        project_id=row.project_id,
        status=row.status,
        scanner_version=row.scanner_version,
        target_path=row.target_path,
        started_at=row.started_at.isoformat(),
        completed_at=row.completed_at.isoformat() if row.completed_at else None,
        duration_ms=row.duration_ms,
        summary=row.summary,
        errors=row.errors or [],
        warnings=row.warnings or [],
        findings=[_serialize_finding(f) for f in row.findings],
    )


@router.get("/projects/{project_id}/scans", response_model=ScanListResponse)
async def list_project_scans(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
) -> ScanListResponse:
    """List scans for a specific project with pagination and optional status filter."""
    rows = await scan_repo.list_for_project(
        db, project_id, status_filter=status_filter, limit=limit, offset=offset
    )
    total = await scan_repo.count_for_project(
        db, project_id, status_filter=status_filter
    )
    return ScanListResponse(
        scans=[_serialize_scan_summary(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )
