"""Where the brain lives, read from the agent-notes state file."""

from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path

BRAIN_BACKEND = "brain"


class BrainPathError(ValueError):
    """The configured brain folder is not one that is safe to use."""


@dataclass
class BrainSettings:
    root: Path
    prompt_recall: bool = True


def validate_brain_path(raw: str) -> Path:
    """The absolute, resolved brain folder, or BrainPathError.

    A relative path would resolve against each hook's own cwd. The home directory, `/` and
    anything above the home directory would put the whole disk under the brain's allow entries,
    and the agent's own settings folders must never be a brain.
    """
    text = (raw or "").strip()
    if not text:
        raise BrainPathError("the brain folder is empty")
    expanded = Path(text).expanduser()
    if not expanded.is_absolute():
        raise BrainPathError(f"the brain folder must be an absolute path, not {text!r}")
    path = expanded.resolve()
    home = Path.home().resolve()
    if path == Path(path.anchor) or path == home or path in home.parents:
        raise BrainPathError(f"{path} is the home directory or above it; pick a folder inside it")
    for guarded in (home / ".claude", home / ".config"):
        if path == guarded or guarded in path.parents:
            raise BrainPathError(f"{path} is inside {guarded}; pick another folder")
    if ".git" in path.parts:
        raise BrainPathError(f"{path} is inside a .git folder")
    return path


def configured_brain_path(raw: str) -> Path:
    from ..config import default_brain_dir
    return validate_brain_path(raw) if raw else default_brain_dir()


def brain_settings() -> BrainSettings | None:
    """Settings when the brain backend is configured, else None. Raises BrainPathError on a bad path."""
    from ..services.state_store import load_state
    state = load_state()
    if state is None or state.memory.backend != BRAIN_BACKEND:
        return None
    return BrainSettings(root=configured_brain_path(state.memory.path),
                         prompt_recall=state.memory.prompt_recall)


def brain_root() -> Path | None:
    settings = brain_settings()
    return settings.root if settings else None
