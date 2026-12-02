from datetime import datetime, timezone
from typing import Dict
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.config import settings

router = APIRouter(tags=["Health"])


class HealthCheckResponse(BaseModel):
    status: str = Field(..., examples=["ok"])
    service: str = Field(..., examples=["analyzer"])
    version: str = Field(..., examples=["0.1.0"])
    environment: str = Field(..., examples=["development"])
    timestamp: str = Field(..., examples=["2026-10-16T10:00:00Z"])
    checks: Dict[str, str] = Field(
        default_factory=dict,
        examples=[{"ast_parser": "ready", "ai_provider": "mock"}]
    )


@router.get("/health", response_model=HealthCheckResponse)
async def get_health() -> HealthCheckResponse:
    """
    Health check endpoint returning system status, service version,
    and core operational checks.
    """
    return HealthCheckResponse(
        status="ok",
        service="analyzer",
        version=settings.VERSION,
        environment=settings.ENVIRONMENT,
        timestamp=datetime.now(timezone.utc).isoformat(),
        checks={
            "ast_parser": "ready",
            "ai_provider": settings.AI_PROVIDER,
            "cors_configured": "yes" if settings.cors_origins_list else "no"
        }
    )
