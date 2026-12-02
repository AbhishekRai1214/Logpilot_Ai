import logging
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import get_agent_run, list_agent_runs, run_agent_orchestration
from app.agent.models import (
    AgentOrchestrateRequest,
    AgentRunListResponse,
    AgentRunResult,
    AgentRunStatus,
    AgentStepRecord,
)
from app.db.engine import get_db
from app.db.repositories import agent_runs as agent_run_repo

logger = logging.getLogger("logpilot.api.agent")
router = APIRouter(prefix="/agent", tags=["Agent Orchestration"])


@router.post("/orchestrate", response_model=AgentRunResult)
async def orchestrate_remediation(
    request: AgentOrchestrateRequest,
    db: AsyncSession = Depends(get_db),
) -> AgentRunResult:
    """
    Execute the multi-step LangGraph-style remediation pipeline for a finding:
    1. Retrieve codebase context (AST symbols, logging patterns, callers, tests)
    2. Run AI diagnosis enriched with retrieved context
    3. Synthesize surgical logging patch
    4. Verify patch & AST syntax (with self-healing refinement loop)
    5. Optional isolated sandbox verification
    6. Halt safely at Human Review Gate (never writes unapproved code to disk)
    """
    logger.info(
        "Starting agent orchestration for finding %s (%s:%d)",
        request.finding_id,
        request.file_path,
        request.line_start,
    )
    result = await run_agent_orchestration(request)

    # Best-effort persistence so workflow traces survive server restarts
    try:
        await agent_run_repo.save(
            db,
            run_id=result.run_id,
            finding_id=result.finding_id,
            file_path=request.file_path,
            status=result.status.value,
            current_step=result.current_step,
            attempts=result.attempts,
            total_duration_ms=result.total_duration_ms,
            patch_id=result.patch.patch_id if result.patch else None,
            steps=[s.model_dump() for s in result.steps],
            error=result.error,
        )
        await db.commit()
    except Exception as exc:
        logger.warning("Failed to persist agent run %s (non-fatal): %s", result.run_id, exc)
        try:
            await db.rollback()
        except Exception:
            pass

    return result


@router.get("/runs", response_model=AgentRunListResponse)
async def get_recent_agent_runs(
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> AgentRunListResponse:
    """List recent agent orchestration runs."""
    in_memory = list_agent_runs(limit=limit)
    if in_memory:
        return AgentRunListResponse(runs=in_memory, total=len(in_memory))

    try:
        rows = await agent_run_repo.list_recent(db, limit=limit)
        total = await agent_run_repo.count_all(db)
        runs = [
            AgentRunResult(
                run_id=row.id,
                finding_id=row.finding_id,
                status=AgentRunStatus(row.status),
                current_step=row.current_step,
                steps=[AgentStepRecord(**s) for s in (row.steps or [])],
                attempts=row.attempts,
                total_duration_ms=row.total_duration_ms,
                error=row.error,
                created_at=row.created_at.isoformat(),
                updated_at=row.updated_at.isoformat(),
            )
            for row in rows
        ]
        return AgentRunListResponse(runs=runs, total=total)
    except Exception as exc:
        logger.warning("Failed to query persisted agent runs: %s", exc)
        return AgentRunListResponse(runs=[], total=0)


@router.get("/runs/{run_id}", response_model=AgentRunResult)
async def get_agent_run_detail(
    run_id: str,
    db: AsyncSession = Depends(get_db),
) -> AgentRunResult:
    """Retrieve a specific agent orchestration run trace by ID."""
    cached = get_agent_run(run_id)
    if cached:
        return cached

    try:
        row = await agent_run_repo.get_by_id(db, run_id)
        if row:
            return AgentRunResult(
                run_id=row.id,
                finding_id=row.finding_id,
                status=AgentRunStatus(row.status),
                current_step=row.current_step,
                steps=[AgentStepRecord(**s) for s in (row.steps or [])],
                attempts=row.attempts,
                total_duration_ms=row.total_duration_ms,
                error=row.error,
                created_at=row.created_at.isoformat(),
                updated_at=row.updated_at.isoformat(),
            )
    except Exception as exc:
        logger.warning("Failed to read agent run %s from DB: %s", run_id, exc)

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Agent run not found: {run_id}",
    )
