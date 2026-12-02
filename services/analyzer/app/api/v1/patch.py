import logging
from fastapi import APIRouter, HTTPException, status

from app.patch.models import (
    PatchActionRequest,
    PatchRequest,
    ProposedPatch,
)
from app.patch.service import (
    get_patch_by_id,
    handle_patch_action,
    propose_patch,
)

logger = logging.getLogger("logpilot.api.patch")
router = APIRouter(tags=["Patch Generator"])


@router.post("/patch/generate", response_model=ProposedPatch)
async def generate_logging_patch(request: PatchRequest) -> ProposedPatch:
    """
    Generate a surgical diagnostic logging patch in unified diff format.
    Does NOT modify the file on disk. Performs in-memory AST syntax validation.
    """
    logger.info("Generating logging patch for finding: %s in %s", request.finding_id, request.file_path)
    return await propose_patch(request)


@router.post("/patch/action", response_model=ProposedPatch)
async def execute_patch_action(request: PatchActionRequest) -> ProposedPatch:
    """
    Execute developer action: 'approve' (applies to file), 'reject' (discards),
    or 'validate' (verifies freshness and AST syntax).
    """
    logger.info("Processing action '%s' for patch %s", request.action, request.patch_id)
    return handle_patch_action(request)


@router.get("/patch/{patch_id}", response_model=ProposedPatch)
def get_patch_status(patch_id: str) -> ProposedPatch:
    """
    Retrieve current status and diff details of a proposed patch.
    """
    patch = get_patch_by_id(patch_id)
    if not patch:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patch not found: {patch_id}",
        )
    return patch
