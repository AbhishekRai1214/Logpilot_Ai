from datetime import datetime, timezone
import hashlib
import logging
from pathlib import Path
from typing import Dict, Optional
import uuid
from fastapi import HTTPException, status

from app.api.v1.scan import get_allowed_root, validate_and_resolve_path
from app.patch.diff_utils import (
    compute_file_hash,
    dry_run_patch,
    generate_unified_diff,
    validate_patch_syntax,
)
from app.patch.models import (
    PatchActionRequest,
    PatchRequest,
    PatchStatus,
    PatchValidationResult,
    ProposedPatch,
)
from app.patch.providers import get_patch_provider

logger = logging.getLogger("logpilot.patch.service")

# In-memory store of proposed patches
_PATCH_STORE: Dict[str, ProposedPatch] = {}
# Retain original file contents for rollback/verification
_ORIGINAL_BACKUPS: Dict[str, str] = {}


def get_patch_by_id(patch_id: str) -> Optional[ProposedPatch]:
    return _PATCH_STORE.get(patch_id)


async def propose_patch(request: PatchRequest) -> ProposedPatch:
    """
    Synthesizes and dry-runs a surgical logging patch without modifying files on disk.
    Enforces security boundary containment and AST syntax verification.
    """
    # 1. Enforce path security boundaries
    allowed_root = get_allowed_root()
    resolved_path = validate_and_resolve_path(request.file_path, allowed_root)

    # 2. Read current file content and fingerprint
    try:
        content = resolved_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        content = resolved_path.read_text(encoding="latin-1")

    file_hash = compute_file_hash(content)

    # 3. Generate patch snippet via active provider (Mock or LLM)
    provider = get_patch_provider()
    orig_snip, patch_snip, explanation, can_apply, refusal = await provider.generate_patch_snippet(
        request, content
    )

    patch_id = f"patch-{uuid.uuid4().hex[:12]}"

    if not can_apply:
        patch = ProposedPatch(
            patch_id=patch_id,
            finding_id=request.finding_id,
            file_path=request.file_path,
            diff="",
            original_snippet=orig_snip,
            patched_snippet=orig_snip,
            explanation=explanation,
            original_file_hash=file_hash,
            status=PatchStatus.REJECTED,
            provider="mock (demo)" if "mock" in str(type(provider)).lower() else "openai",
            is_mock="mock" in str(type(provider)).lower(),
            can_apply_safely=False,
            refusal_reason=refusal or "Patch generation refused due to ambiguous scope.",
            validation=PatchValidationResult(
                is_valid=False,
                syntax_valid=False,
                applies_cleanly=False,
                target_file_exists=True,
                errors=[refusal or "Cannot safely generate patch."],
            ),
        )
        _PATCH_STORE[patch_id] = patch
        return patch

    # 4. Dry-run in memory
    applies_cleanly, patched_text, apply_err = dry_run_patch(content, orig_snip, patch_snip)
    syntax_valid, syntax_err = (False, "Not applied") if not applies_cleanly else validate_patch_syntax(patched_text)

    # 5. Generate unified diff
    diff_text = generate_unified_diff(content, patched_text, request.file_path) if applies_cleanly else ""

    errors = []
    if apply_err:
        errors.append(apply_err)
    if syntax_err:
        errors.append(syntax_err)

    validation = PatchValidationResult(
        is_valid=applies_cleanly and syntax_valid,
        syntax_valid=syntax_valid,
        applies_cleanly=applies_cleanly,
        target_file_exists=True,
        stale_file_detected=False,
        sandbox_available=False,
        sandbox_reason="No isolated container sandbox configured. Code was statically validated in memory without execution.",
        errors=errors,
        warnings=["Dynamic test execution requires container isolation."] if not errors else [],
    )

    patch = ProposedPatch(
        patch_id=patch_id,
        finding_id=request.finding_id,
        file_path=request.file_path,
        diff=diff_text,
        original_snippet=orig_snip,
        patched_snippet=patch_snip,
        explanation=explanation,
        original_file_hash=file_hash,
        status=PatchStatus.PROPOSED,
        provider="mock (demo)" if "mock" in str(type(provider)).lower() else "openai",
        is_mock="mock" in str(type(provider)).lower(),
        can_apply_safely=validation.is_valid,
        refusal_reason=None if validation.is_valid else "Patch dry-run failed validation checks.",
        validation=validation,
    )

    _PATCH_STORE[patch_id] = patch
    _ORIGINAL_BACKUPS[patch_id] = content
    return patch


def handle_patch_action(action_req: PatchActionRequest) -> ProposedPatch:
    """
    Manages human review workflow state transitions: 'approve', 'reject', or 'validate'.
    Enforces stale file detection and prevents unapproved disk modifications.
    """
    patch = get_patch_by_id(action_req.patch_id)
    if not patch:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patch not found: {action_req.patch_id}",
        )

    allowed_root = get_allowed_root()
    resolved_path = validate_and_resolve_path(patch.file_path, allowed_root)

    current_content = resolved_path.read_text(encoding="utf-8")
    current_hash = compute_file_hash(current_content)

    action = action_req.action.lower().strip()

    if action == "reject":
        # Leave original file untouched
        patch.status = PatchStatus.REJECTED
        patch.updated_at = datetime.now(timezone.utc).isoformat()
        logger.info("Patch %s was rejected by developer. File left untouched.", patch.patch_id)
        return patch

    elif action == "validate":
        if patch.status == PatchStatus.APPROVED:
            # The patch was approved and written to disk. Validate the active file on disk.
            syntax_valid, syntax_err = validate_patch_syntax(current_content)
            if syntax_valid:
                patch.status = PatchStatus.VALIDATED
                patch.validation.is_valid = True
                patch.validation.syntax_valid = True
                patch.validation.applies_cleanly = True
                patch.validation.stale_file_detected = False
            else:
                patch.status = PatchStatus.VALIDATION_FAILED
                patch.validation.is_valid = False
                patch.validation.syntax_valid = False
                if syntax_err:
                    patch.validation.errors.append(f"Post-approval syntax error: {syntax_err}")
            patch.updated_at = datetime.now(timezone.utc).isoformat()
            return patch

        # Stale file check for pre-approval validation
        if current_hash != patch.original_file_hash:
            patch.status = PatchStatus.VALIDATION_FAILED
            patch.validation.stale_file_detected = True
            patch.validation.is_valid = False
            patch.validation.errors.append("Target file has been modified externally since patch generation.")
            patch.updated_at = datetime.now(timezone.utc).isoformat()
            return patch

        # Re-run in-memory dry-run and AST check
        applies_cleanly, patched_text, apply_err = dry_run_patch(
            current_content, patch.original_snippet, patch.patched_snippet
        )
        syntax_valid, syntax_err = validate_patch_syntax(patched_text) if applies_cleanly else (False, "Apply failed")

        if applies_cleanly and syntax_valid:
            patch.status = PatchStatus.VALIDATED
            patch.validation.is_valid = True
            patch.validation.syntax_valid = True
            patch.validation.applies_cleanly = True
        else:
            patch.status = PatchStatus.VALIDATION_FAILED
            patch.validation.is_valid = False

        patch.updated_at = datetime.now(timezone.utc).isoformat()
        return patch

    elif action == "approve":
        # Strict pre-requisites for approval
        if current_hash != patch.original_file_hash:
            patch.status = PatchStatus.VALIDATION_FAILED
            patch.updated_at = datetime.now(timezone.utc).isoformat()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Stale file conflict: The target file has been modified externally since the patch was proposed. Please re-generate the patch.",
            )

        applies_cleanly, patched_text, apply_err = dry_run_patch(
            current_content, patch.original_snippet, patch.patched_snippet
        )
        if not applies_cleanly:
            patch.status = PatchStatus.VALIDATION_FAILED
            patch.updated_at = datetime.now(timezone.utc).isoformat()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Patch cannot be applied cleanly: {apply_err}",
            )

        # Write to disk ONLY upon explicit approval
        resolved_path.write_text(patched_text, encoding="utf-8")
        patch.status = PatchStatus.APPROVED
        patch.updated_at = datetime.now(timezone.utc).isoformat()
        logger.info("Patch %s explicitly approved and written to %s", patch.patch_id, patch.file_path)
        return patch

    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown patch action: '{action}'. Must be 'approve', 'reject', or 'validate'.",
        )
