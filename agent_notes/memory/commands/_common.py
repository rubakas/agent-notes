"""Shared helpers for memory subcommands."""

from pathlib import Path
from typing import Optional

from ...config import MEMORY_DIR


_REMOVED_BACKENDS = {"wiki"}


def _load_memory_config():
    from ...services.state_store import load_state
    from ...config import memory_dir_for_backend
    state = load_state()
    if state is None:
        return "local", MEMORY_DIR
    backend = state.memory.backend
    if backend in _REMOVED_BACKENDS:
        import sys
        print(
            f"Error: memory backend {backend!r} has been removed.\n"
            "Run `agent-notes config memory` to switch to a supported backend "
            "(local, obsidian or brain).",
            file=sys.stderr,
        )
        sys.exit(1)
    path = memory_dir_for_backend(backend, state.memory.path)
    return backend, path


def refuse_for_brain(action: str, path) -> None:
    """The old memory commands never act on the brain folder: say so and exit 1."""
    import sys
    print(f"`agent-notes memory {action}` is not available for the brain (folder: {path}). "
          "The brain is managed with `agent-notes brain` (add, search, recall, reindex, status).",
          file=sys.stderr)
    sys.exit(1)


def get_directory_size(path: Path) -> int:
    """Calculate total size of directory in bytes."""
    total = 0
    try:
        for item in path.rglob('*'):
            if item.is_file():
                total += item.stat().st_size
    except (OSError, PermissionError):
        pass
    return total


def format_size(size_bytes: int) -> str:
    """Format size in human-readable format."""
    if size_bytes == 0:
        return "0B"

    original_size = size_bytes
    for unit in ['B', 'K', 'M', 'G', 'T']:
        if original_size < 1024:
            if unit == 'B':
                return f"{original_size}B"
            else:
                return f"{original_size:.1f}{unit}"
        original_size /= 1024

    return f"{original_size:.1f}P"
