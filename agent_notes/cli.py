"""CLI entry point with argument parsing."""

import argparse
import sys

from .config import Color


DESCRIPTION = "AgentNotes is a hub for installing AI best-practices (agents, skills, rules) across AI CLIs."

# Pre-colored usage line: "agent-notes <command> [options]"
# - "agent-notes" magenta (violet)
# - "<command>"   cyan (matches the command-name color in the Commands section)
# - "[options]"   green (matches the flag color)
USAGE = (
    f"{Color.MAGENTA}agent-notes{Color.NC} "
    f"{Color.CYAN}<command>{Color.NC} "
    f"{Color.GREEN}[options]{Color.NC}"
)

# Per-command default-behavior hints shown inline next to the description.
# These describe what happens when the command is run with no flags.
COMMAND_DEFAULTS = {
    "install":   "default: review screen",
    "uninstall": "default: both scopes",
    "doctor":    "default: global scope, read-only",
}

# (command, explanation) pairs — rendered with color in _build_epilog()
EXAMPLES = [
    ("agent-notes install",                    "Review screen with the recommended setup"),
    ("agent-notes install --local",            "Install into current project (Claude + OpenCode, symlinks)"),
    ("agent-notes install --local --copy",     "Same, but copy files (allows local edits)"),
    ("agent-notes doctor --fix",               "Check and repair installation"),
    ("agent-notes list agents",                "List all configured agents"),
]


def _heading(label: str) -> str:
    """Section heading — no color (terminal default)."""
    return label


def _colorize_command(cmd: str) -> str:
    """Color a command line with the same scheme as the Usage: line.

    - "agent-notes" → magenta
    - tokens starting with "-" → green (flags, including their values when joined)
    - other tokens → cyan (subcommand names, positional values)
    """
    parts = cmd.split(" ")
    out = []
    for tok in parts:
        if tok == "agent-notes":
            out.append(f"{Color.MAGENTA}{tok}{Color.NC}")
        elif tok.startswith("-"):
            out.append(f"{Color.GREEN}{tok}{Color.NC}")
        else:
            out.append(f"{Color.CYAN}{tok}{Color.NC}")
    return " ".join(out)


def _build_epilog() -> str:
    """Render the Examples section with ANSI colors (auto-stripped on non-TTY)."""
    # Width is based on the visible (uncolored) length so columns align.
    width = max(len(cmd) for cmd, _ in EXAMPLES)
    lines = [_heading("Examples:")]
    for cmd, note in EXAMPLES:
        padding = " " * (width - len(cmd))
        colored = _colorize_command(cmd)
        lines.append(
            f"  {colored}{padding}  {Color.DIM}{note}{Color.NC}"
        )
    return "\n".join(lines)


def _collect_flags(sub_parser: argparse.ArgumentParser) -> list[tuple[str, str, str]]:
    """Extract (flag_string, help_text, default_repr) tuples from a subparser.

    - Skips -h/--help.
    - Joins short/long forms: `-y, --yes`.
    - Positionals become `<name>` or `[{choice1|choice2}]`.
    - default_repr is `(default: X)` for positionals with a non-None default, else "".
    """
    items: list[tuple[str, str, str]] = []
    for action in sub_parser._actions:
        if isinstance(action, argparse._HelpAction):
            continue

        default_repr = ""
        if action.default is not None and action.default is not False and not isinstance(action, argparse._StoreTrueAction):
            # Show default only if it is a real value (not False from store_true).
            default_repr = f"(default: {action.default})"

        if action.option_strings:
            flag = ", ".join(action.option_strings)
            # Show what value the flag accepts (choices or free-form metavar)
            if action.choices:
                flag = f"{flag} {{{','.join(map(str, action.choices))}}}"
            elif action.nargs != 0 and not isinstance(action, argparse._StoreTrueAction) \
                    and not isinstance(action, argparse._StoreFalseAction) \
                    and not isinstance(action, argparse._StoreConstAction):
                metavar = action.metavar or f"<{action.dest}>"
                flag = f"{flag} {metavar}"
            items.append((flag, action.help or "", default_repr))
        else:
            if action.choices:
                name = "{" + "|".join(map(str, action.choices)) + "}"
            else:
                name = f"<{action.dest}>"
            if action.nargs == "?":
                name = f"[{name}]"
            items.append((name, action.help or "", default_repr))
    return items


def _render_commands_section(subparsers_action: argparse._SubParsersAction) -> str:
    """Build the Commands section manually, with per-command flags inlined."""
    lines = [_heading("Commands:")]
    for name, sub in subparsers_action.choices.items():
        help_text = ""
        for action in subparsers_action._choices_actions:
            if action.dest == name:
                help_text = action.help or ""
                break
        default_hint = COMMAND_DEFAULTS.get(name, "")
        suffix = f" {Color.DIM}({default_hint}){Color.NC}" if default_hint else ""
        lines.append(
            f"  {Color.CYAN}{name:<11}{Color.NC} {help_text}{suffix}"
        )
        flags = _collect_flags(sub)
        # Compute per-command flag column width (min 20 for visual rhythm).
        flag_col = max([20, *(len(flag) for flag, _, _ in flags)])
        for flag, flag_help, default_repr in flags:
            default_tail = f" {Color.DIM}{default_repr}{Color.NC}" if default_repr else ""
            padding = " " * (flag_col - len(flag))
            lines.append(
                f"              {Color.GREEN}{flag}{Color.NC}{padding} "
                f"{Color.DIM}{flag_help}{Color.NC}{default_tail}"
            )
        lines.append("")
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


class _AgentNotesHelp(argparse.RawDescriptionHelpFormatter):
    """Help formatter: plain 'Usage:' prefix and colored global options."""

    def add_usage(self, usage, actions, groups, prefix=None):
        if prefix is None:
            prefix = "Usage: "
        return super().add_usage(usage, actions, groups, prefix)

    def _format_action_invocation(self, action):
        """Colorize -h/--help and -v/--version in green."""
        text = super()._format_action_invocation(action)
        if action.option_strings and any(
            opt in ("-h", "--help", "-v", "--version") for opt in action.option_strings
        ):
            text = f"{Color.GREEN}{text}{Color.NC}"
        return text


def _exit_one_on_error(parser: argparse.ArgumentParser) -> None:
    """The brain commands exit 0 or 1 only, so a usage error exits 1 instead of argparse's 2."""
    def error(message: str):
        parser.print_usage(sys.stderr)
        parser.exit(1, f"{parser.prog}: error: {message}\n")
    parser.error = error


class _AgentNotesParser(argparse.ArgumentParser):
    """Parser with custom help layout: description → usage → commands → options → examples."""

    def format_help(self) -> str:
        formatter = self._get_formatter()

        # 1. Description (blue)
        if self.description:
            formatter.add_text(f"{Color.BLUE}{self.description}{Color.NC}")

        # 2. Usage (plain "Usage:" prefix; usage line has its parts colored)
        formatter.add_usage(
            self.usage, self._actions, self._mutually_exclusive_groups,
            prefix="Usage: ",
        )

        # 3. Commands — hand-rolled to show per-command flags
        subparsers_action = next(
            (a for a in self._actions if isinstance(a, argparse._SubParsersAction)),
            None,
        )
        if subparsers_action is not None:
            formatter.add_text(_render_commands_section(subparsers_action))

        # 4. Options (global) — custom heading color
        optional_group = next(
            (g for g in self._action_groups
             if g.title in ("options", "optional arguments") and g._group_actions),
            None,
        )
        if optional_group is not None:
            formatter.start_section(_heading("Options"))
            formatter.add_text(optional_group.description)
            formatter.add_arguments(optional_group._group_actions)
            formatter.end_section()

        # 5. Examples
        formatter.add_text(_build_epilog())

        return formatter.format_help()


def main():
    from .services.state_store import StateUnreadable
    try:
        _main()
    except StateUnreadable as e:
        print(f"Error: {e}. Fix it or move it aside, then rerun.", file=sys.stderr)
        # Claude Code reads exit 2 from a hook as "block": a hook, or the cost report it runs, never does that
        command = next((arg for arg in sys.argv[1:] if not arg.startswith("-")), "")
        if command not in ("hook", "cost-report"):
            sys.exit(2)


def _main():
    parser = _AgentNotesParser(
        prog="agent-notes",
        description=DESCRIPTION,
        usage=USAGE,
        formatter_class=_AgentNotesHelp,
    )
    parser.add_argument("-v", "--version", action="store_true", help="Show version")

    subparsers = parser.add_subparsers(
        dest="command",
        title="Commands",
        metavar="",
        parser_class=argparse.ArgumentParser,  # subparsers use default formatting
    )
    
    # install
    p_install = subparsers.add_parser("install", help="Build and install components")
    p_install.add_argument("--local", action="store_true", help="Install to current project")
    p_install.add_argument("--copy", action="store_true", help="Copy instead of symlink (with --local)")
    p_install.add_argument("--reconfigure", action="store_true",
        help="Accepted for compatibility: installing over an existing install always replaces it")
    p_install.add_argument("--yes", "-y", action="store_true",
        help="Replace an existing install without asking (required without a terminal)")
    p_install.add_argument("--profile", metavar="LABEL",
        help="Profile label for multi-subscription setups (e.g. work, personal)")
    p_install.add_argument("--folder", metavar="DIR",
        help="Local folder name override (e.g. .claude-work)")
    p_install.add_argument("--global-home", metavar="DIR", dest="global_home",
        help="Global home directory override (e.g. ~/.claude-work)")
    
    # build
    subparsers.add_parser("build", help="Build agent configuration files from source")
    
    # uninstall
    p_uninstall = subparsers.add_parser("uninstall", help="Remove installed components")
    p_uninstall.add_argument("--local", action="store_true", help="Remove from current project only")
    p_uninstall.add_argument("--global", action="store_true", dest="global_", help="Remove from global scope only")
    profile_group = p_uninstall.add_mutually_exclusive_group()
    profile_group.add_argument("--profile", metavar="LABEL",
        help="Profile label to uninstall (e.g. work)")
    profile_group.add_argument("--all-profiles", action="store_true",
        help="Uninstall all profiles for the target scope")
    
    # doctor
    p_doctor = subparsers.add_parser("doctor", help="Check installation health")
    p_doctor.add_argument("--local", action="store_true", help="Check local installation")
    p_doctor.add_argument("--fix", action="store_true", help="Fix found issues")
    
    # info
    subparsers.add_parser("info", help="Show status and component counts")
    
    # list
    p_list = subparsers.add_parser("list", help="List installed components")
    p_list.add_argument("filter", nargs="?", default="all",
        choices=["agents", "skills", "rules", "clis", "models", "roles", "all"],
        help="Which components to list")
    
    # validate
    subparsers.add_parser("validate", help="Lint source configuration files")
    
    # set
    p_set = subparsers.add_parser("set", help="Configure installation")
    p_set_subparsers = p_set.add_subparsers(dest="entity", help="What to configure")
    p_set_role = p_set_subparsers.add_parser("role", help="Set role→model assignment")
    p_set_role.add_argument("role_name", help="Role name")
    p_set_role.add_argument("model_id", help="Model ID")
    p_set_role.add_argument("--cli", help="Target CLI (auto-detect if omitted)")
    p_set_role.add_argument("--scope", choices=["global", "local"], help="Install scope")
    p_set_role.add_argument("--local", action="store_true", help="Use local scope")
    
    # regenerate 
    p_regen = subparsers.add_parser("regenerate", help="Rebuild files from state")
    p_regen.add_argument("--scope", choices=["global", "local"], help="Install scope")
    p_regen.add_argument("--cli", help="Regenerate specific CLI only")
    p_regen.add_argument("--local", action="store_true", help="Use local scope")
    p_regen.add_argument("--profile", metavar="LABEL", help="Profile label")
    
    # memory
    p_memory = subparsers.add_parser("memory", help="Manage agent memory")
    p_memory.add_argument("action", nargs="?", default="list",
        choices=["init", "list", "vault", "index", "add", "size", "show", "reset", "export", "import"],
        help="Memory action")
    p_memory.add_argument("name", nargs="?", help="Agent name / note title (for show/reset/add)")
    p_memory.add_argument("extra", nargs="*", help="Additional args (for add: body [type] [agent] [project])")
    p_memory.add_argument("--description", default="", help="One-liner description for index display")
    p_memory.add_argument("--body-file", metavar="PATH", default=None,
        help="add: read the note body from PATH; '-' reads stdin")

    # brain
    p_brain = subparsers.add_parser("brain", help="Single-brain memory (preview)")
    p_brain_sub = p_brain.add_subparsers(dest="action", metavar="{add,search,recall,reindex,status}", required=True)
    p_brain_add = p_brain_sub.add_parser("add", help="Save a note to the brain")
    p_brain_add.add_argument("title", help="Note title")
    p_brain_add.add_argument("--type", default="context",
        choices=["pattern", "decision", "mistake", "context", "feedback", "session"])
    p_brain_add.add_argument("--scope", default="project", choices=["project", "global", "private"])
    p_brain_add.add_argument("--source", default="agent", choices=["user", "agent", "external"])
    p_brain_add.add_argument("--project", default="", help="Project slug (default: from the current directory)")
    p_brain_add.add_argument("--session", default="", help="Session id (required for type session)")
    p_brain_add.add_argument("--description", default="", help="One-line summary placed above the body")
    p_brain_add.add_argument("--body-file", metavar="PATH", default=None,
        help="Read the note body from PATH; '-' reads stdin")
    p_brain_search = p_brain_sub.add_parser("search", help="Search the brain")
    p_brain_search.add_argument("query", help="Search text")
    p_brain_search.add_argument("--limit", type=int, default=None, help="Hits to show (default 10, max 20)")
    p_brain_search.add_argument("--all-projects", action="store_true", help="Search every project")
    p_brain_search.add_argument("--scope", choices=["project", "global", "private"], default=None)
    p_brain_search.add_argument("--json", action="store_true", help="Print hits as JSON")
    p_brain_recall = p_brain_sub.add_parser("recall", help="Show the newest notes for this project")
    p_brain_recall.add_argument("--limit", type=int, default=None, help="Notes to show (default 10, max 20)")
    p_brain_recall.add_argument("--json", action="store_true", help="Print notes as JSON")
    p_brain_reindex = p_brain_sub.add_parser("reindex", help="Rebuild the search index from the note files")
    p_brain_status = p_brain_sub.add_parser("status", help="Show brain and index health")
    for parser_ in (p_brain, p_brain_add, p_brain_search, p_brain_recall, p_brain_reindex, p_brain_status):
        _exit_one_on_error(parser_)

    # hook
    p_hook = subparsers.add_parser("hook", help="Claude Code hook integrations")
    # No `choices`: argparse would exit 2 on an unknown name, and a hook that exits 2 blocks the
    # user's prompt. An unknown name is reported by the handler and exits 0.
    p_hook.add_argument("subaction", help="Hook to run: memory-bridge, precompact-memory-bridge, "
        "session-discover, guard-credentials, brain-session-start, brain-prompt, brain-session-end")

    # cost-report
    p_cost_report = subparsers.add_parser("cost-report", help="Report token usage and cost for the current AI session")
    p_cost_report.add_argument("--since", help="Only include messages at or after this UTC datetime (ISO 8601)")
    p_cost_report.add_argument("--session", help="Session ID to report on (Claude Code only)")

    # models
    p_models = subparsers.add_parser("models", help="Manage the model catalog")
    p_models_sub = p_models.add_subparsers(dest="subaction", metavar="")
    p_refresh = p_models_sub.add_parser("refresh", help="Fetch latest models from vendor docs and update cache")
    p_refresh.add_argument("--dry-run", action="store_true", dest="dry_run",
        help="Print diff but do not write cache")
    p_models_sub.add_parser("freeze", help="Promote cache to seed.json for committing")

    # plugins
    p_plugins = subparsers.add_parser("plugins", help="Manage agent-notes plugins")
    p_plugins_sub = p_plugins.add_subparsers(dest="subaction", metavar="{list,enable,disable,info}")
    p_plugins_sub.add_parser("list", help="List available plugins and their status")
    p_plugins_enable = p_plugins_sub.add_parser("enable", help="Enable a plugin")
    p_plugins_enable.add_argument("name", help="Plugin name")
    p_plugins_disable = p_plugins_sub.add_parser("disable", help="Disable a plugin")
    p_plugins_disable.add_argument("name", help="Plugin name")
    p_plugins_info = p_plugins_sub.add_parser("info", help="Show details for a plugin")
    p_plugins_info.add_argument("name", help="Plugin name")

    # config
    p_config = subparsers.add_parser("config", help="Reconfigure role/agent/model/memory/skill assignments after install")
    p_config.add_argument("action", nargs="?", default="wizard",
        choices=["wizard", "show", "role-model", "role-agent", "role-effort", "provider", "providers", "memory", "cost-report"],
        help="Config action (default: the review screen)")
    p_config.add_argument("extra", nargs="*",
        help="Additional positional args (role, model, agent). For role-model the model may be "
             "a list index; omit it to print the numbered list")
    p_config.add_argument("--cli", help="Target CLI (claude / opencode / both)")
    
    args = parser.parse_args()
    
    if args.version:
        from .config import get_version
        print(f"agent-notes {get_version()}")
        return
    
    if not args.command:
        parser.print_help()
        return
    
    # Route to modules
    if args.command == "build":
        from .commands.build import build
        from .services.state_store import StateUnreadable
        try:
            build()
        except StateUnreadable:
            raise
        except Exception as e:
            print(f"{Color.RED}Build failed: {e}{Color.NC}")
            sys.exit(1)
    elif args.command == "install":
        if args.local or args.copy or args.profile or args.folder or args.global_home:
            from .commands.install import install
            install(
                local=args.local, copy=args.copy, reconfigure=args.reconfigure,
                profile_label=args.profile or "",
                folder=args.folder or "",
                global_home=args.global_home or "",
                assume_yes=args.yes,
            )
        else:
            from .commands.wizard import interactive_install
            interactive_install(assume_yes=args.yes)
    elif args.command == "uninstall":
        all_profiles = getattr(args, 'all_profiles', False)
        profile_label = getattr(args, 'profile', '') or ""
        from .commands.install import uninstall
        uninstall(local=args.local, global_=args.global_,
                  profile_label=profile_label,
                  all_profiles=all_profiles)
    elif args.command == "doctor":
        from .commands.doctor import doctor
        doctor(local=args.local, fix=args.fix)
    elif args.command == "info":
        from .commands.info import show_info
        show_info()
    elif args.command == "list":
        from .commands.list import list_components
        list_components(args.filter)
    elif args.command == "validate":
        from .commands.validate import validate
        validate()
    elif args.command == "set":
        if args.entity == "role":
            from .commands.set_role import set_role
            set_role(args.role_name, args.model_id, cli=args.cli, scope=args.scope, local=args.local)
    elif args.command == "regenerate":
        from .commands.regenerate import regenerate
        regenerate(scope=args.scope, cli=args.cli, local=args.local,
                   profile_label=getattr(args, 'profile', '') or "")
    elif args.command == "memory":
        from .commands.memory import memory
        memory(args.action, args.name, getattr(args, "extra", None),
               description=getattr(args, "description", ""),
               body_file=getattr(args, "body_file", None))
    elif args.command == "brain":
        from .commands.brain import brain
        sys.exit(brain(args))
    elif args.command == "models":
        subaction = getattr(args, "subaction", None)
        if subaction == "refresh":
            from .commands.models import refresh
            refresh(dry_run=getattr(args, "dry_run", False))
        elif subaction == "freeze":
            from .commands.models import freeze
            freeze()
        else:
            parser.parse_args(["models", "--help"])
    elif args.command == "plugins":
        subaction = getattr(args, "subaction", None)
        if subaction == "list":
            from .commands.plugins import list_plugins
            list_plugins()
        elif subaction == "enable":
            from .commands.plugins import enable_plugin
            enable_plugin(args.name)
        elif subaction == "disable":
            from .commands.plugins import disable_plugin
            disable_plugin(args.name)
        elif subaction == "info":
            from .commands.plugins import info_plugin
            info_plugin(args.name)
        else:
            parser.parse_args(["plugins", "--help"])
    elif args.command == "config":
        from .commands.config import config
        config(action=args.action, args=getattr(args, "extra", None) or [], cli_filter=args.cli)
    elif args.command == "hook":
        from .commands.hook import hook
        hook(args.subaction)
    elif args.command == "cost-report":
        from .cost.cost_report import main as _cost_report_main, _parse_since
        since = _parse_since(args.since) if args.since else None
        session_id = args.session or None
        sys.exit(_cost_report_main(since=since, session_id=session_id))

if __name__ == "__main__":
    main()