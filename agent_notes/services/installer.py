"""Generic install/uninstall engine driven by the CLI backend registry.

Thin coordinator: delegates to focused sub-modules and owns only the functions
that require top-level `load_state` / `load_registry` imports (install_all,
uninstall_all, _install_session_hook, _uninstall_session_hook) so that tests
can patch those names at this module's namespace.

Sub-modules:
  install_plan     — compute WHAT to install (paths, actions, pure — no I/O)
  install_executor — DO it (place files/symlinks for individual components)
"""

from __future__ import annotations

import contextlib
import shlex
from pathlib import Path
from typing import List, Optional

from ..domain.cli_backend import CLIBackend
from ..registries.cli_registry import CLIRegistry, load_registry
from .. import config
from . import fs as _fs
from .ui import printable, regenerate_instruction
from .install_cleanup import (
    claims_of_others, context_in_use, directory_claimed, home_claimed, is_claimed, release_own_hook,
)
from .install_ownership import home_is_valid, replacing
from .state_store import load_state, get_scope, iter_installs

# ---------------------------------------------------------------------------
# Re-export: planning layer (install_plan.py)
# ---------------------------------------------------------------------------
from .install_plan import (
    InstallAction,
    PlanSummary,
    summarize_plan,
    COMPONENT_TYPES,
    _apply_overrides,
    with_recorded_overrides,
    _agent_glob,
    dist_source_for,
    legacy_skills_dir_for,
    target_dir_for,
    config_filename_for,
    _plan_file,
    _plan_component,
    _hooks_filename,
    _session_hook_paths,
    _legacy_hook_command,
    _plan_session_hook,
    plan_install,
)

# ---------------------------------------------------------------------------
# Re-export: execution layer (install_executor.py)
# ---------------------------------------------------------------------------
from .install_executor import (
    install_component_for_backend,
    uninstall_component_for_backend,
    _install_universal_skills,
    _uninstall_universal_skills,
)

from ..registries.plugin_registry import default_plugin_registry


# ---------------------------------------------------------------------------
# Top-level orchestrators (kept here so tests can patch installer.load_state
# and installer.load_registry to intercept calls made inside these functions)
# ---------------------------------------------------------------------------

class HookInstallError(Exception):
    """A CLI's session hook (or its context file) could not be written."""

    def __init__(self, label: str, cause: Exception):
        super().__init__(f"the {label} session hook could not be installed ({cause})")
        self.label, self.cause = label, cause


def install_all(scope: str, copy_mode: bool, registry: Optional[CLIRegistry] = None,
                folder_overrides: Optional[dict] = None,
                global_home_override: Optional[str] = None) -> None:
    """Top-level: install every (backend, component) combo."""
    if registry is None:
        registry = load_registry()

    for backend in registry.all():
        effective = _apply_overrides(backend, folder_overrides, global_home_override)
        for component in COMPONENT_TYPES:
            install_component_for_backend(effective, component, scope, copy_mode)

    # Universal skills mirror: keep existing behavior — also install skills
    # to ~/.agents/skills/ for any backend that supports skills, only for global scope.
    if scope == "global":
        _install_universal_skills(copy_mode, registry)

    # SessionStart hooks — installed for every backend with features.session_hook == true
    for _hook_backend in registry.with_feature("session_hook"):
        sync_session_hook(_apply_overrides(_hook_backend, folder_overrides, global_home_override), scope)


def sync_session_hook(backend, scope: str) -> None:
    """Bring one CLI's session hook, memory hooks and allow entries in line with the saved state
    (the memory backend and its path, the plugin toggles). Install and every command that applies
    saved state (regenerate, config) call this, so settings.json never lags state.json.
    A CLI without the session_hook feature is left alone; a failure is a HookInstallError."""
    if not backend.supports("session_hook"):
        return
    try:
        _install_session_hook(backend, scope)
    except Exception as e:
        raise HookInstallError(backend.label, e) from e


class SyncError(HookInstallError):
    """Some recorded installs could not be synced; the others were."""

    def __init__(self, failures: list):
        Exception.__init__(self, "these installs could not be synced:\n"
                           + "\n".join(f"  {failure}" for failure in failures))


def sync_recorded_installs(state) -> None:
    """sync_session_hook for every recorded install: what a change to a global setting
    (memory, a plugin toggle) calls, so that no install is left with the old hooks."""
    registry = load_registry()
    failures: list = []
    for scope, project_path, _label, scope_state in iter_installs(state):
        try:
            if project_path is not None and not project_path.is_dir():
                continue
            # A local install's paths are relative to its project.
            with contextlib.chdir(project_path) if project_path else contextlib.nullcontext():
                for cli, backend_state in scope_state.clis.items():
                    try:
                        backend = with_recorded_overrides(registry.get(cli), backend_state)
                    except KeyError:
                        continue
                    settings = _session_hook_paths(backend, scope)[0]
                    try:
                        if _home_is_trusted(backend, scope, project_path):
                            sync_session_hook(backend, scope)
                    except (HookInstallError, OSError) as e:
                        where = project_path / settings if project_path else settings
                        failures.append(printable(f"{where}: {getattr(e, 'cause', e)}"))
        except OSError as e:
            failures.append(printable(f"{project_path}: {e}"))
    if failures:
        raise SyncError(failures)


def regenerate_commands(installs) -> list[str]:
    """One `regenerate` command for each (scope, project_path, label) whose folder is there."""
    lines = []
    for scope, project_path, label in installs:
        try:
            if project_path is not None and not project_path.is_dir():
                continue
        except OSError:
            continue
        lines.append(f"  {printable(regenerate_instruction(scope, project_path, label))}")
    return lines


def stale_text_notice(state, rendered: Optional[tuple]) -> list[str]:
    """What to tell the user after a global setting changed: the installs whose files still hold
    the old text. *rendered* is (scope, project_path, profile_label) of the one just
    regenerated, or None. A linked install reads the shared dist/, so once anything was
    rendered only copies are behind."""
    behind = []
    for scope, project_path, label, scope_state in iter_installs(state):
        if rendered is not None:
            same_path = (project_path is None) == (rendered[1] is None) and (
                project_path is None or project_path.resolve() == Path(rendered[1]).resolve())
            if scope_state.mode != "copy" or (scope, label) == (rendered[0], rendered[2]) and same_path:
                continue
        behind.append((scope, project_path, label))
    commands = regenerate_commands(behind)
    return ["These installs still hold the old text; apply it with:", *commands] if commands else []


def _home_is_trusted(backend, scope: str, project_path) -> bool:
    """Uninstall sweeps a CLI's home only when state.json's override did not point it at "/",
    at HOME or at a directory above it."""
    home = backend.global_home if scope == "global" else Path(project_path) / backend.local_dir
    if home_is_valid(home, project_path):
        return True
    print(f"Skipping {backend.label}: its home {printable(home)} is not a CLI directory of its own.")
    return False


def uninstall_all(scope: str, registry: Optional[CLIRegistry] = None,
                  folder_overrides: Optional[dict] = None,
                  global_home_override: Optional[str] = None,
                  profile_label: str = "") -> None:
    """Top-level uninstall."""
    if registry is None:
        registry = load_registry()

    # What this install recorded decides what is ours; other installs' claims decide what stays.
    state = load_state()
    project_path = Path.cwd() if scope == "local" else None
    scope_state = get_scope(state, scope, project_path=project_path,
                            profile_label=profile_label) if state is not None else None
    claims = claims_of_others(state, scope, project_path, profile_label, registry)

    with _fs.silent_ops(), replacing(scope_state, claimed=lambda p, cli: is_claimed(p, cli, claims)):
        # Track counts per (backend, component) for summary output
        summary: dict[str, int] = {}

        for backend in registry.all():
            effective = _apply_overrides(backend, folder_overrides, global_home_override)
            if not _home_is_trusted(effective, scope, project_path):
                continue
            for component in COMPONENT_TYPES:
                count = uninstall_component_for_backend(effective, component, scope)
                if count:
                    dst = target_dir_for(effective, component, scope)
                    if dst is None and component == "skills":
                        dst = legacy_skills_dir_for(effective, scope)
                    if dst is not None:
                        key = str(dst)
                        summary[key] = summary.get(key, 0) + count

        if scope == "global":
            count = _uninstall_universal_skills()
            if count:
                target = config.AGENTS_HOME / "skills"
                key = str(target)
                summary[key] = summary.get(key, 0) + count

    # Print summary lines for components that had files removed
    home = Path.home()
    for path_str, count in summary.items():
        display = path_str.replace(str(home), "~")
        print(f"  Cleaned: {printable(display)}/ ({count} files)")

    # Remove SessionStart hooks — for every backend with features.session_hook == true
    for _hook_backend in registry.with_feature("session_hook"):
        _hook_backend = _apply_overrides(_hook_backend, folder_overrides, global_home_override)
        if not _home_is_trusted(_hook_backend, scope, project_path):
            continue
        if home_claimed(_hook_backend, scope, project_path, claims):
            # Only the settings file is shared (a link): our own hook still goes from it
            if scope_state is not None and _hook_backend.name in scope_state.clis \
                    and not directory_claimed(_hook_backend, scope, project_path, claims):
                release_own_hook(_hook_backend, scope, claims.contexts)
            continue
        if scope_state is not None and _hook_backend.name not in scope_state.clis:
            with _fs.quiet_output():   # never installed by this install: nothing to announce
                _uninstall_session_hook(_hook_backend, scope, keep_contexts=claims.contexts)
        else:
            _uninstall_session_hook(_hook_backend, scope, env=_recorded_env(scope_state, _hook_backend.name),
                                    keep_contexts=claims.contexts)
        _fs.remove_dir_if_empty(
            _hook_backend.global_home if scope == "global" else Path(project_path) / _hook_backend.local_dir)


# ---------------------------------------------------------------------------
# Plugin-driven hook and allow-entry install / remove
# ---------------------------------------------------------------------------

def _apply_plugin_settings(settings_path, backend, config) -> None:
    """Install or remove hooks/allow-entries for all plugins based on enabled state.

    Each hook/allow-entry is gated by ``backend.supports(requires)`` before
    install or remove. Disabled plugins' contributions are actively removed.
    Cost-report has no manifest yet (#37 adds it), so this loop is a no-op
    today and the existing hardcoded Stop-hook line still owns that install.
    """
    from .settings_writer import (
        install_hook, remove_hook, install_allow_entry, remove_allow_entry,
    )
    reg = default_plugin_registry()
    enabled = {p.name for p in reg.enabled(config)}
    for p in reg.all():
        on = p.name in enabled
        for h in p.hooks:
            if h.requires and not backend.supports(h.requires):
                continue
            if on:
                install_hook(settings_path, h.event, h.command, matcher=h.matcher or "")
            else:
                remove_hook(settings_path, h.event, h.command)
        for a in p.allow:
            if a.requires and not backend.supports(a.requires):
                continue
            if on:
                install_allow_entry(settings_path, a.value)
            else:
                remove_allow_entry(settings_path, a.value)


# ---------------------------------------------------------------------------
# Session-hook install / uninstall (kept here: tests patch installer.load_state
# to control the state lookup these functions perform)
# ---------------------------------------------------------------------------

def _one_settings_write(drop_empty: bool = False):
    """Run a session-hook install/uninstall as one transaction on its settings file; an uninstall
    that leaves the file empty (it was created for our hook) removes it."""
    import functools

    def decorate(fn):
        @functools.wraps(fn)
        def wrapper(backend, scope, *args, **kwargs):
            from .settings_writer import drop_if_empty, transaction
            settings_path = _session_hook_paths(backend, scope)[0]
            if _fs.leaves_project(settings_path, scope):
                return None
            with transaction(settings_path):
                result = fn(backend, scope, *args, **kwargs)
            if drop_empty:
                drop_if_empty(settings_path)
            return result
        return wrapper
    return decorate


@_one_settings_write()
def _install_session_hook(backend, scope: str, memory_backend: str = "", memory_path: str = "",
                          enabled_plugins: Optional[dict] = None) -> None:
    """Install the SessionStart hook and write the context file.

    enabled_plugins: this run's plugin toggles; None reads the persisted ones.

    Behaviour is driven by the backend's feature flags:
      stop_hook        — brain and Stop/cost-report hook (claude: true, codex: false)
      pretooluse_hooks — PreToolUse credential guard (claude: true, codex: false)
      allow_entries    — Bash permission allow-list entries (claude: true, codex: false)
    """
    from .settings_writer import install_hook, install_allow_entry, remove_allow_entry, remove_matching_allow_entries, remove_hook, install_env_entries
    from ..constants import Hooks, SubagentCaps
    from .session_context import write_context
    from ..registries.skill_registry import default_skill_registry
    from .. import config
    from ..memory.install import install_memory_hooks, install_memory_allow_entries

    settings_path, context_file, hook_command = _session_hook_paths(backend, scope)

    # Gather installed agent names from dist directory using the backend's agent extension
    agents: list[str] = []
    agents_dist = config.DIST_DIR / backend.name / backend.layout.get("agents", "agents")
    if agents_dist.exists():
        agents = sorted(p.stem for p in agents_dist.glob(_agent_glob(backend)))

    current_state = load_state()
    if not memory_backend:
        memory_backend = current_state.memory.backend if current_state else "builtin"
        memory_path = current_state.memory.path if current_state else ""

    skills = default_skill_registry().available()
    from ..services.user_config import load_user_config, with_toggles
    user_config = with_toggles(load_user_config(), enabled_plugins)
    _preg = default_plugin_registry()
    _disabled_owned = set()
    for _p in _preg.all():
        if _p not in _preg.enabled(user_config):
            _disabled_owned.update(_p.skills)
    skills = [s for s in skills if s.name not in _disabled_owned]

    version = config.get_version()
    if not _fs.silent_file_ops:
        print(f"Installing {backend.label} SessionStart hook ...")
    write_context(context_file, agents, version, skills,
                  root=Path.cwd() if scope == "local" else None)
    install_hook(settings_path, "SessionStart", hook_command, legacy=_legacy_hook_command(backend, scope))

    # Memory hooks — backends that support stop_hook
    if backend.supports("stop_hook"):
        install_memory_hooks(settings_path, memory_backend, brain_hooks=backend.supports("brain_hooks"))

    # PreToolUse credential guard — backends that support pretooluse_hooks
    if backend.supports("pretooluse_hooks"):
        # Scoped to Read|Bash|Grep tools via the matcher field (defense-in-depth).
        install_hook(
            settings_path,
            "PreToolUse",
            Hooks.GUARD_CREDENTIALS,
            matcher=Hooks.GUARD_CREDENTIALS_MATCHER,
        )

    if backend.supports("allow_entries"):
        # Remove ALL agent-notes Bash permission entries (covers stale entries from
        # any previous install, not just the immediately preceding one)
        remove_matching_allow_entries(settings_path, "Bash(agent-notes")
        remove_allow_entry(settings_path, "Bash(cost-report)")
        install_memory_allow_entries(settings_path, memory_backend, memory_path, current_state)

    if backend.supports("subagent_caps"):
        install_env_entries(settings_path, SubagentCaps.ENV)

    # Plugin-driven hooks and allow-entries (no-op until Task 5 ships manifests)
    _apply_plugin_settings(settings_path, backend, user_config)


def _recorded_env(scope_state, cli: str) -> dict:
    """The settings.json env keys (and values) *scope_state* recorded for *cli*."""
    backend_state = scope_state.clis.get(cli) if scope_state is not None else None
    return dict(backend_state.settings_env) if backend_state else {}


@_one_settings_write(drop_empty=True)
def _uninstall_session_hook(backend, scope: str, memory_backend: str = "", memory_path: str = "",
                            env: Optional[dict] = None, keep_contexts: tuple = ()) -> None:
    """Remove the SessionStart hook and context file.

    env: the settings.json env keys (and values) the install recorded; only those that are
    still one of our subagent caps at the value we ship are removed.

    Behaviour is driven by the backend's feature flags:
      stop_hook        — brain and Stop/cost-report hook (claude: true, codex: false)
      pretooluse_hooks — PreToolUse credential guard (claude: true, codex: false)
      allow_entries    — Bash permission allow-list entries (claude: true, codex: false)
    """
    from .settings_writer import remove_hook, remove_allow_entry, remove_matching_allow_entries, remove_env_entries
    from ..constants import Hooks, SubagentCaps
    from ..memory.install import uninstall_memory_hooks

    settings_path, context_file, hook_command = _session_hook_paths(backend, scope)

    print(f"Removing {backend.label} SessionStart hook ...")
    if not context_in_use(context_file, keep_contexts):
        context_file.unlink(missing_ok=True)
    remove_hook(settings_path, "SessionStart", hook_command, legacy=_legacy_hook_command(backend, scope))
    # Cleanup of a dropped or moved install names its folder absolutely (dropped_hook_backends);
    # install writes the command with the folder relative to the project.
    folder = Path(backend.local_dir)
    if scope == "local" and folder.is_absolute() and folder.is_relative_to(Path.cwd()):
        written = backend.with_local_dir(str(folder.relative_to(Path.cwd())))
        remove_hook(settings_path, "SessionStart", _session_hook_paths(written, scope)[2],
                    legacy=_legacy_hook_command(written, scope))

    if backend.supports("stop_hook"):
        uninstall_memory_hooks(settings_path)

    if backend.supports("pretooluse_hooks"):
        remove_hook(settings_path, "PreToolUse", Hooks.GUARD_CREDENTIALS)

    if backend.supports("allow_entries"):
        # Remove ALL agent-notes Bash permission entries (covers old naming too)
        remove_matching_allow_entries(settings_path, "Bash(agent-notes")
        remove_allow_entry(settings_path, "Bash(cost-report)")
        # Read/Write/Edit entries for memory vault paths are intentionally kept —
        # the user may still want Claude to access their vault without agent-notes.
        # The brain never needs Write or Edit, so an earlier install's two entries go.
        _state = load_state()
        if _state is not None and _state.memory.backend == "brain":
            from ..memory.install import remove_brain_write_entries
            remove_brain_write_entries(settings_path, _state.memory.path)

    if backend.supports("subagent_caps"):
        remove_env_entries(settings_path, {k: v for k, v in (env or {}).items()
                                           if SubagentCaps.ENV.get(k) == v})

    # Plugin-driven hooks and allow-entries — disable all so contributions are removed
    _all_disabled = {"enabled_plugins": {p.name: False for p in default_plugin_registry().all()}}
    _apply_plugin_settings(settings_path, backend, _all_disabled)


__all__ = [
    # Data types
    "InstallAction",
    # Constants
    "COMPONENT_TYPES",
    # Planning helpers (from install_plan)
    "_apply_overrides",
    "_agent_glob",
    "dist_source_for",
    "legacy_skills_dir_for",
    "target_dir_for",
    "config_filename_for",
    "_plan_file",
    "_plan_component",
    "_hooks_filename",
    "_session_hook_paths",
    "_plan_session_hook",
    "plan_install",
    # Execution helpers (from install_executor)
    "install_component_for_backend",
    "uninstall_component_for_backend",
    "_install_universal_skills",
    "_uninstall_universal_skills",
    # Orchestrators (defined here — use load_state/load_registry)
    "install_all",
    "uninstall_all",
    "_apply_plugin_settings",
    "_install_session_hook",
    "sync_session_hook",
    "_uninstall_session_hook",
    # Dependencies re-exported so tests can patch installer.load_state etc.
    "load_state",
    "load_registry",
]
