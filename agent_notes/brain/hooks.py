"""Claude Code hook entry points for the brain. Every path returns normally, so every path exits 0."""

from __future__ import annotations
import functools
import json
import os
import sys
from pathlib import Path

from . import digest, index
from .project import project_slug
from .recall import frame_hits, with_snippets
from .settings import brain_settings

SESSION_START_CAP = 6000
PROMPT_CAP = 2000
SESSION_START_LIMIT = 10
PROMPT_LIMIT = 3


def _safely(fn):
    """A hook that raises must still exit 0: exit 2 would reject the user's prompt."""
    @functools.wraps(fn)
    def wrapper() -> None:
        try:
            fn()
        except Exception as exc:
            print(f"agent-notes brain hook: {type(exc).__name__}: {exc}", file=sys.stderr)
    return wrapper


def _payload() -> dict:
    if sys.stdin is None or sys.stdin.isatty():
        return {}
    try:
        data = json.loads(sys.stdin.read())
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _cwd(payload: dict) -> Path:
    raw = payload.get("cwd")
    return Path(raw) if isinstance(raw, str) and raw else Path(os.getcwd())


def _connect(root: Path):
    try:
        return index.connect(root=root)
    except (index.IndexMissing, index.IndexBusy, index.IndexUnreadable):
        return None


@_safely
def session_start() -> None:
    payload = _payload()
    settings = brain_settings()
    if settings is None:
        return
    conn = _connect(settings.root)
    if conn is None:
        return
    try:
        hits = index.recall(conn, project_slug(_cwd(payload)), limit=SESSION_START_LIMIT)
        text = frame_hits(with_snippets(conn, hits), SESSION_START_CAP)
    finally:
        conn.close()
    if text:
        print(text)


@_safely
def prompt() -> None:
    payload = _payload()
    settings = brain_settings()
    text = payload.get("prompt")
    if settings is None or not settings.prompt_recall or not isinstance(text, str):
        return
    conn = _connect(settings.root)
    if conn is None:
        return
    try:
        hits = index.search(conn, text, project_slug(_cwd(payload)), limit=PROMPT_LIMIT,
                            exclude_types=("session",))
        framed = frame_hits(with_snippets(conn, hits), PROMPT_CAP)
    finally:
        conn.close()
    if framed:
        print(framed)


@_safely
def session_end() -> None:
    payload = _payload()
    settings = brain_settings()
    session_id, transcript = payload.get("session_id"), payload.get("transcript_path")
    if settings is None or not isinstance(session_id, str) or not isinstance(transcript, str):
        return
    digest.write_digest(settings.root, session_id, Path(transcript), _cwd(payload))
