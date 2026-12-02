import ast
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from app.core.config import settings
from app.diagnosis.sanitizer import redact_secrets
from app.retrieval.models import CallerReference, LoggingPattern, SymbolInfo
from app.scanner.engine import IGNORED_DIRS

logger = logging.getLogger("logpilot.retrieval.indexer")

LOGGING_METHODS = {"debug", "info", "warning", "warn", "error", "critical", "exception", "log"}


@dataclass
class IndexedFile:
    """AST-extracted metadata for a single Python source file."""
    path: Path
    rel_path: str
    lines: List[str]
    imports: List[str] = field(default_factory=list)
    has_logging_import: bool = False
    logger_names: List[str] = field(default_factory=list)
    symbols: List[SymbolInfo] = field(default_factory=list)
    logging_patterns: List[LoggingPattern] = field(default_factory=list)
    # Maps callee name -> list of (caller_name, line_number, snippet)
    calls: List[Tuple[str, str, int, str]] = field(default_factory=list)
    is_test_file: bool = False


class _FileASTIndexer(ast.NodeVisitor):
    """Visits a module AST to extract symbols, imports, logging patterns, and call sites."""

    def __init__(self, rel_path: str, lines: List[str]) -> None:
        self.rel_path = rel_path
        self.lines = lines
        self.imports: List[str] = []
        self.has_logging_import: bool = False
        self.logger_names: List[str] = []
        self.symbols: List[SymbolInfo] = []
        self.logging_patterns: List[LoggingPattern] = []
        self.calls: List[Tuple[str, str, int, str]] = []
        self._scope_stack: List[str] = []
        self._class_stack: List[str] = []

    def _current_caller(self) -> str:
        return ".".join(self._scope_stack) if self._scope_stack else "<module>"

    def _safe_line(self, lineno: int) -> str:
        if 1 <= lineno <= len(self.lines):
            return redact_secrets(self.lines[lineno - 1].strip())
        return ""

    @staticmethod
    def _format_args(args: ast.arguments) -> str:
        names = [a.arg for a in args.posonlyargs] + [a.arg for a in args.args]
        if args.vararg:
            names.append(f"*{args.vararg.arg}")
        names.extend(a.arg for a in args.kwonlyargs)
        if args.kwarg:
            names.append(f"**{args.kwarg.arg}")
        return f"({', '.join(names)})"

    @staticmethod
    def _extract_docstring(node: ast.AST) -> Optional[str]:
        doc = ast.get_docstring(node)  # type: ignore[arg-type]
        if not doc:
            return None
        first_line = doc.strip().splitlines()[0].strip()
        return redact_secrets(first_line[:240])

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            stmt = f"import {alias.name}" + (f" as {alias.asname}" if alias.asname else "")
            self.imports.append(stmt)
            root_mod = alias.name.split(".")[0]
            if root_mod in ("logging", "structlog", "loguru"):
                self.has_logging_import = True
                if root_mod == "logging" and alias.asname:
                    self.logger_names.append(alias.asname)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        imported = ", ".join(
            alias.name + (f" as {alias.asname}" if alias.asname else "")
            for alias in node.names
        )
        stmt = f"from {module} import {imported}"
        self.imports.append(stmt)

        root_mod = module.split(".")[0] if module else ""
        if root_mod in ("logging", "structlog", "loguru") or "logger" in imported.lower():
            self.has_logging_import = True
            for alias in node.names:
                name = alias.asname or alias.name
                if "log" in name.lower():
                    self.logger_names.append(name)
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        # Detect patterns like: logger = logging.getLogger(__name__)
        if isinstance(node.value, ast.Call):
            call_str = self._call_qualname(node.value.func)
            if call_str in (
                "logging.getLogger",
                "getLogger",
                "structlog.get_logger",
                "get_logger",
            ):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self.logger_names.append(target.id)
                        self.has_logging_import = True
                        self.logging_patterns.append(
                            LoggingPattern(
                                logger_name=target.id,
                                style=f"{call_str}(...)",
                                file_path=self.rel_path,
                                line_number=node.lineno,
                            )
                        )
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        end_line = getattr(node, "end_lineno", None) or node.lineno
        bases = [ast.unparse(b) for b in node.bases] if hasattr(ast, "unparse") else []
        sig = f"({', '.join(bases)})" if bases else ""
        self.symbols.append(
            SymbolInfo(
                name=node.name,
                kind="class",
                file_path=self.rel_path,
                line_start=node.lineno,
                line_end=end_line,
                signature=sig,
                docstring=self._extract_docstring(node),
            )
        )
        self._class_stack.append(node.name)
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()
        self._class_stack.pop()

    def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef, is_async: bool) -> None:
        end_line = getattr(node, "end_lineno", None) or node.lineno
        is_method = bool(self._class_stack)
        full_name = f"{self._class_stack[-1]}.{node.name}" if is_method else node.name
        kind = "method" if is_method else ("async_function" if is_async else "function")

        self.symbols.append(
            SymbolInfo(
                name=full_name,
                kind=kind,
                file_path=self.rel_path,
                line_start=node.lineno,
                line_end=end_line,
                signature=self._format_args(node.args),
                docstring=self._extract_docstring(node),
            )
        )
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_func(node, is_async=False)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_func(node, is_async=True)

    @staticmethod
    def _call_qualname(func_node: ast.AST) -> str:
        if isinstance(func_node, ast.Name):
            return func_node.id
        if isinstance(func_node, ast.Attribute):
            if isinstance(func_node.value, ast.Name):
                return f"{func_node.value.id}.{func_node.attr}"
            return func_node.attr
        return ""

    def visit_Call(self, node: ast.Call) -> None:
        qualname = self._call_qualname(node.func)
        if qualname:
            callee_short = qualname.split(".")[-1]
            self.calls.append(
                (callee_short, self._current_caller(), node.lineno, self._safe_line(node.lineno))
            )
            # Detect direct logging calls like logging.error(...) or logger.warning(...)
            if isinstance(node.func, ast.Attribute) and node.func.attr in LOGGING_METHODS:
                if isinstance(node.func.value, ast.Name):
                    obj_name = node.func.value.id
                    if "log" in obj_name.lower() or obj_name in self.logger_names:
                        if obj_name not in self.logger_names:
                            self.logger_names.append(obj_name)
                        self.logging_patterns.append(
                            LoggingPattern(
                                logger_name=obj_name,
                                style=f"{obj_name}.{node.func.attr}(...)",
                                file_path=self.rel_path,
                                line_number=node.lineno,
                            )
                        )
        self.generic_visit(node)


class CodebaseIndex:
    """
    Deterministic AST-based codebase index built over a bounded directory tree.
    Provides fast symbol lookup, caller resolution, logging convention detection,
    and candidate test file discovery without executing target code.
    """

    def __init__(self, search_root: Path, workspace_root: Path) -> None:
        self.search_root = search_root.resolve()
        self.workspace_root = workspace_root.resolve()
        self.files: Dict[str, IndexedFile] = {}
        self.total_symbols: int = 0

    def _to_rel_path(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.workspace_root)).replace("\\", "/")
        except ValueError:
            return str(path.name)

    def build(self, max_files: int = settings.MAX_FILES_PER_SCAN) -> "CodebaseIndex":
        py_files: List[Path] = []
        if self.search_root.is_file():
            if self.search_root.suffix == ".py":
                py_files.append(self.search_root)
        elif self.search_root.is_dir():
            for root, dirs, files in os.walk(self.search_root):
                dirs[:] = sorted([d for d in dirs if d not in IGNORED_DIRS])
                for file in sorted(files):
                    if file.endswith(".py"):
                        py_files.append(Path(root) / file)
                        if len(py_files) >= max_files:
                            break
                if len(py_files) >= max_files:
                    break

        for file_path in py_files:
            indexed = self._index_single_file(file_path)
            if indexed:
                self.files[indexed.rel_path] = indexed
                self.total_symbols += len(indexed.symbols)

        return self

    def _index_single_file(self, file_path: Path) -> Optional[IndexedFile]:
        try:
            if file_path.stat().st_size > settings.MAX_FILE_SIZE_BYTES:
                return None
            try:
                content = file_path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                content = file_path.read_text(encoding="latin-1")
            tree = ast.parse(content, filename=str(file_path))
        except (OSError, SyntaxError) as exc:
            logger.debug("Skipping file %s during indexing: %s", file_path, exc)
            return None

        rel_path = self._to_rel_path(file_path)
        lines = content.splitlines()
        visitor = _FileASTIndexer(rel_path=rel_path, lines=lines)
        visitor.visit(tree)

        fname = file_path.name
        is_test = (
            fname.startswith("test_")
            or fname.endswith("_test.py")
            or "tests" in file_path.parts
        )

        # Deduplicate logger names preserving order
        seen_loggers: Set[str] = set()
        unique_loggers: List[str] = []
        for ln in visitor.logger_names:
            if ln not in seen_loggers:
                seen_loggers.add(ln)
                unique_loggers.append(ln)

        return IndexedFile(
            path=file_path.resolve(),
            rel_path=rel_path,
            lines=lines,
            imports=visitor.imports,
            has_logging_import=visitor.has_logging_import,
            logger_names=unique_loggers,
            symbols=visitor.symbols,
            logging_patterns=visitor.logging_patterns,
            calls=visitor.calls,
            is_test_file=is_test,
        )

    def find_enclosing_symbol(
        self,
        rel_path: str,
        line_start: int,
        function_name: Optional[str] = None,
    ) -> Optional[SymbolInfo]:
        file_entry = self.files.get(rel_path)
        if not file_entry:
            return None

        # Prefer innermost symbol (function/method over outer class) covering line_start
        covering = [
            sym
            for sym in file_entry.symbols
            if sym.line_start <= line_start <= sym.line_end
        ]
        if covering:
            # Smallest span is the innermost symbol
            covering.sort(key=lambda s: (s.line_end - s.line_start, s.kind == "class"))
            return covering[0]

        if function_name:
            for sym in file_entry.symbols:
                if sym.name == function_name or sym.name.endswith(f".{function_name}"):
                    return sym
        return None

    def find_callers(self, symbol_name: str, limit: int = 5) -> List[CallerReference]:
        short_name = symbol_name.split(".")[-1]
        callers: List[CallerReference] = []
        for entry in self.files.values():
            for callee, caller_name, lineno, snippet in entry.calls:
                if callee == short_name:
                    callers.append(
                        CallerReference(
                            caller_name=caller_name,
                            file_path=entry.rel_path,
                            line_number=lineno,
                            snippet=snippet,
                        )
                    )
                    if len(callers) >= limit:
                        return callers
        return callers

    def find_related_tests(
        self,
        target_rel_path: str,
        symbol_name: Optional[str] = None,
        limit: int = 5,
    ) -> List[str]:
        module_stem = Path(target_rel_path).stem
        short_sym = symbol_name.split(".")[-1] if symbol_name else None
        scored: List[Tuple[int, str]] = []

        for entry in self.files.values():
            if not entry.is_test_file:
                continue
            score = 0
            if module_stem in entry.path.name:
                score += 3
            if any(module_stem in imp for imp in entry.imports):
                score += 2
            if short_sym and any(callee == short_sym for callee, _, _, _ in entry.calls):
                score += 2
            if score > 0:
                scored.append((score, entry.rel_path))

        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return [path for _, path in scored[:limit]]

    def collect_logging_patterns(self, target_rel_path: str, limit: int = 6) -> List[LoggingPattern]:
        patterns: List[LoggingPattern] = []
        # Prioritize target file patterns first
        target_entry = self.files.get(target_rel_path)
        if target_entry:
            patterns.extend(target_entry.logging_patterns)

        for rel, entry in self.files.items():
            if rel == target_rel_path or entry.is_test_file:
                continue
            for pat in entry.logging_patterns:
                patterns.append(pat)
                if len(patterns) >= limit:
                    return patterns[:limit]
        return patterns[:limit]
