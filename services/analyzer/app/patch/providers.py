import abc
import json
import logging
from typing import Optional, Tuple
import httpx

from app.core.config import settings
from app.diagnosis.sanitizer import redact_secrets
from app.patch.models import PatchRequest

logger = logging.getLogger("logpilot.patch.provider")


class BasePatchProvider(abc.ABC):
    """
    Abstract interface for patch generation providers.
    """

    @abc.abstractmethod
    async def generate_patch_snippet(
        self,
        request: PatchRequest,
        original_code: str,
    ) -> Tuple[str, str, str, bool, Optional[str]]:
        """
        Returns (original_snippet, patched_snippet, explanation, can_apply_safely, refusal_reason).
        """
        pass


class MockPatchProvider(BasePatchProvider):
    """
    Deterministic mock provider producing surgical, compliant logging patches
    without external network calls.
    """

    async def generate_patch_snippet(
        self,
        request: PatchRequest,
        original_code: str,
    ) -> Tuple[str, str, str, bool, Optional[str]]:
        evidence = request.evidence.strip()
        rule = request.rule_id.upper()

        # Find the exact indentation of the evidence inside original_code
        evidence_lines = request.evidence.splitlines()
        target_first_line = evidence_lines[0].strip() if evidence_lines else ""

        # Locate indentation in original code
        indent = "    "
        for line in original_code.splitlines():
            if target_first_line and target_first_line in line:
                indent = line[: len(line) - len(line.lstrip())]
                break

        body_indent = indent + "    "

        if rule == "LP001":
            # Empty except block (e.g. `except ZeroDivisionError:\n    pass`)
            if "except" in evidence and "pass" in evidence:
                orig_snip = request.evidence
                # Determine exception clause
                first_line = evidence_lines[0].rstrip()
                if " as " not in first_line and ":" in first_line:
                    header = first_line[:-1] + " as exc:"
                else:
                    header = first_line

                patched_snip = (
                    f"{header}\n"
                    f"{body_indent}logger.warning(\"Handled non-critical error: %s\", exc, exc_info=True)\n"
                    f"{body_indent}pass"
                )
                explanation = (
                    "Replaced the silent 'pass' statement with structured diagnostic logging using "
                    "'logger.warning()' with 'exc_info=True' to record the stack trace while preserving the pass."
                )
                return orig_snip, patched_snip, explanation, True, None

        elif rule == "LP002":
            # Bare except clause (e.g. `except:\n    return None`)
            orig_snip = request.evidence
            # Replace bare except: with except Exception as exc: and add logging
            rest_of_body = "\n".join(evidence_lines[1:]) if len(evidence_lines) > 1 else f"{body_indent}return None"
            patched_snip = (
                f"{indent}except Exception as exc:\n"
                f"{body_indent}logger.error(\"Unhandled error intercepted: %s\", exc, exc_info=True)\n"
                f"{rest_of_body}"
            )
            explanation = (
                "Replaced bare 'except:' with 'except Exception as exc:' to prevent trapping process interrupts "
                "(SystemExit, KeyboardInterrupt), and added structured error logging with stack trace."
            )
            return orig_snip, patched_snip, explanation, True, None

        elif rule == "LP003":
            # Swallowed exception without logging or re-raising
            orig_snip = request.evidence
            first_line = evidence_lines[0]
            # Capture exception variable name if present
            exc_var = "err" if " as err" in first_line else ("exc" if " as exc" in first_line else "e")
            rest_lines = "\n".join(evidence_lines[1:]) if len(evidence_lines) > 1 else ""

            if " as " not in first_line and ":" in first_line:
                header = first_line.rstrip()[:-1] + f" as {exc_var}:"
            else:
                header = first_line

            patched_snip = (
                f"{header}\n"
                f"{body_indent}logger.error(\"Operation failed unexpectedly: %s\", {exc_var}, exc_info=True)\n"
                f"{rest_lines}"
            )
            explanation = (
                "Instrumented structured error telemetry using 'logger.error()' with stack trace before returning, "
                "ensuring errors are visible to monitoring systems."
            )
            return orig_snip, patched_snip, explanation, True, None

        elif rule == "LP004":
            # Unlogged fallback value
            orig_snip = request.evidence
            first_line = evidence_lines[0]
            rest_lines = "\n".join(evidence_lines[1:]) if len(evidence_lines) > 1 else ""
            patched_snip = (
                f"{first_line}\n"
                f"{body_indent}logger.warning(\"Applying fallback response due to error: %s\", getattr(err, 'message', str(err)) if 'err' in locals() else 'unspecified')\n"
                f"{rest_lines}"
            )
            explanation = (
                "Added diagnostic warning telemetry prior to fallback return to track degradation frequency."
            )
            return orig_snip, redact_secrets(patched_snip), explanation, True, None

        elif rule == "LP005":
            # Sensitive data in log statement or credential handling
            orig_snip = request.evidence
            clean_rec = redact_secrets(request.logging_recommendation or "Redact sensitive credential")
            first_line = evidence_lines[0] if evidence_lines else ""
            patched_snip = (
                f"{indent}# Sanitized credential logging: {clean_rec}\n"
                f"{body_indent}logger.info(\"Operation processed with sanitized credentials\")"
            )
            explanation = "Replaced raw credential logging with sanitized, secret-redacted telemetry."
            return orig_snip, redact_secrets(patched_snip), explanation, True, None

        # Generic fallback patch
        orig_snip = request.evidence
        clean_rec = redact_secrets(request.logging_recommendation) if request.logging_recommendation else None
        log_msg = f"Diagnostic: {clean_rec}" if clean_rec else f"Diagnostic log for rule {rule} in {request.file_path}"
        patched_snip = (
            f"{evidence_lines[0]}\n"
            f"{body_indent}logger.info(\"{log_msg}\")\n"
            f"{'\n'.join(evidence_lines[1:]) if len(evidence_lines) > 1 else ''}"
        )
        explanation = f"Added structured diagnostic logging for rule {rule}."
        return orig_snip, redact_secrets(patched_snip), explanation, True, None


class OpenAIPatchProvider(BasePatchProvider):
    """
    Real LLM patch provider connecting to OpenAI-compatible chat endpoints.
    Enforces strict security boundaries to prevent secret logging or arbitrary rewrites.
    """

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 20.0,
    ):
        self.api_key = api_key.strip()
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    async def generate_patch_snippet(
        self,
        request: PatchRequest,
        original_code: str,
    ) -> Tuple[str, str, str, bool, Optional[str]]:
        system_prompt = (
            "You are LogPilot AI, a surgical automated logging patch generator.\n"
            "Your task is to generate minimal, safe logging improvements for Python exception handlers.\n\n"
            "STRICT RULES:\n"
            "1. Output ONLY a valid JSON object matching the requested schema.\n"
            "2. Make minimal, surgical modifications. Do not rewrite unrelated code or logic.\n"
            "3. NEVER log sensitive credentials: passwords, tokens, API keys, secrets, or raw auth headers.\n"
            "4. Do NOT invent variables or functions that do not exist in the enclosing scope.\n"
            "5. Match exact existing whitespace and indentation.\n"
            "6. If the patch cannot be made safely with available context, set 'can_apply_safely': false and explain.\n"
        )

        user_content = (
            f"Generate a logging patch for:\n"
            f"- Rule: {request.rule_id}\n"
            f"- File: {request.file_path}:{request.line_start}\n"
            f"- Evidence block:\n```python\n{request.evidence}\n```\n"
            f"- Recommendation: {request.remediation or 'Add structured logging'}\n\n"
            "Return JSON with keys:\n"
            "- 'original_snippet': exact substring from the file to replace\n"
            "- 'patched_snippet': replacement substring with logging added\n"
            "- 'explanation': plain-language explanation of what is changed\n"
            "- 'can_apply_safely': boolean\n"
            "- 'refusal_reason': optional string if can_apply_safely is false"
        )

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.1,
        }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            res = await client.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=headers,
            )

        if not res.is_success:
            logger.error("Patch generation provider returned HTTP %s", res.status_code)
            return (
                request.evidence,
                request.evidence,
                "Provider error",
                False,
                f"Provider returned HTTP {res.status_code}",
            )

        try:
            data = json.loads(res.json()["choices"][0]["message"]["content"])
            return (
                data.get("original_snippet", request.evidence),
                data.get("patched_snippet", request.evidence),
                data.get("explanation", "Patch generated by AI model."),
                bool(data.get("can_apply_safely", True)),
                data.get("refusal_reason"),
            )
        except Exception as exc:
            logger.error("Failed to parse patch provider response: %s", exc)
            return (
                request.evidence,
                request.evidence,
                "Parsing error",
                False,
                "Invalid response structure from AI provider.",
            )


def get_patch_provider() -> BasePatchProvider:
    """
    Factory resolving the active patch generator provider.
    """
    provider_type = (settings.AI_PROVIDER or "mock").strip().lower()

    if provider_type == "openai" and settings.AI_API_KEY and settings.AI_API_KEY.strip():
        logger.info("Using OpenAI patch generator provider.")
        return OpenAIPatchProvider(api_key=settings.AI_API_KEY)

    return MockPatchProvider()
