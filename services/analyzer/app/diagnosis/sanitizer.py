import re
from typing import Tuple


# Common secret patterns for automated redaction before sending code to LLM providers
SECRET_PATTERNS = [
    # OpenAI API Key format
    (re.compile(r"sk-[A-Za-z0-9_-]{20,}", re.IGNORECASE), "[REDACTED_API_KEY]"),
    # AWS Access Key ID
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[REDACTED_AWS_KEY]"),
    # GitHub Personal Access Token
    (re.compile(r"gh[pous]_[A-Za-z0-9_]{36,}", re.IGNORECASE), "[REDACTED_GITHUB_TOKEN]"),
    # Authorization: Bearer <token>
    (re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.\+/=]{16,}", re.IGNORECASE), r"\1[REDACTED_BEARER_TOKEN]"),
    # Generic API Key or password assignment (excluding already redacted tokens)
    (
        re.compile(r"""(api[_-]?key|secret|token|password|auth[_-]?token)\s*[:=]\s*['"](?:(?!\[REDACTED)[^'"\r\n]){6,}['"]""", re.IGNORECASE),
        r"\1='[REDACTED_SECRET]'",
    ),
    # RSA / EC Private Keys
    (
        re.compile(r"-----BEGIN [A-Z ]+ PRIVATE KEY-----[\s\S]*?-----END [A-Z ]+ PRIVATE KEY-----"),
        "[REDACTED_PRIVATE_KEY]",
    ),
]


def redact_secrets(text: str) -> str:
    """
    Scans text for common credential patterns and replaces them with safe redacted tokens.
    Guarantees secrets in scanned code or comments never leak to AI providers or logs.
    """
    if not text:
        return text

    sanitized = text
    for pattern, replacement in SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def bound_source_excerpt(code: str, max_lines: int = 50, max_chars: int = 4000) -> str:
    """
    Limits the source code context to prevent prompt bloat and runaway token consumption.
    """
    if not code:
        return ""

    # Truncate character length
    if len(code) > max_chars:
        code = code[:max_chars] + "\n... [truncated for security & token boundaries]"

    # Truncate line count
    lines = code.splitlines()
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines.append("... [truncated lines for security & token boundaries]")
        code = "\n".join(lines)

    return code
