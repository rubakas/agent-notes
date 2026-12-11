"""Memory-subsystem install helpers.

Extracted from services/installer.py and services/install_executor.py.
These functions own the memory-specific portions of the session-hook
install/uninstall cycle: memory-bridge hooks, vault allow-entries, and
skill filtering by memory backend requirement.

The hook command strings (Hooks.MEMORY_BRIDGE, Hooks.PRECOMPACT_MEMORY_BRIDGE)
remain in constants.py — they are the *installed contract* matched by
settings_writer.remove_hook for every user's settings.json, not the
implementation. settings.json holds their Hooks.fail_open form; the bare string is the
older form that install rewrites and remove also matches. This module uses those
constants and never re-defines them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional


def install_memory_hooks(
    settings_path: Path,
    memory_backend: str,
    brain_hooks: bool = False,
) -> None:
    """Install (or remove) the memory hooks for the chosen backend.

    "obsidian" installs the SessionStart and PreCompact memory-bridge hooks.
    "brain" installs the three brain hooks when the CLI supports them and removes
    the memory-bridge hooks. Any other backend removes both sets so stale entries
    are cleaned up. Also removes the now-stale PostToolUse memory-bridge from older versions.
    """
    from ..services.settings_writer import install_hook, remove_hook
    from ..constants import Hooks

    if memory_backend == "obsidian":
        install_hook(settings_path, "SessionStart", Hooks.fail_open(Hooks.MEMORY_BRIDGE),
                     legacy=Hooks.MEMORY_BRIDGE)
        install_hook(settings_path, "PreCompact", Hooks.fail_open(Hooks.PRECOMPACT_MEMORY_BRIDGE),
                     legacy=Hooks.PRECOMPACT_MEMORY_BRIDGE)
    else:
        _remove_memory_bridge_hooks(settings_path)

    if memory_backend == "brain" and brain_hooks:
        install_hook(settings_path, "SessionStart", Hooks.fail_open(Hooks.BRAIN_SESSION_START),
                     timeout=Hooks.BRAIN_FAST_TIMEOUT, legacy=Hooks.BRAIN_SESSION_START)
        install_hook(settings_path, "UserPromptSubmit", Hooks.fail_open(Hooks.BRAIN_PROMPT),
                     timeout=Hooks.BRAIN_FAST_TIMEOUT, legacy=Hooks.BRAIN_PROMPT)
        install_hook(settings_path, "SessionEnd", Hooks.fail_open(Hooks.BRAIN_SESSION_END),
                     timeout=Hooks.BRAIN_SESSION_END_TIMEOUT, legacy=Hooks.BRAIN_SESSION_END)
    else:
        _remove_brain_hooks(settings_path)

    # Clean up stale PostToolUse hooks from previous versions
    remove_hook(settings_path, "PostToolUse", Hooks.fail_open(Hooks.MEMORY_BRIDGE), legacy=Hooks.MEMORY_BRIDGE)


def _remove_memory_bridge_hooks(settings_path: Path) -> None:
    from ..services.settings_writer import remove_hook
    from ..constants import Hooks

    remove_hook(settings_path, "SessionStart", Hooks.fail_open(Hooks.MEMORY_BRIDGE), legacy=Hooks.MEMORY_BRIDGE)
    remove_hook(settings_path, "PreCompact", Hooks.fail_open(Hooks.PRECOMPACT_MEMORY_BRIDGE),
                legacy=Hooks.PRECOMPACT_MEMORY_BRIDGE)


def _remove_brain_hooks(settings_path: Path) -> None:
    from ..services.settings_writer import remove_hook
    from ..constants import Hooks

    remove_hook(settings_path, "SessionStart", Hooks.fail_open(Hooks.BRAIN_SESSION_START),
                legacy=Hooks.BRAIN_SESSION_START)
    remove_hook(settings_path, "UserPromptSubmit", Hooks.fail_open(Hooks.BRAIN_PROMPT), legacy=Hooks.BRAIN_PROMPT)
    remove_hook(settings_path, "SessionEnd", Hooks.fail_open(Hooks.BRAIN_SESSION_END),
                legacy=Hooks.BRAIN_SESSION_END)


def uninstall_memory_hooks(settings_path: Path) -> None:
    """Remove the memory-bridge and brain hooks (both the fail-open and the older bare form)."""
    from ..services.settings_writer import remove_hook
    from ..constants import Hooks

    _remove_memory_bridge_hooks(settings_path)
    remove_hook(settings_path, "PostToolUse", Hooks.fail_open(Hooks.MEMORY_BRIDGE), legacy=Hooks.MEMORY_BRIDGE)
    _remove_brain_hooks(settings_path)


def install_memory_allow_entries(
    settings_path: Path,
    memory_backend: str,
    memory_path: str,
    current_state,
) -> None:
    """Install Bash/Read/Write/Edit allow entries for memory operations.

    Installs:
    - Bash(agent-notes memory *)  — always (for non-obsidian memory commands)
    - Bash(<MEMORY_BRIDGE>)       — only for obsidian backend
    - Bash(agent-notes brain *)   — only for brain backend
    - Read/Write/Edit(<vault>/**) — only for obsidian and brain backends

    Also removes stale vault path entries from the obsidian default path and
    any custom path from the previous state, before adding fresh entries.
    """
    from ..services.settings_writer import (
        install_allow_entry,
        remove_allow_entry,
    )
    from ..constants import Hooks
    from ..config import memory_dir_for_backend

    install_allow_entry(settings_path, "Bash(agent-notes memory *)")

    if memory_backend == "obsidian":
        install_allow_entry(settings_path, f"Bash({Hooks.MEMORY_BRIDGE})")
    if memory_backend == "brain":
        install_allow_entry(settings_path, Hooks.BRAIN_ALLOW)
        remove_brain_write_entries(settings_path, memory_path)

    # Remove memory path permissions for the obsidian default path so that
    # stale entries from previous installs are cleaned up before adding fresh ones.
    default_path = memory_dir_for_backend("obsidian", "")
    if default_path:
        p = str(default_path) + "/**"
        remove_allow_entry(settings_path, f"Read({p})")
        remove_allow_entry(settings_path, f"Write({p})")
        remove_allow_entry(settings_path, f"Edit({p})")

    # Also remove any custom path recorded in old state
    if current_state and current_state.memory.backend in ("obsidian", "brain") and current_state.memory.path:
        old_resolved = memory_dir_for_backend(
            current_state.memory.backend, current_state.memory.path
        )
        if old_resolved:
            old_pattern = str(old_resolved) + "/**"
            remove_allow_entry(settings_path, f"Read({old_pattern})")
            remove_allow_entry(settings_path, f"Write({old_pattern})")
            remove_allow_entry(settings_path, f"Edit({old_pattern})")

    # Add permissions for the new memory path. Brain notes are written through the CLI, which
    # validates them, so the brain gets Read only; a Write entry would let an agent hand-write
    # a note that claims any scope or source.
    if memory_backend == "obsidian":
        resolved_path = memory_dir_for_backend(memory_backend, memory_path)
        if resolved_path:
            path_pattern = str(resolved_path) + "/**"
            install_allow_entry(settings_path, f"Read({path_pattern})")
            install_allow_entry(settings_path, f"Write({path_pattern})")
            install_allow_entry(settings_path, f"Edit({path_pattern})")
    elif memory_backend == "brain":
        root = _brain_root_or_none(memory_path)
        if root:
            install_allow_entry(settings_path, f"Read({root}/**)")


def _brain_root_or_none(memory_path: str):
    from ..brain.settings import BrainPathError, configured_brain_path
    try:
        return configured_brain_path(memory_path)
    except BrainPathError:
        return None


def brain_write_patterns(settings_path: Path, memory_path: str) -> list[str]:
    root = _brain_root_or_none(memory_path)
    return [f"{tool}({root}/**)" for tool in ("Write", "Edit")] if root else []


def remove_brain_write_entries(settings_path: Path, memory_path: str) -> None:
    """Drop the Write and Edit entries an earlier install added for the brain folder."""
    from ..services.settings_writer import remove_allow_entry

    for pattern in brain_write_patterns(settings_path, memory_path):
        remove_allow_entry(settings_path, pattern)


def filter_skills_by_backend(skills, memory_backend: str) -> list:
    """Return skills compatible with the given memory backend.

    Skills without a requires_memory constraint are always included.
    Skills with requires_memory are included only if memory_backend appears
    in their comma-separated backend list.
    """
    result = []
    for skill in skills:
        if skill.requires_memory is None:
            result.append(skill)
        else:
            allowed = {b.strip() for b in skill.requires_memory.split(",")}
            if memory_backend in allowed:
                result.append(skill)
    return result
