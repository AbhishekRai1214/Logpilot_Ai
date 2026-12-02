"""Agent runs repository — database access for the `agent_runs` table."""
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AgentRunRow

logger = logging.getLogger("logpilot.db.agent_runs")


async def save(
    db: AsyncSession,
    *,
    run_id: str,
    finding_id: str,
    file_path: str,
    status: str,
    current_step: str,
    attempts: int,
    total_duration_ms: float,
    patch_id: Optional[str],
    steps: List[Dict[str, Any]],
    error: Optional[str] = None,
) -> AgentRunRow:
    """Persist an agent orchestration trace using merge() for idempotency."""
    row = AgentRunRow(
        id=run_id,
        finding_id=finding_id,
        file_path=file_path,
        status=status,
        current_step=current_step,
        attempts=attempts,
        total_duration_ms=total_duration_ms,
        patch_id=patch_id,
        steps=steps,
        error=error,
    )
    await db.merge(row)
    await db.flush()
    logger.info("Saved agent run %s with status=%s", run_id, status)
    return row


async def get_by_id(db: AsyncSession, run_id: str) -> Optional[AgentRunRow]:
    """Fetch a persisted agent run by its ID."""
    result = await db.execute(
        select(AgentRunRow).where(AgentRunRow.id == run_id)
    )
    return result.scalar_one_or_none()


async def list_recent(
    db: AsyncSession,
    *,
    limit: int = 20,
    offset: int = 0,
) -> List[AgentRunRow]:
    """List recent agent orchestration runs, newest first."""
    result = await db.execute(
        select(AgentRunRow)
        .order_by(AgentRunRow.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all())


async def count_all(db: AsyncSession) -> int:
    result = await db.execute(select(func.count()).select_from(AgentRunRow))
    return result.scalar_one()
