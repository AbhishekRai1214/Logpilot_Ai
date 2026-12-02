import ast
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Set, Tuple

from app.core.config import settings
from app.scanner.models import Finding, FindingSeverity, ScanReport, ScanStatus, ScanSummary
from app.scanner.visitor import LogPilotASTVisitor

logger = logging.getLogger("logpilot.scanner")

IGNORED_DIRS: Set[str] = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    ".next",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "build",
    "dist",
}


class CodeScanner:
    """
    Orchestrates deterministic AST static code analysis across Python projects.
    Enforces file size limits, max file caps, and safe syntax error handling.
    """

    def __init__(
        self,
        target_path: str,
        max_file_size: int = settings.MAX_FILE_SIZE_BYTES,
        max_files: int = settings.MAX_FILES_PER_SCAN,
        scanner_version: str = settings.SCANNER_VERSION,
    ):
        self.target_path = Path(target_path).resolve()
        self.max_file_size = max_file_size
        self.max_files = max_files
        self.scanner_version = scanner_version

    def run(self) -> ScanReport:
        start_time = time.perf_counter()
        findings: List[Finding] = []
        errors: List[str] = []
        warnings: List[str] = []
        files_scanned = 0

        logger.info("Scan started for target: %s", self.target_path)

        if not self.target_path.exists():
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            logger.warning("Scan target does not exist: %s", self.target_path)
            return ScanReport(
                status=ScanStatus.FAILED,
                scanner_version=self.scanner_version,
                target_path=str(self.target_path),
                scanned_at=datetime.now(timezone.utc).isoformat(),
                duration_ms=duration_ms,
                summary=ScanSummary(scan_duration_ms=duration_ms),
                findings=[],
                errors=[f"Target path does not exist: {self.target_path}"],
                warnings=[],
            )

        # Collect files to scan
        files_to_scan: List[Path] = []
        if self.target_path.is_file():
            if self.target_path.suffix == ".py":
                files_to_scan.append(self.target_path)
            else:
                warnings.append(f"Target file {self.target_path.name} is not a Python source file.")
        else:
            for root, dirs, files in os.walk(self.target_path):
                dirs[:] = sorted([d for d in dirs if d not in IGNORED_DIRS])
                for file in sorted(files):
                    if file.endswith(".py"):
                        files_to_scan.append(Path(root) / file)
                        if len(files_to_scan) >= self.max_files:
                            warnings.append(
                                f"Scan reached maximum file limit of {self.max_files}. Additional files were omitted."
                            )
                            break
                if len(files_to_scan) >= self.max_files:
                    break

        # Process each file
        for file_path in files_to_scan:
            files_scanned += 1
            file_findings, file_error, file_warning = self._scan_single_file(file_path)
            if file_error:
                errors.append(file_error)
            if file_warning:
                warnings.append(file_warning)
            findings.extend(file_findings)

        # Ensure deterministic finding ordering across platforms and filesystems
        findings.sort(key=lambda f: (f.file_path, f.line_start, f.column, f.rule_id))

        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

        # Determine overall scan status
        status = ScanStatus.COMPLETED
        if errors and not findings and files_scanned == 0:
            status = ScanStatus.FAILED
        elif errors:
            status = ScanStatus.PARTIAL

        # Aggregate summary statistics
        summary = ScanSummary(
            total_files_scanned=files_scanned,
            total_findings=len(findings),
            critical_count=sum(1 for f in findings if f.severity == FindingSeverity.CRITICAL),
            high_count=sum(1 for f in findings if f.severity == FindingSeverity.HIGH),
            medium_count=sum(1 for f in findings if f.severity == FindingSeverity.MEDIUM),
            low_count=sum(1 for f in findings if f.severity == FindingSeverity.LOW),
            scan_duration_ms=duration_ms,
        )

        logger.info(
            "Scan %s: %d files processed, %d findings in %.2f ms",
            status.value,
            files_scanned,
            len(findings),
            duration_ms,
        )

        return ScanReport(
            status=status,
            scanner_version=self.scanner_version,
            target_path=str(self.target_path),
            scanned_at=datetime.now(timezone.utc).isoformat(),
            duration_ms=duration_ms,
            summary=summary,
            findings=findings,
            errors=errors,
            warnings=warnings,
        )

    def _scan_single_file(self, file_path: Path) -> Tuple[List[Finding], Optional[str], Optional[str]]:
        # Guard: Check file size to prevent memory exhaustion (DoS)
        try:
            file_size = file_path.stat().st_size
            if file_size > self.max_file_size:
                return (
                    [],
                    None,
                    f"Skipped {file_path.name}: file size ({file_size} bytes) exceeds limit ({self.max_file_size} bytes)",
                )
        except OSError as os_err:
            return [], f"Failed to access file {file_path}: {str(os_err)}", None

        # Guard: Empty file handling
        if file_size == 0:
            return [], None, None

        # Read content safely with encoding fallback
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
        except UnicodeDecodeError:
            try:
                with open(file_path, "r", encoding="latin-1") as f:
                    content = f.read()
            except Exception as e:
                return [], f"Failed to read file {file_path}: {str(e)}", None

        # Parse AST safely
        try:
            tree = ast.parse(content, filename=str(file_path))
        except SyntaxError as syn_err:
            line_info = f" (line {syn_err.lineno})" if syn_err.lineno is not None else ""
            return [], f"SyntaxError in {file_path.name}{line_info}: {syn_err.msg}", None
        except Exception as parse_err:
            return [], f"Parse error in {file_path.name}: {str(parse_err)}", None

        # Relative path for portable findings
        try:
            rel_path = file_path.relative_to(self.target_path)
            display_path = str(rel_path)
        except ValueError:
            display_path = str(file_path)

        visitor = LogPilotASTVisitor(file_path=display_path, source_code=content)
        visitor.visit(tree)
        return visitor.findings, None, None
