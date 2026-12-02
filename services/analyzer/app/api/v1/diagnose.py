import logging
from typing import Dict
from fastapi import APIRouter, HTTPException, status

from app.diagnosis.models import DiagnosisRequest, FindingDiagnosis
from app.diagnosis.providers import (
    ProviderAuthenticationError,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    get_diagnosis_provider,
)

logger = logging.getLogger("logpilot.api.diagnose")
router = APIRouter(tags=["Diagnosis"])

# In-memory cache for recent finding diagnoses to avoid repeated expensive AI calls
_DIAGNOSIS_CACHE: Dict[str, FindingDiagnosis] = {}
MAX_CACHE_ENTRIES = 250


def get_cached_diagnosis(finding_id: str) -> FindingDiagnosis | None:
    return _DIAGNOSIS_CACHE.get(finding_id)


def set_cached_diagnosis(finding_id: str, diagnosis: FindingDiagnosis) -> None:
    if len(_DIAGNOSIS_CACHE) >= MAX_CACHE_ENTRIES:
        # Evict oldest entry (first key in dict)
        oldest_key = next(iter(_DIAGNOSIS_CACHE))
        _DIAGNOSIS_CACHE.pop(oldest_key, None)
    _DIAGNOSIS_CACHE[finding_id] = diagnosis


@router.post("/diagnose", response_model=FindingDiagnosis)
async def diagnose_finding(request: DiagnosisRequest) -> FindingDiagnosis:
    """
    Perform AI-powered diagnostic reasoning on a static analysis finding.
    Returns structured explanation, likely cause, evidence analysis, recommended actions,
    and explicit limitations.
    """
    # 1. Check in-memory cache
    cached = get_cached_diagnosis(request.finding_id)
    if cached:
        logger.info("Serving diagnosis from in-memory cache for finding: %s", request.finding_id)
        return cached

    # 2. Resolve active diagnosis provider (Mock or real LLM)
    provider = get_diagnosis_provider()

    # 3. Execute diagnosis with bounded exception mapping
    try:
        diagnosis = await provider.diagnose(request)
        set_cached_diagnosis(request.finding_id, diagnosis)
        return diagnosis
    except ProviderTimeoutError as exc:
        logger.warning("Diagnosis timeout for finding %s: %s", request.finding_id, exc)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="The AI diagnosis service timed out. Please retry in a moment.",
        )
    except ProviderRateLimitError as exc:
        logger.warning("Diagnosis rate limit for finding %s: %s", request.finding_id, exc)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI service rate limit exceeded. Please wait a moment before requesting another diagnosis.",
        )
    except ProviderAuthenticationError as exc:
        logger.error("Diagnosis authentication error for finding %s: %s", request.finding_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI diagnosis credentials are not configured or invalid. The service has fallen back to demonstration mode.",
        )
    except ProviderError as exc:
        logger.error("Diagnosis provider error for finding %s: %s", request.finding_id, exc)
        raise HTTPException(
            status_code=exc.status_code,
            detail="Failed to generate AI diagnosis from provider. Please check service health.",
        )
    except Exception as exc:
        logger.exception("Unexpected error during diagnosis for finding %s", request.finding_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal error occurred during diagnosis processing.",
        )
