from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import time
from typing import Awaitable, Callable, Dict, List, Optional
import uuid
from fastapi import HTTPException

from app.agent.models import (
    AgentOrchestrateRequest,
    AgentRunResult,
    AgentRunStatus,
    AgentStepRecord,
    AgentStepStatus,
)
from app.api.v1.scan import get_allowed_root, validate_and_resolve_path
from app.diagnosis.models import DiagnosisRequest, FindingDiagnosis
from app.diagnosis.providers import get_diagnosis_provider
from app.patch.models import PatchRequest, PatchStatus, ProposedPatch
from app.patch.service import propose_patch
from app.retrieval.models import RetrievalRequest, RetrievedContext
from app.retrieval.retriever import retrieve_finding_context
from app.sandbox.models import TestRunRequest, TestRunResult
from app.sandbox.runner import is_docker_available, run_patch_validation

logger = logging.getLogger("logpilot.agent.graph")

END = "__end__"
MAX_GRAPH_HOPS = 20

# In-memory store for recent agent runs (backed optionally by DB persistence)
_AGENT_RUN_STORE: Dict[str, AgentRunResult] = {}


def get_agent_run(run_id: str) -> Optional[AgentRunResult]:
    return _AGENT_RUN_STORE.get(run_id)


def list_agent_runs(limit: int = 20) -> List[AgentRunResult]:
    runs = list(_AGENT_RUN_STORE.values())
    runs.sort(key=lambda r: r.created_at, reverse=True)
    return runs[:limit]


@dataclass
class AgentWorkflowState:
    """Mutable state object flowing through the remediation StateGraph."""
    run_id: str
    request: AgentOrchestrateRequest
    status: AgentRunStatus = AgentRunStatus.RUNNING
    current_step: str = "retrieve_context"
    steps: List[AgentStepRecord] = field(default_factory=list)
    context: Optional[RetrievedContext] = None
    diagnosis: Optional[FindingDiagnosis] = None
    patch: Optional[ProposedPatch] = None
    sandbox_result: Optional[TestRunResult] = None
    attempts: int = 1
    max_attempts: int = 2
    error: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_result(self, total_duration_ms: float) -> AgentRunResult:
        return AgentRunResult(
            run_id=self.run_id,
            finding_id=self.request.finding_id,
            status=self.status,
            current_step=self.current_step,
            steps=self.steps,
            context=self.context,
            diagnosis=self.diagnosis,
            patch=self.patch,
            sandbox_result=self.sandbox_result,
            attempts=self.attempts,
            total_duration_ms=total_duration_ms,
            error=self.error,
            created_at=self.created_at,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )


NodeHandler = Callable[[AgentWorkflowState], Awaitable[AgentWorkflowState]]
RouterFn = Callable[[AgentWorkflowState], str]


class CompiledStateGraph:
    """Executable state machine compiled from a StateGraph definition."""

    def __init__(
        self,
        entry_point: str,
        nodes: Dict[str, NodeHandler],
        edges: Dict[str, str],
        conditional_edges: Dict[str, tuple[RouterFn, Dict[str, str]]],
    ) -> None:
        self.entry_point = entry_point
        self.nodes = nodes
        self.edges = edges
        self.conditional_edges = conditional_edges

    async def ainvoke(self, state: AgentWorkflowState) -> AgentWorkflowState:
        current: Optional[str] = self.entry_point
        hops = 0

        while current and current != END:
            hops += 1
            if hops > MAX_GRAPH_HOPS:
                raise RuntimeError(f"Agent workflow exceeded max hops ({MAX_GRAPH_HOPS}).")

            handler = self.nodes.get(current)
            if not handler:
                raise KeyError(f"Unknown graph node: {current}")

            state.current_step = current
            state = await handler(state)

            if current in self.conditional_edges:
                router_fn, branch_map = self.conditional_edges[current]
                route_key = router_fn(state)
                current = branch_map.get(route_key, END)
            else:
                current = self.edges.get(current, END)

        return state


class StateGraph:
    """
    Lightweight, deterministic LangGraph-compatible state machine builder.
    Supports typed state, async node handlers, deterministic edges, and conditional routing.
    """

    def __init__(self) -> None:
        self._entry_point: Optional[str] = None
        self._nodes: Dict[str, NodeHandler] = {}
        self._edges: Dict[str, str] = {}
        self._conditional_edges: Dict[str, tuple[RouterFn, Dict[str, str]]] = {}

    def add_node(self, name: str, handler: NodeHandler) -> None:
        self._nodes[name] = handler

    def set_entry_point(self, name: str) -> None:
        self._entry_point = name

    def add_edge(self, source: str, target: str) -> None:
        self._edges[source] = target

    def add_conditional_edges(
        self,
        source: str,
        router: RouterFn,
        mapping: Dict[str, str],
    ) -> None:
        self._conditional_edges[source] = (router, mapping)

    def compile(self) -> CompiledStateGraph:
        if not self._entry_point or self._entry_point not in self._nodes:
            raise ValueError("Graph entry point must be set to a registered node.")
        return CompiledStateGraph(
            entry_point=self._entry_point,
            nodes=self._nodes,
            edges=self._edges,
            conditional_edges=self._conditional_edges,
        )


# ─────────────────────────────────────────────────────────────────────────────
# Workflow Node Implementations
# ─────────────────────────────────────────────────────────────────────────────

async def _node_retrieve_context(state: AgentWorkflowState) -> AgentWorkflowState:
    t0 = time.perf_counter()
    started = datetime.now(timezone.utc).isoformat()
    req = state.request

    ctx = retrieve_finding_context(
        RetrievalRequest(
            file_path=req.file_path,
            line_start=req.line_start,
            line_end=req.line_end,
            function_name=req.function_name,
            project_root=req.project_root,
            context_lines=15,
        )
    )
    state.context = ctx
    duration_ms = round((time.perf_counter() - t0) * 1000, 2)

    symbol_desc = ctx.enclosing_symbol.name if ctx.enclosing_symbol else "module scope"
    state.steps.append(
        AgentStepRecord(
            step_name="retrieve_context",
            title="Retrieve Codebase Context",
            status=AgentStepStatus.COMPLETED,
            started_at=started,
            duration_ms=duration_ms,
            summary=(
                f"Indexed {ctx.stats.files_indexed} files ({ctx.stats.symbols_indexed} symbols) "
                f"around {symbol_desc}; found {ctx.stats.callers_found} caller(s) and "
                f"{ctx.stats.tests_found} test file(s)."
            ),
            details={
                "files_indexed": ctx.stats.files_indexed,
                "symbols_indexed": ctx.stats.symbols_indexed,
                "enclosing_symbol": symbol_desc,
                "has_logging_import": ctx.has_logging_import,
                "detected_logger": ctx.detected_logger_name,
                "related_tests": ctx.related_test_files,
            },
        )
    )
    return state


async def _node_diagnose_finding(state: AgentWorkflowState) -> AgentWorkflowState:
    t0 = time.perf_counter()
    started = datetime.now(timezone.utc).isoformat()
    req = state.request
    ctx = state.context

    # Assemble bounded context string enriched with project logging conventions
    excerpt_parts: List[str] = []
    if ctx:
        if ctx.detected_logger_name:
            excerpt_parts.append(f"# Detected project logger: {ctx.detected_logger_name}")
        elif not ctx.has_logging_import:
            excerpt_parts.append("# Note: Target file does not yet import `logging`.")
        if ctx.related_callers:
            caller_list = ", ".join(f"{c.caller_name} ({c.file_path}:{c.line_number})" for c in ctx.related_callers[:3])
            excerpt_parts.append(f"# Callers: {caller_list}")
        if ctx.surrounding_code:
            excerpt_parts.append(ctx.surrounding_code)

    diag_req = DiagnosisRequest(
        finding_id=req.finding_id,
        rule_id=req.rule_id,
        title=req.title,
        description=req.description,
        severity=req.severity,
        category=req.category,
        confidence=req.confidence,
        file_path=req.file_path,
        line_start=req.line_start,
        line_end=req.line_end,
        evidence=req.evidence,
        remediation=req.remediation or "Instrument structured diagnostic logging.",
        function_name=ctx.enclosing_symbol.name if (ctx and ctx.enclosing_symbol) else req.function_name,
        source_excerpt="\n".join(excerpt_parts) if excerpt_parts else None,
    )

    provider = get_diagnosis_provider()
    diagnosis = await provider.diagnose(diag_req)
    state.diagnosis = diagnosis

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    state.steps.append(
        AgentStepRecord(
            step_name="diagnose_finding",
            title="AI Root-Cause Diagnosis",
            status=AgentStepStatus.COMPLETED,
            started_at=started,
            duration_ms=duration_ms,
            summary=f"Generated {diagnosis.confidence.value}-confidence diagnosis via {diagnosis.provider}.",
            details={
                "provider": diagnosis.provider,
                "model": diagnosis.model,
                "confidence": diagnosis.confidence.value,
                "is_mock": diagnosis.is_mock,
            },
        )
    )
    return state


async def _node_synthesize_patch(state: AgentWorkflowState) -> AgentWorkflowState:
    t0 = time.perf_counter()
    started = datetime.now(timezone.utc).isoformat()
    req = state.request
    ctx = state.context
    diag = state.diagnosis

    rec = diag.logging_recommendation if diag else req.remediation
    if ctx and ctx.detected_logger_name:
        rec = f"Use project logger `{ctx.detected_logger_name}`. {rec}"

    patch_req = PatchRequest(
        finding_id=req.finding_id,
        rule_id=req.rule_id,
        file_path=req.file_path,
        line_start=req.line_start,
        line_end=req.line_end,
        evidence=req.evidence,
        remediation=req.remediation,
        logging_recommendation=rec,
        diagnosis_summary=diag.summary if diag else None,
    )

    patch = await propose_patch(patch_req)
    state.patch = patch

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    state.steps.append(
        AgentStepRecord(
            step_name="synthesize_patch",
            title="Synthesize Logging Patch",
            status=AgentStepStatus.COMPLETED,
            started_at=started,
            duration_ms=duration_ms,
            summary=f"Proposed unified diff patch `{patch.patch_id}` via {patch.provider}.",
            details={
                "patch_id": patch.patch_id,
                "provider": patch.provider,
                "can_apply_safely": patch.can_apply_safely,
            },
        )
    )
    return state


async def _node_verify_patch(state: AgentWorkflowState) -> AgentWorkflowState:
    t0 = time.perf_counter()
    started = datetime.now(timezone.utc).isoformat()
    patch = state.patch

    is_valid = bool(patch and patch.validation and patch.validation.is_valid)
    duration_ms = round((time.perf_counter() - t0) * 1000, 2)

    if is_valid:
        state.steps.append(
            AgentStepRecord(
                step_name="verify_patch",
                title="Verify Patch & AST Syntax",
                status=AgentStepStatus.COMPLETED,
                started_at=started,
                duration_ms=duration_ms,
                summary="Dry-run replacement applied cleanly and passed `ast.parse` syntax check.",
                details={
                    "syntax_valid": True,
                    "applies_cleanly": True,
                    "attempt": state.attempts,
                },
            )
        )
    else:
        errs = patch.validation.errors if (patch and patch.validation) else ["Unknown patch validation error."]
        state.steps.append(
            AgentStepRecord(
                step_name="verify_patch",
                title="Verify Patch & AST Syntax",
                status=AgentStepStatus.FAILED,
                started_at=started,
                duration_ms=duration_ms,
                summary=f"Patch validation failed on attempt {state.attempts}: {'; '.join(errs)}",
                details={"errors": errs, "attempt": state.attempts},
            )
        )
    return state


async def _node_refine_patch(state: AgentWorkflowState) -> AgentWorkflowState:
    """
    Self-healing refinement loop: extracts the exact on-disk lines around `line_start`..`line_end`
    when an initial snippet failed to match cleanly, then re-synthesizes and re-validates the patch.
    """
    t0 = time.perf_counter()
    started = datetime.now(timezone.utc).isoformat()
    req = state.request
    state.attempts += 1

    allowed_root = get_allowed_root()
    resolved = validate_and_resolve_path(req.file_path, allowed_root)
    try:
        file_lines = resolved.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        file_lines = resolved.read_text(encoding="latin-1").splitlines()

    start_idx = max(0, req.line_start - 1)
    end_idx = min(len(file_lines), req.line_end or (req.line_start + 1))
    disk_evidence = "\n".join(file_lines[start_idx:end_idx]) if file_lines else req.evidence

    patch_req = PatchRequest(
        finding_id=req.finding_id,
        rule_id=req.rule_id,
        file_path=req.file_path,
        line_start=req.line_start,
        line_end=req.line_end,
        evidence=disk_evidence or req.evidence,
        remediation=req.remediation,
        logging_recommendation=state.diagnosis.logging_recommendation if state.diagnosis else None,
        diagnosis_summary=state.diagnosis.summary if state.diagnosis else None,
    )
    state.patch = await propose_patch(patch_req)

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    state.steps.append(
        AgentStepRecord(
            step_name="refine_patch",
            title="Self-Heal & Re-Synthesize Patch",
            status=AgentStepStatus.RETRIED,
            started_at=started,
            duration_ms=duration_ms,
            summary=(
                f"Attempt {state.attempts}: Re-aligned evidence snippet against disk lines "
                f"{req.line_start}-{end_idx} and regenerated patch `{state.patch.patch_id}`."
            ),
            details={"attempt": state.attempts, "patch_id": state.patch.patch_id},
        )
    )
    return state


async def _node_sandbox_check(state: AgentWorkflowState) -> AgentWorkflowState:
    t0 = time.perf_counter()
    started = datetime.now(timezone.utc).isoformat()

    if not state.request.run_sandbox:
        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        state.steps.append(
            AgentStepRecord(
                step_name="sandbox_check",
                title="Isolated Sandbox Verification",
                status=AgentStepStatus.SKIPPED,
                started_at=started,
                duration_ms=duration_ms,
                summary="Dynamic sandbox execution not requested; AST static validation verified.",
                details={"run_sandbox": False},
            )
        )
        return state

    if not state.patch or not state.patch.can_apply_safely:
        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        state.steps.append(
            AgentStepRecord(
                step_name="sandbox_check",
                title="Isolated Sandbox Verification",
                status=AgentStepStatus.SKIPPED,
                started_at=started,
                duration_ms=duration_ms,
                summary="Skipped sandbox test run because no valid patch is available.",
                details={"reason": "invalid_patch"},
            )
        )
        return state

    docker_ok, docker_reason = is_docker_available()
    if not docker_ok:
        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        state.steps.append(
            AgentStepRecord(
                step_name="sandbox_check",
                title="Isolated Sandbox Verification",
                status=AgentStepStatus.SKIPPED,
                started_at=started,
                duration_ms=duration_ms,
                summary=f"Sandbox unavailable ({docker_reason}). Host execution blocked for safety.",
                details={"sandbox_available": False, "reason": docker_reason},
            )
        )
        return state

    # Pick most relevant discovered test file if available
    test_subpath: Optional[str] = None
    if state.context and state.context.related_test_files:
        # Convert workspace-relative path to project-relative subpath if possible
        candidate = state.context.related_test_files[0]
        test_subpath = candidate.split("/")[-1] if "/" not in candidate else None

    result = await run_patch_validation(
        TestRunRequest(patch_id=state.patch.patch_id, test_path=test_subpath, timeout_seconds=30.0)
    )
    state.sandbox_result = result
    duration_ms = round((time.perf_counter() - t0) * 1000, 2)

    step_status = (
        AgentStepStatus.COMPLETED
        if result.status.value == "passed"
        else (AgentStepStatus.SKIPPED if result.status.value == "sandbox_unavailable" else AgentStepStatus.FAILED)
    )
    state.steps.append(
        AgentStepRecord(
            step_name="sandbox_check",
            title="Isolated Sandbox Verification",
            status=step_status,
            started_at=started,
            duration_ms=duration_ms,
            summary=f"Sandbox run finished with status `{result.status.value}`.",
            details={"validation_id": result.validation_id, "status": result.status.value},
        )
    )
    return state


async def _node_human_review_gate(state: AgentWorkflowState) -> AgentWorkflowState:
    t0 = time.perf_counter()
    started = datetime.now(timezone.utc).isoformat()

    has_valid_patch = bool(state.patch and state.patch.can_apply_safely)
    if has_valid_patch:
        state.status = AgentRunStatus.AWAITING_APPROVAL
        summary = (
            f"Patch `{state.patch.patch_id}` is validated and awaiting explicit human approval. "
            "No files were modified on disk."
        )
    else:
        state.status = AgentRunStatus.COMPLETED
        summary = "Workflow finished without a safely applicable patch; manual remediation advised."

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    state.steps.append(
        AgentStepRecord(
            step_name="human_review_gate",
            title="Human Review Gate",
            status=AgentStepStatus.COMPLETED,
            started_at=started,
            duration_ms=duration_ms,
            summary=summary,
            details={"final_status": state.status.value, "disk_modified": False},
        )
    )
    state.current_step = "human_review_gate"
    return state


def _route_after_verify(state: AgentWorkflowState) -> str:
    is_valid = bool(state.patch and state.patch.validation and state.patch.validation.is_valid)
    if is_valid:
        return "valid"
    if state.attempts < state.max_attempts:
        return "retry"
    return "give_up"


def build_remediation_graph() -> CompiledStateGraph:
    """Constructs and compiles the LogPilot multi-step remediation StateGraph."""
    graph = StateGraph()
    graph.add_node("retrieve_context", _node_retrieve_context)
    graph.add_node("diagnose_finding", _node_diagnose_finding)
    graph.add_node("synthesize_patch", _node_synthesize_patch)
    graph.add_node("verify_patch", _node_verify_patch)
    graph.add_node("refine_patch", _node_refine_patch)
    graph.add_node("sandbox_check", _node_sandbox_check)
    graph.add_node("human_review_gate", _node_human_review_gate)

    graph.set_entry_point("retrieve_context")
    graph.add_edge("retrieve_context", "diagnose_finding")
    graph.add_edge("diagnose_finding", "synthesize_patch")
    graph.add_edge("synthesize_patch", "verify_patch")
    graph.add_conditional_edges(
        "verify_patch",
        _route_after_verify,
        {
            "valid": "sandbox_check",
            "retry": "refine_patch",
            "give_up": "human_review_gate",
        },
    )
    graph.add_edge("refine_patch", "verify_patch")
    graph.add_edge("sandbox_check", "human_review_gate")
    graph.add_edge("human_review_gate", END)

    return graph.compile()


_REMEDIATION_GRAPH = build_remediation_graph()


async def run_agent_orchestration(request: AgentOrchestrateRequest) -> AgentRunResult:
    """
    Executes the compiled remediation agent graph for a single finding and stores
    the resulting trace for inspection.
    """
    t0 = time.perf_counter()
    run_id = f"run-{uuid.uuid4().hex[:12]}"
    state = AgentWorkflowState(
        run_id=run_id,
        request=request,
        max_attempts=request.max_repair_attempts,
    )

    try:
        final_state = await _REMEDIATION_GRAPH.ainvoke(state)
    except HTTPException:
        # Preserve explicit security/validation HTTP status codes (403, 404, 400)
        raise
    except Exception as exc:
        logger.exception("Agent orchestration failed for finding %s", request.finding_id)
        state.status = AgentRunStatus.FAILED
        state.error = str(exc)
        state.steps.append(
            AgentStepRecord(
                step_name=state.current_step,
                title="Workflow Error",
                status=AgentStepStatus.FAILED,
                duration_ms=0.0,
                summary=f"Orchestration failed during `{state.current_step}`: {exc}",
            )
        )
        final_state = state

    total_ms = round((time.perf_counter() - t0) * 1000, 2)
    result = final_state.to_result(total_duration_ms=total_ms)
    _AGENT_RUN_STORE[run_id] = result
    return result
