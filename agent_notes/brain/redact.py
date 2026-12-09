"""Pattern-based secret redaction applied before any brain write."""

from __future__ import annotations
import re

# Anywhere in the text, not only at a line start: a pasted .env line, `export A=1 B_TOKEN=x`, or
# `FOO_KEY=x cmd`. The lookbehind makes each name start at the beginning of an identifier, which keeps
# the scan linear.
_ENV_ASSIGNMENT = re.compile(r"(?<![A-Za-z0-9_])([A-Z][A-Z0-9_]*)([ \t]*=[ \t]*)(?!\[REDACTED)\S+")
_ENV_NAME = re.compile(r"KEY|SECRET|TOKEN|PASSWORD|PASS")


def _redact_env(text: str) -> tuple[str, int]:
    count = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal count
        if not _ENV_NAME.search(match.group(1)):
            return match.group(0)
        count += 1
        return f"{match.group(1)}{match.group(2)}[REDACTED:env-assignment]"

    return _ENV_ASSIGNMENT.sub(replace, text), count


_SIMPLE: list[tuple[str, re.Pattern[str], str]] = [
    ("private-key", re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
     "[REDACTED:private-key]"),
    ("provider-key", re.compile(
        r"AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{20,}"
        r"|sk-[A-Za-z0-9_-]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}"),
     "[REDACTED:provider-key]"),
    ("url-credentials", re.compile(r"(://[^/\s:@]{1,256}:)[^@\s/]{1,512}@"),
     r"\1[REDACTED:url-credentials]@"),
    ("bearer", re.compile(r"(Bearer\s+)(?!\[REDACTED)\S+"), r"\1[REDACTED:bearer]"),
]

_INLINE = re.compile(
    r"""((?:password|passwd|secret|token|api[_-]?key|client_secret)["']?\s*[:=]\s*)["']?(?!\[REDACTED)\S+""",
    re.I)


def redact(text: str) -> tuple[str, int]:
    """Return (redacted text, number of replacements). Key names stay; only values are replaced."""
    total = 0
    for _kind, pattern, repl in _SIMPLE:
        text, n = pattern.subn(repl, text)
        total += n
    text, n = _redact_env(text)
    total += n
    text, n = _INLINE.subn(r"\1[REDACTED:inline-assignment]", text)
    return text, total + n
