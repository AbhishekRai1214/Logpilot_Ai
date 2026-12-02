import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from app.main import app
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
    ProposedPatch,
)
from app.patch.providers import MockPatchProvider
from app.patch.service import (
    _PATCH_STORE,
    get_patch_by_id,
    handle_patch_action,
    propose_patch,
)
from app.api.v1.scan import get_allowed_root

client = TestClient(app)


# ---------------------------------------------------------------------------
# 1. AST Syntax & Diff Utilities Tests
# ---------------------------------------------------------------------------

def test_dry_run_patch_clean_replacement():
    original = "def compute():\n    try:\n        x = 1 / 0\n    except ZeroDivisionError:\n        pass\n"
    snippet = "    except ZeroDivisionError:\n        pass"
    replacement = "    except ZeroDivisionError as exc:\n        logging.error(f'Division error: {exc}')\n        pass"

    success, patched, err = dry_run_patch(original, snippet, replacement)
    assert success is True
    assert err is None
    assert "logging.error" in patched

    is_valid, err_syntax = validate_patch_syntax(patched)
    assert is_valid is True
    assert err_syntax is None


def test_validate_patch_syntax_catches_invalid_syntax():
    malformed_code = "def broken_code(:\n    logger.error('Syntax error missing paren')\n"
    is_valid, err = validate_patch_syntax(malformed_code)
    assert is_valid is False
    assert err is not None
    assert "Syntax error" in err or "invalid syntax" in err.lower()


def test_unified_diff_format():
    orig = "a = 1\nb = 2\n"
    mod = "a = 1\nb = 3\n"
    diff = generate_unified_diff(orig, mod, "test.py")

    assert "--- a/test.py" in diff
    assert "+++ b/test.py" in diff
    assert "-b = 2" in diff
    assert "+b = 3" in diff


def test_dry_run_patch_snippet_not_found():
    original = "x = 10\n"
    success, patched, err = dry_run_patch(original, "y = 20", "y = 30")
    assert success is False
    assert err is not None
    assert "Target code snippet not found" in err


# ---------------------------------------------------------------------------
# 2. Mock Provider Behavior & Secret Redaction
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_mock_provider_lp001_empty_except():
    provider = MockPatchProvider()
    code = (
        "def process():\n"
        "    try:\n"
        "        do_work()\n"
        "    except ZeroDivisionError:\n"
        "        pass\n"
    )
    req = PatchRequest(
        finding_id="finding-001",
        rule_id="LP001",
        file_path="process.py",
        line_start=4,
        evidence="except ZeroDivisionError:\n    pass",
        remediation="Log the exception instead of passing silently.",
    )

    orig_snip, patch_snip, explanation, can_apply, refusal = await provider.generate_patch_snippet(
        req, code
    )

    assert can_apply is True
    assert refusal is None
    assert "logger.warning" in patch_snip
    assert "exc_info=True" in patch_snip
    assert "except ZeroDivisionError as exc:" in patch_snip


@pytest.mark.anyio
async def test_mock_provider_lp002_logger_without_exc_info():
    provider = MockPatchProvider()
    code = (
        "def query():\n"
        "    try:\n"
        "        connect()\n"
        "    except Exception as exc:\n"
        "        logger.error('Connection failed')\n"
    )
    req = PatchRequest(
        finding_id="finding-002",
        rule_id="LP002",
        file_path="db.py",
        line_start=5,
        evidence="logger.error('Connection failed')",
        logging_recommendation="Include exc_info=True to preserve stack trace",
    )

    orig_snip, patch_snip, explanation, can_apply, refusal = await provider.generate_patch_snippet(
        req, code
    )

    assert can_apply is True
    assert "exc_info=True" in patch_snip


@pytest.mark.anyio
async def test_mock_provider_redacts_secrets_in_logs():
    provider = MockPatchProvider()
    code = (
        "def login():\n"
        "    try:\n"
        "        token = 'Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9'\n"
        "    except Exception as err:\n"
        "        pass\n"
    )
    req = PatchRequest(
        finding_id="finding-003",
        rule_id="LP005",
        file_path="auth.py",
        line_start=4,
        evidence="except Exception as err:\n    pass",
        logging_recommendation="Log token Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
    )

    orig_snip, patch_snip, explanation, can_apply, _ = await provider.generate_patch_snippet(
        req, code
    )
    # Ensure raw bearer token string is not leaked in the synthesized patch
    assert "eyJhbGciOi" not in patch_snip
    assert "[REDACTED_BEARER_TOKEN]" in patch_snip


# ---------------------------------------------------------------------------
# 3. Security Boundary: Path Traversal Tests
# ---------------------------------------------------------------------------

def test_path_traversal_attempts_blocked():
    response = client.post(
        "/api/v1/patch/generate",
        json={
            "finding_id": "traversal-001",
            "rule_id": "LP001",
            "file_path": "../../etc/shadow",
            "line_start": 1,
            "evidence": "pass",
        },
    )
    assert response.status_code == 403
    assert "Access denied" in response.json()["detail"] or "workspace" in response.json()["detail"]


# ---------------------------------------------------------------------------
# 4. Patch Lifecycle: Propose, Reject (Leaves File Untouched), Approve, Stale Check
# ---------------------------------------------------------------------------

@pytest.fixture
def temp_workspace_pyfile():
    """
    Creates a temporary python file within the project boundary.
    """
    allowed_root = get_allowed_root()
    sandbox_dir = allowed_root / "temp_test_patch_dir"
    sandbox_dir.mkdir(exist_ok=True)
    file_path = sandbox_dir / "calculator.py"
    initial_content = (
        "def divide(a, b):\n"
        "    try:\n"
        "        return a / b\n"
        "    except ZeroDivisionError:\n"
        "        pass\n"
    )
    file_path.write_text(initial_content, encoding="utf-8")
    rel_path = str(file_path.relative_to(allowed_root)).replace("\\", "/")

    yield file_path, rel_path, initial_content

    # Cleanup after test
    if file_path.exists():
        file_path.unlink()
    if sandbox_dir.exists():
        try:
            sandbox_dir.rmdir()
        except OSError:
            pass


@pytest.mark.anyio
async def test_propose_patch_does_not_modify_file_on_disk(temp_workspace_pyfile):
    file_path, rel_path, initial_content = temp_workspace_pyfile

    req = PatchRequest(
        finding_id="test-prop-01",
        rule_id="LP001",
        file_path=rel_path,
        line_start=4,
        evidence="except ZeroDivisionError:\n        pass",
    )

    patch = await propose_patch(req)
    assert patch.status == PatchStatus.PROPOSED
    assert patch.diff != ""
    assert patch.validation is not None
    assert patch.validation.syntax_valid is True
    # Verify sandbox security policy is reported
    assert patch.validation.sandbox_available is False
    assert "container" in patch.validation.sandbox_reason.lower() or "sandbox" in patch.validation.sandbox_reason.lower()

    # CRITICAL: Verify file on disk has NOT changed
    disk_content = file_path.read_text(encoding="utf-8")
    assert disk_content == initial_content


def test_reject_patch_leaves_file_untouched(temp_workspace_pyfile):
    file_path, rel_path, initial_content = temp_workspace_pyfile

    # Generate patch via API
    gen_res = client.post(
        "/api/v1/patch/generate",
        json={
            "finding_id": "test-rej-01",
            "rule_id": "LP001",
            "file_path": rel_path,
            "line_start": 4,
            "evidence": "except ZeroDivisionError:\n        pass",
        },
    )
    assert gen_res.status_code == 200
    patch_data = gen_res.json()
    patch_id = patch_data["patch_id"]

    # Reject patch
    act_res = client.post(
        "/api/v1/patch/action",
        json={
            "patch_id": patch_id,
            "action": "reject",
            "expected_file_hash": patch_data["original_file_hash"],
        },
    )
    assert act_res.status_code == 200
    updated_patch = act_res.json()
    assert updated_patch["status"] == "rejected"

    # Verify disk content is 100% unchanged
    assert file_path.read_text(encoding="utf-8") == initial_content


def test_approve_patch_applies_cleanly_and_validates(temp_workspace_pyfile):
    file_path, rel_path, initial_content = temp_workspace_pyfile

    # Generate patch via API
    gen_res = client.post(
        "/api/v1/patch/generate",
        json={
            "finding_id": "test-appr-01",
            "rule_id": "LP001",
            "file_path": rel_path,
            "line_start": 4,
            "evidence": "except ZeroDivisionError:\n        pass",
        },
    )
    assert gen_res.status_code == 200
    patch_data = gen_res.json()
    patch_id = patch_data["patch_id"]

    # Approve patch
    act_res = client.post(
        "/api/v1/patch/action",
        json={
            "patch_id": patch_id,
            "action": "approve",
            "expected_file_hash": patch_data["original_file_hash"],
        },
    )
    assert act_res.status_code == 200
    approved_patch = act_res.json()
    assert approved_patch["status"] == "approved"

    # Verify disk content has been updated cleanly
    patched_disk_content = file_path.read_text(encoding="utf-8")
    assert patched_disk_content != initial_content
    assert "logger.warning" in patched_disk_content or "exc_info=True" in patched_disk_content

    # Now run validate action
    val_res = client.post(
        "/api/v1/patch/action",
        json={
            "patch_id": patch_id,
            "action": "validate",
            "expected_file_hash": compute_file_hash(patched_disk_content),
        },
    )
    assert val_res.status_code == 200
    validated_patch = val_res.json()
    assert validated_patch["status"] == "validated"
    assert validated_patch["validation"]["syntax_valid"] is True


def test_stale_file_detected_prevents_patch_application(temp_workspace_pyfile):
    file_path, rel_path, initial_content = temp_workspace_pyfile

    # Generate patch
    gen_res = client.post(
        "/api/v1/patch/generate",
        json={
            "finding_id": "test-stale-01",
            "rule_id": "LP001",
            "file_path": rel_path,
            "line_start": 4,
            "evidence": "except ZeroDivisionError:\n        pass",
        },
    )
    assert gen_res.status_code == 200
    patch_data = gen_res.json()
    patch_id = patch_data["patch_id"]

    # Simulate an external edit to the source file before approval
    file_path.write_text(initial_content + "\n# Externally modified line\n", encoding="utf-8")

    # Try to approve with stale hash
    act_res = client.post(
        "/api/v1/patch/action",
        json={
            "patch_id": patch_id,
            "action": "approve",
            "expected_file_hash": patch_data["original_file_hash"],
        },
    )
    # Must fail with 409 Conflict due to stale file detection
    assert act_res.status_code == 409
    assert "Stale file conflict" in act_res.json()["detail"]


def test_get_patch_by_id_endpoints(temp_workspace_pyfile):
    _, rel_path, _ = temp_workspace_pyfile

    gen_res = client.post(
        "/api/v1/patch/generate",
        json={
            "finding_id": "test-get-01",
            "rule_id": "LP001",
            "file_path": rel_path,
            "line_start": 4,
            "evidence": "except ZeroDivisionError:\n        pass",
        },
    )
    patch_id = gen_res.json()["patch_id"]

    # Valid GET
    res = client.get(f"/api/v1/patch/{patch_id}")
    assert res.status_code == 200
    assert res.json()["patch_id"] == patch_id

    # Invalid GET 404
    res_404 = client.get("/api/v1/patch/non-existent-uuid-12345")
    assert res_404.status_code == 404
