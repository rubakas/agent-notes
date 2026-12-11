"""The real CLI in subprocesses with a scratch HOME: install, switch memory on, reinstall, switch off."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_notes.constants import Hooks

REPO_ROOT = Path(__file__).resolve().parents[3]
BRAIN_COMMANDS = (Hooks.BRAIN_SESSION_START, Hooks.BRAIN_PROMPT, Hooks.BRAIN_SESSION_END)
BRAIN_DOCTOR_WORDS = ("brain hooks", "Missing brain folder", "Brain path", "Brain index")


class Sandbox:
    def __init__(self, home: Path):
        self.home = home
        self.env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / "xdg"),
                        XDG_CACHE_HOME=str(home / "cache"), XDG_DATA_HOME=str(home / "data"),
                        PYTHONPATH=str(REPO_ROOT))
        for name in ("CLAUDE_CONFIG_DIR", "AGENTS_HOME"):
            self.env.pop(name, None)

    def run(self, *args, stdin=""):
        return subprocess.run([sys.executable, "-m", "agent_notes", *args], input=stdin, text=True,
                              capture_output=True, env=self.env, cwd=self.home, timeout=300)

    @property
    def settings_text(self) -> str:
        path = self.home / ".claude" / "settings.json"
        return path.read_text() if path.exists() else ""

    @property
    def allow(self) -> list:
        return (json.loads(self.settings_text).get("permissions") or {}).get("allow") or []

    @property
    def memory(self) -> dict:
        return json.loads((self.home / "xdg" / "agent-notes" / "state.json").read_text())["memory"]

    def hook_count(self, command: str) -> int:
        """How many times settings.json holds the fail-open form of the bare *command*."""
        return self.settings_text.count(f'"{Hooks.fail_open(command)}"')


@pytest.fixture
def box(tmp_path):
    sandbox = Sandbox(tmp_path / "home")
    sandbox.home.mkdir()
    result = sandbox.run("install", "--yes")
    assert result.returncode == 0, result.stdout + result.stderr
    return sandbox


def test_brain_switch_on_survives_a_reinstall_and_switches_off(box):
    brain = box.home / "Obsidian Vault" / "Cortex"
    assert all(box.hook_count(c) == 0 for c in BRAIN_COMMANDS)

    result = box.run("config", "memory", stdin=f"3\n{brain}\ny\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (box.memory["backend"], box.memory["path"]) == ("brain", str(brain))
    assert [box.hook_count(c) for c in BRAIN_COMMANDS] == [1, 1, 1]
    assert Hooks.BRAIN_ALLOW in box.allow
    assert not [e for e in box.allow if e.startswith(("Write(", "Edit(")) and str(brain) in e]
    assert brain.is_dir()

    doctor = box.run("doctor")
    assert not [w for w in BRAIN_DOCTOR_WORDS if w in doctor.stdout + doctor.stderr], doctor.stdout
    for command in BRAIN_COMMANDS:
        hook = box.run(*command.split()[1:], stdin="{}")
        assert hook.returncode == 0, (command, hook.stderr)

    added = box.run("brain", "add", "Kept note", "--body-file", "-", stdin="needle survives the switch")
    assert added.returncode == 0, added.stderr

    again = box.run("install", "--yes")
    assert again.returncode == 0, again.stdout + again.stderr
    assert (box.memory["backend"], box.memory["path"]) == ("brain", str(brain))
    assert [box.hook_count(c) for c in BRAIN_COMMANDS] == [1, 1, 1]
    assert Hooks.BRAIN_ALLOW in box.allow

    off = box.run("config", "memory", stdin="1\ny\n")
    assert off.returncode == 0, off.stdout + off.stderr
    assert box.memory["backend"] == "local"
    assert [box.hook_count(c) for c in BRAIN_COMMANDS] == [0, 0, 0]
    assert Hooks.BRAIN_ALLOW not in box.allow
    assert brain.is_dir() and list(brain.rglob("*.md"))


def test_obsidian_switch_installs_and_removes_its_bridge_hooks(box):
    vault = box.home / "Vault"
    vault.mkdir()
    result = box.run("config", "memory", stdin=f"2\n1\n{vault}\ny\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert box.memory["backend"] == "obsidian"
    assert box.hook_count(Hooks.MEMORY_BRIDGE) == 1
    assert box.hook_count(Hooks.PRECOMPACT_MEMORY_BRIDGE) == 1

    assert box.run("install", "--yes").returncode == 0
    assert box.memory["backend"] == "obsidian"
    assert box.hook_count(Hooks.MEMORY_BRIDGE) == 1

    assert box.run("config", "memory", stdin="1\ny\n").returncode == 0
    assert box.hook_count(Hooks.MEMORY_BRIDGE) == 0
    assert box.hook_count(Hooks.PRECOMPACT_MEMORY_BRIDGE) == 0


def test_regenerate_puts_back_brain_hooks_that_were_removed(box):
    brain = box.home / "Obsidian Vault" / "Cortex"
    assert box.run("config", "memory", stdin=f"3\n{brain}\ny\n").returncode == 0
    path = box.home / ".claude" / "settings.json"
    data = json.loads(path.read_text())
    data["hooks"] = {}
    data["permissions"]["allow"] = [e for e in data["permissions"]["allow"] if e != Hooks.BRAIN_ALLOW]
    path.write_text(json.dumps(data))
    assert [box.hook_count(c) for c in BRAIN_COMMANDS] == [0, 0, 0]

    result = box.run("regenerate")
    assert result.returncode == 0, result.stdout + result.stderr
    assert [box.hook_count(c) for c in BRAIN_COMMANDS] == [1, 1, 1]
    assert Hooks.BRAIN_ALLOW in box.allow


def test_doctor_fix_puts_back_brain_hooks_that_were_removed(box):
    brain = box.home / "Obsidian Vault" / "Cortex"
    assert box.run("config", "memory", stdin=f"3\n{brain}\ny\n").returncode == 0
    path = box.home / ".claude" / "settings.json"
    data = json.loads(path.read_text())
    data["hooks"] = {}
    path.write_text(json.dumps(data))

    fixed = box.run("doctor", "--fix", stdin="y\n")
    assert [box.hook_count(c) for c in BRAIN_COMMANDS] == [1, 1, 1], fixed.stdout + fixed.stderr
