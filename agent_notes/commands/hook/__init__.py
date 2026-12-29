"""Hook command — Claude Code hook integrations.

Entry-point functions (_guard_credentials, _brain_hook)
are defined here so that ``patch("agent_notes.commands.hook.<name>", ...)`` targets
in tests resolve to this module's namespace and intercept calls correctly.

Implementation logic is split across focused submodules:
  _guard.py    — credential detection helpers + evaluate_credential_access
  _session.py  — _session_discover
"""

from __future__ import annotations

import json
import sys

# Re-export everything tests import from this package
from ._guard import (
    evaluate_credential_access,
    is_credential_path,
    _bash_reads_credential,
    _keyword_in_segment,
    _deny_payload,
    _ask_payload,
    _is_template_file,
    _is_path_shaped,
    Finding,
    credential_match,
    _strip_token_punctuation,
    _command_contains_credential_path,
    _TEMPLATE_MARKERS,
    _HARD_SECRET_EXTS,
    _SOURCE_EXTS,
    _CREDENTIAL_BASENAME_PATTERNS,
    _SEG_SEPS,
    _TOKEN_SPLIT,
    _CREDENTIAL_SEGMENT_KEYWORDS,
)
from ._session import _session_discover


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def hook(subaction: str) -> None:
    """Handle hook subactions."""
    if subaction == "session-discover":
        _session_discover()
    elif subaction == "guard-credentials":
        _guard_credentials()
    elif subaction in ("brain-session-start", "brain-prompt", "brain-session-end"):
        _brain_hook(subaction)
    else:
        print(f"agent-notes hook: unknown hook {subaction!r}", file=sys.stderr)


def _brain_hook(subaction: str) -> None:
    """The one catch-all for brain hooks, import failures included: a hook that exits 2 would
    reject the user's prompt, so every path exits 0."""
    try:
        from ...brain import hooks
        if subaction == "brain-session-start":
            hooks.session_start()
        elif subaction == "brain-prompt":
            hooks.prompt()
        elif subaction == "brain-session-end":
            hooks.session_end()
    except Exception as exc:
        print(f"agent-notes brain hook: {type(exc).__name__}: {exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Entry-point functions that call module-level names (kept here so that
# patch("agent_notes.commands.hook.<dep>", ...) intercepts their calls).
# ---------------------------------------------------------------------------

def _guard_credentials() -> None:
    """PreToolUse hook that denies attempts to read credential files.

    Reads the PreToolUse JSON payload from stdin, calls evaluate_credential_access,
    and prints a deny or allow response. Always exits 0 so Claude Code parses stdout.

    Fail-closed for recognized tool types: if stdin parsed and tool_name is a
    guarded tool (Read/Bash/Grep), any downstream error emits a static deny.
    Only a total stdin/JSON parse failure fails open (writes to stderr).
    """
    raw = ""
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw)
    except Exception as exc:
        # Total infrastructure failure — cannot parse stdin at all; fail open
        # with a stderr note so operators can diagnose.
        print(f"credential-guard: stdin parse error ({exc})", file=sys.stderr)
        return

    if not isinstance(payload, dict):
        # Valid JSON that is not an object: the tool cannot be known, so fail closed.
        print(json.dumps(_deny_payload(
            "Credential guard: evaluation error — denying as a precaution; "
            "remove the guard hook from settings.json to override."
        )))
        return

    tool_name = payload.get("tool_name", "")
    tool_input = payload.get("tool_input", {})
    permission_mode = payload.get("permission_mode")

    _GUARDED_TOOLS = {"Read", "Bash", "Grep"}

    if tool_name in _GUARDED_TOOLS:
        try:
            decision = evaluate_credential_access(tool_name, tool_input, permission_mode)
            if decision is not None:
                print(json.dumps(decision))
        except Exception:
            # Evaluation error on a guarded tool — fail closed
            print(json.dumps(_deny_payload(
                "Credential guard: evaluation error — denying as a precaution; "
                "remove the guard hook from settings.json to override."
            )))
    else:
        # Non-guarded tool: pass through (hook matcher already scopes to Read|Bash|Grep,
        # but defensive check here in case Claude Code invokes us for other tools)
        try:
            decision = evaluate_credential_access(tool_name, tool_input, permission_mode)
            if decision is not None:
                print(json.dumps(decision))
        except Exception:
            pass  # Non-guarded tool errors fail open
