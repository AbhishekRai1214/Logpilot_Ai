import ast
import tempfile
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import app
from app.scanner.engine import CodeScanner
from app.scanner.visitor import LogPilotASTVisitor
from app.scanner.models import FindingSeverity, FindingCategory, ScanStatus

client = TestClient(app)


def test_empty_except_detected():
    code = """
try:
    val = 10 / 0
except ZeroDivisionError:
    pass
"""
    tree = ast.parse(code)
    visitor = LogPilotASTVisitor("dummy.py", code)
    visitor.visit(tree)

    assert len(visitor.findings) == 1
    f = visitor.findings[0]
    assert f.rule_id == "LP001"
    assert f.category == FindingCategory.EMPTY_EXCEPT
    assert f.severity == FindingSeverity.HIGH
    assert f.line_start == 4
    assert f.confidence == "high"  # FindingConfidence.HIGH serializes to "high"


def test_bare_except_detected():
    """
    A bare `except: pass` should be reported as LP002 (BARE_EXCEPT), not LP001.
    The visitor processes bare-except blocks in their own branch (step 1) before
    checking for an empty body (step 3). LP002 correctly captures that this handler
    traps SystemExit and KeyboardInterrupt in addition to being empty.
    """
    code = """
try:
    do_something()
except:
    pass
"""
    tree = ast.parse(code)
    visitor = LogPilotASTVisitor("dummy.py", code)
    visitor.visit(tree)

    assert len(visitor.findings) == 1
    f = visitor.findings[0]
    # Bare except is handled by the LP002 rule (bare-except branch) which takes
    # priority. LP001 only fires for typed except blocks with an empty body.
    assert f.rule_id == "LP002"
    assert f.category == FindingCategory.BARE_EXCEPT
    assert f.severity == FindingSeverity.HIGH


def test_swallowed_exception_without_log_detected():
    code = """
def process():
    try:
        item = fetch()
        return item
    except Exception:
        return None
"""
    tree = ast.parse(code)
    visitor = LogPilotASTVisitor("dummy.py", code)
    visitor.visit(tree)

    assert len(visitor.findings) == 1
    finding = visitor.findings[0]
    assert finding.rule_id == "LP003"
    assert finding.severity == FindingSeverity.CRITICAL
    assert finding.function_name == "process"
    assert finding.line_start == 6


def test_deduplication_single_finding_per_except_handler():
    """
    Ensure a single except block does NOT produce compounding duplicate findings
    (e.g., LP002 + LP003 + LP004 on the exact same lines).
    """
    code = """
def run():
    try:
        exec_something()
    except:
        return False
"""
    tree = ast.parse(code)
    visitor = LogPilotASTVisitor("dummy.py", code)
    visitor.visit(tree)

    # Exactly 1 primary finding, NOT 3 duplicate findings!
    assert len(visitor.findings) == 1
    assert visitor.findings[0].rule_id == "LP002"
    assert visitor.findings[0].category == FindingCategory.BARE_EXCEPT


def test_proper_logging_is_never_flagged():
    code = """
import logging
logger = logging.getLogger(__name__)

def safe_divide(a, b):
    try:
        return a / b
    except ZeroDivisionError as err:
        logger.exception("Division by zero occurred: %s", err)
        return 0.0
"""
    tree = ast.parse(code)
    visitor = LogPilotASTVisitor("dummy.py", code)
    visitor.visit(tree)

    # ZERO findings because logger.exception was used
    assert len(visitor.findings) == 0


def test_empty_source_file_handling():
    """Empty files must produce 0 findings and 0 errors."""
    with tempfile.NamedTemporaryFile(suffix=".py", mode="w", delete=False) as tmp:
        tmp.write("")
        tmp_path = Path(tmp.name)

    try:
        scanner = CodeScanner(str(tmp_path))
        report = scanner.run()
        assert report.summary.total_files_scanned == 1
        assert len(report.findings) == 0
        assert len(report.errors) == 0
        assert report.status == ScanStatus.COMPLETED
    finally:
        tmp_path.unlink()


def test_syntax_error_handling():
    """Malformed syntax must be caught gracefully and recorded in errors."""
    with tempfile.NamedTemporaryFile(suffix=".py", mode="w", delete=False) as tmp:
        tmp.write("def broken_syntax(:\n    pass\n")
        tmp_path = Path(tmp.name)

    try:
        scanner = CodeScanner(str(tmp_path))
        report = scanner.run()
        assert report.summary.total_files_scanned == 1
        assert len(report.findings) == 0
        assert len(report.errors) == 1
        assert "SyntaxError" in report.errors[0]
    finally:
        tmp_path.unlink()


def test_file_size_limit_guard():
    """Files exceeding max_file_size must be skipped safely with a warning."""
    with tempfile.NamedTemporaryFile(suffix=".py", mode="w", delete=False) as tmp:
        tmp.write("# " + "A" * 5000)
        tmp_path = Path(tmp.name)

    try:
        # Set max_file_size to 1000 bytes
        scanner = CodeScanner(str(tmp_path), max_file_size=1000)
        report = scanner.run()
        assert len(report.warnings) == 1
        assert "exceeds limit" in report.warnings[0]
    finally:
        tmp_path.unlink()


def test_scan_buggy_python_project_end_to_end():
    examples_dir = Path(__file__).resolve().parent.parent.parent.parent / "examples" / "buggy-python-project"
    assert examples_dir.exists(), f"Examples directory missing at: {examples_dir}"

    scanner = CodeScanner(str(examples_dir))
    report = scanner.run()

    assert report.scan_id is not None
    assert report.status == ScanStatus.COMPLETED
    assert report.scanner_version == "0.2.0"
    assert report.duration_ms > 0
    assert report.summary.total_files_scanned >= 2
    assert report.summary.total_findings >= 3
    assert report.summary.critical_count >= 1
    assert report.summary.high_count >= 1
    assert len(report.errors) == 0

    # Ensure findings have line_start and confidence fields
    for f in report.findings:
        assert f.line_start > 0
        assert f.confidence in ("high", "medium", "low")  # FindingConfidence enum values
        assert f.remediation is not None


def test_scan_api_endpoint_success():
    examples_dir = Path(__file__).resolve().parent.parent.parent.parent / "examples" / "buggy-python-project"
    response = client.post("/api/v1/scan", json={"target_path": str(examples_dir)})

    assert response.status_code == 200
    data = response.json()
    assert "scan_id" in data
    assert data["status"] == "completed"
    assert "scanner_version" in data
    assert "summary" in data
    assert data["summary"]["total_findings"] >= 3
    assert len(data["findings"]) == data["summary"]["total_findings"]


def test_scan_api_endpoint_invalid_path():
    response = client.post("/api/v1/scan", json={"target_path": "non_existent_folder_xyz"})
    assert response.status_code == 404


def test_scan_api_endpoint_path_traversal_blocked():
    """Security test: Attempts to scan outside the allowed workspace must be rejected with 403."""
    response = client.post("/api/v1/scan", json={"target_path": "../../.."})
    assert response.status_code == 403
    data = response.json()
    assert "Access denied" in data["detail"]


def test_confidence_serialization_values():
    """Verify that FindingConfidence serializes to lowercase 'high', 'medium', 'low'."""
    from app.scanner.models import FindingConfidence, Finding

    assert FindingConfidence.HIGH.value == "high"
    assert FindingConfidence.MEDIUM.value == "medium"
    assert FindingConfidence.LOW.value == "low"

    f = Finding(
        id="test12345678",
        rule_id="LP001",
        title="Test finding",
        description="Test description",
        severity=FindingSeverity.HIGH,
        category=FindingCategory.EMPTY_EXCEPT,
        file_path="test.py",
        line_start=1,
        evidence="except: pass",
        remediation="Log the error",
        confidence=FindingConfidence.HIGH,
    )
    dumped = f.model_dump()
    assert dumped["confidence"] == "high"


def test_scope_traversal_nested_function_not_credited():
    """
    If an unlogged except handler defines a nested function that calls logger.info(),
    the outer handler must STILL be flagged as swallowed because the outer scope has no logging.
    """
    code = """
try:
    do_something()
except Exception:
    def nested_worker():
        import logging
        logging.info("Inside nested function only")
    # Outer block has NO logging and swallows Exception
"""
    tree = ast.parse(code)
    visitor = LogPilotASTVisitor("dummy.py", code)
    visitor.visit(tree)

    # Must produce LP003 because outer handler did not log or re-raise
    assert len(visitor.findings) == 1
    assert visitor.findings[0].rule_id == "LP003"
    assert visitor.findings[0].category == FindingCategory.SWALLOWED_EXCEPTION


def test_scope_traversal_nested_try_except_raise_not_credited():
    """
    If an except handler contains an inner try...except block where the inner handler raises,
    that inner raise must NOT be credited as a re-raise of the outer exception.
    """
    code = """
try:
    primary_operation()
except Exception:
    try:
        cleanup()
    except InnerCleanupError:
        raise
    # Outer Exception is still swallowed!
"""
    tree = ast.parse(code)
    visitor = LogPilotASTVisitor("dummy.py", code)
    visitor.visit(tree)

    assert len(visitor.findings) == 1
    assert visitor.findings[0].rule_id == "LP003"
    assert visitor.findings[0].category == FindingCategory.SWALLOWED_EXCEPTION


def test_direct_logging_import_recognized():
    """
    If a file imports logging functions directly (e.g. from logging import exception),
    calling exception() must be recognized as valid logging and not flagged as swallowed.
    """
    code = """
from logging import exception

try:
    compute()
except ValueError as err:
    exception("Computation failed: %s", err)
"""
    tree = ast.parse(code)
    visitor = LogPilotASTVisitor("dummy.py", code)
    visitor.visit(tree)

    assert len(visitor.findings) == 0


def test_deterministic_finding_order():
    """
    Multiple scan runs over the same codebase must produce findings in identical order.
    """
    examples_dir = Path(__file__).resolve().parent.parent.parent.parent / "examples" / "buggy-python-project"
    scanner1 = CodeScanner(str(examples_dir))
    report1 = scanner1.run()

    scanner2 = CodeScanner(str(examples_dir))
    report2 = scanner2.run()

    assert len(report1.findings) == len(report2.findings)
    ids1 = [f.id for f in report1.findings]
    ids2 = [f.id for f in report2.findings]
    assert ids1 == ids2

