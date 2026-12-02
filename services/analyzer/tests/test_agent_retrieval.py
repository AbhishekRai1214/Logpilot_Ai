"""
Tests for Milestone 8 — Codebase Context Retrieval & Agent Orchestration.
"""
import httpx
from pathlib import Path
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.agent.graph import _AGENT_RUN_STORE, AgentWorkflowState, StateGraph, END
from app.agent.models import AgentOrchestrateRequest, AgentRunStatus, AgentStepStatus
from app.db.engine import get_db
from app.db.repositories import agent_runs as agent_run_repo
from app.retrieval.models import RetrievalRequest
from app.retrieval.retriever import retrieve_finding_context


# ---------------------------------------------------------------------------
# 1. Context Retrieval Unit & Security Tests
# ---------------------------------------------------------------------------

def test_retrieve_context_for_buggy_calculator():
    ctx = retrieve_finding_context(
        RetrievalRequest(
            file_path="examples/buggy-python-project/calculator.py",
            line_start=13,
            line_end=15,
            context_lines=10,
        )
    )

    assert ctx.file_path.endswith("examples/buggy-python-project/calculator.py")
    assert ctx.has_logging_import is True
    assert ctx.detected_logger_name == "logger"
    assert ctx.enclosing_symbol is not None
    assert ctx.enclosing_symbol.name == "divide_numbers"
    assert "(a, b)" in ctx.enclosing_symbol.signature
    assert "ZeroDivisionError" in ctx.surrounding_code
    assert ctx.stats.files_indexed >= 2
    assert ctx.stats.secrets_redacted is True
    assert any("test_calculator.py" in t for t in ctx.related_test_files)
    assert any(c.caller_name.startswith("test_") for c in ctx.related_callers)


def test_retrieve_context_redacts_secrets(tmp_path: Path, monkeypatch):
    # Point allowed root to tmp_path so we can test a file with embedded secrets
    monkeypatch.setattr("app.core.config.settings.ALLOWED_BASE_DIR", str(tmp_path))

    secret_file = tmp_path / "leaky.py"
    secret_file.write_text(
        'API_KEY = "sk-testsecretkey1234567890abcdef"\n'
        "def fetch():\n"
        "    try:\n"
        "        return 1\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )

    ctx = retrieve_finding_context(
        RetrievalRequest(
            file_path="leaky.py",
            line_start=5,
            line_end=6,
            context_lines=10,
        )
    )

    assert "sk-testsecretkey1234567890abcdef" not in ctx.surrounding_code
    assert "[REDACTED_API_KEY]" in ctx.surrounding_code


@pytest.mark.anyio
async def test_retrieval_endpoint_blocks_path_traversal(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/retrieval/context",
            json={
                "file_path": "../../../../etc/passwd",
                "line_start": 1,
            },
        )
        assert res.status_code == 403
    app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_retrieval_endpoint_returns_context(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/retrieval/context",
            json={
                "file_path": "examples/buggy-python-project/data_processor.py",
                "line_start": 16,
                "line_end": 19,
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["enclosing_symbol"]["name"] == "load_user_profile"
        assert data["has_logging_import"] is True
        assert data["detected_logger_name"] == "logger"
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 2. StateGraph Engine & Infinite Loop Guard Tests
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_state_graph_hop_limit_prevents_infinite_loop():
    graph = StateGraph()

    async def loop_node(state: AgentWorkflowState) -> AgentWorkflowState:
        return state

    graph.add_node("loop", loop_node)
    graph.set_entry_point("loop")
    graph.add_edge("loop", "loop")
    compiled = graph.compile()

    req = AgentOrchestrateRequest(
        finding_id="f-loop",
        rule_id="LP001",
        title="Loop test",
        description="Test",
        severity="HIGH",
        category="EMPTY_EXCEPT",
        file_path="examples/buggy-python-project/calculator.py",
        line_start=13,
        evidence="pass",
    )
    state = AgentWorkflowState(run_id="run-loop", request=req)
    with pytest.raises(RuntimeError, match="max hops"):
        await compiled.ainvoke(state)


# ---------------------------------------------------------------------------
# 3. End-to-End Agent Orchestration Integration Tests
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_agent_orchestration_end_to_end_preserves_disk(db_session: AsyncSession):
    _AGENT_RUN_STORE.clear()
    target_path = Path("examples/buggy-python-project/calculator.py")
    original_disk_content = target_path.read_text(encoding="utf-8")

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/agent/orchestrate",
            json={
                "finding_id": "f-lp001-calc-agent",
                "rule_id": "LP001",
                "title": "Empty except block silently dropping ZeroDivisionError",
                "description": "Empty except block contains pass.",
                "severity": "HIGH",
                "category": "EMPTY_EXCEPT",
                "confidence": "high",
                "file_path": "examples/buggy-python-project/calculator.py",
                "line_start": 13,
                "line_end": 15,
                "evidence": "    except ZeroDivisionError:\n        # ANTI-PATTERN 1: Completely silent empty exception block\n        pass",
                "remediation": "Add structured logging.",
                "run_sandbox": False,
            },
        )
        assert res.status_code == 200
        data = res.json()

        assert data["status"] == AgentRunStatus.AWAITING_APPROVAL.value
        assert data["current_step"] == "human_review_gate"
        assert data["context"]["enclosing_symbol"]["name"] == "divide_numbers"
        assert data["diagnosis"]["is_mock"] is True
        assert data["patch"]["status"] == "proposed"
        assert data["patch"]["validation"]["is_valid"] is True
        assert data["patch"]["validation"]["syntax_valid"] is True

        step_names = [s["step_name"] for s in data["steps"]]
        assert step_names == [
            "retrieve_context",
            "diagnose_finding",
            "synthesize_patch",
            "verify_patch",
            "sandbox_check",
            "human_review_gate",
        ]

        # Ensure persisted in DB and fetchable via GET endpoints
        run_id = data["run_id"]
        db_row = await agent_run_repo.get_by_id(db_session, run_id)
        assert db_row is not None
        assert db_row.status == "awaiting_approval"

        get_res = await client.get(f"/api/v1/agent/runs/{run_id}")
        assert get_res.status_code == 200
        assert get_res.json()["run_id"] == run_id

        list_res = await client.get("/api/v1/agent/runs")
        assert list_res.status_code == 200
        assert list_res.json()["total"] >= 1

    app.dependency_overrides.clear()

    # Safety invariant: original file on disk must NEVER be mutated by the agent
    assert target_path.read_text(encoding="utf-8") == original_disk_content


@pytest.mark.anyio
async def test_agent_self_healing_retry_loop_recovers_mismatched_evidence(db_session: AsyncSession):
    _AGENT_RUN_STORE.clear()

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Provide deliberately mismatched evidence so attempt 1 dry-run fails,
        # triggering refine_patch using disk lines 13-15
        res = await client.post(
            "/api/v1/agent/orchestrate",
            json={
                "finding_id": "f-retry-test",
                "rule_id": "LP001",
                "title": "Empty except block",
                "description": "Empty except block",
                "severity": "HIGH",
                "category": "EMPTY_EXCEPT",
                "file_path": "examples/buggy-python-project/calculator.py",
                "line_start": 13,
                "line_end": 15,
                "evidence": "except ZeroDivisionError:\n    NON_EXISTENT_LINE",
                "max_repair_attempts": 2,
            },
        )
        assert res.status_code == 200
        data = res.json()

        assert data["attempts"] == 2
        assert data["status"] == AgentRunStatus.AWAITING_APPROVAL.value
        assert data["patch"]["validation"]["is_valid"] is True
        step_statuses = [(s["step_name"], s["status"]) for s in data["steps"]]
        assert ("verify_patch", AgentStepStatus.FAILED.value) in step_statuses
        assert ("refine_patch", AgentStepStatus.RETRIED.value) in step_statuses
        assert ("verify_patch", AgentStepStatus.COMPLETED.value) in step_statuses

    app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_agent_orchestration_sandbox_unavailable_does_not_fail_run(
    db_session: AsyncSession, monkeypatch
):
    _AGENT_RUN_STORE.clear()
    monkeypatch.setattr(
        "app.agent.graph.is_docker_available",
        lambda: (False, "Docker daemon not running in test environment."),
    )

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/agent/orchestrate",
            json={
                "finding_id": "f-sandbox-skip",
                "rule_id": "LP001",
                "title": "Empty except",
                "description": "Empty except",
                "severity": "HIGH",
                "category": "EMPTY_EXCEPT",
                "file_path": "examples/buggy-python-project/calculator.py",
                "line_start": 13,
                "line_end": 15,
                "evidence": "    except ZeroDivisionError:\n        # ANTI-PATTERN 1: Completely silent empty exception block\n        pass",
                "run_sandbox": True,
            },
        )
        assert res.status_code == 200
        data = res.json()
        sandbox_steps = [s for s in data["steps"] if s["step_name"] == "sandbox_check"]
        assert len(sandbox_steps) == 1
        assert sandbox_steps[0]["status"] == "skipped"
        assert "Host execution blocked" in sandbox_steps[0]["summary"]

    app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_agent_orchestration_blocks_path_traversal(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/agent/orchestrate",
            json={
                "finding_id": "f-traversal",
                "rule_id": "LP001",
                "title": "Traversal attempt",
                "description": "Test",
                "severity": "HIGH",
                "category": "EMPTY_EXCEPT",
                "file_path": "../../../../Windows/System32/drivers/etc/hosts",
                "line_start": 1,
                "evidence": "pass",
            },
        )
        assert res.status_code == 403

    app.dependency_overrides.clear()
