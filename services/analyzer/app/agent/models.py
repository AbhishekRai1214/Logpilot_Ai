from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from app.diagnosis.models import FindingDiagnosis
from app.patch.models import ProposedPatch
from app.retrieval.models import RetrievedContext
from app.sandbox.models import TestRunResult


class AgentRunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"


class AgentStepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    RETRIED = "retried"
    FAILED = "failed"


class AgentStepRecord(BaseModel):
    """Telemetry record for a single node execution inside the agent state graph."""
    step_name: str = Field(..., description="Graph node identifier (e.g. 'retrieve_context').")
    title: str = Field(..., description="Human-readable step title.")
    status: AgentStepStatus
    started_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    duration_ms: float = Field(0.0, ge=0.0)
    summary: str = Field(..., description="Concise summary of what this step produced.")
    details: Dict[str, Any] = Field(default_factory=dict)


class AgentOrchestrateRequest(BaseModel):
    """Input payload to run the multi-step Retrieval -> Diagnosis -> Patch -> Verify agent pipeline."""
    finding_id: str = Field(..., max_length=128)
    rule_id: str = Field(..., max_length=32)
    title: str = Field(..., max_length=512)
    description: str = Field(..., max_length=2048)
    severity: str = Field(..., max_length=32)
    category: str = Field(..., max_length=64)
    confidence: str = Field("high", max_length=32)
    file_path: str = Field(..., max_length=1024)
    line_start: int = Field(..., ge=1)
    line_end: Optional[int] = Field(None, ge=1)
    evidence: str = Field(..., max_length=4096)
    remediation: str = Field("", max_length=2048)
    function_name: Optional[str] = Field(None, max_length=256)
    project_root: Optional[str] = Field(None, max_length=1024)
    run_sandbox: bool = Field(
        False,
        description="If true, attempts isolated Docker sandbox verification when available.",
    )
    max_repair_attempts: int = Field(
        2,
        ge=1,
        le=3,
        description="Maximum self-healing patch refinement iterations on validation failure.",
    )


class AgentRunResult(BaseModel):
    """Complete execution trace and artifacts produced by the LogPilot remediation agent."""
    run_id: str
    finding_id: str
    status: AgentRunStatus
    current_step: str
    steps: List[AgentStepRecord] = Field(default_factory=list)
    context: Optional[RetrievedContext] = None
    diagnosis: Optional[FindingDiagnosis] = None
    patch: Optional[ProposedPatch] = None
    sandbox_result: Optional[TestRunResult] = None
    attempts: int = 1
    total_duration_ms: float = 0.0
    error: Optional[str] = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class AgentRunListResponse(BaseModel):
    """Paginated list of recent agent orchestration runs."""
    runs: List[AgentRunResult]
    total: int
