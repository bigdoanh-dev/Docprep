"""Deterministic minimisation, not a claim of complete natural-language PII detection.

Where it runs (redesign 2026-12-04): identifiers are removed from learner-typed text when it is
accepted (app/api/turns.py, app/api/chat.py), before it is stored and before any model sees it.
That is the only content filter. Nothing later rewrites or blocks text by these patterns:
- prompts: validate_prompt checks only the message structure; the evidence they carry is the
  published, public corpus and the learner text is already minimised;
- embeddings: corpus passages are public;
- model answers: the patterns match medical numbers (a dose "300.000-1000.000 đơn vị", a section
  "4.1.2.1"), and silently rewriting a number in a clinical answer is worse than leaving it.
Any new way for a learner to put free text into the system (uploads, notes, ...) must pass through
clean() / clean_tree() when it is accepted.
"""
import re
from app.gateway import GatewayError

# A Vietnamese phone number as people write it: mobile 0[35789] + 8 digits, landline 02 + 9 digits,
# or the same after +84/84, optionally grouped by spaces, dots or dashes. It must not be part of a
# larger number: no word character, dot or comma before it, and no word character or ".d"/",d"
# after it, so thousands-separated doses ("300.000-1000.000") and year lists do not match.
PHONE_VN = re.compile(r"(?<![\w.,])(?:\+?84|0)[ .-]?(?:[35789](?:[ .-]?\d){8}|2(?:[ .-]?\d){9})(?![\w]|[.,]\d)")

PATTERNS = (
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I),
    PHONE_VN,
    re.compile(r"\b(?:\d{12}|\d{9})\b"),          # CCCD (12) / CMND (9)
    re.compile(r"\b(?:at|rt)_[A-Za-z0-9_-]+\b"),  # access / refresh tokens
    re.compile(r"\bHV-[A-Za-z0-9-]+\b", re.I),    # learner codes
    re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I),
    re.compile(r"Bearer\s+\S+", re.I),
    # No IPv4 pattern: learners do not type addresses, and it matched section numbers ("4.1.2.1").
)


def clean(text: str) -> str:
    for pattern in PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def clean_tree(value):
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, dict):
        return {k: clean_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean_tree(v) for v in value]
    return value


def validate_prompt(system, messages):
    """Structure only: plain user/assistant turns with string content and nothing else attached."""
    if not isinstance(system, str) or any(
            not isinstance(message, dict) or set(message) - {"role", "content"} or
            message.get("role") not in ("user", "assistant") or
            not isinstance(message.get("content"), str) for message in messages):
        raise GatewayError("prompt_metadata_blocked")
