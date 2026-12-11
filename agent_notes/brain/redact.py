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


_TOKEN_SHAPES = (
    r"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}",
    r"gh[opsur]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{20,}",
    r"sk-[A-Za-z0-9_-]{20,}|(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}",
    r"xox[abprs]-[A-Za-z0-9-]{10,}",
    r"glpat-[A-Za-z0-9_-]{20,}|npm_[A-Za-z0-9]{36}|hf_[A-Za-z0-9]{30,}|AIza[0-9A-Za-z_-]{35}",
    r"eyJ[A-Za-z0-9_-]{10,4096}\.[A-Za-z0-9_-]{10,4096}\.[A-Za-z0-9_-]{10,4096}",
)

# Every quantifier below is a bounded or a single class run, and every match starts at a fixed
# anchor, so a hostile input costs a bounded amount per character.
_SIMPLE: list[tuple[str, re.Pattern[str], str]] = [
    ("private-key", re.compile(
        r"-----BEGIN [A-Z ]{0,32}PRIVATE KEY(?: BLOCK)?-----.*?"
        r"(?:-----END [A-Z ]{0,32}PRIVATE KEY(?: BLOCK)?-----|\Z)", re.S),
     "[REDACTED:private-key]"),
    ("provider-key", re.compile("|".join(_TOKEN_SHAPES)), "[REDACTED:provider-key]"),
    ("url-credentials", re.compile(r"(://[^/\s:@]{1,256}:)[^@\s/]{1,512}@"),
     r"\1[REDACTED:url-credentials]@"),
    ("basic-auth", re.compile(r"(Authorization[\"']?\s{0,8}[:=]\s{0,8}Basic\s{1,32})(?!\[REDACTED)\S+", re.I),
     r"\1[REDACTED:basic-auth]"),
    ("bearer", re.compile(r"(bearer\s{1,32})(?!\[REDACTED)\S+", re.I), r"\1[REDACTED:bearer]"),
    ("secret-flag", re.compile(
        r"(--[A-Za-z-]{0,32}(?:password|passwd|pwd|token|secret|key)[A-Za-z-]{0,32}[ \t]{1,16})"
        r"(?![\[-]|REDACTED)\S+", re.I),
     r"\1[REDACTED:flag-value]"),
]

# `name: value` or `name=value` where the name contains key, secret, token, password, passwd or pwd,
# in any case, with or without quotes. A quoted value is replaced up to its closing quote.
_INLINE = re.compile(
    r"""((?<![A-Za-z0-9_.-])["']?[A-Za-z0-9_.-]{0,64}(?:key|secret|token|password|passwd|pwd)[A-Za-z0-9_.-]{0,64}"""
    r"""["']?\s{0,8}[:=]\s{0,8})(?!\[REDACTED)(?:"[^"\n]{0,1024}"|'[^'\n]{0,1024}'|\S+)""",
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
