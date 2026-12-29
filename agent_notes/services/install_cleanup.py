"""Cleanup after a reinstall: remove what the replaced install placed and the new one does not.

    stale = owned(old manifest + marker scan) - new placements - claimed by other installs

Computing the stale set writes nothing; removing it is a separate step so callers
can place first, build the new manifest, and only then remove (spec 007 FR-A07).
Anything doubtful is kept: removal re-checks ownership at the moment it deletes.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Iterator, Optional

from .. import config
from ..domain.state import InstalledItem, ScopeState, State
from . import fs as _fs
from .ui import printable
from .install_ownership import confined, home_is_valid, is_ours, path_key as _key, reserved_under_root
from .install_plan import _hooks_filename, with_recorded_overrides
from .state_store import get_scope, iter_installs

COMPONENT_DIRS = ("agents", "skills", "rules", "commands")
CONTEXT_FILE = "agent-notes-context.md"


@dataclass(frozen=True)
class Stale:
    """A path the replaced install owns and the new one drops."""

    path: Path
    recorded: Optional[InstalledItem] = None
    root: Optional[Path] = None   # the install root it was found under: removal re-checks it


@dataclass
class Claims:
    """What the OTHER installs in the snapshot still use, per CLI."""

    paths: dict[str, set[str]] = field(default_factory=dict)   # cli -> dirs and config files
    configs: set[str] = field(default_factory=set)             # every config file any CLI of another install writes
    homes: dict[str, set[str]] = field(default_factory=dict)   # cli -> home dirs
    mirror: set[str] = field(default_factory=set)              # ~/.agents/skills entries
    mirror_all: bool = False                                   # a global install that predates mirror records
    settings: list[Path] = field(default_factory=list)         # every other install's hook settings file
    contexts: list[Path] = field(default_factory=list)         # and its context file


def _effective(backend, backend_state, scope: str, project_path: Optional[Path]):
    """The backend with the install's overrides applied, or None when its home may not be
    trusted as a root (an override of "/", of HOME or of a directory above it)."""
    effective = with_recorded_overrides(backend, backend_state)
    return effective if home_is_valid(_home(effective, scope, project_path), project_path) else None


def _home(backend, scope: str, project_path: Optional[Path]) -> Path:
    return backend.global_home if scope == "global" else Path(project_path) / backend.local_dir


def _component_dirs(backend, scope: str, project_path: Optional[Path]) -> list[Path]:
    home = _home(backend, scope, project_path)
    return [home / backend.layout[c].rstrip("/") for c in COMPONENT_DIRS
            if backend.supports(c) and backend.layout.get(c)]


def _config_file(backend, scope: str, project_path: Optional[Path]) -> Optional[Path]:
    name = backend.layout.get("config")
    if not name:
        return None
    return (_home(backend, scope, project_path) if scope == "global" else Path(project_path)) / name


def _mirror_dir() -> Path:
    return config.AGENTS_HOME / "skills"


def _hook_files(backend, scope: str, project_path: Optional[Path]) -> tuple[Path, Path]:
    """The settings file and the context file of *backend*'s session hook."""
    home = _home(backend, scope, project_path)
    return home / _hooks_filename(backend), home / CONTEXT_FILE


def manifest_targets(scope_state: Optional[ScopeState]) -> set[Path]:
    """Every path a manifest lists."""
    if scope_state is None:
        return set()
    return {Path(item.target) for bs in scope_state.clis.values()
            for items in bs.installed.values() for item in items.values()}


def _same_install(scope, project_path, label, other_scope, other_path, other_label) -> bool:
    if (scope, label) != (other_scope, other_label):
        return False
    return scope == "global" or Path(project_path).resolve() == Path(other_path).resolve()


def claims_of_others(snapshot: Optional[State], scope: str, project_path: Optional[Path],
                     label: str, registry) -> Claims:
    """The dirs, config files, homes and mirror entries every other install lists."""
    claims = Claims()
    if snapshot is None:
        return claims
    for o_scope, o_path, o_label, o_state in iter_installs(snapshot):
        try:
            if _same_install(scope, project_path, label, o_scope, o_path, o_label):
                continue
            _add_claims(claims, o_scope, o_path, o_state, registry)
        except (OSError, ValueError, TypeError, AttributeError):
            continue  # a malformed entry claims nothing
    return claims


def _add_claims(claims: Claims, o_scope: str, o_path: Optional[Path], o_state: ScopeState, registry) -> None:
    for cli, bs in o_state.clis.items():
        try:
            backend = _effective(registry.get(cli), bs, o_scope, o_path)
        except KeyError:
            continue
        if backend is None:
            continue
        claimed = claims.paths.setdefault(cli, set())
        claimed.update(_key(d) for d in _component_dirs(backend, o_scope, o_path))
        config_file = _config_file(backend, o_scope, o_path)
        if config_file is not None:
            claimed.add(_key(config_file))
            claims.configs.add(_key(config_file))
        claims.homes.setdefault(cli, set()).add(_key(_home(backend, o_scope, o_path)))
        if backend.supports("session_hook"):
            settings, context = _hook_files(backend, o_scope, o_path)
            claims.settings.append(settings)
            claims.contexts.append(context)
    if o_scope == "global":
        # The key is absent only in a manifest that predates mirror records: then everything is claimed
        if any("skills_mirror" in bs.installed for bs in o_state.clis.values()):
            claims.mirror |= {_key(Path(i.target)) for bs in o_state.clis.values()
                              for i in bs.installed.get("skills_mirror", {}).values()}
        else:
            claims.mirror_all = True


def _scan_links(directory: Path) -> Iterator[Path]:
    """Our symlinks directly inside a real directory: a symlinked directory is
    never walked, a user's file or foreign link is never listed."""
    try:
        if directory.is_symlink() or not directory.is_dir():
            return
        entries = sorted(directory.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.is_symlink() and not reserved_under_root(entry, directory) and is_ours(entry):
            yield entry


def _roots(backend, scope: str, project_path: Optional[Path]) -> list[Path]:
    """Where an install's files may be: its component dirs, the shared mirror and its config
    file. Not the CLI home itself (that holds the user's own files); an emptied home is
    removed by prunable_dirs."""
    roots = _component_dirs(backend, scope, project_path)
    if scope == "global":
        roots.append(_mirror_dir())
    config_file = _config_file(backend, scope, project_path)
    if config_file is not None:
        roots.append(config_file)
    return roots


def _root_for(path: Path, backend, scope: str, project_path: Optional[Path]) -> Optional[Path]:
    """The install root *path* is confined to (no symlink in between), if any: a corrupted or
    hand-edited state.json must never steer deletion elsewhere."""
    return next((root for root in _roots(backend, scope, project_path) if confined(path, root)), None)


def install_roots(registry, scope: str, project_path: Optional[Path],
                  scope_state: Optional[ScopeState] = None) -> list[Path]:
    """Every root an install of *scope* may use: each registered CLI's default dirs, and the
    dirs the recorded install used (its overrides applied). For tools that judge paths on
    their own findings, like doctor."""
    roots: list[Path] = []
    for backend in registry.all():
        roots += _roots(backend, scope, project_path)
    for cli, bs in (scope_state.clis.items() if scope_state is not None else ()):
        try:
            backend = _effective(registry.get(cli), bs, scope, project_path)
        except KeyError:
            continue
        if backend is not None:
            roots += _roots(backend, scope, project_path)
    return roots


def _owned(old: ScopeState, scope: str, project_path: Optional[Path], registry) -> dict[str, tuple[str, Stale]]:
    """key -> (cli, Stale): the old manifest's paths that are ours and inside the install's roots,
    plus our links found in the old install's component dirs and config files, so a manifest
    that is incomplete (or predates this cleanup) still gets cleaned."""
    owned: dict[str, tuple[str, Stale]] = {}
    for cli, bs in old.clis.items():
        try:
            backend = _effective(registry.get(cli), bs, scope, project_path)
        except KeyError:
            continue
        if backend is None:
            continue
        for component, items in bs.installed.items():
            if component == "context":
                continue  # removed with its session hook (dropped_hook_backends), not by path
            for item in items.values():
                try:
                    path = Path(item.target)
                    root = _root_for(path, backend, scope, project_path)
                    if root is not None and is_ours(path, item):  # confined: never synced/.trash
                        owned.setdefault(_key(path), (cli, Stale(path, item, root)))
                except (TypeError, ValueError, OSError, AttributeError):
                    continue  # a malformed record names nothing
        for directory in _component_dirs(backend, scope, project_path):
            for link in _scan_links(directory):
                owned.setdefault(_key(link), (cli, Stale(link, None, directory)))
        config_file = _config_file(backend, scope, project_path)
        if config_file is not None and config_file.is_symlink() and is_ours(config_file):
            owned.setdefault(_key(config_file), (cli, Stale(config_file, None, config_file)))
    if scope == "global" and old.clis:
        for link in _scan_links(_mirror_dir()):
            owned.setdefault(_key(link), ("", Stale(link, None, _mirror_dir())))
    return owned


def is_claimed(path: Path, cli: str, claims: Claims) -> bool:
    """True when another install still uses *path* (a CLI's dir or config file, or a mirror entry)."""
    if _key(path.parent) == _key(_mirror_dir()):
        # A dead link is used by nobody, whatever another install's manifest still lists: without this a
        # skill the new release dropped lingers in the shared mirror while a second global install, not
        # yet reinstalled, still records it.
        if path.is_symlink() and not path.exists():
            return False
        return claims.mirror_all or _listed_entry(path, claims.mirror)
    claimed = claims.paths.get(cli, set())
    return (any(_same_path(path.parent, Path(other)) for other in claimed)
            or _listed_entry(path, claimed | claims.configs))


def _listed_entry(path: Path, keys: set[str]) -> bool:
    """True when *path* is one of *keys*, also under another spelling (the case of a folder)."""
    return _key(path) in keys or bool(_entry_ids([path]) & _entry_ids(Path(k) for k in keys))


def stale_placements(old: Optional[ScopeState], scope: str, project_path: Optional[Path],
                     new_targets: Iterable[Path], claims: Claims, registry) -> list[Stale]:
    """The paths to remove. Reads the disk, writes nothing."""
    if old is None:
        return []
    targets = [Path(t) for t in new_targets]
    kept = {_key(t) for t in targets}
    placed = _entry_ids(targets)   # the same entry under another spelling of its folder
    return [stale for key, (cli, stale) in sorted(_owned(old, scope, project_path, registry).items())
            if key not in kept and not _entry_ids([stale.path]) & placed
            and not is_claimed(stale.path, cli, claims)
            and not (scope == "local" and _fs.leaves_root(stale.path.parent, project_path))]


def planned_stale(snapshot: Optional[State], scope: str, project_path: Optional[Path], label: str,
                  new_targets: Iterable[Path], registry) -> list[Stale]:
    """What an install about to place *new_targets* would remove, for a preview."""
    old = get_scope(snapshot, scope, project_path, profile_label=label) if snapshot else None
    claims = claims_of_others(snapshot, scope, project_path, label, registry)
    return stale_placements(old, scope, project_path, new_targets, claims, registry)


def prunable_dirs(old: Optional[ScopeState], scope: str, project_path: Optional[Path], registry) -> list[Path]:
    """The directories cleanup may remove once they are empty: a CLI's component dirs and its
    own home (~/.codex/agents, ~/.codex), never a project folder and never HOME."""
    if old is None:
        return []
    dirs: list[Path] = []
    for cli, bs in old.clis.items():
        try:
            backend = _effective(registry.get(cli), bs, scope, project_path)
        except KeyError:
            continue
        if backend is not None:
            dirs += [*_component_dirs(backend, scope, project_path), _home(backend, scope, project_path)]
    return list(dict.fromkeys(dirs))


def prune_empty(directories: Iterable[Path]) -> None:
    """Remove the given directories that are empty, deepest first."""
    for directory in sorted(set(directories), key=lambda d: len(d.parts), reverse=True):
        _fs.remove_dir_if_empty(directory)


def remove_stale(stale: Iterable[Stale], prune: Iterable[Path] = ()) -> list[Path]:
    """Delete what is still ours and still inside its root at this moment: a link, or a copy
    that has not been edited. Then remove the *prune* directories that ended up empty."""
    removed: list[Path] = []
    for item in stale:
        path = item.path
        if item.root is None or not confined(path, item.root) or not is_ours(path, item.recorded):
            continue
        try:
            if path.is_symlink() or path.is_file():
                path.unlink()
            else:
                shutil.rmtree(path)
        except OSError as e:
            print(f"Could not remove {printable(path)}: {printable(e)}")
            continue
        _fs._removed(str(path))
        removed.append(path)
    if removed:
        prune_empty(prune)
    return removed


def deletion_guard(state: Optional[State], registry, cwd: Path) -> Callable[[Path], bool]:
    """A predicate for tools that delete on their own findings (doctor --fix): a path is
    deletable only if it is ours (a link into a real dist, or a copy still matching its
    manifest record) AND inside the roots of an install or of a registered CLI's default dirs."""
    records: dict[str, list[InstalledItem]] = {}
    roots: list[Path] = []
    if state is not None:
        for o_scope, o_path, _label, o_state in iter_installs(state):
            for cli, bs in o_state.clis.items():
                try:
                    backend = _effective(registry.get(cli), bs, o_scope, o_path)
                    if backend is None:
                        continue
                    roots += _roots(backend, o_scope, o_path)
                    for items in bs.installed.values():
                        for item in items.values():
                            records.setdefault(_key(Path(item.target)), []).append(item)
                except (KeyError, TypeError, ValueError, OSError, AttributeError):
                    continue
    for backend in registry.all():
        roots += _roots(backend, "global", None) + _roots(backend, "local", cwd)

    def deletable(path: Path) -> bool:
        return (any(is_ours(path, record) for record in records.get(_key(path), [None]))
                and any(confined(path, root) for root in roots))

    return deletable


def home_claimed(backend, scope: str, project_path: Optional[Path], claims: Claims) -> bool:
    """True when another install lists this CLI under the same home, or writes the same settings
    file (a link): the hooks there are theirs too."""
    settings = _hook_files(backend, scope, project_path)[0]
    return (directory_claimed(backend, scope, project_path, claims)
            or any(_same_path(settings, other) for other in claims.settings))


def directory_claimed(backend, scope: str, project_path: Optional[Path], claims: Claims) -> bool:
    """True when another install lists this CLI under the same home directory."""
    home = _home(backend, scope, project_path)
    return any(_same_path(home, Path(other)) for other in claims.homes.get(backend.name, set()))


def context_in_use(context_file: Path, others: Iterable[Path]) -> bool:
    """True when removing *context_file* would take a file another install reads. A link is only
    ever unlinked, which takes nothing from its target."""
    return not context_file.is_symlink() and any(_same_path(context_file, other) for other in others)


def context_files(scope_state: Optional[ScopeState], scope: str, project_path: Optional[Path],
                  registry) -> list[Path]:
    """The context files of an install."""
    files = []
    for cli, bs in (scope_state.clis.items() if scope_state is not None else ()):
        try:
            backend = with_recorded_overrides(registry.get(cli), bs)
        except KeyError:
            continue
        files.append(_hook_files(backend, scope, project_path)[1])
    return files


def release_own_hook(backend, scope: str, keep_contexts: Iterable[Path]) -> None:
    """For a settings file others use: take out only what names this home, its SessionStart
    command and its context file."""
    from .install_plan import _legacy_hook_command, _session_hook_paths
    from .settings_writer import remove_hook, transaction

    settings_path, context_file, command = _session_hook_paths(backend, scope)
    if _fs.leaves_project(settings_path, scope):
        return
    if settings_path.exists():
        with transaction(settings_path):
            remove_hook(settings_path, "SessionStart", command,
                        legacy=_legacy_hook_command(backend, scope))
    if not context_in_use(context_file, keep_contexts):
        context_file.unlink(missing_ok=True)


def _same_path(a: Path, b: Path) -> bool:
    """True when *a* and *b* are one file or directory, however they are spelled: through a
    symlink, or in another case on a filesystem that ignores it."""
    try:
        if os.path.samefile(a, b):
            return True
    except (OSError, ValueError):
        pass
    return _key(a) == _key(b)


def _entry_ids(paths: Iterable[Path]) -> set[tuple[int, int]]:
    """(device, inode) of the directory entries themselves: a link is not followed, so two
    links to one source stay two entries."""
    ids = set()
    for path in paths:
        try:
            info = os.lstat(path)
        except (OSError, ValueError):
            continue
        ids.add((info.st_dev, info.st_ino))
    return ids


def dropped_hook_backends(old: Optional[ScopeState], new_clis: Iterable[str], scope: str,
                          project_path: Optional[Path], claims: Claims, registry) -> list:
    """The CLIs whose session hook (and context file) is ours to remove from the old home: those
    the new install no longer covers, and those whose home moved (*new_clis* is then the new
    install's {cli: BackendState}). Not when another install still uses that home."""
    if old is None:
        return []
    new_states = new_clis if isinstance(new_clis, dict) else dict.fromkeys(new_clis)
    dropped = []
    for cli, bs in old.clis.items():
        try:
            backend = _effective(registry.get(cli), bs, scope, project_path)
        except KeyError:
            continue
        if backend is None or not backend.supports("session_hook"):
            continue
        if cli in new_states:
            if new_states[cli] is None:
                continue
            moved_to = with_recorded_overrides(registry.get(cli), new_states[cli])
            if _same_path(_home(moved_to, scope, project_path), _home(backend, scope, project_path)) \
                    or _same_path(_hook_files(moved_to, scope, project_path)[0],
                                  _hook_files(backend, scope, project_path)[0]):
                continue
        if home_claimed(backend, scope, project_path, claims):
            continue
        if scope == "local":
            backend = backend.with_local_dir(str(_home(backend, scope, project_path)))
        dropped.append(backend)
    return dropped


def drop_old_hook_spellings(old: Optional[ScopeState], new: ScopeState, scope: str,
                            project_path: Optional[Path], claims: Claims, registry) -> None:
    """Where the old install's settings file stays in use, remove only what the old home put
    there. A home that kept its directory under another spelling now holds two SessionStart
    hooks: the old one goes. A home that moved away from a settings file the new install or
    another one still writes (a link) loses its own hook and context file, nothing else."""
    from .install_plan import _legacy_hook_command, _session_hook_paths
    from .settings_writer import remove_hook

    for cli, bs in (old.clis.items() if old is not None else ()):
        try:
            before = _effective(registry.get(cli), bs, scope, project_path)
        except KeyError:
            continue
        if before is None or not before.supports("session_hook"):
            continue
        after = with_recorded_overrides(registry.get(cli), new.clis[cli]) if cli in new.clis else None
        if after is not None and _same_path(_home(before, scope, project_path),
                                            _home(after, scope, project_path)):
            settings_path, _context, command = _session_hook_paths(after, scope)
            old_command = _session_hook_paths(before, scope)[2]
            if scope == "local" and _fs.leaves_root(settings_path, project_path):
                continue
            if old_command != command and settings_path.exists():
                remove_hook(settings_path, "SessionStart", old_command,
                            legacy=_legacy_hook_command(before, scope))
            continue
        if directory_claimed(before, scope, project_path, claims):
            continue
        keep = list(claims.contexts)
        settings = _hook_files(before, scope, project_path)[0]
        shared = any(_same_path(settings, other) for other in claims.settings)
        if after is not None:
            new_settings, new_context = _hook_files(after, scope, project_path)
            keep.append(new_context)
            shared = shared or _same_path(settings, new_settings)
        if shared:
            release_own_hook(before, scope, keep)


def remove_dropped_hooks(backends: Iterable, scope: str, old: Optional[ScopeState] = None,
                         keep_contexts: Iterable[Path] = ()) -> None:
    """*old* is the replaced install: its record says which settings.json env keys are ours.
    *keep_contexts*: the context files still read, by the new install or another one."""
    from . import installer
    keep = tuple(keep_contexts)
    for backend in backends:
        env = installer._recorded_env(old, backend.name)
        if _fs.silent_file_ops:
            with _fs.quiet_output():
                installer._uninstall_session_hook(backend, scope, env=env, keep_contexts=keep)
        else:
            installer._uninstall_session_hook(backend, scope, env=env, keep_contexts=keep)
