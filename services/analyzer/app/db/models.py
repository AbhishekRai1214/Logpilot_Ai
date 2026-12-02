"""
SQLAlchemy ORM table definitions for LogPilot AI.

Beginner note — What is an ORM model?
───────────────────────────────────────
Each Python class here represents one database table.
Each class attribute (like `id`, `status`, `created_at`) represents
a column in that table.

SQLAlchemy reads these class definitions and knows how to:
 1. Create the table in the database (CREATE TABLE ...)
 2. Insert/update/delete rows (INSERT INTO ... / UPDATE ...)
 3. Query rows (SELECT ... FROM ...)

Foreign keys work like references: a Finding's `scan_id` column
must match a Scan's `id` column. If the scan is deleted, all its
findings are deleted too (CASCADE DELETE).

JSON columns store Python dicts/lists as a JSON string in the database.
SQLAlchemy automatically serializes/deserializes them for you.
"""
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
from sqlalchemy import JSON


def _utcnow() -> datetime:
    """Returns the current time in UTC. All timestamps are stored in UTC."""
    return datetime.now(timezone.utc)


def _new_uuid() -> str:
    """Generates a new UUID string for use as a primary key."""
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    """
    Base class for all ORM models. Every table class must inherit from this.

    `DeclarativeBase` is a modern SQLAlchemy 2.0 pattern that replaces the
    older `declarative_base()` function. It gives us type-safe mapped_column()
    definitions that work well with Python type checkers.
    """
    pass


# ─────────────────────────────────────────────────────────────────────────────
# Table 1: Projects
# ─────────────────────────────────────────────────────────────────────────────
# A Project groups multiple scans of the same codebase together.
# Example: "My Calculator Service" project might have 5 scans over time.

class ProjectRow(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    allowed_root: Mapped[str] = mapped_column(String(1000), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    # Relationship: one project has many scans
    scans: Mapped[List["ScanRow"]] = relationship(
        "ScanRow", back_populates="project", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("display_name", name="uq_projects_display_name"),
    )

    def __repr__(self) -> str:
        return f"<Project id={self.id!r} name={self.display_name!r}>"


# ─────────────────────────────────────────────────────────────────────────────
# Table 2: Scans
# ─────────────────────────────────────────────────────────────────────────────
# A Scan represents one execution of the AST scanner against a project.
# It contains the summary counts and links to the individual findings.

class ScanRow(Base):
    __tablename__ = "scans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    scanner_version: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    target_path: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duration_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Summary counts are stored as JSON (a Python dict in the database)
    # Example: {"total_files_scanned": 8, "total_findings": 6, ...}
    summary: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    errors: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True, default=list)
    warnings: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True, default=list)

    # Relationships
    project: Mapped[Optional["ProjectRow"]] = relationship(
        "ProjectRow", back_populates="scans"
    )
    findings: Mapped[List["FindingRow"]] = relationship(
        "FindingRow", back_populates="scan", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Scan id={self.id!r} status={self.status!r}>"


# ─────────────────────────────────────────────────────────────────────────────
# Table 3: Findings
# ─────────────────────────────────────────────────────────────────────────────
# A Finding is one specific logging anti-pattern detected by the AST scanner.

class FindingRow(Base):
    __tablename__ = "findings"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    scan_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # The rule that flagged this finding (LP001, LP002, ...)
    rule_id: Mapped[str] = mapped_column(String(20), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    confidence: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    remediation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Location in the source file
    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    line_start: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    line_end: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    column: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # The actual code snippet flagged (bounded — we don't store full files)
    evidence: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    has_logging: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Relationships
    scan: Mapped["ScanRow"] = relationship("ScanRow", back_populates="findings")
    diagnoses: Mapped[List["DiagnosisRow"]] = relationship(
        "DiagnosisRow", back_populates="finding", cascade="all, delete-orphan"
    )
    patches: Mapped[List["PatchRow"]] = relationship(
        "PatchRow", back_populates="finding", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Finding id={self.id!r} rule={self.rule_id!r}>"


# ─────────────────────────────────────────────────────────────────────────────
# Table 4: Diagnoses
# ─────────────────────────────────────────────────────────────────────────────
# A Diagnosis is the AI's analysis of a finding — why it's a problem and how
# to fix it. It's generated on demand and cached so we don't call the AI twice.

class DiagnosisRow(Base):
    __tablename__ = "diagnoses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    finding_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("findings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    is_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # The diagnosis content — stored as individual text fields (not raw JSON)
    # so they're queryable and can't accidentally store secrets
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    likely_cause: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    limitations: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    logging_recommendation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # List fields stored as JSON
    recommended_actions: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    # Relationship
    finding: Mapped["FindingRow"] = relationship("FindingRow", back_populates="diagnoses")

    def __repr__(self) -> str:
        return f"<Diagnosis id={self.id!r} finding={self.finding_id!r}>"


# ─────────────────────────────────────────────────────────────────────────────
# Table 5: Patches
# ─────────────────────────────────────────────────────────────────────────────
# A Patch is a proposed code change for a specific finding.
# It goes through states: proposed → approved/rejected → validated/validation_failed

class PatchRow(Base):
    __tablename__ = "patches"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    finding_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("findings.id", ondelete="CASCADE"), nullable=False, index=True
    )

    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    diff: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # The exact original and patched code snippets
    original_snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    patched_snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Hash of the file at patch generation time — used to detect stale patches
    original_file_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Current lifecycle state
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="proposed")

    provider: Mapped[str] = mapped_column(String(50), nullable=False, default="mock (demo)")
    is_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    finding: Mapped["FindingRow"] = relationship("FindingRow", back_populates="patches")
    validation_runs: Mapped[List["ValidationRunRow"]] = relationship(
        "ValidationRunRow", back_populates="patch", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Patch id={self.id!r} status={self.status!r}>"


# ─────────────────────────────────────────────────────────────────────────────
# Table 6: ValidationRuns
# ─────────────────────────────────────────────────────────────────────────────
# A ValidationRun records what happened when the sandbox tested an approved patch.
# Output is bounded to 16KB per stream — we never store unlimited log data.

class ValidationRunRow(Base):
    __tablename__ = "validation_runs"

    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    patch_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("patches.id", ondelete="CASCADE"), nullable=False, index=True
    )

    status: Mapped[str] = mapped_column(String(30), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    duration_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    exit_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Bounded output — 16KB max per stream (enforced at application layer too)
    stdout: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    stderr: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Parsed pytest results as JSON
    test_summary: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)

    timeout_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=30.0)
    sandbox_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    # Relationship
    patch: Mapped["PatchRow"] = relationship("PatchRow", back_populates="validation_runs")

    def __repr__(self) -> str:
        return f"<ValidationRun id={self.id!r} status={self.status!r}>"


# ─────────────────────────────────────────────────────────────────────────────
# Table 7: AgentRuns (Milestone 8 — Agentic Orchestration Traces)
# ─────────────────────────────────────────────────────────────────────────────

class AgentRunRow(Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    finding_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    current_step: Mapped[str] = mapped_column(String(60), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    total_duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    patch_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    steps: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True, default=list)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    def __repr__(self) -> str:
        return f"<AgentRun id={self.id!r} status={self.status!r}>"
