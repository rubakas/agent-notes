"""State storage I/O operations.

Concurrent installs are unsupported: each run reads state.json once, works from
that snapshot and writes it back whole at the end.
"""

from __future__ import annotations

import os
import json
import hashlib
from pathlib import Path
from dataclasses import asdict
from typing import Iterator, Optional
from .. import config
from ..domain.state import State, ScopeState, BackendState, InstalledItem, MemoryConfig
from ._memory_utils import now_iso as _memory_now_iso


class StateUnreadable(Exception):
    """state.json exists but cannot be read or understood."""

    def __init__(self, path: Path, cause: BaseException):
        super().__init__(f"state file {path} is unreadable ({cause})")
        self.path = path
        self.cause = cause


def state_dir() -> Path:
    """~/.config/agent-notes/ respecting $XDG_CONFIG_HOME."""
    return config.config_dir()


def atomic_write_text(path: Path, text: str) -> None:
    """Write *text* to *path* all or nothing: a temp file beside it, then os.replace.
    A symlinked path keeps its link, and an existing file its mode."""
    path = Path(path)
    target = Path(os.path.realpath(path))
    tmp_path = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        # O_EXCL: never write through something already there, such as a committed link
        with os.fdopen(os.open(tmp_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            f.write(text)
        if target.exists():
            mode = target.stat().st_mode & 0o777
        else:
            umask = os.umask(0)
            os.umask(umask)
            mode = 0o666 & ~umask
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, target)
    finally:
        tmp_path.unlink(missing_ok=True)


def state_file() -> Path:
    return state_dir() / "state.json"


def load_state() -> Optional[State]:
    """Load state from disk. None only when the file is absent.

    An unreadable or unparseable file raises StateUnreadable: absent state is a
    fresh machine, unreadable state is an install we can no longer see, and
    callers must not clean or overwrite on the strength of it.
    """
    file_path = state_file()
    if not file_path.exists():
        return None

    try:
        return _state_from_dict(json.loads(file_path.read_text()))
    except Exception as e:
        raise StateUnreadable(file_path, e) from e


def save_state(state: State) -> None:
    """Atomic write. Updates updated_at on any ScopeState that has changed — but
    caller is responsible for setting installed_at on first creation. `save_state` itself
    refreshes `updated_at` on ALL present scopes (simple semantics).
    
    Serialize as JSON with keys:
      source_path, source_commit, global, local
    
    - `global_install` serializes to key "global" (None → omit or null)
    - `local_installs` serializes to key "local"
    - `BackendState.role_models` and `BackendState.installed` serialize naturally
    - `installed[component_type]` is a dict of name → InstalledItem as dict
    """
    # Update timestamps on all scopes
    now = now_iso()
    if state.global_install:
        state.global_install.updated_at = now
    for scope_state in state.global_installs.values():
        scope_state.updated_at = now
    for scope_state in state.local_installs.values():
        scope_state.updated_at = now
    
    # Ensure directory exists
    file_path = state_file()
    file_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Convert to JSON-serializable dict
    data = _state_to_dict(state)
    
    # Atomic write
    tmp_path = file_path.with_suffix(".json.tmp")
    try:
        tmp_path.write_text(json.dumps(data, indent=2))
        os.replace(tmp_path, file_path)
    except Exception:
        # Cleanup on failure
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def clear_state() -> None:
    """Delete state file. No error if absent."""
    file_path = state_file()
    if file_path.exists():
        file_path.unlink()


def _local_key(project_path: Path, profile_label: str = "") -> str:
    """Build the local_installs dict key, with optional #profile suffix."""
    key = str(Path(project_path).resolve())
    if profile_label:
        key = f"{key}#{profile_label}"
    return key


def get_scope(state: State, scope: str, project_path: Optional[Path] = None,
              profile_label: str = "") -> Optional[ScopeState]:
    """Fetch the ScopeState for a scope. scope is 'global' or 'local'.
    For 'local', project_path MUST be provided (absolute path).
    When profile_label is set, looks up the named profile instead of the default."""
    if scope == "global":
        if profile_label:
            return state.global_installs.get(profile_label)
        return state.global_install
    if scope == "local":
        if project_path is None:
            raise ValueError("project_path required for local scope")
        return state.local_installs.get(_local_key(project_path, profile_label))
    raise ValueError(f"Unknown scope: {scope}")


def set_scope(state: State, scope: str, scope_state: ScopeState,
              project_path: Optional[Path] = None, profile_label: str = "") -> None:
    """Set/replace the scope state."""
    if scope == "global":
        if profile_label:
            state.global_installs[profile_label] = scope_state
        else:
            state.global_install = scope_state
    elif scope == "local":
        if project_path is None:
            raise ValueError("project_path required for local scope")
        state.local_installs[_local_key(project_path, profile_label)] = scope_state
    else:
        raise ValueError(f"Unknown scope: {scope}")


def remove_scope(state: State, scope: str, project_path: Optional[Path] = None,
                 profile_label: str = "") -> None:
    """Remove scope state (for uninstall)."""
    if scope == "global":
        if profile_label:
            state.global_installs.pop(profile_label, None)
        else:
            state.global_install = None
    elif scope == "local":
        if project_path is None:
            raise ValueError("project_path required for local scope")
        state.local_installs.pop(_local_key(project_path, profile_label), None)


def label_from_key(key: str, project_path) -> str:
    """Extract the profile label from a local-install key.

    Keys are 'path' (default profile) or 'path#label' (named profile).
    """
    prefix = str(Path(project_path).resolve())
    return key[len(prefix) + 1:] if key.startswith(prefix + "#") else ""


def get_profiles_for_project(state: State, project_path: Path) -> list[tuple[str, ScopeState]]:
    """Return all (key, ScopeState) pairs for a given project path.
    Matches both 'path' (legacy default) and 'path#label' keys."""
    prefix = str(Path(project_path).resolve())
    results = []
    for key, ss in state.local_installs.items():
        if key == prefix or key.startswith(prefix + "#"):
            results.append((key, ss))
    return results


def iter_installs(state: State) -> Iterator[tuple[str, Optional[Path], str, ScopeState]]:
    """Every recorded install as (scope, project_path, profile_label, ScopeState): the global
    default, the global profiles, then the local installs."""
    if state.global_install is not None:
        yield "global", None, "", state.global_install
    for label, scope_state in state.global_installs.items():
        yield "global", None, label, scope_state
    for key, scope_state in state.local_installs.items():
        label = scope_state.profile_label
        path = key[:-len(label) - 1] if label and key.endswith("#" + label) else key
        yield "local", Path(path), label, scope_state


def from_here(installs, path_of, cwd: Path) -> list:
    """The installs a command run in *cwd* may act on without being told: every global one, and
    the local ones of that folder. *path_of* gives an install's project path (None: global)."""
    return [i for i in installs if path_of(i) is None or Path(path_of(i)).resolve() == cwd]


def select_install(state: State, scope: Optional[str] = None,
                   profile_label: str = "") -> tuple[str, Optional[Path], str, ScopeState]:
    """The install a command acts on. A local install is only ever chosen from its own folder:
    the named profile (global, else this folder's); else the default global install, else this
    folder's default one; else the only global or this-folder install there is.
    A LookupError carries the message to show."""
    cwd = Path.cwd().resolve()

    recorded = [i for i in iter_installs(state) if scope in (None, i[0])]
    candidates = from_here(recorded, lambda i: i[1], cwd)
    hint = f" (profile={profile_label})" if profile_label else ""
    for install in candidates:
        if install[2] == profile_label:
            return install
    if not profile_label:
        if len(candidates) == 1:
            return candidates[0]
        if candidates:
            raise LookupError("Several installs are recorded:\n" + _listed(candidates) +
                              "\nName one with --profile <label>.")
    message = (f"No {scope} installation found{hint}." if scope
               else f"No installation found in state{hint}.")
    elsewhere = [i for i in recorded if i not in candidates]
    if elsewhere:
        message += "\nLocal installs are changed from their own folder:\n" + _listed(elsewhere)
    raise LookupError(message)


def _listed(installs) -> str:
    lines = []
    for scope, path, label, _ in installs:
        where = scope if path is None else f"{scope} {path}"
        lines.append(f"  {where}" + (f" (profile {label})" if label else ""))
    return "\n".join(lines)


def default_state() -> State:
    """Create an empty state."""
    return State(
        source_path="",
        source_commit="",
        global_install=None,
        local_installs={},
        global_installs={},
    )


def sha256_of(path: Path) -> str:
    """Return sha256 hex digest of a file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def now_iso() -> str:
    """Current UTC ISO 8601 timestamp, seconds precision, trailing Z."""
    return _memory_now_iso()


def _state_to_dict(s: State) -> dict:
    d = {
        "source_path": s.source_path,
        "source_commit": s.source_commit,
        "global": _scope_to_dict(s.global_install) if s.global_install else None,
        "local": {path: _scope_to_dict(ss) for path, ss in s.local_installs.items()},
        "memory": {"backend": s.memory.backend, "path": s.memory.path},
    }
    if not s.memory.prompt_recall:
        d["memory"]["prompt_recall"] = False
    if s.global_installs:
        d["global_installs"] = {label: _scope_to_dict(ss) for label, ss in s.global_installs.items()}
    return d


def _scope_to_dict(s: ScopeState) -> dict:
    d = {
        "installed_at": s.installed_at,
        "updated_at": s.updated_at,
        "mode": s.mode,
        "installed_version": s.installed_version,
        "clis": {name: _backend_to_dict(bs) for name, bs in s.clis.items()},
    }
    if s.profile_label:
        d["profile_label"] = s.profile_label
    return d


def _backend_to_dict(b: BackendState) -> dict:
    d = {
        "role_models": dict(b.role_models),
        "role_efforts": dict(b.role_efforts),
        "installed": {
            component: {name: asdict(item) for name, item in items.items()}
            for component, items in b.installed.items()
        },
    }
    if b.local_dir_override:
        d["local_dir_override"] = b.local_dir_override
    if b.global_home_override:
        d["global_home_override"] = b.global_home_override
    if b.settings_env:
        d["settings_env"] = dict(b.settings_env)
    return d


def _state_from_dict(data: dict) -> State:
    """Load State from JSON dict, handling missing fields defensively."""
    global_data = data.get("global")
    global_install = _scope_from_dict(global_data) if global_data else None

    local_data = data.get("local", {})
    local_installs = {path: _scope_from_dict(scope_data) for path, scope_data in local_data.items()}

    global_installs_data = data.get("global_installs", {})
    global_installs = {label: _scope_from_dict(sd) for label, sd in global_installs_data.items()}

    memory_data = data.get("memory", {})
    backend = memory_data.get("backend")
    memory = MemoryConfig(
        backend="brain" if backend == "brain" else "builtin",
        path=memory_data.get("path", "") if backend in ("brain", "builtin") else "",
        prompt_recall=memory_data.get("prompt_recall", True) is not False,
    )

    return State(
        source_path=data.get("source_path", ""),
        source_commit=data.get("source_commit", ""),
        global_install=global_install,
        local_installs=local_installs,
        memory=memory,
        global_installs=global_installs,
    )


def _scope_from_dict(data: dict) -> ScopeState:
    """Load ScopeState from JSON dict."""
    clis_data = data.get("clis", {})
    clis = {name: _backend_from_dict(backend_data) for name, backend_data in clis_data.items()}

    return ScopeState(
        installed_at=data.get("installed_at", ""),
        updated_at=data.get("updated_at", ""),
        mode=data.get("mode", "symlink"),
        installed_version=data.get("installed_version", ""),
        clis=clis,
        profile_label=data.get("profile_label", ""),
    )


def _backend_from_dict(data: dict) -> BackendState:
    """Load BackendState from JSON dict."""
    role_models = data.get("role_models", {})
    role_efforts = data.get("role_efforts", {})

    installed_data = data.get("installed", {})
    installed = {}
    for component, items_data in installed_data.items():
        items = {name: InstalledItem(**item_data) for name, item_data in items_data.items()}
        installed[component] = items

    return BackendState(
        role_models=role_models,
        role_efforts=role_efforts,
        installed=installed,
        local_dir_override=data.get("local_dir_override", ""),
        global_home_override=data.get("global_home_override", ""),
        settings_env={k: v for k, v in (data.get("settings_env") or {}).items() if isinstance(v, str)},
    )


# I/O functions moved from install_state.py
def record_install_state(state: State) -> None:
    """Persist state via save_state()."""
    save_state(state)


def load_current_state() -> Optional[State]:
    return load_state()


def remove_install_state(scope: str, project_path: Optional[Path] = None,
                         profile_label: str = "") -> None:
    """Remove install state for the given scope without affecting other scopes.

    For uninstall operations - this should only remove the target scope,
    not clear the entire state file.
    """
    current_state = load_state()
    if current_state is None:
        return  # Nothing to remove

    remove_scope(current_state, scope, project_path, profile_label)

    # If state is now completely empty, clear the file
    if (current_state.global_install is None
            and not current_state.global_installs
            and not current_state.local_installs):
        clear_state()
    else:
        save_state(current_state)