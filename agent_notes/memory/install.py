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
    memory setting is removed only when this file held the brain hooks. The legacy memory-bridge hooks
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
        if _brain_hook_present(settings_path):
            remove_setting(settings_path, AUTO_MEMORY_KEY)
        _remove_brain_hooks(settings_path)


def _brain_hook_present(settings_path: Path) -> bool:
    """Any of the three brain hooks, in either form, is in this settings file."""
    from ..services.settings_writer import has_hook
    from ..constants import Hooks

    for event, command in (("SessionStart", Hooks.BRAIN_SESSION_START), ("UserPromptSubmit", Hooks.BRAIN_PROMPT),
                           ("SessionEnd", Hooks.BRAIN_SESSION_END)):
        if has_hook(settings_path, event, Hooks.fail_open(command)) or has_hook(settings_path, event, command):
            return True
    return False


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
    if _brain_hook_present(settings_path):
        remove_setting(settings_path, AUTO_MEMORY_KEY)
    _remove_brain_hooks(settings_path)


def install_memory_allow_entries(
    settings_path: Path,
    memory_backend: str,
    memory_path: str,
    current_state,
) -> None:
    """Install the allow entries of the chosen backend and drop the legacy ones.

    Brain adds Bash(agent-notes brain *) and Read(//<brain>/**). Built-in adds nothing.
    Always removed first: the legacy Bash(agent-notes memory *) and
    Bash(agent-notes hook memory-bridge) entries, the Read/Write/Edit entries of the default and
    the stored brain folder (the brain's own entries when it is switched off), and those of the old
    Obsidian default folder and its project folders.
    """
    from ..services.settings_writer import install_allow_entry, remove_allow_entries_where, remove_allow_entry

    for entry in _LEGACY_ALLOW:
        remove_allow_entry(settings_path, entry)
    keep = _brain_root_or_none(memory_path) if memory_backend == "brain" else None
    exact, obsidian = _exact_roots(current_state, keep), _old_obsidian_root()
    remove_allow_entries_where(settings_path, lambda entry: _is_folder_entry(entry, exact, obsidian))

    if memory_backend == "brain":
        from ..constants import Hooks

        install_allow_entry(settings_path, Hooks.BRAIN_ALLOW)
        remove_brain_write_entries(settings_path, memory_path)
        # Brain notes are written through the CLI, which validates them, so the brain gets Read
        # only; a Write entry would let an agent hand-write a note that claims any scope or source.
        root = _brain_root_or_none(memory_path)
        if root:
            remove_allow_entry(settings_path, legacy_brain_read_entry(root))
            install_allow_entry(settings_path, brain_read_entry(root))


def _exact_roots(current_state, keep) -> set[str]:
    """Folders whose Read/Write/Edit(<root>/**) entries are dropped: the default brain folder and the
    stored brain folder, except *keep* (the brain being installed). Never "/", the home folder or above."""
    from ..config import default_brain_dir

    roots = {str(default_brain_dir())}
    if current_state is not None and current_state.memory.path:
        roots.add(str(Path(current_state.memory.path).expanduser()))
        stored = _brain_root_or_none(current_state.memory.path)
        if stored:
            roots.add(str(stored))
    home = Path.home().resolve()
    unsafe = {str(home), str(Path.home()), *map(str, home.parents)}
    return roots - unsafe - {str(keep)}


def _old_obsidian_root() -> str:
    from ..constants import DEFAULT_VAULT_DIR, DEFAULT_VAULT_NAME

    return str(Path.home() / DEFAULT_VAULT_DIR / DEFAULT_VAULT_NAME / "projects")


def _is_folder_entry(entry, exact: set[str], obsidian: str) -> bool:
    """Read/Write/Edit(<root>/**) for a root in *exact* (Read(//<root>/**) matches too), or
    Read/Write/Edit(<obsidian>/**) and (<obsidian>/<one folder>/**) for the old Obsidian default folder."""
    if not isinstance(entry, str) or not entry.endswith("/**)"):
        return False
    for tool in ("Read", "Write", "Edit"):
        if entry.startswith(tool + "("):
            folder = entry[len(tool) + 1:-4]
            if folder.startswith("//"):
                folder = folder[1:]
            if folder in exact or folder == obsidian:
                return True
            rest = folder[len(obsidian) + 1:] if folder.startswith(obsidian + "/") else ""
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


def brain_read_entry(root) -> str:
    """Claude Code reads `//path` as absolute and `/path` as relative to the settings file."""
    return f"Read(/{root}/**)"


def legacy_brain_read_entry(root) -> str:
    return f"Read({root}/**)"


def stale_brain_read_entries(settings_path: Path, memory_path: str) -> list[str]:
    from ..services.settings_writer import has_allow_entry

    root = _brain_root_or_none(memory_path)
    if not root:
        return []
    entry = legacy_brain_read_entry(root)
    return [entry] if has_allow_entry(settings_path, entry) else []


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
