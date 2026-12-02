from typing import List, Optional
from pydantic import BaseModel, Field


class SymbolInfo(BaseModel):
    """Metadata for a Python function, async function, method, or class."""
    name: str = Field(..., description="Symbol name (e.g. 'divide_numbers' or 'MyClass.method').")
    kind: str = Field(..., description="Symbol type: 'function', 'async_function', 'method', or 'class'.")
    file_path: str = Field(..., description="Path to the file defining this symbol.")
    line_start: int = Field(..., ge=1)
    line_end: int = Field(..., ge=1)
    signature: str = Field(..., description="Normalized parameter signature or class bases.")
    docstring: Optional[str] = Field(None, description="First line or bounded docstring summary.")


class CallerReference(BaseModel):
    """Cross-file or intra-file call site referencing the enclosing symbol."""
    caller_name: str = Field(..., description="Name of the calling function or module scope.")
    file_path: str = Field(..., description="File path containing the call site.")
    line_number: int = Field(..., ge=1)
    snippet: str = Field(..., description="Secret-redacted line snippet at the call site.")


class LoggingPattern(BaseModel):
    """Detected logging convention in the project."""
    logger_name: str = Field(..., description="Variable or module name used for logging (e.g. 'logger').")
    style: str = Field(..., description="Detected pattern (e.g. 'logging.getLogger(__name__)', 'structlog').")
    file_path: str = Field(..., description="File where this pattern was observed.")
    line_number: int = Field(..., ge=1)


class RetrievalRequest(BaseModel):
    """Request payload for retrieving codebase context around a static analysis finding."""
    file_path: str = Field(..., max_length=1024, description="Target file path relative to workspace.")
    line_start: int = Field(1, ge=1, description="1-indexed start line of the finding.")
    line_end: Optional[int] = Field(None, ge=1, description="Optional 1-indexed end line.")
    function_name: Optional[str] = Field(None, max_length=256, description="Enclosing function name if known.")
    project_root: Optional[str] = Field(
        None,
        max_length=1024,
        description="Optional sub-directory within workspace to index for callers and tests.",
    )
    context_lines: int = Field(
        15,
        ge=5,
        le=40,
        description="Number of surrounding source lines before and after the finding.",
    )


class RetrievalStats(BaseModel):
    """Telemetry describing what the retrieval engine indexed and found."""
    files_indexed: int = Field(0, ge=0)
    symbols_indexed: int = Field(0, ge=0)
    callers_found: int = Field(0, ge=0)
    tests_found: int = Field(0, ge=0)
    retrieval_ms: float = Field(0.0, ge=0.0)
    secrets_redacted: bool = Field(True)


class RetrievedContext(BaseModel):
    """Structured multi-file context assembled for AI diagnosis and patch synthesis."""
    file_path: str
    surrounding_code: str = Field(..., description="Line-numbered, secret-redacted source window.")
    enclosing_symbol: Optional[SymbolInfo] = None
    module_imports: List[str] = Field(default_factory=list)
    has_logging_import: bool = False
    detected_logger_name: Optional[str] = None
    project_logging_patterns: List[LoggingPattern] = Field(default_factory=list)
    related_callers: List[CallerReference] = Field(default_factory=list)
    related_test_files: List[str] = Field(default_factory=list)
    stats: RetrievalStats = Field(default_factory=RetrievalStats)
