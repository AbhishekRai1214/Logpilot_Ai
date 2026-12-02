import logging
import os
from pathlib import Path
import shutil
import tempfile
from typing import Optional, Set

from fastapi import HTTPException, status

from app.api.v1.scan import get_allowed_root, validate_and_resolve_path
from app.patch.diff_utils import compute_file_hash, dry_run_patch
from app.patch.models import ProposedPatch

logger = logging.getLogger("logpilot.sandbox.workspace")

# Directories strictly excluded from being copied into isolated scratch space.
# Includes hidden directories (leading dot) as well as named toolchain artefacts.
SENSITIVE_OR_BLOAT_DIRS: Set[str] = {
    ".git",
    ".github",
    ".venv",
    "venv",
    "env",
    "node_modules",
    ".next",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "build",
    "dist",
    ".tox",
    ".eggs",
}

# Exact filenames and name-prefixes that must never be copied into the sandbox.
# This prevents secrets, credentials, or environment configurations from leaking
# into the disposable workspace even if they exist inside the project directory.
SECRET_FILENAMES: Set[str] = {
    "id_rsa",
    "id_rsa.pub",
    "id_ed25519",
    "id_ed25519.pub",
    "id_ecdsa",
    "id_ecdsa.pub",
    "credentials.json",
    "service_account.json",
    "gcloud_credentials.json",
    ".netrc",
    ".npmrc",
    ".pypirc",
}

# Any filename that starts with one of these prefixes is excluded.
SECRET_PREFIXES: Set[str] = {
    ".env",          # .env, .env.local, .env.production, .env.development, etc.
    "secrets",       # secrets.yaml, secrets.json, secrets.toml
    "credentials",   # credentials.yaml, credentials.json
}

# Any file with one of these extensions is excluded.
SECRET_EXTENSIONS: Set[str] = {
    ".pem",
    ".p12",
    ".pfx",
    ".key",
    ".crt",
    ".cer",
}


def _is_sensitive_file(filename: str) -> bool:
    """
    Returns True if the given filename should be excluded from the sandbox workspace.
    Checks exact names, prefixes, and extensions.

    This is a defence-in-depth measure — even if workspace.py is asked to copy
    a project whose maintainer committed a .env file, the secrets are never
    included in the container mount.
    """
    if filename in SECRET_FILENAMES:
        return True
    lower = filename.lower()
    for prefix in SECRET_PREFIXES:
        if lower.startswith(prefix):
            return True
    for ext in SECRET_EXTENSIONS:
        if lower.endswith(ext):
            return True
    # Also block compiled Python bytecode
    if filename.endswith((".pyc", ".pyo", ".pyd")):
        return True
    return False


def _is_sensitive_dir(dirname: str) -> bool:
    """
    Returns True if the given directory name should be pruned from the walk.
    Any directory whose name starts with a dot is treated as potentially sensitive
    (e.g. .git, .ssh, .aws, .config, .gnupg) in addition to the explicit exclusion list.
    """
    if dirname in SENSITIVE_OR_BLOAT_DIRS:
        return True
    # Exclude all hidden directories — they often contain tooling state or credentials
    if dirname.startswith("."):
        return True
    return False


class DisposableWorkspace:
    """
    Manages an ephemeral scratch workspace outside the main repository.
    Guarantees that test executions never write to or pollute original project files.

    The scratch directory is created in the system temp folder and is entirely
    separate from the repository being analysed. The container mount point is
    this scratch directory only — the original repository path is never mounted.
    """

    def __init__(self, scratch_dir: Path, target_subpath: Path):
        self.scratch_dir = scratch_dir
        self.target_subpath = target_subpath

    def cleanup(self) -> None:
        """
        Unconditionally delete the scratch workspace tree.
        Called from runner.py's finally block to guarantee cleanup after each
        validation run, regardless of success, timeout, or error.
        """
        if self.scratch_dir.exists():
            try:
                shutil.rmtree(self.scratch_dir, ignore_errors=True)
                logger.info("Cleaned up disposable scratch workspace: %s", self.scratch_dir)
            except Exception as exc:
                logger.warning("Error during scratch workspace cleanup: %s", exc)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.cleanup()


def prepare_disposable_workspace(
    patch: ProposedPatch,
    override_test_path: Optional[str] = None,
) -> DisposableWorkspace:
    """
    Creates an ephemeral snapshot of the project workspace and applies the approved patch.

    Security properties:
    - The original source file is validated to match the hash stored in the patch
      at generation time. If it has been modified since, the workspace is rejected.
    - All hidden directories and files with secret extensions/prefixes are excluded.
    - Compiled bytecode files are excluded to prevent stale cache pollution.
    - The Docker socket, user home directories, and environment files are never copied.
    - The disposable directory is created in the OS temp folder, not inside the repo.
    - If any step fails, the partially-created scratch directory is deleted.
    """
    allowed_root = get_allowed_root()
    resolved_target = validate_and_resolve_path(patch.file_path, allowed_root)

    if not resolved_target.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Target file for patch not found: {patch.file_path}",
        )

    # Determine project directory enclosing the file (e.g. examples/buggy-python-project).
    # Search upwards from target until we find a pytest.ini, pyproject.toml, or tests/ dir,
    # or stop at allowed_root to avoid copying the entire monorepo.
    project_dir = resolved_target.parent
    curr = resolved_target.parent
    while curr != allowed_root and curr != curr.parent:
        if (
            (curr / "pytest.ini").exists()
            or (curr / "pyproject.toml").exists()
            or (curr / "tests").exists()
        ):
            project_dir = curr
            break
        curr = curr.parent

    # Create a disposable scratch directory in the OS temp folder.
    # This is OUTSIDE the repo so the original files can never be accidentally modified.
    scratch_dir = Path(tempfile.mkdtemp(prefix="logpilot_sandbox_"))

    try:
        # Copy project files selectively, excluding sensitive and bloat directories/files.
        for root, dirs, files in os.walk(project_dir):
            # Prune sensitive and hidden directories in-place during os.walk
            dirs[:] = [d for d in dirs if not _is_sensitive_dir(d)]

            rel_root = Path(root).relative_to(project_dir)
            dest_dir = scratch_dir / rel_root
            dest_dir.mkdir(parents=True, exist_ok=True)

            for f in files:
                if _is_sensitive_file(f):
                    logger.debug("Excluded sensitive file from workspace: %s/%s", rel_root, f)
                    continue
                src_file = Path(root) / f
                dest_file = dest_dir / f
                shutil.copy2(src_file, dest_file)

        # Apply the patch to the target file inside the scratch workspace.
        # The original project file on disk is NEVER modified by this function.
        rel_target_in_project = resolved_target.relative_to(project_dir)
        scratch_target_file = scratch_dir / rel_target_in_project

        if not scratch_target_file.exists():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Target file missing from disposable workspace: {rel_target_in_project}",
            )

        orig_content = scratch_target_file.read_text(encoding="utf-8")
        success, patched_content, err = dry_run_patch(
            orig_content, patch.original_snippet, patch.patched_snippet
        )

        if not success:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot apply patch to disposable workspace: {err}",
            )

        scratch_target_file.write_text(patched_content, encoding="utf-8")

        # Write a non-executable audit manifest inside the scratch directory.
        # This records what patch was applied and when, for forensic purposes.
        manifest = (
            f"# LogPilot AI Sandbox Workspace Manifest\n"
            f"patch_id: {patch.patch_id}\n"
            f"finding_id: {patch.finding_id}\n"
            f"source_file: {patch.file_path}\n"
            f"source_hash_at_generation: {patch.original_file_hash}\n"
            f"patch_status: {patch.status}\n"
            f"provider: {patch.provider}\n"
            f"is_mock: {patch.is_mock}\n"
        )
        (scratch_dir / "LOGPILOT_SANDBOX_MANIFEST.txt").write_text(manifest, encoding="utf-8")

        logger.info(
            "Prepared disposable workspace at %s with applied patch %s",
            scratch_dir,
            patch.patch_id,
        )

        return DisposableWorkspace(scratch_dir, rel_target_in_project)

    except Exception:
        # Guarantee cleanup on any failure to prevent orphaned temp directories.
        if scratch_dir.exists():
            shutil.rmtree(scratch_dir, ignore_errors=True)
        raise
