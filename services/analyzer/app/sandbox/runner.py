import asyncio
from datetime import datetime, timezone
import logging
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Dict, Optional, Tuple
import uuid

from fastapi import HTTPException, status

from app.patch.models import PatchStatus
from app.patch.service import get_patch_by_id
from app.sandbox.models import (
    SandboxSecurityPolicy,
    TestRunRequest,
    TestRunResult,
    TestRunStatus,
    TestSummary,
)
from app.sandbox.workspace import prepare_disposable_workspace

logger = logging.getLogger("logpilot.sandbox.runner")

# Maximum bytes captured from stdout / stderr independently
MAX_OUTPUT_BYTES = 16 * 1024  # 16 KB per stream

# Forbidden shell characters in test path arguments
ILLEGAL_PATH_CHARS = re.compile(r"[\s;&|`$<>\r\n\"'\\]")

# In-memory store for validation run results
_VALIDATION_STORE: Dict[str, TestRunResult] = {}


def get_validation_result(validation_id: str) -> Optional[TestRunResult]:
    return _VALIDATION_STORE.get(validation_id)


def is_docker_available() -> Tuple[bool, str]:
    """
    Checks if Docker CLI is installed and the Docker daemon is actively responding.
    Returns (available: bool, reason: str).
    """
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return False, "Docker CLI is not installed or not in system PATH."

    try:
        proc = subprocess.run(
            ["docker", "info"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=2.5,
        )
        if proc.returncode == 0:
            return True, "Docker daemon is running and reachable."
        err_msg = proc.stderr.strip() or proc.stdout.strip()
        return False, f"Docker daemon is not reachable: {err_msg[:200]}"
    except subprocess.TimeoutExpired:
        return False, "Docker daemon health check timed out."
    except Exception as exc:
        return False, f"Docker availability check failed: {str(exc)}"


def bound_output(text: str, max_bytes: int = MAX_OUTPUT_BYTES) -> str:
    """
    Truncates output to prevent memory exhaustion and log flooding.
    Both stdout and stderr are independently bounded.
    """
    if len(text.encode("utf-8")) <= max_bytes:
        return text

    truncated = text.encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore")
    return f"{truncated}\n\n[... LogPilot AI: Output truncated after {max_bytes} bytes ...]"


def parse_pytest_summary(output: str) -> Optional[TestSummary]:
    """
    Parses standard pytest summary lines (e.g. '4 passed, 1 failed in 0.25s').
    Only returns a summary when at least one count is found to avoid fabrication.
    """
    passed = 0
    failed = 0
    errors = 0
    skipped = 0

    p_match = re.search(r"(\d+)\s+passed", output)
    if p_match:
        passed = int(p_match.group(1))

    f_match = re.search(r"(\d+)\s+failed", output)
    if f_match:
        failed = int(f_match.group(1))

    e_match = re.search(r"(\d+)\s+error", output)
    if e_match:
        errors = int(e_match.group(1))

    s_match = re.search(r"(\d+)\s+skipped", output)
    if s_match:
        skipped = int(s_match.group(1))

    total = passed + failed + errors + skipped
    if total > 0:
        return TestSummary(
            passed=passed,
            failed=failed,
            errors=errors,
            skipped=skipped,
            total=total,
        )
    return None


def sanitize_test_subpath(raw_path: Optional[str]) -> Optional[str]:
    """
    Strictly sanitizes user-supplied test paths against traversal and shell injection.
    Raises HTTP 400 if illegal characters or path traversal patterns are found.
    """
    if not raw_path:
        return None

    clean = raw_path.strip().replace("\x00", "")
    if ".." in clean or clean.startswith("/") or clean.startswith("\\"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Illegal test path: Path traversal or absolute paths are not permitted.",
        )

    if ILLEGAL_PATH_CHARS.search(clean):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Illegal characters detected in test path argument.",
        )

    return clean


def _force_kill_container(container_name: str) -> None:
    """
    Issues a synchronous `docker kill` to guarantee a named container is terminated.
    This is called from the timeout handler to prevent Docker orphan processes.
    Why: asyncio.TimeoutError cancels our Python coroutine but does NOT send a signal
    to the docker subprocess; the container keeps consuming host resources indefinitely.
    """
    try:
        subprocess.run(
            ["docker", "kill", container_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5.0,
        )
        logger.info("Force-killed timed-out container: %s", container_name)
    except Exception as exc:
        logger.warning("Could not force-kill container %s: %s", container_name, exc)


async def run_patch_validation(request: TestRunRequest) -> TestRunResult:
    """
    Executes test validation for an approved patch.
    Guarantees that untrusted project code is never executed directly on the host.

    Security invariants:
    - If Docker is unavailable, returns sandbox_unavailable immediately.
    - Container is force-killed by name on timeout to prevent orphan processes.
    - Stdout and stderr are independently bounded to MAX_OUTPUT_BYTES each.
    - All test paths are sanitized before being passed to the container.
    - The original project directory is never modified; a disposable copy is used.
    """
    validation_id = f"val-{uuid.uuid4().hex[:12]}"
    start_time = time.perf_counter()

    # 1. Fetch patch and verify it exists in store
    patch = get_patch_by_id(request.patch_id)
    if not patch:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patch not found: {request.patch_id}",
        )

    # 2. Sanitize test command arguments FIRST — path security is enforced regardless
    # of whether Docker is available. A path traversal request must always be rejected.
    clean_test_subpath = sanitize_test_subpath(request.test_path)

    # 3. Check container sandbox availability — MUST NOT fall through to host execution
    docker_ok, docker_reason = is_docker_available()

    if not docker_ok:
        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        result = TestRunResult(
            validation_id=validation_id,
            patch_id=request.patch_id,
            status=TestRunStatus.SANDBOX_UNAVAILABLE,
            duration_ms=duration_ms,
            sandbox_available=False,
            error_message=(
                "Docker container sandbox is unavailable on this host. Untrusted project code "
                "cannot be executed directly inside the host process without container isolation. "
                "Prerequisite: Ensure Docker Desktop is running to enable isolated testing."
            ),
            security_policy=SandboxSecurityPolicy(),
        )
        _VALIDATION_STORE[validation_id] = result
        return result

    # 4. Prepare ephemeral disposable workspace — original files are never mounted
    workspace = prepare_disposable_workspace(patch, clean_test_subpath)

    # A stable, short container name allows force-kill on timeout
    container_name = f"logpilot-{validation_id}"

    try:
        # Convert host path for Docker volume mounting (forward slashes on Windows)
        host_scratch_path = str(workspace.scratch_dir.resolve()).replace("\\", "/")

        test_args = ["pytest", "-v", "--tb=short"]
        if clean_test_subpath:
            test_args.append(clean_test_subpath)

        docker_cmd = [
            "docker",
            "run",
            "--rm",
            "--name", container_name,          # Named for deterministic force-kill on timeout
            "--stop-timeout", "0",             # Zero grace period — SIGKILL immediately on stop
            "--network", "none",               # Network stack entirely disabled
            "--read-only",                     # Root filesystem is immutable
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",  # tmpfs: writable but not executable
            "--memory", "256m",                # Hard memory limit
            "--memory-swap", "256m",           # Swap = memory limit (effectively no swap)
            "--cpus", "1.0",                   # CPU quota
            "--pids-limit", "64",              # Prevent fork bombs
            "--cap-drop", "ALL",               # Drop every Linux capability
            "--security-opt", "no-new-privileges:true",  # Block setuid escalation
            "--user", "1000:1000",             # Run as unprivileged user — never root
            "-v", f"{host_scratch_path}:/workspace:rw",  # Only disposable copy mounted
            "-w", "/workspace",
            "python:3.11-slim",
            *test_args,
        ]

        logger.info(
            "Launching isolated test container '%s' for patch %s in workspace %s",
            container_name,
            patch.patch_id,
            host_scratch_path,
        )

        # 5. Run the container with an enforced wall-clock timeout
        try:
            proc = await asyncio.create_subprocess_exec(
                *docker_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(),
                timeout=request.timeout_seconds,
            )

            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            exit_code = proc.returncode

            # Independently bound both streams to prevent memory exhaustion
            stdout_str = bound_output(stdout_bytes.decode("utf-8", errors="replace"))
            stderr_str = bound_output(stderr_bytes.decode("utf-8", errors="replace"))

            test_summary = parse_pytest_summary(stdout_str)
            status_enum = TestRunStatus.PASSED if exit_code == 0 else TestRunStatus.FAILED

            result = TestRunResult(
                validation_id=validation_id,
                patch_id=request.patch_id,
                status=status_enum,
                duration_ms=duration_ms,
                exit_code=exit_code,
                stdout=stdout_str,
                stderr=stderr_str,
                test_summary=test_summary,
                timeout_seconds=request.timeout_seconds,
                sandbox_available=True,
                security_policy=SandboxSecurityPolicy(),
            )
            _VALIDATION_STORE[validation_id] = result
            return result

        except asyncio.TimeoutError:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            logger.warning(
                "Test execution timed out after %s seconds. Force-killing container '%s'.",
                request.timeout_seconds,
                container_name,
            )
            # CRITICAL: Force-kill the Docker container by name to prevent orphan processes.
            # asyncio.TimeoutError cancels only our coroutine — the container subprocess
            # continues running on the host and consuming resources without this call.
            _force_kill_container(container_name)

            result = TestRunResult(
                validation_id=validation_id,
                patch_id=request.patch_id,
                status=TestRunStatus.TIMED_OUT,
                duration_ms=duration_ms,
                timeout_seconds=request.timeout_seconds,
                sandbox_available=True,
                error_message=(
                    f"Execution timed out after {request.timeout_seconds} seconds. "
                    f"The container was force-terminated to prevent resource exhaustion."
                ),
                security_policy=SandboxSecurityPolicy(),
            )
            _VALIDATION_STORE[validation_id] = result
            return result

    except Exception as exc:
        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        logger.exception("Unexpected error during sandbox validation: %s", exc)
        result = TestRunResult(
            validation_id=validation_id,
            patch_id=request.patch_id,
            status=TestRunStatus.ERROR,
            duration_ms=duration_ms,
            timeout_seconds=request.timeout_seconds,
            sandbox_available=True,
            error_message=f"Internal sandbox error: {str(exc)}",
            security_policy=SandboxSecurityPolicy(),
        )
        _VALIDATION_STORE[validation_id] = result
        return result

    finally:
        # Guarantee scratch workspace cleanup regardless of success or failure.
        # This always runs even when an exception propagates or a return fires above.
        workspace.cleanup()
