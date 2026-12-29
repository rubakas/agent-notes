"""A local reinstall that leaves a folder behind takes our hooks with it, whatever form the
SessionStart command was written in."""
import json

import pytest

from agent_notes.commands.install import install

USER_HOOK = {"matcher": "", "hooks": [{"type": "command", "command": "echo mine"}]}


def _commands(settings):
    if not settings.exists():
        return []
    hooks = json.loads(settings.read_text()).get("hooks", {})
    return [handler["command"] for entries in hooks.values() for entry in entries
            for handler in entry["hooks"]]


def _prepare(settings, form, project):
    """Add a user's hook, and respell ours the way an older install may have written it."""
    data = json.loads(settings.read_text())
    ours = [handler for entry in data["hooks"]["SessionStart"] for handler in entry["hooks"]
            if "agent-notes-context" in handler["command"]]
    assert len(ours) == 1
    relative = f"{settings.parent.name}/agent-notes-context.md"
    absolute = str(project.resolve() / relative)
    if form == "legacy":
        ours[0]["command"] = f"cat {relative} 2>/dev/null || true"
    elif form == "absolute":
        ours[0]["command"] = ours[0]["command"].replace(relative, absolute)
    elif form == "absolute legacy":
        ours[0]["command"] = f"cat {absolute} 2>/dev/null || true"
    data["hooks"]["SessionStart"].append(USER_HOOK)
    settings.write_text(json.dumps(data))


@pytest.mark.parametrize("form", ["current", "legacy", "absolute", "absolute legacy"])
def test_a_folder_move_leaves_only_the_users_hook(world, form):
    world.wizard(scope="local")
    settings = world.project / ".claude" / "settings.json"
    _prepare(settings, form, world.project)

    install(local=True, folder=".claude-x", assume_yes=True)

    assert _commands(settings) == ["echo mine"]
    assert any("agent-notes-context" in c
               for c in _commands(world.project / ".claude-x" / "settings.json"))


@pytest.mark.parametrize("form", ["current", "legacy", "absolute"])
def test_a_dropped_cli_leaves_only_the_users_hook(world, form):
    world.wizard(scope="local", clis=("claude", "codex"))
    settings = world.project / ".claude" / "settings.json"
    _prepare(settings, form, world.project)

    world.wizard(scope="local", clis=("codex",))

    assert _commands(settings) == ["echo mine"]
