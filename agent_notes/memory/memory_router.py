"""Backend-agnostic dispatch for common memory operations."""
from __future__ import annotations

from pathlib import Path

from .memory_backend import get_backend


def memory_init(backend: str, path: Path) -> None:
    get_backend(backend).init(path)


def memory_regenerate_index(backend: str, path: Path) -> None:
    get_backend(backend).regenerate_index(path)


def init_memory_folder(memory) -> None:
    """Create the chosen backend's folder after a config change; report, never raise."""
    from ..config import memory_dir_for_backend
    try:
        memory_init(memory.backend, memory_dir_for_backend(memory.backend, memory.path))
    except Exception as exc:
        print(f"Warning: the {memory.backend} memory folder could not be initialised ({exc}).")
