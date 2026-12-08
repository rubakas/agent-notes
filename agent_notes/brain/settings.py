"""Where the brain lives, read from the agent-notes state file."""

from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path

BRAIN_BACKEND = "brain"


@dataclass
class BrainSettings:
    root: Path
    prompt_recall: bool = True


def brain_settings() -> BrainSettings | None:
    """Settings when the brain backend is configured, else None."""
    from ..config import memory_dir_for_backend
    from ..services.state_store import load_state
    state = load_state()
    if state is None or state.memory.backend != BRAIN_BACKEND:
        return None
    root = memory_dir_for_backend(BRAIN_BACKEND, state.memory.path)
    return BrainSettings(root=root, prompt_recall=state.memory.prompt_recall)


def brain_root() -> Path | None:
    settings = brain_settings()
    return settings.root if settings else None
