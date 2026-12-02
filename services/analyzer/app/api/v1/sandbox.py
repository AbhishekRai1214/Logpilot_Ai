import logging
from fastapi import APIRouter, HTTPException, status

from app.sandbox.models import TestRunRequest, TestRunResult
from app.sandbox.runner import (
    get_validation_result,
    is_docker_available,
    run_patch_validation,
)

logger = logging.getLogger("logpilot.api.sandbox")
router = APIRouter(tags=["Isolated Test Runner"])


@router.post("/sandbox/run", response_model=TestRunResult)
async def execute_isolated_test_run(request: TestRunRequest) -> TestRunResult:
    """
    Execute tests for an approved patch inside an isolated, disposable container sandbox.
    Guarantees no untrusted code execution directly on the host machine.
    """
    logger.info("Initiating test validation for patch: %s", request.patch_id)
    return await run_patch_validation(request)


@router.get("/sandbox/status/{validation_id}", response_model=TestRunResult)
def get_validation_run_status(validation_id: str) -> TestRunResult:
    """
    Retrieve results of a previous patch test validation run.
    """
    result = get_validation_result(validation_id)
    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Validation run not found: {validation_id}",
        )
    return result


@router.get("/sandbox/health")
def get_sandbox_engine_health():
    """
    Check container engine availability and isolation capabilities on this host.
    """
    available, reason = is_docker_available()
    return {
        "sandbox_available": available,
        "engine": "docker",
        "detail": reason,
        "security_policy": {
            "network_disabled": True,
            "read_only_root": True,
            "memory_limit": "256m",
            "cpu_limit": 1.0,
            "pids_limit": 64,
            "no_host_execution": True,
        },
    }
