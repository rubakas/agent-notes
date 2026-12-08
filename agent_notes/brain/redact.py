"""Pattern-based secret redaction applied before any brain write."""

from __future__ import annotations
import re

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private-key", re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)),
    ("provider-key", re.compile(
        r"AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{20,}"
        r"|sk-[A-Za-z0-9_-]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}")),
    ("env-assignment", re.compile(
        r"^[ \t]*[A-Z][A-Z0-9_]*(?:KEY|SECRET|TOKEN|PASSWORD|PASS)[A-Z0-9_]*[ \t]*=[ \t]*(?!\[REDACTED)\S+",
        re.M)),
    ("inline-assignment", re.compile(
        r"(?:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*(?!\[REDACTED)\S+", re.I)),
]


def redact(text: str) -> tuple[str, int]:
    """Return (redacted text, number of replacements)."""
    total = 0
    for kind, pattern in _PATTERNS:
        text, n = pattern.subn(f"[REDACTED:{kind}]", text)
        total += n
    return text, total
