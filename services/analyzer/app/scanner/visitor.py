import ast
import hashlib
from typing import Generator, List, Optional, Set
from app.scanner.models import Finding, FindingCategory, FindingConfidence, FindingSeverity

LOGGING_METHODS = {
    "debug",
    "info",
    "warning",
    "warn",
    "error",
    "exception",
    "critical",
    "log",
}

DEFAULT_LOGGER_NAMES = {"logger", "log", "LOGGER", "LOG", "logging", "loguru"}


class LogPilotASTVisitor(ast.NodeVisitor):
    """
    AST Visitor that inspects Python Abstract Syntax Trees for logging anti-patterns,
    swallowed exceptions, empty except blocks, and unlogged fallbacks.

    Features:
    - Scope-aware AST traversal: excludes nested functions, lambdas, and classes from outer handler actions.
    - Import-aware logging detection: recognizes both attribute calls (logger.error) and direct imports (from logging import exception).
    - Differentiates bare re-raise (raise) from new exception raise (raise Exc()).
    - Clean confidence classification: 'high', 'medium', 'low'.
    """

    def __init__(self, file_path: str, source_code: str):
        self.file_path = file_path
        self.source_code = source_code
        self.source_lines = source_code.splitlines()
        self.findings: List[Finding] = []
        self.current_function: Optional[str] = None

        # Import tracking
        self.imported_logging_modules: Set[str] = set()
        self.imported_logging_symbols: Set[str] = set()

    def visit_Import(self, node: ast.Import):
        for alias in node.names:
            name = alias.asname or alias.name
            if alias.name in ("logging", "loguru"):
                self.imported_logging_modules.add(name)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom):
        if node.module and (node.module == "logging" or node.module.startswith("logging.")):
            for alias in node.names:
                imported_name = alias.asname or alias.name
                if alias.name in LOGGING_METHODS:
                    self.imported_logging_symbols.add(imported_name)
                elif alias.name == "getLogger":
                    self.imported_logging_symbols.add(imported_name)
        elif node.module == "loguru":
            for alias in node.names:
                imported_name = alias.asname or alias.name
                if alias.name == "logger":
                    self.imported_logging_modules.add(imported_name)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef):
        prev_function = self.current_function
        self.current_function = node.name
        self.generic_visit(node)
        self.current_function = prev_function

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef):
        prev_function = self.current_function
        self.current_function = node.name
        self.generic_visit(node)
        self.current_function = prev_function

    def visit_Try(self, node: ast.Try):
        """
        Inspect each exception handler in a try...except construct.
        """
        for handler in node.handlers:
            self._analyze_except_handler(handler, node)

        # Continue traversing inner blocks (e.g. nested try blocks)
        self.generic_visit(node)

    def _analyze_except_handler(self, handler: ast.ExceptHandler, parent_try: ast.Try):
        line_num = handler.lineno
        end_line_num = getattr(handler, "end_lineno", line_num)
        col_offset = handler.col_offset

        # Extract code snippet for evidence
        evidence = self._get_code_snippet(line_num, end_line_num)

        # Scope-aware inspections (does not descend into nested functions or classes)
        has_logging = self._has_logging_call(handler.body)
        has_print = self._has_print_call(handler.body)
        has_bare_raise, has_new_raise = self._get_raise_status(handler.body)
        has_return = self._has_return_statement(handler.body)
        is_empty = self._is_empty_or_pass(handler.body)

        has_any_raise = has_bare_raise or has_new_raise
        exception_name = self._get_exception_name(handler.type)

        # -------------------------------------------------------------
        # 1. BARE EXCEPT HANDLING (handler.type is None)
        # -------------------------------------------------------------
        if handler.type is None:
            # Case A: Bare except that re-raises (e.g., cleanup pattern: except: cleanup(); raise)
            if has_bare_raise:
                finding_id = self._generate_id("LP002", line_num)
                self.findings.append(
                    Finding(
                        id=finding_id,
                        rule_id="LP002",
                        title="Potential code smell: Bare 'except:' re-raises but temporarily intercepts system exits",
                        description=(
                            "A bare 'except:' clause intercepts SystemExit, KeyboardInterrupt, and GeneratorExit. "
                            "Although it re-raises, consider using 'except Exception:' or a 'finally:' block for cleanup."
                        ),
                        severity=FindingSeverity.LOW,
                        category=FindingCategory.BARE_EXCEPT,
                        file_path=self.file_path,
                        line_start=line_num,
                        line_end=end_line_num,
                        column=col_offset,
                        evidence=evidence,
                        remediation="Use 'except Exception:' or a 'finally:' block to avoid temporarily trapping system signals.",
                        confidence=FindingConfidence.LOW,
                        function_name=self.current_function,
                        has_logging=has_logging,
                    )
                )
                return

            # Case B: Bare except with logging, but no re-raise
            if has_logging:
                finding_id = self._generate_id("LP002", line_num)
                self.findings.append(
                    Finding(
                        id=finding_id,
                        rule_id="LP002",
                        title="Potential code smell: Bare 'except:' logs but traps system signals",
                        description=(
                            "A bare 'except:' clause catches SystemExit and KeyboardInterrupt. "
                            "Even though diagnostic logging exists, specify 'except Exception:' to allow clean process termination."
                        ),
                        severity=FindingSeverity.MEDIUM,
                        category=FindingCategory.BARE_EXCEPT,
                        file_path=self.file_path,
                        line_start=line_num,
                        line_end=end_line_num,
                        column=col_offset,
                        evidence=evidence,
                        remediation="Replace bare 'except:' with 'except Exception as err:' to preserve standard signal handling.",
                        confidence=FindingConfidence.MEDIUM,
                        function_name=self.current_function,
                        has_logging=True,
                    )
                )
                return

            # Case C: Bare except completely unlogged & unraised
            finding_id = self._generate_id("LP002", line_num)
            self.findings.append(
                Finding(
                    id=finding_id,
                    rule_id="LP002",
                    title="Potential unlogged error: Bare 'except:' clause without structured diagnostics",
                    description=(
                        "A bare 'except:' clause catches all exceptions including system exits without "
                        "recording structured diagnostic logs. In production, this can hide critical defects."
                    ),
                    severity=FindingSeverity.HIGH,
                    category=FindingCategory.BARE_EXCEPT,
                    file_path=self.file_path,
                    line_start=line_num,
                    line_end=end_line_num,
                    column=col_offset,
                    evidence=evidence,
                    remediation="Replace bare 'except:' with 'except Exception as err:' and log via logger.exception().",
                    confidence=FindingConfidence.HIGH,
                    function_name=self.current_function,
                    has_logging=False,
                )
            )
            return

        # -------------------------------------------------------------
        # 2. PROPERLY LOGGED OR PROPERLY RE-RAISED HANDLERS
        # -------------------------------------------------------------
        # If the handler caught a specific exception and either logged it or re-raised it,
        # it is NOT an observability gap!
        if has_logging or has_any_raise:
            return

        # -------------------------------------------------------------
        # 3. DEDUPLICATION HIERARCHY FOR SPECIFIC EXCEPTIONS
        # -------------------------------------------------------------
        # Priority A: Empty or Pass exception block
        if is_empty:
            finding_id = self._generate_id("LP001", line_num)
            self.findings.append(
                Finding(
                    id=finding_id,
                    rule_id="LP001",
                    title="Potential unlogged error: Empty exception handler completely silences failures",
                    description=(
                        f"The except block for '{exception_name}' contains only 'pass' or '...'. "
                        f"Exceptions on this code path are silently dropped with zero diagnostics."
                    ),
                    severity=FindingSeverity.HIGH,
                    category=FindingCategory.EMPTY_EXCEPT,
                    file_path=self.file_path,
                    line_start=line_num,
                    line_end=end_line_num,
                    column=col_offset,
                    evidence=evidence,
                    remediation=(
                        f"Add structured diagnostic logging (e.g., logger.warning or logger.exception) "
                        f"with contextual parameters before passing."
                    ),
                    confidence=FindingConfidence.HIGH,
                    function_name=self.current_function,
                    has_logging=False,
                )
            )
            return

        # Priority B: Swallowed exception without logging or re-raising
        if not has_logging and not has_any_raise:
            title = (
                f"Potential observability gap: Exception '{exception_name}' logged via print() instead of diagnostic logger"
                if has_print
                else f"Potential observability gap: Exception '{exception_name}' swallowed without diagnostic log or re-raise"
            )
            severity = FindingSeverity.MEDIUM if has_print else FindingSeverity.CRITICAL

            finding_id = self._generate_id("LP003", line_num)
            self.findings.append(
                Finding(
                    id=finding_id,
                    rule_id="LP003",
                    title=title,
                    description=(
                        f"Exception '{exception_name}' is caught and handled without recording a structured "
                        f"log or re-raising. Failures on this path will not produce diagnostic evidence in production."
                    ),
                    severity=severity,
                    category=FindingCategory.SWALLOWED_EXCEPTION,
                    file_path=self.file_path,
                    line_start=line_num,
                    line_end=end_line_num,
                    column=col_offset,
                    evidence=evidence,
                    remediation="Log the caught exception using logger.exception() or logger.error() with relevant arguments.",
                    confidence=FindingConfidence.HIGH,
                    function_name=self.current_function,
                    has_logging=False,
                )
            )
            return

        # Priority C: Unlogged fallback return
        if has_return and not has_logging:
            finding_id = self._generate_id("LP004", line_num)
            self.findings.append(
                Finding(
                    id=finding_id,
                    rule_id="LP004",
                    title=f"Potential unlogged error path: Silent fallback return in '{exception_name}' handler",
                    description=(
                        f"The handler catches '{exception_name}' and returns a fallback value "
                        f"without recording a diagnostic log explaining why the primary operation failed."
                    ),
                    severity=FindingSeverity.MEDIUM,
                    category=FindingCategory.UNLOGGED_FALLBACK,
                    file_path=self.file_path,
                    line_start=line_num,
                    line_end=end_line_num,
                    column=col_offset,
                    evidence=evidence,
                    remediation="Record a warning log explaining that a fallback value is being returned due to an error.",
                    confidence=FindingConfidence.MEDIUM,
                    function_name=self.current_function,
                    has_logging=False,
                )
            )

    # -----------------------------------------------------------------
    # Scope-Aware Traversal Helpers
    # -----------------------------------------------------------------

    def _iter_scope_nodes(self, stmts: List[ast.stmt]) -> Generator[ast.AST, None, None]:
        """
        Walk statements within the current exception handler's scope.
        Crucially stops traversal when encountering nested functions, async functions,
        classes, lambdas, or nested exception handlers, ensuring their statements
        are never credited to the outer handler.
        """
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            for node in ast.iter_child_nodes(stmt):
                # Guard against traversing into nested scopes or inner except handlers
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda, ast.ExceptHandler)):
                    continue
                yield node
                # Recursively walk sub-nodes within this statement
                yield from self._walk_non_scope_children(node)
            yield stmt

    def _walk_non_scope_children(self, parent: ast.AST) -> Generator[ast.AST, None, None]:
        for child in ast.iter_child_nodes(parent):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda, ast.ExceptHandler)):
                continue
            yield child
            yield from self._walk_non_scope_children(child)

    def _has_logging_call(self, body: List[ast.stmt]) -> bool:
        """
        Check if any call within the handler scope invokes a structured logger.
        Recognizes:
        - Attribute calls: logger.error, logging.warning, self.logger.info, etc.
        - Direct imports: from logging import error; error(...)
        """
        for node in self._iter_scope_nodes(body):
            if isinstance(node, ast.Call):
                func = node.func
                # Attribute call (e.g. logger.info, logging.error, self.logger.debug)
                if isinstance(func, ast.Attribute):
                    attr_name = func.attr.lower()
                    if attr_name in LOGGING_METHODS:
                        # Check base object
                        if isinstance(func.value, ast.Name):
                            base_name = func.value.id.lower()
                            if (
                                base_name in DEFAULT_LOGGER_NAMES
                                or base_name in self.imported_logging_modules
                                or "log" in base_name
                            ):
                                return True
                        elif isinstance(func.value, ast.Attribute):
                            # e.g. self.logger, app.logger
                            if "log" in func.value.attr.lower():
                                return True
                        else:
                            # Conservative match for any logger-like call
                            return True
                # Direct name call (e.g. from logging import exception -> exception(...))
                elif isinstance(func, ast.Name):
                    if func.id in self.imported_logging_symbols:
                        return True
        return False

    def _has_print_call(self, body: List[ast.stmt]) -> bool:
        for node in self._iter_scope_nodes(body):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
                return True
        return False

    def _get_raise_status(self, body: List[ast.stmt]) -> tuple[bool, bool]:
        """
        Returns (has_bare_raise, has_new_raise) in handler scope.
        Excludes raises that occur inside inner exception handlers of nested try blocks.
        """
        has_bare = False
        has_new = False

        for node in self._iter_scope_nodes(body):
            # If an inner try block exists, don't attribute raises inside its inner handlers to this handler
            if isinstance(node, ast.ExceptHandler):
                continue
            if isinstance(node, ast.Raise):
                if node.exc is None:
                    has_bare = True
                else:
                    has_new = True

        return has_bare, has_new

    def _has_return_statement(self, body: List[ast.stmt]) -> bool:
        for node in self._iter_scope_nodes(body):
            if isinstance(node, ast.Return):
                return True
        return False

    def _is_empty_or_pass(self, body: List[ast.stmt]) -> bool:
        if not body:
            return True
        for stmt in body:
            if isinstance(stmt, ast.Pass):
                continue
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
                # Ellipsis (...) or standalone string
                continue
            return False
        return True

    def _get_exception_name(self, node: Optional[ast.AST]) -> str:
        if node is None:
            return "bare except"
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return f"{self._get_attribute_name(node.value)}.{node.attr}"
        return "Exception"

    def _get_attribute_name(self, node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return f"{self._get_attribute_name(node.value)}.{node.attr}"
        return ""

    def _get_code_snippet(self, start_line: int, end_line: int) -> str:
        s = max(0, start_line - 1)
        e = min(len(self.source_lines), end_line)
        return "\n".join(self.source_lines[s:e])

    def _generate_id(self, rule_id: str, line_number: int) -> str:
        # Normalize relative path with forward slashes for cross-platform deterministic ID
        norm_path = self.file_path.replace("\\", "/")
        raw = f"{norm_path}:{line_number}:{rule_id}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
