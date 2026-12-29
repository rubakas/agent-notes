"""Install execution functions for the install review screen."""

import sys
from pathlib import Path
from typing import Dict, List, Optional, Set

from ... import config
from ...config import Color
from ...services.fs import place_file, place_dir_contents, leaves_project
from ...services.state_store import StateUnreadable
from ...services.ui import printable
from .._install_helpers import count_agents, override_problem
from ._common import _get_skill_groups, _count_rules


def install_skills_filtered(skill_names: List[str], targets: List[Path], copy_mode: bool = False,
                            scope: str = "global") -> None:
    """Install only specified skills to target directories."""
    from ...config import DIST_SKILLS_DIR, placeable_skill_dirs
    wanted = set(skill_names)
    skill_dirs = [d for d in placeable_skill_dirs(DIST_SKILLS_DIR) if d.name in wanted]
    if not skill_dirs:
        return

    for target_dir in targets:
        if leaves_project(target_dir, scope):
            continue
        target_dir.mkdir(parents=True, exist_ok=True)

        for skill_dir in skill_dirs:
            place_file(skill_dir, target_dir / skill_dir.name, copy_mode)


def install_agents_filtered(clis: Set[str], scope: str, copy_mode: bool = False,
                            folder_overrides: dict = None, global_home_override: str = "") -> None:
    """Install agents for the CLIs selected on the review screen."""
    from ...services import installer
    from ...services.installer import _apply_overrides, _agent_glob
    from ...registries.cli_registry import load_registry

    registry = load_registry()
    for backend in registry.all():
        if backend.name not in clis:
            continue
        effective = _apply_overrides(backend, folder_overrides, global_home_override or None)
        src = installer.dist_source_for(effective, "agents")
        if src is None:
            continue
        dst = installer.target_dir_for(effective, "agents", scope)
        if dst is None or leaves_project(dst, scope):
            continue

        glob = _agent_glob(effective)
        files = list(src.glob(glob))
        if not files:
            continue

        place_dir_contents(src, dst, glob, copy_mode)


def install_config_filtered(clis: Set[str], scope: str, copy_mode: bool = False,
                            folder_overrides: dict = None, global_home_override: str = "") -> None:
    """Install config + rules for selected CLIs."""
    from ...services import installer
    from ...services.installer import _apply_overrides
    from ...registries.cli_registry import load_registry

    registry = load_registry()

    for backend in registry.all():
        if backend.name not in clis:
            continue
        effective = _apply_overrides(backend, folder_overrides, global_home_override or None)

        config_src = installer.dist_source_for(effective, "config")
        config_dst = installer.target_dir_for(effective, "config", scope)
        if config_src is not None and config_dst is not None and not leaves_project(config_dst, scope):
            filename = installer.config_filename_for(effective)
            if filename:
                src_file = config_src / filename
                if src_file.exists():
                    place_file(src_file, config_dst / filename, copy_mode)

        rules_src = installer.dist_source_for(effective, "rules")
        rules_dst = installer.target_dir_for(effective, "rules", scope)
        if rules_src is not None and rules_dst is not None and not leaves_project(rules_dst, scope):
            files = list(rules_src.glob("*.md"))
            if files:
                place_dir_contents(rules_src, rules_dst, "*.md", copy_mode)


def _display_path(path: Path) -> str:
    """Render a filesystem path with the home directory shortened to ~."""
    return str(path).replace(str(Path.home()), "~")


def _step_line(label: str, desc: str, width: int) -> str:
    """One aligned '✓ Label  desc' install-progress row."""
    return f"  {Color.GREEN}✓{Color.NC} {label:<{width}}  {desc}"


def _render_configuration(role_models: Dict[str, Dict[str, str]],
                          role_efforts: Optional[Dict[str, Dict[str, str]]]) -> None:
    """Print the post-install Configuration section: role → model · effort,
    one row per role in canonical role order, using the effort the user picked
    (state pin) with fallback to the role's typical_effort, formatted by
    _format_role_model_display."""
    from . import _format_role_model_display
    from ._common import _ROLE_ANSI, _role_sort_key
    from ...registries.cli_registry import load_registry
    from ...registries.model_registry import load_model_registry
    from ...registries.role_registry import load_role_registry

    if not any(role_models.get(cli) for cli in role_models):
        return

    registry = load_registry()
    models_registry = load_model_registry()
    role_map = {r.name: r for r in load_role_registry().all()}

    print("\nConfiguration")
    for cli_name, cli_models in role_models.items():
        if not cli_models:
            continue
        try:
            cli_label = registry.get(cli_name).label
        except KeyError:
            cli_label = cli_name
        print(f"\n  {Color.CYAN}{cli_label}{Color.NC}")
        cli_efforts = (role_efforts or {}).get(cli_name, {})
        role_items = sorted(cli_models.items(),
                            key=lambda kv: _role_sort_key(role_map.get(kv[0]), kv[0]))
        for role_name, model_id in role_items:
            role = role_map.get(role_name)
            role_label = role.label if role else role_name
            role_ansi = (_ROLE_ANSI.get(role.color, "") if role and role.color else "") if Color.CYAN else ""
            colored_role = f"{role_ansi}{role_label}{Color.NC}" if role_ansi else role_label
            padding = " " * max(0, 28 - len(role_label))
            display = _format_role_model_display(role, model_id, models_registry,
                                                 picked_effort=cli_efforts.get(role_name))
            print(f"    {colored_role}{padding} {Color.DIM}{display}{Color.NC}")

    print(f"\n  {Color.DIM}Change anytime:{Color.NC} agent-notes config role-model "
          f"{Color.DIM}·{Color.NC} agent-notes config role-effort")


def _memory_line(backend: str, path: str) -> str:
    """The post-install memory line, in the names the review uses (FR-028)."""
    from ...domain.state import MemoryConfig
    from .review import memory_label
    return memory_label(MemoryConfig(backend=backend, path=path))


def _execute_install(
    clis: Set[str],
    scope: str,
    copy_mode: bool,
    selected_skills: List[str],
    role_models: Dict[str, Dict[str, str]],
    memory_backend: str,
    memory_path: str,
    role_efforts: Optional[Dict[str, Dict[str, str]]] = None,
    profile_label: str = "",
    folder_overrides: dict = None,
    global_home_override: str = "",
    enabled_plugins: dict = None,
) -> bool:
    """Run all installation steps after parameters have been collected and the build is done.
    False when the install is placed but another install could not be synced."""
    for name, kind, value in (("local folder", "folder", (folder_overrides or {}).get("claude", "")),
                              ("global home", "home", global_home_override)):
        problem = override_problem(kind, value, Path.cwd()) if value else ""
        if problem:   # the review refuses these; this is the last look before anything is placed
            print(f"Error: the {name} {printable(value)} {problem}. Nothing was installed.", file=sys.stderr)
            sys.exit(2)

    from ...services.install_plan import absolute_home
    global_home_override = absolute_home(global_home_override) if global_home_override else ""

    label_msg = f", profile={profile_label}" if profile_label else ""
    print(f"\nInstalling ({scope}, {'copy' if copy_mode else 'symlink'}{label_msg}) ...\n")

    from ...services import fs as _fs
    from ...services.state_store import load_current_state
    snapshot = load_current_state()  # read-only: nothing changes state until the final write

    from ...services.install_ownership import replacing
    from ...services.state_store import get_scope
    _old = get_scope(snapshot, scope, Path.cwd() if scope == "local" else None,
                     profile_label=profile_label) if snapshot else None

    from .._install_helpers import commit_install, placement_errors, wizard_recovery
    _recovery = wizard_recovery(scope, copy_mode, profile_label, folder_overrides, global_home_override)

    with _fs.silent_ops(), replacing(_old), placement_errors(_recovery):
        from ...registries.cli_registry import load_registry as _load_registry
        from ...services import installer as _installer
        from ...services.installer import _apply_overrides
        _registry = _load_registry()

        _selected_backends = [_b for _b in _registry.all() if _b.name in clis]

        # Align all '✓ Label  desc' rows on one label column (CLI labels included).
        _fixed_labels = ("Skills", "Agents", "Config", "Commands", "Hook", "Cleanup", "Memory")
        _label_w = max(len(l) for l in
                       [*(_b.label for _b in _selected_backends), *_fixed_labels])

        # Install destination per CLI (the real target the files land in)
        for _b in _selected_backends:
            _eff = _apply_overrides(_b, folder_overrides, global_home_override or None)
            _dest = _eff.global_home if scope == "global" else Path.cwd() / _eff.local_dir
            print(_step_line(_b.label, f"→  {_display_path(_dest)}", _label_w))

        # Skills
        if selected_skills:
            targets = []
            for _b in _selected_backends:
                if _b.supports("skills"):
                    _eff = _apply_overrides(_b, folder_overrides, global_home_override or None)
                    _t = _installer.target_dir_for(_eff, "skills", scope)
                    if _t is not None:
                        targets.append(_t)
            if scope == "global":
                targets.append(config.AGENTS_HOME / "skills")
            install_skills_filtered(selected_skills, targets, copy_mode, scope=scope)
            _skill_groups = _get_skill_groups()
            _group_parts = []
            for _gn, _gs in _skill_groups.items():
                _cnt = sum(1 for s in selected_skills if s in _gs)
                if _cnt:
                    _group_parts.append(f"{_gn} ({_cnt})")
            _all_grouped = {s for gs in _skill_groups.values() for s in gs}
            _ungrouped = sum(1 for s in selected_skills if s not in _all_grouped)
            if _ungrouped:
                _group_parts.append(f"Other ({_ungrouped})")
            print(_step_line("Skills", ', '.join(_group_parts) if _group_parts else f"{len(selected_skills)} skills", _label_w))

        # Agents
        install_agents_filtered(clis, scope, copy_mode,
                                folder_overrides=folder_overrides, global_home_override=global_home_override)
        _agent_parts = []
        for _b in _selected_backends:
            if _b.supports("agents"):
                _cnt = count_agents(_b)
                if _cnt:
                    _agent_parts.append(f"{_b.label} ({_cnt})")
        if _agent_parts:
            print(_step_line("Agents", ', '.join(_agent_parts), _label_w))

        # Config + Rules
        install_config_filtered(clis, scope, copy_mode,
                                folder_overrides=folder_overrides, global_home_override=global_home_override)
        _rules_n = _count_rules()
        _cfg_files = [_installer.config_filename_for(_b) for _b in _selected_backends if _installer.config_filename_for(_b)]
        _cfg_desc = ", ".join(_cfg_files) if _cfg_files else "config"
        _cfg_desc += f" + {_rules_n} rules" if _rules_n else ""
        print(_step_line("Config", _cfg_desc, _label_w))

        # Commands
        from ...services.installer import install_component_for_backend as _install_component
        _cmd_names = set()
        for _backend in _selected_backends:
            _eff_cmd = _apply_overrides(_backend, folder_overrides, global_home_override or None)
            _install_component(_eff_cmd, "commands", scope, copy_mode)
            if _backend.supports("commands"):
                _cmd_src = _installer.dist_source_for(_backend, "commands")
                if _cmd_src is not None:
                    _cmd_names.update(f.stem for f in _cmd_src.glob("*.md"))
        if _cmd_names:
            print(_step_line("Commands", ', '.join(sorted(_cmd_names)), _label_w))

        # SessionStart hooks — for every backend with features.session_hook == true
        from ...services.installer import _install_session_hook
        _hooked_labels = []
        for _hook_backend in _registry.with_feature("session_hook"):
            if _hook_backend.name not in clis:
                continue
            try:
                _hook_eff = _apply_overrides(_hook_backend, folder_overrides, global_home_override or None)
                _install_session_hook(_hook_eff, scope, memory_backend=memory_backend,
                                      memory_path=memory_path or "", enabled_plugins=enabled_plugins)
                _hooked_labels.append(_hook_backend.label)
            except StateUnreadable:
                raise
            except Exception as e:
                print(f"Error: the {_hook_backend.label} session hook could not be installed ({e}).\n"
                      f"{_recovery}", file=sys.stderr)
                sys.exit(1)
        if _hooked_labels:
            print(_step_line("Hook", f"SessionStart ({', '.join(_hooked_labels)})", _label_w))


    # The new manifest, then cleanup of what the replaced install placed and this one does not,
    # then state.json: a failure while placing never reaches the cleanup.
    from ...services.install_state_builder import build_install_state
    from ...domain.state import MemoryConfig
    project_path = Path.cwd() if scope == "local" else None
    try:
        st = build_install_state(
            mode="copy" if copy_mode else "symlink",
            scope=scope,
            repo_root=config.PKG_DIR.parent,
            project_path=project_path,
            role_models=role_models,
            role_efforts=role_efforts,
            selected_clis=set(clis),
            profile_label=profile_label,
            folder_overrides=folder_overrides,
            global_home_override=global_home_override or None,
            selected_skills=selected_skills,
        )
        st.memory = MemoryConfig(backend=memory_backend, path=memory_path,
                                 prompt_recall=snapshot.memory.prompt_recall if snapshot else True)
    except StateUnreadable:
        raise
    except Exception as e:
        print(f"Error: the install was placed but its manifest could not be built ({e}).\n"
              f"{_recovery}", file=sys.stderr)
        sys.exit(1)
    with _fs.silent_ops():
        removed = commit_install(st, snapshot, scope, project_path, profile_label, _recovery)
    if removed:
        print(_step_line("Cleanup", f"{removed} stale files removed", _label_w))

    # Persist enabled-plugins selections (cost-report and any future toggle)
    toggled = False
    if enabled_plugins:
        try:
            from ...services.user_config import load_user_config as _load_user_config, save_user_config as _save_user_config
            _ucfg = _load_user_config()
            from ...registries.plugin_registry import default_plugin_registry
            _was_on = {p.name for p in default_plugin_registry().enabled(_ucfg)}
            toggled = any(bool(on) != (name in _was_on) for name, on in enabled_plugins.items())
            _ucfg.setdefault("enabled_plugins", {}).update(
                {name: bool(on) for name, on in enabled_plugins.items()}
            )
            _save_user_config(_ucfg)
        except Exception as e:
            print(f"{Color.YELLOW}Warning: failed to save plugin preferences: {e}{Color.NC}")

    # Memory and plugin toggles are global: a change reaches every other install too
    synced = True
    if snapshot is not None and (toggled or snapshot.memory != st.memory):
        try:
            with _fs.silent_ops(), _fs.quiet_output():
                _installer.sync_recorded_installs(st)
        except _installer.HookInstallError as e:
            synced = False
            print(f"{Color.YELLOW}Warning: {e}{Color.NC}")
        for line in _installer.stale_text_notice(st, (scope, project_path, profile_label)):
            print(line)

    # Create the brain folder and its index
    memory_label = _memory_line(memory_backend, memory_path)
    if memory_backend == "brain":
        from ...memory.install import init_brain
        try:
            init_brain(memory_path)
        except Exception as e:
            memory_label = f"(init failed: {e})"
    print(_step_line("Memory", memory_label, _label_w))

    _render_configuration(role_models, role_efforts)

    print(f"\n{Color.GREEN}Done.{Color.NC} Restart Claude Code / OpenCode to pick up changes.")
    return synced
