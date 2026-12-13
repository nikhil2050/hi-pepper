# Guardrails are safety checks that run BEFORE the agent (input)
# and AFTER the agent (output). They are plain Python — no LangChain needed.
#
# Pattern:
#   GuardrailError is raised → pipeline stops → safe error message returned
#   No exception → pipeline continues

import re
from config import BLOCKED_WORDS


class GuardrailError(Exception):
    """Raised when a guardrail blocks the input or output."""
    pass


# ── INPUT GUARDRAILS ────────────────────────────────────────────────────────

def check_content_policy(user_input: str) -> str:
    """
    Guardrail 1: Content Policy (BEFORE agent)
    Blocks inputs containing dangerous or policy-violating words.
    Returns the input unchanged if clean.
    Raises GuardrailError if blocked.
    """
    found = [w for w in BLOCKED_WORDS if w in user_input.lower()]
    if found:
        raise GuardrailError(f"Input blocked — policy violation: {found}")
    return user_input

def check_input_valid(user_input: str, max_chars: int = 150) -> str:
    """
    Guardrail 2: Input Length (BEFORE agent)
    Prevents excessively long inputs that waste LLM tokens.
    
    Guardrail 3: Non-empty check (BEFORE agent)
    """
    if not user_input.strip():
        raise GuardrailError("Input cannot be empty.")

    if len(user_input) > max_chars:
        raise GuardrailError(
            f"Input too long ({len(user_input)} chars). Max allowed: {max_chars}."
        )
    return user_input


# ── OUTPUT GUARDRAILS ───────────────────────────────────────────────────────

# Regex patterns for PII detection in output
_EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
_PHONE_RE = re.compile(r"(\+91[-\s]?)?\b[6-9]\d{9}\b")


def mask_pii_in_output(text: str) -> str:
    """
    Guardrail 4: PII Masking (AFTER agent)
    Masks email addresses and phone numbers in the agent's output
    before returning to the user. Does NOT raise — always returns.
    """
    text = _EMAIL_RE.sub("[EMAIL_REDACTED]", text)
    text = _PHONE_RE.sub("[PHONE_REDACTED]", text)
    return text


def check_output_not_empty(output: str) -> str:
    """
    Guardrail 5: Output Non-empty (AFTER agent)
    Ensures the agent actually produced a response.
    """
    if not output or not output.strip():
        raise GuardrailError("Agent produced an empty response.")
    return output


# ── CONVENIENCE RUNNERS ─────────────────────────────────────────────────────

def run_input_guardrails(user_input: str) -> str:
    """Run all input guardrails in sequence. Returns cleaned input."""
    user_input = check_input_valid(user_input)
    user_input = check_content_policy(user_input)
    return user_input


def run_output_guardrails(output: str) -> str:
    """Run all output guardrails in sequence. Returns safe output."""
    output = check_output_not_empty(output)
    output = mask_pii_in_output(output)
    return output
