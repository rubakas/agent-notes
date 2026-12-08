"""Where the brain lives, read from the agent-notes state file."""

from __future__ import annotations
from pathlib import Path

DEFAULT_BRAIN_DIR = "~/Obsidian/agent-notes-brain"
BRAIN_BACKEND = "brain"


def brain_root() -> Path | None:
    """Brain folder when the brain backend is configured, else None."""
    from ..services.state_store import load_state
    state = load_state()
    if state is None or state.memory.backend != BRAIN_BACKEND:
        return None
    return Path(state.memory.path or DEFAULT_BRAIN_DIR).expanduser()
