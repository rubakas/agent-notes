"""The real CLI in subprocesses with a scratch HOME: install, switch memory on, reinstall, switch off."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_notes.constants import Hooks

BRAIN_COMMANDS = (Hooks.BRAIN_SESSION_START, Hooks.BRAIN_PROMPT, Hooks.BRAIN_SESSION_END)
BRAIN_DOCTOR_WORDS = ("brain hooks", "Missing brain folder", "Brain path", "Brain index")


class Sandbox:
    def __init__(self, home: Path, package_root: Path):
        self.home = home
        self.env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / "xdg"),
                        XDG_CACHE_HOME=str(home / "cache"), XDG_DATA_HOME=str(home / "data"),
                        PYTHONPATH=str(package_root))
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
def box(tmp_path, package_copy_root):
    sandbox = Sandbox(tmp_path / "home", package_copy_root)
    sandbox.home.mkdir()
    result = sandbox.run("install", "--yes")
    assert result.returncode == 0, result.stdout + result.stderr
    return sandbox


def test_brain_switch_on_survives_a_reinstall_and_switches_off(box):
    brain = box.home / "Obsidian Vault" / "Cortex"
    assert all(box.hook_count(c) == 0 for c in BRAIN_COMMANDS)

    result = box.run("config", "memory", stdin=f"2\n{brain}\ny\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (box.memory["backend"], box.memory["path"]) == ("brain", str(brain))
    assert [box.hook_count(c) for c in BRAIN_COMMANDS] == [1, 1, 1]
    assert Hooks.BRAIN_ALLOW in box.allow
    assert not [e for e in box.allow if e.startswith(("Write(", "Edit(")) and str(brain) in e]
    assert json.loads(box.settings_text)["autoMemoryEnabled"] is False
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
    assert box.memory["backend"] == "builtin"
    assert [box.hook_count(c) for c in BRAIN_COMMANDS] == [0, 0, 0]
    assert Hooks.BRAIN_ALLOW not in box.allow
    assert not [e for e in box.allow if str(brain) in e]
    assert "autoMemoryEnabled" not in json.loads(box.settings_text)
    assert brain.is_dir() and list(brain.rglob("*.md"))

    back = box.run("config", "memory", stdin="2\n\ny\n")
    assert back.returncode == 0, back.stdout + back.stderr
    assert (box.memory["backend"], box.memory["path"]) == ("brain", str(brain))
    assert [box.hook_count(c) for c in BRAIN_COMMANDS] == [1, 1, 1]
    assert f"Read({brain}/**)" in box.allow


def test_an_obsidian_install_loads_as_builtin_and_the_next_install_strips_what_it_left(box):
    vault = box.home / "Obsidian" / "agent-notes" / "projects"
    (vault / "proj").mkdir(parents=True)
    note = vault / "proj" / "note.md"
    note.write_text("kept")
    state_path = box.home / "xdg" / "agent-notes" / "state.json"
    state = json.loads(state_path.read_text())
    state["memory"] = {"backend": "obsidian", "path": str(vault), "strategy": "per-project"}
    state_path.write_text(json.dumps(state))
    settings_path = box.home / ".claude" / "settings.json"
    settings = json.loads(box.settings_text)
    settings["hooks"] = {event: [{"matcher": "", "hooks": [{"type": "command", "command": command}]}]
                         for event, command in (("SessionStart", Hooks.fail_open(Hooks.MEMORY_BRIDGE)),
                                                ("PreCompact", Hooks.PRECOMPACT_MEMORY_BRIDGE))}
    own = [f"{tool}({vault}/**)" for tool in ("Read", "Write", "Edit")] + [f"Read({vault}/proj/**)"]
    keep = [f"Read({vault}/proj/deep/more/**)", "Bash(my-tool)"]
    settings["permissions"] = {"allow": ["Bash(agent-notes memory *)", f"Bash({Hooks.MEMORY_BRIDGE})", *own, *keep]}
    settings_path.write_text(json.dumps(settings))

    result = box.run("install", "--yes")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (box.memory["backend"], box.memory["path"]) == ("builtin", "")
    assert "strategy" not in box.memory
    assert box.hook_count(Hooks.MEMORY_BRIDGE) == 0 and "precompact-memory-bridge" not in box.settings_text
    assert not [e for e in box.allow if e in own or "memory" in e]
    assert all(entry in box.allow for entry in keep)
    assert note.read_text() == "kept"


def test_an_old_vault_path_never_becomes_the_brain_folder(box):
    vault = box.home / "MyVault" / "projects"
    (vault / "proj").mkdir(parents=True)
    (vault / "proj" / "note.md").write_text("kept")
    before = sorted(p.relative_to(vault) for p in vault.rglob("*"))
    state_path = box.home / "xdg" / "agent-notes" / "state.json"
    state = json.loads(state_path.read_text())
    state["memory"] = {"backend": "obsidian", "path": str(vault)}
    state_path.write_text(json.dumps(state))

    result = box.run("config", "memory", stdin="2\n\ny\n")
    assert result.returncode == 0, result.stdout + result.stderr
    default = (box.home / "Obsidian" / "agent-notes-brain").resolve()
    assert (box.memory["backend"], box.memory["path"]) == ("brain", str(default))
    assert f"Read({default}/**)" in box.allow
    assert [e for e in box.allow if e.startswith(("Read(", "Write(", "Edit("))] == [f"Read({default}/**)"]
    assert sorted(p.relative_to(vault) for p in vault.rglob("*")) == before


def test_regenerate_puts_back_brain_hooks_that_were_removed(box):
    brain = box.home / "Obsidian Vault" / "Cortex"
    assert box.run("config", "memory", stdin=f"2\n{brain}\ny\n").returncode == 0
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
    assert box.run("config", "memory", stdin=f"2\n{brain}\ny\n").returncode == 0
    path = box.home / ".claude" / "settings.json"
    data = json.loads(path.read_text())
    data["hooks"] = {}
    path.write_text(json.dumps(data))

    fixed = box.run("doctor", "--fix", stdin="y\n")
    assert [box.hook_count(c) for c in BRAIN_COMMANDS] == [1, 1, 1], fixed.stdout + fixed.stderr
