"""Where the brain lives, read from the agent-notes state file."""

from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path

BRAIN_BACKEND = "brain"


class BrainPathError(ValueError):
    """The configured brain folder is not one that is safe to use."""


@dataclass
class BrainSettings:
    root: Path
    prompt_recall: bool = True


_GUARDED_HOME_FOLDERS = (".claude", ".config", ".ssh", ".aws", ".gnupg", ".kube", "Library")
_GLOB_CHARS = frozenset("*?[]\0")


def _same(a: Path, b: Path) -> bool:
    """The same folder, whatever the case rules of the filesystem: samefile when both exist,
    a casefolded comparison of the parts otherwise."""
    try:
        if a.exists() and b.exists():
            return os.path.samefile(a, b)
    except OSError:
        pass
    return [part.casefold() for part in a.parts] == [part.casefold() for part in b.parts]


def _is_inside_or_equal(path: Path, folder: Path) -> bool:
    return any(_same(candidate, folder) for candidate in (path, *path.parents))


def validate_brain_path(raw: str) -> Path:
    """The absolute, resolved brain folder, or BrainPathError.

    A relative path would resolve against each hook's own cwd. The home directory, `/` and
    anything above the home directory would put the whole disk under the brain's allow entries,
    and the agent's own settings and credential folders must never be a brain. Glob characters
    would widen the `Read(//<brain>/**)` entry.
    """
    text = (raw or "").strip()
    if not text:
        raise BrainPathError("the brain folder is empty")
    if _GLOB_CHARS & set(text):
        raise BrainPathError(f"the brain folder may not contain * ? [ ] or a NUL: {text!r}")
    try:
        expanded = Path(text).expanduser()
        if not expanded.is_absolute():
            raise BrainPathError(f"the brain folder must be an absolute path, not {text!r}")
        path = expanded.resolve()
        home = Path.home().resolve()
    except (RuntimeError, ValueError, OSError) as exc:
        raise BrainPathError(f"the brain folder {text!r} cannot be resolved: {exc}") from exc
    if path == Path(path.anchor) or _is_inside_or_equal(home, path):
        raise BrainPathError(f"{path} is the home directory or above it; pick a folder inside it")
    for name in _GUARDED_HOME_FOLDERS:
        if _is_inside_or_equal(path, home / name):
            raise BrainPathError(f"{path} is inside {home / name}; pick another folder")
    if ".git" in (part.casefold() for part in path.parts):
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
