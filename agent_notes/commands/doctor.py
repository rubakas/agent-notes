"""Health check for agent-notes installation."""

from pathlib import Path

from ..registries.skill_registry import load_skill_registry

# Re-export for backward compatibility. New code should import from agent_notes.domain.
from ..domain.diagnostics import Issue, FixAction  # noqa: F401

# Re-export config constants that tests mock  
from ..config import (
    ROOT, DIST_CLAUDE_DIR, DIST_OPENCODE_DIR, DIST_GITHUB_DIR, DIST_RULES_DIR,
    DIST_SKILLS_DIR,
    CLAUDE_HOME, OPENCODE_HOME, GITHUB_HOME, AGENTS_HOME,
    Color, info, issue, ok, warn, fail
)

# Re-export all diagnostic functions from services
from ..services.diagnostics import (
    check_stale_files,
    check_broken_symlinks,
    check_shadowed_files,
    check_missing_files,
    check_content_drift,
    check_build_freshness,
    count_stale,
    print_summary,
    print_issues,
    do_fix,
    _check_role_models,
    _count_agents,
    _count_skills,
    _count_rules,
    _check_config,
    _cli_base_dir,
    _print_status
)

# Canonical group vocabulary for skill frontmatter.
# "process" and "domain" come from the base skills in data/skills/.
# "rails", "docker", and "kamal" come from the sub-skills that are generated
# during the release/packaging step and land in data/skills/ of the built
# package (e.g. rails-models → group: rails, rails-kamal → group: kamal,
# docker-compose → group: docker).  There is no single source-of-truth
# constant elsewhere in the codebase, so the full vocabulary is listed here.
_VALID_GROUPS = {"process", "domain", "rails", "docker", "kamal"}


def check_skill_frontmatter(scope: str, issues: list, fix_actions: list, profile_label: str = "") -> None:
    """Warn (non-fatal) about skill frontmatter violations.

    Checks every skill for:
    - non-empty name and description
    - group, if present, is in {"process", "domain"}

    Violations are printed as advisories and do NOT affect issues/fix_actions or exit code.
    """
    registry = load_skill_registry()
    for skill in registry.all():
        if not skill.name:
            print(f"  [skill-frontmatter] {skill.path.name}: 'name' is empty")
        if not skill.description:
            print(f"  [skill-frontmatter] {skill.path.name}: 'description' is empty")
        if skill.group and skill.group not in _VALID_GROUPS:
            print(f"  [skill-frontmatter] {skill.name}: 'group' value '{skill.group}' is not in {sorted(_VALID_GROUPS)}")


def _check_wip_components() -> None:
    """Print any work-in-progress components and whether they are force-enabled."""
    from ..registries.cli_registry import load_registry
    from ..registries.plugin_registry import default_plugin_registry
    from ..registries.skill_registry import default_skill_registry
    from ..registries.agent_registry import default_agent_registry
    from ..services.stability import enabled_wip, STABILITY_WIP

    override = enabled_wip()
    wip = []
    for kind, items in (
        ("backend", load_registry().all()),
        ("plugin", default_plugin_registry().all()),
        ("skill", default_skill_registry().all()),
        ("agent", default_agent_registry().all()),
    ):
        for item in items:
            if getattr(item, "stability", "stable") == STABILITY_WIP:
                state = "ENABLED" if item.name in override else "hidden"
                wip.append(f"  - {kind} {item.name}: {state}")

    if not wip:
        return
    print("\nWork-in-progress components:")
    print("\n".join(wip))
    if override:
        print(f"  (AGENT_NOTES_ENABLE_WIP={','.join(sorted(override))})")


def _check_session_hook(scope: str, issues: list, fix_actions: list | None = None) -> None:
    """Check that the Claude Code SessionStart hook is registered in every install's settings.json."""
    from ..services.settings_writer import has_hook
    from ..services.installer import _session_hook_paths, _legacy_hook_command
    from ..domain.diagnostics import Issue, FixAction

    try:
        from ..registries.cli_registry import load_registry
        registry = load_registry()
        claude_backend = registry.get("claude")
    except KeyError:
        return

    from ..services.install_plan import with_recorded_overrides
    from ..services.state_store import load_state
    state = load_state()

    backends_to_check = []
    for _label, scope_state in _installs_here(state, scope):
        bs = scope_state.clis.get("claude")
        if bs:
            backends_to_check.append(with_recorded_overrides(claude_backend, bs))
    backends_to_check = backends_to_check or [claude_backend]

    for backend in backends_to_check:
        settings_path, _context_file, hook_command = _session_hook_paths(backend, scope)
        if settings_path.exists():
            legacy = _legacy_hook_command(backend, scope)
            if legacy and has_hook(settings_path, "SessionStart", legacy):
                issues.append(Issue(
                    "outdated_hook",
                    str(settings_path),
                    "SessionStart hook prints the context file even when it is a link — "
                    "run: agent-notes doctor --local --fix",
                ))
                if fix_actions is not None:
                    fix_actions.append(FixAction("_TRIGGER_INSTALL", str(settings_path), "rewrite the SessionStart hook"))
            elif not has_hook(settings_path, "SessionStart", hook_command):
                issues.append(Issue(
                    "missing_hook",
                    str(settings_path),
                    "SessionStart hook not found — run: agent-notes install to re-add the hook",
                ))
        if state and state.memory.backend == "brain":
            _check_brain(state, settings_path, issues, fix_actions if fix_actions is not None else [])


def _check_brain(state, settings_path, issues: list, fix_actions: list) -> None:
    """Brain backend only: its hooks, its permissions, its folder, and the health of its index."""
    from ..brain.settings import BrainPathError, configured_brain_path
    from ..constants import Hooks
    from ..memory.install import brain_write_patterns, stale_brain_read_entries
    from ..services.settings_writer import has_allow_entry, has_hook, hook_timeout

    wanted = (("SessionStart", Hooks.fail_open(Hooks.BRAIN_SESSION_START), Hooks.BRAIN_FAST_TIMEOUT),
              ("UserPromptSubmit", Hooks.fail_open(Hooks.BRAIN_PROMPT), Hooks.BRAIN_FAST_TIMEOUT),
              ("SessionEnd", Hooks.fail_open(Hooks.BRAIN_SESSION_END), Hooks.BRAIN_SESSION_END_TIMEOUT))
    reinstall = FixAction("_TRIGGER_INSTALL", str(settings_path), "re-add the brain hooks and permissions")
    if settings_path.exists():
        missing = [event for event, command, _ in wanted if not has_hook(settings_path, event, command)]
        if missing:
            issues.append(Issue(
                "missing_hook", str(settings_path),
                f"brain hooks not found or not fail-open ({', '.join(missing)}) — run: agent-notes install to re-add",
            ))
            fix_actions.append(reinstall)
        else:
            wrong = [event for event, command, seconds in wanted
                     if hook_timeout(settings_path, event, command) != seconds]
            if wrong:
                issues.append(Issue(
                    "missing_hook", str(settings_path),
                    f"brain hooks have the wrong timeout ({', '.join(wrong)}) — run: agent-notes install",
                ))
                fix_actions.append(reinstall)
        stale = [p for p in brain_write_patterns(settings_path, state.memory.path)
                 if has_allow_entry(settings_path, p)]
        if stale:
            issues.append(Issue(
                "missing_hook", str(settings_path),
                f"permissions the brain no longer uses are still allowed ({', '.join(stale)}) — "
                "run: agent-notes install to remove them",
            ))
            fix_actions.append(reinstall)
        legacy_read = stale_brain_read_entries(settings_path, state.memory.path)
        if legacy_read:
            issues.append(Issue(
                "missing_hook", str(settings_path),
                "the brain Read permission uses a path form Claude Code does not read as absolute "
                f"({', '.join(legacy_read)}) — run: agent-notes install to rewrite it",
            ))
            fix_actions.append(reinstall)

    try:
        root = configured_brain_path(state.memory.path)
    except BrainPathError as exc:
        issues.append(Issue("brain_path", state.memory.path or "state.json", str(exc)))
        return
    if not root.is_dir():
        issues.append(Issue("missing_brain", str(root),
                            "brain folder not found — run: agent-notes config memory to recreate it"))
        return
    problem = _brain_index_problem(root)
    if problem:
        issues.append(Issue("brain_index", str(root), problem))


def _brain_index_problem(root) -> str:
    from ..brain import index

    if not index.fts5_available():
        return "SQLite FTS5 is not available in this Python — the brain cannot search"
    try:
        conn = index.connect(root=root)
    except index.IndexMissing:
        return "brain index missing — run: agent-notes brain reindex"
    except (index.IndexBusy, index.IndexUnreadable):
        return "brain index unreadable — run: agent-notes brain reindex"
    try:
        rows, _ = index.counts(conn)
    finally:
        conn.close()
    files = len(index.scan(root)[0])
    if rows != files:
        return f"brain index differs from the files ({rows} rows, {files} files) — run: agent-notes brain reindex"
    return ""


def check_version_drift(scope: str, issues: list, fix_actions: list, profile_label: str = "") -> None:
    """Check if the installed package version matches the current running version."""
    from ..services.state_store import load_current_state, get_scope
    from ..config import get_version
    from ..domain.diagnostics import Issue, FixAction
    from pathlib import Path

    state = load_current_state()
    if state is None:
        return

    project_path = Path.cwd() if scope == "local" else None
    scope_state = get_scope(state, scope, project_path, profile_label=profile_label)
    if scope_state is None:
        return

    installed_version = scope_state.installed_version
    if not installed_version:
        return

    current_version = get_version()
    if installed_version != current_version:
        issues.append(Issue(
            "version_drift",
            "state.json",
            f"Installed with v{installed_version} but running v{current_version}. "
            "Run `agent-notes doctor --fix` or `agent-notes install` to update.",
        ))
        fix_actions.append(FixAction("_TRIGGER_INSTALL", "state.json", "reinstall to update"))


def diagnose(scope: str, fix: bool = False) -> bool:
    """Run all diagnostic checks and optionally apply fixes."""
    from ..services.state_store import load_current_state as _snapshot
    _snapshot()  # an unreadable state.json stops the run before any check or fix
    print_summary(scope)

    issues = []
    fix_actions = []

    from ..services.state_store import load_current_state

    # Every recorded install of this scope; the default paths when none is recorded
    labels = [label for label, _ in _installs_here(load_current_state(), scope)] or [""]
    for label in labels:
        check_stale_files(scope, issues, fix_actions, profile_label=label)
        check_broken_symlinks(scope, issues, fix_actions, profile_label=label)
        check_shadowed_files(scope, issues, fix_actions, profile_label=label)
        check_missing_files(scope, issues, fix_actions, profile_label=label)
        check_content_drift(scope, issues, fix_actions, profile_label=label)

    # Build freshness check (scope-independent)
    check_build_freshness(issues, fix_actions)

    # Version drift check
    for label in labels:
        check_version_drift(scope, issues, fix_actions, profile_label=label)

    # SessionStart hook check (Claude Code only)
    _check_session_hook(scope, issues, fix_actions)

    # Installs share the mirror, state.json and the brain: report each finding once
    issues = list({(i.type, i.file, i.message): i for i in issues}.values())
    fix_actions = list({(a.action, a.file, a.details): a for a in fix_actions}.values())

    # Skill frontmatter advisory check (warn-only, non-fatal)
    check_skill_frontmatter(scope, issues, fix_actions)

    # Print role→model assignments
    state = load_current_state()
    if state is not None:
        _check_role_models(state)

    # Print any work-in-progress components (advisory, non-fatal)
    _check_wip_components()

    # Print issues and optionally fix
    if print_issues(issues):
        return True  # No issues
    
    if fix:
        result = do_fix(issues, fix_actions, scope=scope)
        # Services layer flagged that the install needs re-placing — regenerate it here
        # (commands layer, avoiding a services→commands dependency). Not `install`: that
        # would reset the install's pins and always targets the global scope.
        if result and any(a.action == "_TRIGGER_INSTALL" for a in fix_actions):
            result = _regenerate_installs(scope)
        return result
    else:
        return False  # Issues found but not fixed

def _installs_here(state, scope: str) -> list:
    """(profile_label, ScopeState) of the recorded installs doctor looks at: every global one,
    or every one of this project. The default profile comes last, so that when they are
    regenerated in this order the shared dist/ ends up rendered for it."""
    from ..services.state_store import iter_installs

    if state is None:
        return []
    project = Path.cwd().resolve()
    found = [(label, scope_state) for o_scope, o_path, label, scope_state in iter_installs(state)
             if o_scope == scope and (o_path is None or o_path.resolve() == project)]
    return sorted(found, key=lambda entry: not entry[0])


def _regenerate_installs(scope: str) -> bool:
    """Regenerate the install(s) doctor just checked. False when any of them could not be."""
    from ..services.state_store import load_current_state
    from .regenerate import regenerate, regenerate_instruction

    project = Path.cwd().resolve()
    labels = [label for label, _ in _installs_here(load_current_state(), scope)]
    if not labels:
        print("Nothing to regenerate: no install found. Run `agent-notes install` first.")
        return False
    done = True
    for label in labels:
        try:
            regenerate(scope=scope, profile_label=label)
        except SystemExit as e:
            print(f"Regenerate failed ({e.code}); run {regenerate_instruction(scope, project, label)}")
            done = False
    return done


# Alias for backward compatibility with CLI
def doctor(local: bool = False, fix: bool = False):
    """Main doctor function called by CLI."""
    scope = "local" if local else "global"
    return diagnose(scope, fix)