import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from agent_notes.constants import Hooks
from agent_notes.memory.memory_backend import get_backend
from agent_notes.registries.cli_registry import load_registry
from agent_notes.services import installer, settings_writer

BRAIN_COMMANDS = [value for name, value in vars(Hooks).items()
                  if name in ("BRAIN_SESSION_START", "BRAIN_PROMPT", "BRAIN_SESSION_END")]


def run(brain_env, *args, stdin="{}"):
    return subprocess.run([sys.executable, "-m", "agent_notes", *args], input=stdin,
                          capture_output=True, text=True, env=brain_env.env, cwd=brain_env.repo)


@pytest.mark.parametrize("command", BRAIN_COMMANDS)
def test_every_installed_brain_hook_command_is_a_known_hook(brain_env, command):
    words = shlex.split(command)
    assert words[:2] == ["agent-notes", "hook"]
    result = run(brain_env, *words[1:])
    assert result.returncode == 0
    assert "unknown hook" not in result.stderr and "invalid choice" not in result.stderr


def test_an_unknown_hook_name_exits_zero_with_a_message_on_stderr(brain_env):
    result = run(brain_env, "hook", "brain-sesion-start")
    assert result.returncode == 0
    assert result.stdout == ""
    assert "unknown hook" in result.stderr


def test_a_brain_folder_with_a_space_works_from_install_to_search(brain_env):
    spaced = brain_env.root.parent / "Obsidian Vault" / "Cortex"
    state = Path(os.environ["XDG_CONFIG_HOME"]) / "agent-notes" / "state.json"
    state.write_text(json.dumps({"memory": {"backend": "brain", "path": str(spaced)}}))
    backend = load_registry().get("claude")
    settings = installer._session_hook_paths(backend, "global")[0]
    get_backend("brain").init(spaced)
    installer._install_session_hook(backend, "global", memory_backend="brain", memory_path=str(spaced))
    assert settings_writer.has_allow_entry(settings, f"Read({spaced}/**)")
    assert settings_writer.has_hook(settings, "SessionStart", Hooks.fail_open(Hooks.BRAIN_SESSION_START))

    added = run(brain_env, "brain", "add", "Spaced note", "--body-file", "-", stdin="needle lives in a spaced folder")
    assert added.returncode == 0, added.stderr
    assert list((spaced / brain_env.slug).glob("*.md"))
    found = run(brain_env, "brain", "search", "needle")
    assert "Spaced note" in found.stdout
    start = run(brain_env, "hook", "brain-session-start", stdin=json.dumps({"cwd": str(brain_env.repo)}))
    assert "Spaced note" in start.stdout
