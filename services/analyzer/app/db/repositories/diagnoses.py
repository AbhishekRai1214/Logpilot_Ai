"""Diagnoses repository — database access for the `diagnoses` table."""
import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DiagnosisRow

logger = logging.getLogger("logpilot.db.diagnoses")


async def save(
    db: AsyncSession,
    *,
    finding_id: str,
    provider: str,
    is_mock: bool,
    summary: str,
    likely_cause: str,
    evidence_text: str,
    limitations: str,
    logging_recommendation: str,
    recommended_actions: list,
) -> DiagnosisRow:
    """
    Persist a diagnosis result.
    Note: API keys and raw credential data must NEVER be passed here.
    The diagnosis service should redact secrets before calling this function.
    """
    row = DiagnosisRow(
        finding_id=finding_id,
        provider=provider,
        is_mock=is_mock,
        summary=summary,
        likely_cause=likely_cause,
        evidence_text=evidence_text,
        limitations=limitations,
        logging_recommendation=logging_recommendation,
        recommended_actions=recommended_actions,
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return row


async def get_latest_for_finding(
    db: AsyncSession, finding_id: str
) -> Optional[DiagnosisRow]:
    """
    Return the most recently created diagnosis for a finding.
    A finding can have multiple diagnoses (e.g. retried with different providers)
    but we typically display only the most recent one.
    """
    result = await db.execute(
        select(DiagnosisRow)
        .where(DiagnosisRow.finding_id == finding_id)
        .order_by(DiagnosisRow.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()
