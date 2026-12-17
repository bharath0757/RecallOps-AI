"""Best-effort redaction before persistence and external model calls."""

import re

PATTERNS = [
    (r"(?i)(authorization\s*[:=]\s*(?:bearer\s+)?)[^\s,;]+", r"\1[REDACTED]"),
    (r"(?i)((?:api[_-]?key|password|passwd|token|secret)\s*[=:]\s*)[^\s,;]+", r"\1[REDACTED]"),
    (r"\b(?:sk-|gsk_|ghp_)[A-Za-z0-9_-]{12,}\b", "[REDACTED]"),
    (r"\bAIza[A-Za-z0-9_-]{35}\b", "[REDACTED]"),
    (r"(://[^:\s/]+:)[^@\s]+(@)", r"\1[REDACTED]\2"),
    (r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "[REDACTED_EMAIL]"),
]


def redact(text: str) -> str:
    for pattern, replacement in PATTERNS:
        text = re.sub(pattern, replacement, text)
    return text
