import uuid
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class FindingSeverity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


class FindingCategory(str, Enum):
    EMPTY_EXCEPT = "EMPTY_EXCEPT"
    SWALLOWED_EXCEPTION = "SWALLOWED_EXCEPTION"
    BARE_EXCEPT = "BARE_EXCEPT"
    UNLOGGED_FALLBACK = "UNLOGGED_FALLBACK"
    UNHANDLED_RISKY_OPERATION = "UNHANDLED_RISKY_OPERATION"


class FindingConfidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ScanStatus(str, Enum):
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"


class Finding(BaseModel):
    id: str = Field(..., description="Unique deterministic identifier for the finding")
    rule_id: str = Field(..., description="Rule code, e.g. LP001")
    title: str = Field(..., description="Short summary of the finding")
    description: str = Field(..., description="Detailed explanation of why this was flagged")
    severity: FindingSeverity
    category: FindingCategory
    file_path: str = Field(..., description="Path to the file containing the finding")
    line_start: int = Field(..., description="1-indexed line number where the issue starts")
    line_end: Optional[int] = Field(None, description="End line number of the block")
    column: int = Field(0, description="Column offset")
    evidence: str = Field(..., description="Code snippet demonstrating the anti-pattern")
    remediation: str = Field(..., description="Recommended fix or logging approach")
    confidence: FindingConfidence = Field(
        FindingConfidence.HIGH,
        description="Confidence in finding: 'high', 'medium', or 'low'"
    )
    function_name: Optional[str] = Field(None, description="Name of the enclosing function if any")
    has_logging: bool = Field(False, description="Whether any logging was detected in this block")

    # Backward compatibility aliases for existing clients
    @property
    def line_number(self) -> int:
        return self.line_start

    @property
    def end_line_number(self) -> Optional[int]:
        return self.line_end

    @property
    def suggestion(self) -> str:
        return self.remediation

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "id": "e3b0c44298fc",
                "rule_id": "LP001",
                "title": "Potential observability gap: Empty exception handler silences errors",
                "description": "The except block for 'ZeroDivisionError' contains only 'pass'.",
                "severity": "HIGH",
                "category": "EMPTY_EXCEPT",
                "file_path": "calculator.py",
                "line_start": 12,
                "line_end": 13,
                "column": 4,
                "evidence": "except ZeroDivisionError:\n    pass",
                "remediation": "Add structured logger.warning() before passing.",
                "confidence": "high",
                "function_name": "divide_numbers",
                "has_logging": False
            }
        }
    }

    # Serialization helper to include legacy alias fields for backwards compatibility with existing UI
    def model_dump(self, *args, **kwargs):
        d = super().model_dump(*args, **kwargs)
        d["line_number"] = self.line_start
        d["end_line_number"] = self.line_end
        d["suggestion"] = self.remediation
        return d


class ScanSummary(BaseModel):
    total_files_scanned: int = 0
    total_findings: int = 0
    critical_count: int = 0
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    scan_duration_ms: float = 0.0


class ScanReport(BaseModel):
    scan_id: str = Field(default_factory=lambda: str(uuid.uuid4()), description="Unique ID for this scan run")
    status: ScanStatus = Field(ScanStatus.COMPLETED, description="Status of the scan")
    scanner_version: str = Field("0.2.0", description="Version of the scanner engine used")
    target_path: str
    scanned_at: str
    duration_ms: float = Field(0.0, description="Total execution duration in milliseconds")
    summary: ScanSummary
    findings: List[Finding] = []
    errors: List[str] = []
    warnings: List[str] = []
