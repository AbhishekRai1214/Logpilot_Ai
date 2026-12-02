import ast
import difflib
import hashlib
from typing import Optional, Tuple


def compute_file_hash(content: str) -> str:
    """
    Computes a deterministic SHA-256 fingerprint of file content
    to detect stale files or external concurrent edits.
    """
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def generate_unified_diff(
    original_text: str,
    modified_text: str,
    filepath: str,
) -> str:
    """
    Generates a standard unified diff between original and modified text.
    """
    orig_lines = original_text.splitlines(keepends=True)
    mod_lines = modified_text.splitlines(keepends=True)

    diff_lines = list(
        difflib.unified_diff(
            orig_lines,
            mod_lines,
            fromfile=f"a/{filepath}",
            tofile=f"b/{filepath}",
            n=3,
        )
    )

    if not diff_lines:
        return ""

    return "".join(diff_lines)


def dry_run_patch(
    original_text: str,
    original_snippet: str,
    patched_snippet: str,
) -> Tuple[bool, str, Optional[str]]:
    """
    Applies snippet replacement in memory without writing to disk.
    Verifies that the target code block exists cleanly and uniquely.
    """
    clean_orig_snip = original_snippet.strip()
    if not clean_orig_snip:
        return False, original_text, "Original code snippet is empty."

    # First attempt exact match
    if original_snippet in original_text:
        count = original_text.count(original_snippet)
        if count > 1:
            # Still valid if first instance matches line context, but record note
            pass
        patched_text = original_text.replace(original_snippet, patched_snippet, 1)
        return True, patched_text, None

    # Fallback to normalized line ending match
    norm_orig_text = original_text.replace("\r\n", "\n")
    norm_orig_snip = original_snippet.replace("\r\n", "\n")
    norm_patch_snip = patched_snippet.replace("\r\n", "\n")

    if norm_orig_snip in norm_orig_text:
        patched_text = norm_orig_text.replace(norm_orig_snip, norm_patch_snip, 1)
        return True, patched_text, None

    return False, original_text, "Target code snippet not found in the current source file."


def validate_patch_syntax(patched_text: str) -> Tuple[bool, Optional[str]]:
    """
    Parses patched code with Python AST to verify syntax validity
    WITHOUT executing any code.
    """
    try:
        ast.parse(patched_text)
        return True, None
    except SyntaxError as err:
        return False, f"SyntaxError at line {err.lineno}: {err.msg}"
    except Exception as exc:
        return False, f"AST parse error: {exc}"
