"""Regenerate agent files from current state.json."""

import contextlib
import sys
from pathlib import Path
from typing import Optional

from ..config import Color


def regenerate_instruction(scope: str, project_path: Optional[Path], profile_label: str = "") -> str:
    """The shell command that re-renders one install (what to run after a
    regenerate failed): plain `agent-notes regenerate` only fits a global,
    profile-less one."""
    import shlex
    from ._install_helpers import _shell_word
    command = "agent-notes regenerate"
    if scope == "local":
        command += " --local"
    if profile_label:
        command += f" --profile={_shell_word(profile_label)}"
    if scope == "local":
        command = f"cd {shlex.quote(str(project_path))} && {command}"
    return command


def regenerate(scope: Optional[str] = None, cli: Optional[str] = None, local: bool = False,
               project_path: Optional[Path] = None, profile_label: str = "") -> None:
    """Rebuild agent/skill/config files from current state.json.

    Args:
        scope: 'global' or 'local' (auto-detect if omitted)
        cli: Target CLI (regenerate all if omitted)
        local: Shortcut for scope='local'
        project_path: Explicit project path for local scope
        profile_label: Named profile to regenerate
    """
    from ..services.state_store import load_state, get_scope, record_install_state, select_install
    from ..services.install_ownership import home_is_valid, replacing
    from ..services.install_plan import (
        expanded_home, is_safe_local_dir, recorded_skills, with_recorded_overrides,
    )
    from ..services.ui import printable
    from ..services.install_state_builder import build_install_state
    from .build import build
    from ..services import installer
    from ..registries.cli_registry import load_registry
    from ..config import PKG_DIR

    # Load state
    current_state = load_state()
    if current_state is None:
        print("No state.json found. Nothing to regenerate.")
        sys.exit(1)

    # Determine scope and install
    if local:
        scope = 'local'
    explicit_project = project_path is not None
    if not explicit_project:
        try:
            scope, found_path, profile_label, _ = select_install(current_state, scope, profile_label)
        except LookupError as e:
            print(e)
            sys.exit(1)
        if scope == 'local':
            # The only install may be another folder's; this one is regenerated as written.
            explicit_project = found_path.resolve() != Path.cwd().resolve()
            project_path = found_path if explicit_project else Path.cwd()
    scope = scope or 'local'

    # Local targets (rules, CLAUDE.md, skills) resolve against the working
    # directory. An explicit project is placed from inside that project, so
    # regenerating it from another folder never writes into that folder.
    placement_dir = contextlib.nullcontext()
    if scope == 'local' and explicit_project:
        project_path = Path(project_path).resolve()
        placement_dir = contextlib.chdir(project_path)

    scope_state = get_scope(current_state, scope, project_path, profile_label=profile_label)
    if scope_state is None:
        hint = f" (profile={profile_label})" if profile_label else ""
        print(f"No {scope} installation found{hint}")
        sys.exit(1)

    # Determine target CLIs
    if cli:
        if cli not in scope_state.clis:
            print(f"CLI '{cli}' not in {scope} installation")
            print(f"Installed: {', '.join(scope_state.clis.keys())}")
            sys.exit(1)
        target_clis = [cli]
    else:
        target_clis = list(scope_state.clis.keys())
    
    registry = load_registry()

    # state.json can be hand-edited: never fill a "home" that is "/", HOME or the project itself
    for cli_name in target_clis:
        backend_state = scope_state.clis.get(cli_name)
        folder = backend_state.local_dir_override if backend_state else ""
        if folder and not is_safe_local_dir(folder):
            print(f"Error: the {registry.get(cli_name).label} local folder {printable(folder)} in state.json "
                  "is not a folder inside the project: it is absolute, starts with '~', climbs out "
                  "with '..', or holds a control character.")
            sys.exit(2)
        override = backend_state.global_home_override if backend_state else ""
        if override and expanded_home(override) is None:
            print(f"Error: the {registry.get(cli_name).label} home {printable(override)} in state.json "
                  "has no home directory: the user after '~' does not exist.")
            sys.exit(2)
        backend = with_recorded_overrides(registry.get(cli_name), backend_state)
        home = backend.global_home if scope == 'global' else Path(project_path) / backend.local_dir
        if not home_is_valid(home, project_path):
            print(f"Error: the {backend.label} home {printable(home)} in state.json is not a CLI directory of "
                  "its own: it is '/', your home folder, a folder above it, or the project itself.")
            sys.exit(2)

    print(f"Regenerating {scope} installation...")

    total_files = 0
    copy_mode = scope_state.mode == "copy"
    # What the install chose; skills shipped since are added by `install`, not here.
    skills = recorded_skills(scope_state)

    with placement_dir, replacing(scope_state):
        # The package ships no dist/ (a reinstall leaves it empty), and the
        # placed links point into it: render it first, exactly as install does.
        build(scope=scope, project_path=project_path, profile_label=profile_label)

        for cli_name in target_clis:
            backend = with_recorded_overrides(registry.get(cli_name), scope_state.clis.get(cli_name))
            print(f"\n{backend.label}:")

            for component in installer.COMPONENT_TYPES:
                # A CLI without this component (codex has no commands) has no target.
                if installer.target_dir_for(backend, component, scope) is None:
                    continue
                if installer.dist_source_for(backend, component) is None:
                    # A string code: config's quiet_output hides prints but keeps the reason.
                    sys.exit(f"Error: nothing was rendered for {backend.label} {component}; "
                             f"its links would dangle.")
                planned = installer._plan_component(backend, component, scope, copy_mode)
                if component == "skills" and skills is not None:
                    planned = [action for action in planned if action.dst.name in skills]
                installer.install_component_for_backend(backend, component, scope, copy_mode,
                                                        skills=skills)
                placed = [action for action in planned if action.dst.exists()]
                if not placed:
                    continue
                total_files += len(placed)
                if component == "agents":
                    print(f"  ✓ {len(placed)} agents regenerated")
                else:
                    print(f"  ✓ {component} regenerated for {backend.label}")

            try:
                installer.sync_session_hook(backend, scope)
            except installer.HookInstallError as e:
                sys.exit(f"Error: {e}.")

        if scope == "global":
            installer._install_universal_skills(copy_mode, registry, skills)

    # Update installed manifest to reflect current state
    try:
        # Get current role_models/role_efforts and overrides from state to preserve them
        existing_role_models = {}
        existing_role_efforts = {}
        folder_overrides = {}
        global_home_override = None
        for cli_name, backend_state in scope_state.clis.items():
            existing_role_models[cli_name] = backend_state.role_models
            existing_role_efforts[cli_name] = backend_state.role_efforts
            if backend_state.local_dir_override:
                folder_overrides[cli_name] = backend_state.local_dir_override
            if backend_state.global_home_override:
                global_home_override = backend_state.global_home_override

        # Build new state with current files but preserve role_models/role_efforts
        new_state = build_install_state(
            mode=scope_state.mode,
            scope=scope,
            repo_root=PKG_DIR.parent,
            project_path=project_path,
            role_models=existing_role_models,
            role_efforts=existing_role_efforts,
            profile_label=profile_label,
            selected_clis=set(scope_state.clis),
            folder_overrides=folder_overrides or None,
            global_home_override=global_home_override,
            selected_skills=skills,
        )

        # A CLI this run did not place keeps the record of the copies it has on disk.
        if copy_mode:
            placed_state = get_scope(new_state, scope, project_path, profile_label=profile_label)
            for cli_name in set(scope_state.clis) - set(target_clis):
                placed_state.clis[cli_name] = scope_state.clis[cli_name]

        # Merge back into current_state preserving other scopes
        from ..services.state_store import _local_key
        if scope == 'global':
            if profile_label:
                current_state.global_installs[profile_label] = new_state.global_installs.get(profile_label, new_state.global_install)
            else:
                current_state.global_install = new_state.global_install
        else:
            if project_path:
                key = _local_key(project_path, profile_label)
                current_state.local_installs[key] = new_state.local_installs.get(key, new_state.local_installs.get(str(project_path.resolve())))

        record_install_state(current_state)
    except Exception as e:
        print(f"{Color.YELLOW}Warning: failed to update install state: {e}{Color.NC}")
    
    print(f"\n{Color.GREEN}Regenerated {total_files} files.{Color.NC}")