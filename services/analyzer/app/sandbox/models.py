from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class TestRunStatus(str, Enum):
    __test__ = False
    QUEUED = "queued"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    SANDBOX_UNAVAILABLE = "sandbox_unavailable"
    ERROR = "error"


class TestSummary(BaseModel):
    """
    Summary breakdown of test suite execution metrics.
    """
    __test__ = False
    passed: int = Field(0, description="Number of passing tests.")
    failed: int = Field(0, description="Number of failed tests.")
    errors: int = Field(0, description="Number of setup/teardown errors.")
    skipped: int = Field(0, description="Number of skipped tests.")
    total: int = Field(0, description="Total tests discovered and executed.")


class SandboxSecurityPolicy(BaseModel):
    """
    Audit record of security boundaries enforced on the execution environment.
    """
    network_disabled: bool = Field(True, description="Network stack disabled (--network none).")
    read_only_root: bool = Field(True, description="Container root filesystem mounted read-only (--read-only).")
    memory_limit: str = Field("256m", description="Hard memory and swap limit (--memory 256m --memory-swap 256m).")
    cpu_limit: float = Field(1.0, description="Maximum CPU allocation (--cpus 1.0).")
    pids_limit: int = Field(64, description="Maximum process / fork limit (--pids-limit 64).")
    non_root_user: bool = Field(True, description="Container runs as non-privileged unmapped UID (--user 1000:1000).")
    dropped_capabilities: List[str] = Field(default_factory=lambda: ["ALL"], description="Linux capabilities dropped.")
    no_new_privileges: bool = Field(True, description="Privilege escalation disabled (--security-opt no-new-privileges:true).")
    no_docker_socket: bool = Field(True, description="Docker socket (/var/run/docker.sock) is never mounted.")
    isolated_scratch_workspace: bool = Field(True, description="Original source files are never mounted; runs in disposable copy.")


class TestRunRequest(BaseModel):
    """
    Request to execute isolated test validation against an approved patch.
    """
    __test__ = False
    patch_id: str = Field(..., max_length=128, description="ID of the approved patch to validate.")
    test_path: Optional[str] = Field(
        None,
        max_length=512,
        description="Optional relative path to a specific test file or directory.",
    )
    timeout_seconds: float = Field(
        15.0,
        ge=2.0,
        le=60.0,
        description="Maximum execution time before container termination.",
    )


class TestRunResult(BaseModel):
    """
    Structured execution result from the isolated test runner.
    """
    __test__ = False
    validation_id: str = Field(..., description="Unique deterministic identifier for this validation run.")
    patch_id: str = Field(..., description="Associated patch identifier.")
    status: TestRunStatus = Field(..., description="High-level test run outcome.")
    started_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="ISO 8601 timestamp of execution launch.",
    )
    duration_ms: float = Field(0.0, description="Elapsed wall-clock execution duration in milliseconds.")
    exit_code: Optional[int] = Field(None, description="Process exit code if container finished execution.")
    stdout: str = Field("", description="Bounded standard output captured from test execution.")
    stderr: str = Field("", description="Bounded standard error output captured from test execution.")
    test_summary: Optional[TestSummary] = Field(None, description="Parsed test suite statistics if available.")
    timeout_seconds: float = Field(15.0, description="Enforced timeout limit in seconds.")
    error_message: Optional[str] = Field(None, description="Safe error or diagnostic guidance description.")
    security_policy: SandboxSecurityPolicy = Field(
        default_factory=SandboxSecurityPolicy,
        description="Security controls configured for this run.",
    )
    sandbox_available: bool = Field(
        False,
        description="Whether an isolated container runtime was reachable for execution.",
    )
    disclaimer: str = Field(
        "Passing automated unit tests validates regression safety, but does not provide mathematical proof that a bug is resolved in production.",
        description="Reliability and assurance disclaimer.",
    )
