"""Backend-agnostic dispatch for common memory operations."""
from __future__ import annotations

from pathlib import Path

from .memory_backend import get_backend


def memory_init(backend: str, path: Path) -> None:
    get_backend(backend).init(path)


def memory_regenerate_index(backend: str, path: Path) -> None:
    get_backend(backend).regenerate_index(path)


def init_brain_memory(memory) -> None:
    """Create the brain folder and index when the brain is the chosen backend; report, never raise."""
    if memory.backend != "brain":
        return
    from ..config import memory_dir_for_backend
    try:
        memory_init("brain", memory_dir_for_backend("brain", memory.path))
    except Exception as exc:
        print(f"Warning: the brain could not be initialised ({exc}).")
