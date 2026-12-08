"""Where the brain lives, read from the agent-notes state file."""

from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BRAIN_DIR = "~/Obsidian/agent-notes-brain"
BRAIN_BACKEND = "brain"


@dataclass
class BrainSettings:
    root: Path
    prompt_recall: bool = True


def brain_settings() -> BrainSettings | None:
    """Settings when the brain backend is configured, else None."""
    from ..services.state_store import load_state
    state = load_state()
    if state is None or state.memory.backend != BRAIN_BACKEND:
        return None
    root = Path(state.memory.path or DEFAULT_BRAIN_DIR).expanduser()
    return BrainSettings(root=root, prompt_recall=state.memory.prompt_recall)


def brain_root() -> Path | None:
    settings = brain_settings()
    return settings.root if settings else None
