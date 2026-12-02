import logging
import os
import time
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.scanner.engine import CodeScanner
from app.scanner.models import ScanReport
from app.db.engine import get_db
from app.db.repositories import scans as scan_repo
from app.db.repositories import findings as finding_repo
from app.db.repositories import projects as project_repo

logger = logging.getLogger("logpilot.api.scan")
router = APIRouter(tags=["Scanner"])


class ScanRequest(BaseModel):
    target_path: str = Field(
        ...,
        examples=["examples/buggy-python-project"],
        description="Path to directory or Python file to scan (relative to workspace or within allowed boundary)",
    )
    project_id: str = Field(
        default="default",
        description="Project ID to associate this scan with. Use 'default' to auto-create the default project.",
    )


def get_allowed_root() -> Path:
    """
    Resolve the boundary root for all file scanning operations.
    Prevents path traversal attacks to sensitive host files.
    """
    if settings.ALLOWED_BASE_DIR:
        return Path(settings.ALLOWED_BASE_DIR).resolve()

    # app/api/v1/scan.py -> v1 -> api -> app -> analyzer -> services -> LogpilotAi root (parents[5])
    current_file = Path(__file__).resolve()
    repo_root = current_file.parents[5]
    return repo_root


def validate_and_resolve_path(raw_path: str, allowed_root: Path) -> Path:
    """
    Sanitize and enforce boundary constraints on the target path.
    """
    clean_path = raw_path.strip().replace("\x00", "")  # Strip null bytes

    if not clean_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target path cannot be empty.",
        )

    # Resolve relative paths against the allowed root
    p = Path(clean_path)
    if not p.is_absolute():
        resolved = (allowed_root / p).resolve()
    else:
        resolved = p.resolve()

    # Enforce containment: Target must be inside or equal to the allowed root
    try:
        resolved.relative_to(allowed_root)
    except ValueError:
        logger.warning(
            "Security: Path traversal attempt blocked for path: '%s' against root '%s'",
            raw_path,
            allowed_root,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Target path must reside within the authorized workspace.",
        )

    if not resolved.exists():
        # Fallback: search within authorized workspace subdirectories (excluding venvs/node_modules/git)
        matches = list(allowed_root.glob(f"**/{p.name}"))
        valid = [
            m for m in matches
            if not any(part in (".venv", "venv", "node_modules", ".git", ".next", "__pycache__") for part in m.parts)
        ]
        if valid:
            resolved = valid[0]

    if not resolved.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Target path does not exist: {clean_path}",
        )

    return resolved


@router.post("/scan", response_model=ScanReport)
async def scan_codebase(
    request: ScanRequest,
    db: AsyncSession = Depends(get_db),
) -> ScanReport:
    """
    Deterministically scan an approved Python repository or file for missing, swallowed,
    or empty exception logging with security boundary validation.

    Now persists the scan and all findings to the database so history survives restarts.
    The existing API response contract (ScanReport shape) is preserved unchanged.
    """
    allowed_root = get_allowed_root()
    target_path = validate_and_resolve_path(request.target_path, allowed_root)

    # Resolve project — if "default" or not found, use the auto-created default project.
    # This is a best-effort operation: if DB is unavailable, we still run the scan.
    project_id: str | None = None
    try:
        if request.project_id and request.project_id != "default":
            proj = await project_repo.get_by_id(db, request.project_id)
            project_id = proj.id if proj else None
        if not project_id:
            default_proj = await project_repo.get_or_create_default(db, str(allowed_root))
            await db.commit()
            project_id = default_proj.id
    except Exception as exc:
        logger.warning("Could not resolve project (continuing without DB): %s", exc)

    # Run the scanner
    scanner = CodeScanner(str(target_path))
    report: ScanReport = scanner.run()

    # Persist scan and findings — best-effort (DB failure does not fail the scan response)
    try:
        # 1. Create scan record in RUNNING state
        await scan_repo.create(
            db,
            scan_id=report.scan_id,
            project_id=project_id,
            scanner_version=report.scanner_version,
            target_path=str(request.target_path),
        )

        # 2. Persist findings (upsert — idempotent on retry)
        findings_data = [f.model_dump() for f in report.findings]
        await finding_repo.upsert_many(db, report.scan_id, findings_data)

        # 3. Mark scan completed with summary
        summary_dict = report.summary.model_dump() if report.summary else {}
        await scan_repo.mark_completed(
            db,
            scan_id=report.scan_id,
            summary=summary_dict,
            errors=report.errors or [],
            warnings=report.warnings or [],
            duration_ms=report.duration_ms or 0.0,
        )

        await db.commit()
        logger.info("Persisted scan %s with %d findings", report.scan_id, len(report.findings))

    except Exception as exc:
        logger.error("Failed to persist scan %s: %s", report.scan_id, exc)
        try:
            await db.rollback()
        except Exception:
            pass
        # Return the scan result anyway — persistence failure is logged but not fatal

    return report
