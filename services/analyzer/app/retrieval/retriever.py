import logging
import time
from pathlib import Path
from typing import Optional

from app.api.v1.scan import get_allowed_root, validate_and_resolve_path
from app.diagnosis.sanitizer import bound_source_excerpt, redact_secrets
from app.retrieval.indexer import CodebaseIndex
from app.retrieval.models import RetrievalRequest, RetrievalStats, RetrievedContext

logger = logging.getLogger("logpilot.retrieval.retriever")

PROJECT_MARKERS = ("pyproject.toml", "pytest.ini", "setup.py", "setup.cfg", "requirements.txt")


def infer_project_root(target_file: Path, allowed_root: Path) -> Path:
    """
    Infers the nearest Python project root enclosing `target_file` without ever
    escaping `allowed_root`.
    """
    allowed = allowed_root.resolve()
    current = target_file.resolve().parent

    while True:
        if any((current / marker).exists() for marker in PROJECT_MARKERS):
            return current
        if current == allowed or allowed not in current.parents:
            break
        current = current.parent

    # Fallback: use immediate parent directory of target_file (or allowed_root if direct child)
    return target_file.resolve().parent


def _extract_surrounding_window(
    lines: list[str],
    line_start: int,
    line_end: Optional[int],
    context_lines: int,
) -> str:
    """
    Builds a line-numbered, secret-redacted, bounded snippet around the target lines.
    """
    if not lines:
        return ""

    end_anchor = line_end if (line_end and line_end >= line_start) else line_start
    start_idx = max(0, line_start - 1 - context_lines)
    end_idx = min(len(lines), end_anchor + context_lines)

    numbered = [
        f"{idx + 1:>4} | {lines[idx]}"
        for idx in range(start_idx, end_idx)
    ]
    raw_window = "\n".join(numbered)
    return bound_source_excerpt(redact_secrets(raw_window), max_lines=90, max_chars=4000)


class ContextRetriever:
    """
    Retrieves structured multi-file codebase context for a finding:
    - Bounded, secret-redacted surrounding lines
    - Enclosing function/class symbol metadata
    - Module imports and project logging conventions
    - Cross-file callers and candidate test files
    """

    def retrieve(self, request: RetrievalRequest) -> RetrievedContext:
        t0 = time.perf_counter()
        allowed_root = get_allowed_root()
        target_path = validate_and_resolve_path(request.file_path, allowed_root)

        if target_path.is_dir():
            # Pick first Python file if a directory was given
            py_candidates = sorted(target_path.glob("*.py"))
            if py_candidates:
                target_path = py_candidates[0]

        if request.project_root:
            search_root = validate_and_resolve_path(request.project_root, allowed_root)
        else:
            search_root = infer_project_root(target_path, allowed_root)

        index = CodebaseIndex(search_root=search_root, workspace_root=allowed_root).build()

        try:
            rel_path = str(target_path.resolve().relative_to(allowed_root.resolve())).replace("\\", "/")
        except ValueError:
            rel_path = target_path.name

        target_entry = index.files.get(rel_path)
        if target_entry:
            lines = target_entry.lines
            module_imports = [redact_secrets(imp) for imp in target_entry.imports]
            has_logging_import = target_entry.has_logging_import
            detected_logger_name = (
                target_entry.logger_names[0]
                if target_entry.logger_names
                else ("logging" if has_logging_import else None)
            )
        else:
            try:
                content = target_path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                content = target_path.read_text(encoding="latin-1")
            lines = content.splitlines()
            module_imports = []
            has_logging_import = False
            detected_logger_name = None

        surrounding_code = _extract_surrounding_window(
            lines=lines,
            line_start=request.line_start,
            line_end=request.line_end,
            context_lines=request.context_lines,
        )

        enclosing_symbol = index.find_enclosing_symbol(
            rel_path=rel_path,
            line_start=request.line_start,
            function_name=request.function_name,
        )

        symbol_lookup = enclosing_symbol.name if enclosing_symbol else request.function_name
        related_callers = (
            index.find_callers(symbol_lookup, limit=5) if symbol_lookup else []
        )
        related_test_files = index.find_related_tests(
            target_rel_path=rel_path,
            symbol_name=symbol_lookup,
            limit=5,
        )
        logging_patterns = index.collect_logging_patterns(rel_path, limit=6)

        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        stats = RetrievalStats(
            files_indexed=len(index.files),
            symbols_indexed=index.total_symbols,
            callers_found=len(related_callers),
            tests_found=len(related_test_files),
            retrieval_ms=duration_ms,
            secrets_redacted=True,
        )

        logger.info(
            "Retrieved context for %s:%d (%d files indexed, %d callers, %d tests, %.2fms)",
            rel_path,
            request.line_start,
            stats.files_indexed,
            stats.callers_found,
            stats.tests_found,
            duration_ms,
        )

        return RetrievedContext(
            file_path=rel_path,
            surrounding_code=surrounding_code,
            enclosing_symbol=enclosing_symbol,
            module_imports=module_imports,
            has_logging_import=has_logging_import,
            detected_logger_name=detected_logger_name,
            project_logging_patterns=logging_patterns,
            related_callers=related_callers,
            related_test_files=related_test_files,
            stats=stats,
        )


def retrieve_finding_context(request: RetrievalRequest) -> RetrievedContext:
    """Convenience function executing synchronous AST codebase context retrieval."""
    return ContextRetriever().retrieve(request)
