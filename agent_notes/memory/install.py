"""Memory-subsystem install helpers.

These functions own the memory-specific portions of the session-hook
install/uninstall cycle: the brain hooks, the brain allow entries and the
cleanup of what the removed Obsidian backend left in settings.json.

The hook command strings live in constants.py: they are the *installed contract*
matched by settings_writer.remove_hook for every user's settings.json. settings.json holds
their Hooks.fail_open form; the bare string is the older form that install rewrites and remove
also matches. Hooks.MEMORY_BRIDGE and Hooks.PRECOMPACT_MEMORY_BRIDGE are legacy strings,
used only here, to remove what an older version installed.
"""

from __future__ import annotations

from pathlib import Path

AUTO_MEMORY_KEY = "autoMemoryEnabled"
_LEGACY_ALLOW = ("Bash(agent-notes memory *)", "Bash(agent-notes hook memory-bridge)")


def install_memory_hooks(
    settings_path: Path,
    memory_backend: str,
    brain_hooks: bool = False,
) -> None:
    """Install (or remove) the memory hooks for the chosen backend.

    "brain" installs the three brain hooks when the CLI supports them and turns Claude Code's
    auto memory off. Built-in installs no memory hooks and removes the brain hooks; the auto
    memory setting is removed only when the brain was on before. The legacy memory-bridge hooks
    of older versions are always removed.
    """
    from ..services.settings_writer import install_hook, remove_setting, set_setting
    from ..constants import Hooks

    _remove_legacy_memory_bridge_hooks(settings_path)

    if memory_backend == "brain" and brain_hooks:
        install_hook(settings_path, "SessionStart", Hooks.fail_open(Hooks.BRAIN_SESSION_START),
                     timeout=Hooks.BRAIN_FAST_TIMEOUT, legacy=Hooks.BRAIN_SESSION_START)
        install_hook(settings_path, "UserPromptSubmit", Hooks.fail_open(Hooks.BRAIN_PROMPT),
                     timeout=Hooks.BRAIN_FAST_TIMEOUT, legacy=Hooks.BRAIN_PROMPT)
        install_hook(settings_path, "SessionEnd", Hooks.fail_open(Hooks.BRAIN_SESSION_END),
                     timeout=Hooks.BRAIN_SESSION_END_TIMEOUT, legacy=Hooks.BRAIN_SESSION_END)
        set_setting(settings_path, AUTO_MEMORY_KEY, False)
    else:
        if _brain_was_on(settings_path):
            remove_setting(settings_path, AUTO_MEMORY_KEY)
        _remove_brain_hooks(settings_path)


def _brain_was_on(settings_path: Path) -> bool:
    """The brain is the saved backend, or its SessionStart hook is still in settings.json."""
    from ..services.settings_writer import has_hook
    from ..services.state_store import load_state
    from ..constants import Hooks

    state = load_state()
    if state is not None and state.memory.backend == "brain":
        return True
    command = Hooks.BRAIN_SESSION_START
    return has_hook(settings_path, "SessionStart", Hooks.fail_open(command)) \
        or has_hook(settings_path, "SessionStart", command)


def _remove_legacy_memory_bridge_hooks(settings_path: Path) -> None:
    from ..services.settings_writer import remove_hook
    from ..constants import Hooks

    remove_hook(settings_path, "SessionStart", Hooks.fail_open(Hooks.MEMORY_BRIDGE), legacy=Hooks.MEMORY_BRIDGE)
    remove_hook(settings_path, "PreCompact", Hooks.fail_open(Hooks.PRECOMPACT_MEMORY_BRIDGE),
                legacy=Hooks.PRECOMPACT_MEMORY_BRIDGE)
    remove_hook(settings_path, "PostToolUse", Hooks.fail_open(Hooks.MEMORY_BRIDGE), legacy=Hooks.MEMORY_BRIDGE)


def _remove_brain_hooks(settings_path: Path) -> None:
    from ..services.settings_writer import remove_hook
    from ..constants import Hooks

    remove_hook(settings_path, "SessionStart", Hooks.fail_open(Hooks.BRAIN_SESSION_START),
                legacy=Hooks.BRAIN_SESSION_START)
    remove_hook(settings_path, "UserPromptSubmit", Hooks.fail_open(Hooks.BRAIN_PROMPT), legacy=Hooks.BRAIN_PROMPT)
    remove_hook(settings_path, "SessionEnd", Hooks.fail_open(Hooks.BRAIN_SESSION_END),
                legacy=Hooks.BRAIN_SESSION_END)


def uninstall_memory_hooks(settings_path: Path) -> None:
    """Remove the brain hooks and the auto memory setting (both hook forms, and the legacy memory-bridge hooks)."""
    from ..services.settings_writer import remove_setting

    _remove_legacy_memory_bridge_hooks(settings_path)
    if _brain_was_on(settings_path):
        remove_setting(settings_path, AUTO_MEMORY_KEY)
    _remove_brain_hooks(settings_path)


def install_memory_allow_entries(
    settings_path: Path,
    memory_backend: str,
    memory_path: str,
    current_state,
) -> None:
    """Install the allow entries of the chosen backend and drop the legacy ones.

    Brain adds Bash(agent-notes brain *) and Read(<brain>/**). Built-in adds nothing.
    Always removed first: the legacy Bash(agent-notes memory *) and
    Bash(agent-notes hook memory-bridge) entries, and the Read/Write/Edit entries for the
    previous memory folder and for the old Obsidian default folder, which includes the brain's
    own entries when the brain is switched off.
    """
    from ..services.settings_writer import install_allow_entry, remove_allow_entries_where, remove_allow_entry

    for entry in _LEGACY_ALLOW:
        remove_allow_entry(settings_path, entry)
    roots = _legacy_roots(current_state)
    remove_allow_entries_where(settings_path, lambda entry: _is_folder_entry(entry, roots))

    if memory_backend == "brain":
        from ..constants import Hooks

        install_allow_entry(settings_path, Hooks.BRAIN_ALLOW)
        remove_brain_write_entries(settings_path, memory_path)
        # Brain notes are written through the CLI, which validates them, so the brain gets Read
        # only; a Write entry would let an agent hand-write a note that claims any scope or source.
        root = _brain_root_or_none(memory_path)
        if root:
            install_allow_entry(settings_path, f"Read({root}/**)")


def _legacy_roots(current_state) -> set[str]:
    """The folders whose Read/Write/Edit entries an earlier install may have added."""
    from ..constants import DEFAULT_VAULT_DIR, DEFAULT_VAULT_NAME

    roots = {str(Path.home() / DEFAULT_VAULT_DIR / DEFAULT_VAULT_NAME / "projects")}
    if current_state is not None:
        memory = current_state.memory
        if memory.path:
            roots.add(str(Path(memory.path).expanduser()))
        brain = _brain_root_or_none(memory.path) if memory.backend == "brain" else None
        if brain:
            roots.add(str(brain))
    return roots


def _is_folder_entry(entry, roots: set[str]) -> bool:
    """Read/Write/Edit(<root>/**) or Read/Write/Edit(<root>/<one folder>/**) for one of *roots*."""
    if not isinstance(entry, str) or not entry.endswith("/**)"):
        return False
    for tool in ("Read", "Write", "Edit"):
        if entry.startswith(tool + "("):
            folder = entry[len(tool) + 1:-4]
            for root in roots:
                if folder == root:
                    return True
                rest = folder[len(root) + 1:] if folder.startswith(root + "/") else ""
                if rest and "/" not in rest:
                    return True
    return False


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


def init_brain(path: str) -> Path:
    """Create the brain folder and its index; return the folder."""
    from ..brain import fs, index
    from ..brain.settings import configured_brain_path

    root = configured_brain_path(path)
    fs.init_brain(root)
    try:
        index.connect(root=root).close()
    except (index.IndexMissing, index.IndexUnreadable):
        index.reindex(root)
    return root


def init_brain_folder(memory) -> None:
    """Create the brain folder after a config change; report, never raise."""
    if memory.backend != "brain":
        return
    try:
        init_brain(memory.path)
    except Exception as exc:
        print(f"Warning: the brain folder could not be initialised ({exc}).")
