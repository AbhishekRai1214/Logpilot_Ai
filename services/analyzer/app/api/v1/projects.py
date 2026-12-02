"""
Projects API — CRUD endpoints for managing LogPilot AI projects.

A "project" groups multiple scans of the same codebase together.
Think of it like a folder in a file manager.

All endpoints return consistent JSON shapes with no secrets or
raw filesystem paths exposed to untrusted callers.
"""
import logging
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_db
from app.db.repositories import projects as project_repo
from app.db.models import ProjectRow

logger = logging.getLogger("logpilot.api.projects")

router = APIRouter(prefix="/projects", tags=["Projects"])


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic schemas (request/response shapes)
# ─────────────────────────────────────────────────────────────────────────────

class ProjectCreate(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=200)
    allowed_root: str = Field(..., min_length=1, max_length=1000)
    description: Optional[str] = Field(None, max_length=2000)


class ProjectResponse(BaseModel):
    id: str
    display_name: str
    description: Optional[str]
    created_at: str
    updated_at: str
    # Note: allowed_root is intentionally omitted — it contains a filesystem path
    # that should not be exposed to frontend clients.

    model_config = {"from_attributes": True}


class ProjectListResponse(BaseModel):
    projects: List[ProjectResponse]
    total: int
    limit: int
    offset: int


def _serialize_project(row: ProjectRow) -> ProjectResponse:
    """Convert a database row to an API response object."""
    return ProjectResponse(
        id=row.id,
        display_name=row.display_name,
        description=row.description,
        created_at=row.created_at.isoformat(),
        updated_at=row.updated_at.isoformat(),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    body: ProjectCreate,
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    """
    Create a new project.

    Returns 409 Conflict if a project with the same name already exists.
    """
    try:
        row = await project_repo.create(
            db,
            display_name=body.display_name,
            allowed_root=body.allowed_root,
            description=body.description,
        )
        await db.commit()
        return _serialize_project(row)
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A project named {body.display_name!r} already exists.",
        )


@router.get("", response_model=ProjectListResponse)
async def list_projects(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> ProjectListResponse:
    """List all projects with pagination."""
    rows = await project_repo.list_all(db, limit=limit, offset=offset)
    total = await project_repo.count_all(db)
    return ProjectListResponse(
        projects=[_serialize_project(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: str,
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    """Fetch a single project by ID."""
    row = await project_repo.get_by_id(db, project_id)
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project not found: {project_id}",
        )
    return _serialize_project(row)
