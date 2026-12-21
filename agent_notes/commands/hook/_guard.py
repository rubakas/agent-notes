"""Credential guard — pure functions that detect attempts to read credential files.

All logic here is stateless: it only inspects tool_name and tool_input strings
and never reads file contents, makes network calls, or produces side effects.

Moved verbatim from commands/hook.py (was: _guard_credentials and its helpers).
The entry-point function _guard_credentials lives in __init__.py so that
``patch("agent_notes.commands.hook.evaluate_credential_access", ...)``
intercepts its call correctly in tests.
"""

from __future__ import annotations

import re
from typing import Optional

from ...services.sensitive_paths import (  # noqa: F401 — re-exported for the hook package and its tests
    _CREDENTIAL_BASENAME_PATTERNS,
    _CREDENTIAL_SEGMENT_KEYWORDS,
    _HARD_SECRET_EXTS,
    _SEG_SEPS,
    _SOURCE_EXTS,
    _TEMPLATE_MARKERS,
    _is_template_file,
    _keyword_in_segment,
    is_credential_path,
)


# ---------------------------------------------------------------------------
# Credential patterns (from safety.md "Credentials — ABSOLUTE PROHIBITION")
# ---------------------------------------------------------------------------

# Shell/quote/paren punctuation used to decompose compound tokens (e.g. the
# single shlex token "cat credentials.toml" inside a -c argument).
_TOKEN_SPLIT = re.compile(r"""[\s()'"<>|;&`]+""")

# Existence/metadata commands that are ALWAYS allowed even if they reference a
# credential path — these never surface file contents.
_SAFE_EXISTENCE_COMMANDS = frozenset({"test", "[", "ls", "stat", "find", "file"})

# Prefix tokens that do not change the effective command — stripped before
# identifying the first real command.
_COMMAND_PREFIXES = frozenset({
    "sudo", "time", "nohup", "env", "xargs", "exec", "command",
    "nice", "doas",
})


def _is_path_shaped(token: str) -> bool:
    """Return True if token looks like a file-system path.

    A token is path-shaped when it contains a `/` (slash-separated path),
    starts with `.` (hidden file or relative ref), or ends with a file
    extension (a dot followed by 1-6 alphanumeric characters).
    Non-path tokens like variable names, option arguments, or issue titles
    are not path-shaped and are not checked against credential patterns.
    """
    if not token:
        return False
    if "/" in token:
        return True
    if token.startswith("."):
        return True
    return bool(re.search(r"\.\w{1,6}$", token))


def _first_effective_command(tokens: list[str]) -> str:
    """Return the basename of the first non-prefix, non-env-var token."""
    i = 0
    while i < len(tokens):
        t = tokens[i]
        # Skip VAR=value env-var assignments
        if "=" in t and not t.startswith("-"):
            i += 1
            continue
        # Strip absolute path prefix (/usr/bin/cat → cat)
        cmd = t.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        if cmd in _COMMAND_PREFIXES:
            i += 1
            continue
        # Handle `su -c` (next token is the command string, not a prefix)
        if cmd == "su":
            break
        return cmd
    return ""


def _strip_token_punctuation(token: str) -> str:
    """Strip surrounding shell metacharacters that shlex may leave on a token.

    Handles: leading < > ' " ( and trailing ) ' " so that tokens like
    `'.env)'`, `<.env`, `"< .env`, `$(cat .env)` pass through to path check.
    """
    return token.strip("<>()'\"`")


def _command_contains_credential_path(command: str) -> bool:
    """Return True if any path-shaped token in the command is a credential path.

    Tokenizes with shlex; on parse error falls back to whitespace splitting.
    Only tokens that look like file paths (contain /, start with ., or carry a
    file extension) are checked against credential patterns — option values,
    issue titles, variable names, and other non-path tokens are skipped.

    Each shlex token is also decomposed using shell/quote/punctuation splits so
    that a credential path embedded inside a compound argument (e.g. the single
    token "cat credentials.toml" from `bash -c '...'`) is still detected.
    The value half of any key=value operand (e.g. `if=credentials.toml`) is also
    extracted and checked.

    Known non-goals (static string analysis cannot catch):
      - Variable-built paths: f=.env; cat $f  (path not present as literal)
      - Glob obfuscation: cat .e*              (glob expands at runtime)
    These are accepted limitations, not bugs.
    """
    try:
        import shlex
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()

    for token in tokens:
        cleaned = _strip_token_punctuation(token)
        if not cleaned:
            continue

        # Build the candidate list: the token itself, plus any pieces obtained by
        # splitting on shell metacharacters (covers bash -c '...' style args) and
        # the value half of key=value operands (covers dd if=...).
        # A token with whitespace AND another shell metacharacter is inline code: only its
        # pieces are checked. A spaced path or name is still checked whole.
        is_inline_code = bool(re.search(r"\s", cleaned) and re.search(r"[()'\"<>|;&`]", cleaned))
        candidates = [] if is_inline_code else [cleaned]
        if _TOKEN_SPLIT.search(cleaned):
            candidates.extend(_TOKEN_SPLIT.split(cleaned))
        # Split on "=" unconditionally — this covers both plain key=value
        # operands (dd if=...) and flag-style tokens (--config=credentials.toml).
        # The guard against false positives is _is_path_shaped, not startswith("-"):
        # non-path values such as "json" or "2" are not path-shaped and are ignored.
        if "=" in cleaned:
            candidates.append(cleaned.partition("=")[2])

        for cand in candidates:
            c = _strip_token_punctuation(cand)
            if c and _is_path_shaped(c) and is_credential_path(c):
                return True

    return False


def _bash_reads_credential(command: str) -> bool:
    """Return True if the Bash command may expose credential file contents.

    New deny boundary (defense-in-depth, correctness over leniency):

    ALLOW only when the first effective command (after stripping prefixes) is a
    pure existence/metadata op: test / [ / ls / stat / find / file.
    These never surface file contents even when given a credential path.

    DENY when a credential path appears ANYWHERE in the command AND the first
    effective command is NOT a safe existence check.

    Over-blocking writes/deletes (rm .env, git add .env, echo x >> .env) is
    intentional — deny those too.  Defense-in-depth beats precision here.

    This function ONLY inspects the command string — it never reads file contents.
    """
    if not command:
        return False

    try:
        import shlex
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()

    if not tokens:
        return False

    first_cmd = _first_effective_command(tokens)

    # Pure existence/metadata commands: always allow regardless of path
    if first_cmd in _SAFE_EXISTENCE_COMMANDS:
        return False

    # For everything else: deny if a credential path appears anywhere
    return _command_contains_credential_path(command)


def _deny_payload(reason: str) -> dict:
    """Return the Claude Code PreToolUse deny payload."""
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def evaluate_credential_access(
    tool_name: str, tool_input: dict
) -> Optional[dict]:
    """Evaluate whether the tool call attempts to read a credential file.

    Returns a deny payload dict if the call should be blocked, or None to allow.

    This is a pure function with no side effects — it only inspects the
    tool_name and tool_input strings and never reads file contents or logs values.

    Deny cases:
      - Read tool: file_path matches a credential pattern
      - Bash tool: credential path appears anywhere in command AND first effective
        command is not a safe existence check (test/ls/stat/find/file/[)
      - Grep tool: path or glob targets a credential path

    Allow cases:
      - Read of non-credential paths (and .env.example/.env.sample templates)
      - Bash with first effective command = test/ls/stat/find/file/[
      - Bash with no credential path in the command
      - Grep on non-credential paths
      - Edit/Write/WebFetch — out of scope; not in matcher
      - Any other unrecognized tool

    Note: Edit and Write are intentionally excluded from the guard scope —
    writing to a credential path is not the same threat as reading it into
    model context. WebFetch is not path-based. Both are left to the prompt rule.
    """
    if tool_name == "Read":
        path_str = tool_input.get("file_path", "")
        if is_credential_path(path_str):
            return _deny_payload(
                f"Credential guard: reading '{path_str}' is prohibited. "
                "Use 'test -f' or 'ls' to verify file existence instead."
            )
        return None

    if tool_name == "Bash":
        command = tool_input.get("command", "")
        if _bash_reads_credential(command):
            return _deny_payload(
                "Credential guard: the command may expose credential file contents. "
                "Use 'test -f <path>' to check existence without exposing contents."
            )
        return None

    if tool_name == "Grep":
        # Grep can surface file contents; deny when path/glob targets a credential.
        # tool_input fields used by Claude Code's Grep: "path" and/or "glob".
        for field in ("path", "glob"):
            val = tool_input.get(field, "")
            if val and is_credential_path(val):
                return _deny_payload(
                    f"Credential guard: grep on '{val}' is prohibited. "
                    "Credential file contents must not be surfaced."
                )
        return None

    # All other tools: allow (hook matcher scopes to Read|Bash|Grep)
    return None
