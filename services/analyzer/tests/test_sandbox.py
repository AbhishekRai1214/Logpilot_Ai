import asyncio
import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.patch.models import PatchRequest, PatchStatus, ProposedPatch
from app.patch.service import _PATCH_STORE, propose_patch
from app.sandbox.models import (
    SandboxSecurityPolicy,
    TestRunRequest,
    TestRunResult,
    TestRunStatus,
    TestSummary,
)
from app.sandbox.runner import (
    bound_output,
    is_docker_available,
    parse_pytest_summary,
    run_patch_validation,
    sanitize_test_subpath,
)
from app.sandbox.workspace import prepare_disposable_workspace
from app.api.v1.scan import get_allowed_root

client = TestClient(app)


# ---------------------------------------------------------------------------
# 1. Output Bounding & Parsing Tests
# ---------------------------------------------------------------------------

def test_bound_output_limits_size():
    huge_str = "A" * (20 * 1024)  # 20 KB
    bounded = bound_output(huge_str, max_bytes=4096)
    assert len(bounded.encode("utf-8")) < 5000
    assert "Output truncated" in bounded


def test_parse_pytest_summary_all_passing():
    stdout = "==== 4 passed in 0.12s ===="
    summary = parse_pytest_summary(stdout)
    assert summary is not None
    assert summary.passed == 4
    assert summary.failed == 0
    assert summary.total == 4


def test_parse_pytest_summary_with_failures_and_errors():
    stdout = "==== 3 failed, 5 passed, 1 error, 2 skipped in 1.45s ===="
    summary = parse_pytest_summary(stdout)
    assert summary is not None
    assert summary.passed == 5
    assert summary.failed == 3
    assert summary.errors == 1
    assert summary.skipped == 2
    assert summary.total == 11


# ---------------------------------------------------------------------------
# 2. Input Sanitization & Security Boundary Tests
# ---------------------------------------------------------------------------

def test_sanitize_test_subpath_valid():
    assert sanitize_test_subpath("tests/test_calc.py") == "tests/test_calc.py"
    assert sanitize_test_subpath(None) is None


def test_sanitize_test_subpath_traversal_blocked():
    with pytest.raises(Exception) as exc_info:
        sanitize_test_subpath("../../etc/passwd")
    assert "Path traversal or absolute paths are not permitted" in str(exc_info.value)

    with pytest.raises(Exception):
        sanitize_test_subpath("/etc/shadow")


def test_sanitize_test_subpath_shell_injection_blocked():
    malicious = [
        "test.py; rm -rf /",
        "test.py && cat /etc/passwd",
        "test.py | sh",
        "test.py `id`",
        "test.py $(whoami)",
    ]
    for m in malicious:
        with pytest.raises(Exception):
            sanitize_test_subpath(m)


# ---------------------------------------------------------------------------
# 3. Ephemeral Workspace Snapshot & Secret Scrubbing
# ---------------------------------------------------------------------------

@pytest.fixture
def dummy_approved_patch():
    patch_id = "test-approved-patch-99"
    patch = ProposedPatch(
        patch_id=patch_id,
        finding_id="finding-test-01",
        file_path="examples/buggy-python-project/calculator.py",
        diff="--- a\n+++ b",
        original_snippet="    except ZeroDivisionError:\n        # ANTI-PATTERN 1: Completely silent empty exception block\n        pass",
        patched_snippet="    except ZeroDivisionError as exc:\n        logger.warning('Handled error: %s', exc)\n        pass",
        explanation="Added diagnostic warning",
        original_file_hash="dummy-hash",
        status=PatchStatus.APPROVED,
        provider="mock (demo)",
        is_mock=True,
    )
    _PATCH_STORE[patch_id] = patch
    return patch


def test_disposable_workspace_creation_and_cleanup(dummy_approved_patch):
    workspace = prepare_disposable_workspace(dummy_approved_patch)
    scratch_path = workspace.scratch_dir

    assert scratch_path.exists()
    assert (scratch_path / "calculator.py").exists()

    # Verify that the patch was applied in the scratch file
    patched_code = (scratch_path / "calculator.py").read_text(encoding="utf-8")
    assert "logger.warning('Handled error: %s', exc)" in patched_code

    # Verify original file remains completely untouched
    allowed_root = get_allowed_root()
    original_code = (allowed_root / "examples/buggy-python-project/calculator.py").read_text(encoding="utf-8")
    assert "ANTI-PATTERN 1" in original_code

    # Test cleanup
    workspace.cleanup()
    assert not scratch_path.exists()


# ---------------------------------------------------------------------------
# 4. Docker Availability & Safe Fallback (No Untrusted Host Execution)
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_sandbox_unavailable_fallback_when_docker_down(dummy_approved_patch):
    # Mock is_docker_available to return False
    with patch("app.sandbox.runner.is_docker_available", return_value=(False, "Docker daemon is stopped.")):
        req = TestRunRequest(patch_id=dummy_approved_patch.patch_id)
        result = await run_patch_validation(req)

        assert result.status == TestRunStatus.SANDBOX_UNAVAILABLE
        assert result.sandbox_available is False
        assert "Docker container sandbox is unavailable" in result.error_message
        assert result.security_policy.network_disabled is True
        assert result.security_policy.no_docker_socket is True


@pytest.mark.anyio
async def test_simulated_docker_passed_run(dummy_approved_patch):
    # Simulate Docker being available and returning a passing pytest run
    mock_proc = MagicMock()
    mock_proc.returncode = 0
    mock_proc.communicate = AsyncMock(
        return_value=(b"==== 4 passed in 0.15s ====", b"")
    )

    with patch("app.sandbox.runner.is_docker_available", return_value=(True, "Docker daemon reachable")), \
         patch("asyncio.create_subprocess_exec", return_value=mock_proc):

        req = TestRunRequest(patch_id=dummy_approved_patch.patch_id)
        result = await run_patch_validation(req)

        assert result.status == TestRunStatus.PASSED
        assert result.exit_code == 0
        assert result.sandbox_available is True
        assert result.test_summary is not None
        assert result.test_summary.passed == 4
        assert result.test_summary.failed == 0


@pytest.mark.anyio
async def test_simulated_docker_failed_run(dummy_approved_patch):
    # Simulate Docker returning a failed pytest run
    mock_proc = MagicMock()
    mock_proc.returncode = 1
    mock_proc.communicate = AsyncMock(
        return_value=(b"==== 1 failed, 3 passed in 0.20s ====", b"AssertionError: failed")
    )

    with patch("app.sandbox.runner.is_docker_available", return_value=(True, "Docker daemon reachable")), \
         patch("asyncio.create_subprocess_exec", return_value=mock_proc):

        req = TestRunRequest(patch_id=dummy_approved_patch.patch_id)
        result = await run_patch_validation(req)

        assert result.status == TestRunStatus.FAILED
        assert result.exit_code == 1
        assert result.test_summary is not None
        assert result.test_summary.failed == 1
        assert "AssertionError" in result.stderr


@pytest.mark.anyio
async def test_simulated_docker_timeout(dummy_approved_patch):
    # Simulate execution timing out
    with patch("app.sandbox.runner.is_docker_available", return_value=(True, "Docker daemon reachable")), \
         patch("asyncio.create_subprocess_exec") as mock_exec:

        mock_proc = MagicMock()
        mock_proc.communicate = AsyncMock(side_effect=asyncio.TimeoutError())
        mock_exec.return_value = mock_proc

        req = TestRunRequest(patch_id=dummy_approved_patch.patch_id, timeout_seconds=2.0)
        result = await run_patch_validation(req)

        assert result.status == TestRunStatus.TIMED_OUT
        assert "timed out" in result.error_message


# ---------------------------------------------------------------------------
# 5. FastAPI Endpoints & Health Check
# ---------------------------------------------------------------------------

def test_sandbox_health_endpoint():
    res = client.get("/api/v1/sandbox/health")
    assert res.status_code == 200
    data = res.json()
    assert "sandbox_available" in data
    assert data["engine"] == "docker"
    assert data["security_policy"]["network_disabled"] is True
    assert data["security_policy"]["no_host_execution"] is True


def test_sandbox_run_non_existent_patch():
    res = client.post("/api/v1/sandbox/run", json={"patch_id": "non-existent-patch-999"})
    assert res.status_code == 404
    assert "Patch not found" in res.json()["detail"]


def test_sandbox_get_status_non_existent():
    res = client.get("/api/v1/sandbox/status/non-existent-validation-123")
    assert res.status_code == 404
