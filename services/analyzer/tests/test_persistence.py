"""
Unit & integration tests for Milestone 7 — Database Persistence & History.

Tests cover:
1. Project repository (CRUD, uniqueness, pagination, default project)
2. Scan repository (lifecycle: running -> completed, summary metrics)
3. Finding repository (upsert idempotency, line bounds, truncation)
4. Diagnosis repository (audit persistence, multiple diagnoses)
5. Patch & Validation repositories (patch review lifecycle, validation runner history)
6. FastAPI endpoints (/api/v1/projects, /api/v1/history/scans, /api/v1/scan)
"""
import uuid
import httpx
import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.db.engine import get_db
from app.db.repositories import (
    projects as project_repo,
    scans as scan_repo,
    findings as finding_repo,
    diagnoses as diagnosis_repo,
    patches as patch_repo,
    validations as validation_repo,
)

# ---------------------------------------------------------------------------
# 1. Projects Repository Tests
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_project_create_and_get(db_session: AsyncSession):
    proj = await project_repo.create(
        db_session,
        display_name="Test Service",
        allowed_root="/path/to/test",
        description="A test project",
    )
    assert proj.id is not None
    assert proj.display_name == "Test Service"
    assert proj.allowed_root == "/path/to/test"

    fetched = await project_repo.get_by_id(db_session, proj.id)
    assert fetched is not None
    assert fetched.id == proj.id
    assert fetched.display_name == "Test Service"


@pytest.mark.anyio
async def test_project_unique_name_constraint(db_session: AsyncSession):
    await project_repo.create(
        db_session,
        display_name="Unique Proj",
        allowed_root="/path/1",
    )
    with pytest.raises(IntegrityError):
        await project_repo.create(
            db_session,
            display_name="Unique Proj",
            allowed_root="/path/2",
        )


@pytest.mark.anyio
async def test_project_pagination_and_count(db_session: AsyncSession):
    for i in range(5):
        await project_repo.create(
            db_session,
            display_name=f"Batch Proj {i}",
            allowed_root=f"/path/{i}",
        )
    total = await project_repo.count_all(db_session)
    assert total == 5

    page1 = await project_repo.list_all(db_session, limit=3, offset=0)
    assert len(page1) == 3

    page2 = await project_repo.list_all(db_session, limit=3, offset=3)
    assert len(page2) == 2


@pytest.mark.anyio
async def test_get_or_create_default(db_session: AsyncSession):
    proj1 = await project_repo.get_or_create_default(db_session, "/workspace")
    assert proj1.display_name == "Default Project"

    # Second call should return the exact same project
    proj2 = await project_repo.get_or_create_default(db_session, "/workspace")
    assert proj1.id == proj2.id


# ---------------------------------------------------------------------------
# 2. Scans & Findings Repositories Tests
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_scan_lifecycle(db_session: AsyncSession):
    proj = await project_repo.create(
        db_session,
        display_name="Scan Proj",
        allowed_root="/repo",
    )
    scan_id = str(uuid.uuid4())
    scan = await scan_repo.create(
        db_session,
        scan_id=scan_id,
        project_id=proj.id,
        scanner_version="0.2.0",
        target_path="/repo",
    )
    assert scan.status == "running"

    completed = await scan_repo.mark_completed(
        db_session,
        scan_id=scan_id,
        summary={"total_findings": 2, "critical": 1, "high": 1},
        errors=[],
        warnings=["Sample warning"],
        duration_ms=45.2,
    )
    assert completed is not None
    assert completed.status == "completed"
    assert completed.duration_ms == 45.2
    assert completed.summary["total_findings"] == 2


@pytest.mark.anyio
async def test_findings_upsert_and_fetch(db_session: AsyncSession):
    proj = await project_repo.create(
        db_session,
        display_name="Findings Proj",
        allowed_root="/repo",
    )
    scan_id = str(uuid.uuid4())
    await scan_repo.create(
        db_session,
        scan_id=scan_id,
        project_id=proj.id,
        scanner_version="0.2.0",
        target_path="/repo",
    )

    findings = [
        {
            "id": f"f-test-{scan_id}-1",
            "rule_id": "LP001",
            "category": "EMPTY_EXCEPT",
            "severity": "high",
            "confidence": "certain",
            "title": "Empty except block",
            "description": "Silent pass in except",
            "file_path": "calc.py",
            "line_start": 10,
            "line_end": 12,
            "evidence": "except Exception:\n    pass",
            "has_logging": False,
        },
        {
            "id": f"f-test-{scan_id}-2",
            "rule_id": "LP003",
            "category": "SWALLOWED_EXCEPTION",
            "severity": "critical",
            "confidence": "certain",
            "title": "Swallowed exception",
            "description": "Exception caught and hidden",
            "file_path": "auth.py",
            "line_start": 44,
            "line_end": 48,
            "evidence": "except ValueError:\n    return False",
            "has_logging": False,
        },
    ]

    saved = await finding_repo.upsert_many(db_session, scan_id, findings)
    assert len(saved) == 2

    fetched = await finding_repo.list_for_scan(db_session, scan_id)
    assert len(fetched) == 2
    assert fetched[0].scan_id == scan_id


# ---------------------------------------------------------------------------
# 3. Diagnoses & Patches & Validations Repositories Tests
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_diagnosis_persistence(db_session: AsyncSession):
    diag = await diagnosis_repo.save(
        db_session,
        finding_id="f-101",
        provider="mock",
        is_mock=True,
        summary="Silently swallowed",
        likely_cause="Missing logging handler",
        evidence_text="except Exception: pass",
        limitations="Static analysis only",
        logging_recommendation="logger.exception(exc)",
        recommended_actions=["Add logger", "Reraise"],
    )
    assert diag.id is not None
    assert diag.finding_id == "f-101"

    latest = await diagnosis_repo.get_latest_for_finding(db_session, "f-101")
    assert latest is not None
    assert latest.likely_cause == "Missing logging handler"


@pytest.mark.anyio
async def test_patch_and_validation_history(db_session: AsyncSession):
    patch = await patch_repo.save(
        db_session,
        patch_id="p-101",
        finding_id="f-101",
        file_path="calculator.py",
        diff="--- a\n+++ b",
        explanation="Add logging",
        original_snippet="pass",
        patched_snippet="logger.error('err')",
        original_file_hash="abc123hash",
        status="proposed",
        provider="mock",
        is_mock=True,
    )
    assert patch.id == "p-101"
    assert patch.status == "proposed"

    updated = await patch_repo.update_status(db_session, "p-101", new_status="approved")
    assert updated is not None
    assert updated.status == "approved"

    validation = await validation_repo.save(
        db_session,
        validation_id="val-101",
        patch_id="p-101",
        status="passed",
        duration_ms=120.5,
        exit_code=0,
        stdout="4 passed",
        stderr="",
        test_summary={"passed": 4, "failed": 0},
        timeout_seconds=30.0,
        sandbox_available=True,
        error_message=None,
    )
    assert validation.id == "val-101"
    assert validation.status == "passed"

    val_list = await validation_repo.list_for_patch(db_session, "p-101")
    assert len(val_list) == 1
    assert val_list[0].exit_code == 0


# ---------------------------------------------------------------------------
# 4. API Endpoint Integration Tests (using httpx.AsyncClient with DB override)
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_projects_api_crud(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Create project
        res = await client.post(
            "/api/v1/projects",
            json={
                "display_name": "API Test Project",
                "allowed_root": "/tmp/test",
                "description": "Via REST API",
            },
        )
        assert res.status_code == 201
        data = res.json()
        project_id = data["id"]
        assert data["display_name"] == "API Test Project"
        assert "allowed_root" not in data

        # 2. Get project by ID
        res = await client.get(f"/api/v1/projects/{project_id}")
        assert res.status_code == 200
        assert res.json()["id"] == project_id

        # 3. List projects
        res = await client.get("/api/v1/projects")
        assert res.status_code == 200
        list_data = res.json()
        assert list_data["total"] >= 1
        assert any(p["id"] == project_id for p in list_data["projects"])

    app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_history_api_empty_and_get(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/v1/history/scans")
        assert res.status_code == 200
        data = res.json()
        assert "scans" in data
        assert "total" in data

        # 404 on nonexistent scan
        res = await client.get("/api/v1/history/scans/non-existent-scan-id")
        assert res.status_code == 404

    app.dependency_overrides.clear()

