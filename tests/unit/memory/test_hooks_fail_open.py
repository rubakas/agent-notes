"""A hook command in settings.json that is not meant to block always ends in `|| true`.

On 2026-12-12 `agent-notes hook brain-prompt` sat on UserPromptSubmit while an older binary, whose
argparse did not know `brain-prompt`, answered it: argparse exits 2, Claude Code reads exit 2 from
that event as "block the prompt", and every prompt was rejected. Only guard-credentials may block.
"""

import json
import os
import stat
import subprocess

import pytest

from agent_notes.constants import Hooks
from agent_notes.memory import install as mem_install
from agent_notes.services import installer, settings_writer
from agent_notes.registries.cli_registry import load_registry

BRAIN = (("SessionStart", Hooks.BRAIN_SESSION_START, 5),
         ("UserPromptSubmit", Hooks.BRAIN_PROMPT, 5),
         ("SessionEnd", Hooks.BRAIN_SESSION_END, 30))


@pytest.fixture
def settings(tmp_path):
    return tmp_path / "settings.json"


def handlers(settings, event):
    data = json.loads(settings.read_text()) if settings.exists() else {}
    return [h for entry in data.get("hooks", {}).get(event, []) for h in entry["hooks"]]


def commands(settings, event):
    return [h["command"] for h in handlers(settings, event)]


def write_legacy_brain_settings(settings):
    other = {"matcher": "", "hooks": [{"type": "command", "command": "echo unrelated"}]}
    settings.write_text(json.dumps({"hooks": {
        "SessionStart": [other, {"matcher": "", "hooks": [
            {"type": "command", "command": Hooks.BRAIN_SESSION_START, "timeout": 5}]},
            {"matcher": "x", "hooks": [{"type": "command", "command": "echo after"}]}],
        "UserPromptSubmit": [{"matcher": "", "hooks": [
            {"type": "command", "command": Hooks.BRAIN_PROMPT, "timeout": 5}]}, other],
        "SessionEnd": [{"matcher": "", "hooks": [
            {"type": "command", "command": Hooks.BRAIN_SESSION_END, "timeout": 30}]}],
    }}))


def test_a_fresh_brain_install_writes_the_three_fail_open_commands_with_their_timeouts(settings):
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    for event, bare, timeout in BRAIN:
        assert commands(settings, event) == [f"{bare} || true"]
        assert [h["timeout"] for h in handlers(settings, event)] == [timeout]


def test_install_migrates_the_legacy_bare_brain_entries_in_place(settings):
    write_legacy_brain_settings(settings)
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    assert commands(settings, "SessionStart") == [
        "echo unrelated", f"{Hooks.BRAIN_SESSION_START} || true", "echo after"]
    assert commands(settings, "UserPromptSubmit") == [f"{Hooks.BRAIN_PROMPT} || true", "echo unrelated"]
    assert commands(settings, "SessionEnd") == [f"{Hooks.BRAIN_SESSION_END} || true"]
    for event, bare, timeout in BRAIN:
        assert bare not in commands(settings, event)
        assert [h["timeout"] for h in handlers(settings, event) if h["command"] != "echo unrelated"
                and h["command"] != "echo after"] == [timeout]
    assert not settings_writer.has_hook(settings, "UserPromptSubmit", Hooks.BRAIN_PROMPT)
    assert settings_writer.has_hook(settings, "UserPromptSubmit", Hooks.fail_open(Hooks.BRAIN_PROMPT))


def test_a_second_install_after_the_migration_changes_nothing(settings):
    write_legacy_brain_settings(settings)
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    once = settings.read_text()
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    assert settings.read_text() == once


def test_a_bare_entry_beside_a_fail_open_one_is_dropped_not_duplicated(settings):
    settings_writer.install_hook(settings, "UserPromptSubmit", Hooks.BRAIN_PROMPT, timeout=5)
    settings_writer.install_hook(settings, "UserPromptSubmit", Hooks.fail_open(Hooks.BRAIN_PROMPT), timeout=5)
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    assert commands(settings, "UserPromptSubmit") == [f"{Hooks.BRAIN_PROMPT} || true"]


@pytest.mark.parametrize("other", ["local", "obsidian"])
def test_switching_the_backend_away_removes_both_forms_of_the_brain_hooks(settings, other):
    write_legacy_brain_settings(settings)
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    for event, bare, timeout in BRAIN:   # one bare entry back beside the fail-open one
        settings_writer.install_hook(settings, event, bare, timeout=timeout)
    mem_install.install_memory_hooks(settings, other, brain_hooks=True)
    for event, bare, _ in BRAIN:
        assert bare not in commands(settings, event)
        assert f"{bare} || true" not in commands(settings, event)
    assert "echo unrelated" in commands(settings, "UserPromptSubmit")


def test_uninstall_removes_both_forms_of_the_memory_bridge_hooks(settings):
    for command in (Hooks.MEMORY_BRIDGE, Hooks.fail_open(Hooks.MEMORY_BRIDGE)):
        settings_writer.install_hook(settings, "SessionStart", command)
    for command in (Hooks.PRECOMPACT_MEMORY_BRIDGE, Hooks.fail_open(Hooks.PRECOMPACT_MEMORY_BRIDGE)):
        settings_writer.install_hook(settings, "PreCompact", command)
    mem_install.uninstall_memory_hooks(settings)
    assert commands(settings, "SessionStart") == [] and commands(settings, "PreCompact") == []


def test_obsidian_migrates_the_legacy_bare_memory_bridge_entries(settings):
    settings_writer.install_hook(settings, "SessionStart", Hooks.MEMORY_BRIDGE)
    settings_writer.install_hook(settings, "PreCompact", Hooks.PRECOMPACT_MEMORY_BRIDGE)
    mem_install.install_memory_hooks(settings, "obsidian")
    assert commands(settings, "SessionStart") == [f"{Hooks.MEMORY_BRIDGE} || true"]
    assert commands(settings, "PreCompact") == [f"{Hooks.PRECOMPACT_MEMORY_BRIDGE} || true"]


def test_guard_credentials_is_written_bare_because_it_blocks_on_purpose(tmp_path, brain_env):
    backend = load_registry().get("claude")
    path = installer._session_hook_paths(backend, "global")[0]
    installer._install_session_hook(backend, "global", memory_backend="brain", memory_path=str(brain_env.root))
    assert commands(path, "PreToolUse") == [Hooks.GUARD_CREDENTIALS]
    assert "|| true" not in Hooks.GUARD_CREDENTIALS


def _fake_old_binary(tmp_path):
    """An `agent-notes` of an older release: argparse rejects the unknown subcommand and exits 2."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "agent-notes"
    fake.write_text("#!/bin/sh\n"
                    "echo \"usage: agent-notes hook [-h] {memory-bridge,guard-credentials}\" >&2\n"
                    "echo \"agent-notes: error: argument action: invalid choice: '$2'\" >&2\n"
                    "exit 2\n")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    return dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def _exit_status(command, env):
    return subprocess.run(["/bin/sh", "-c", command], env=env, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL).returncode


def test_an_older_binary_that_exits_2_cannot_block_a_prompt(settings, tmp_path):
    env = _fake_old_binary(tmp_path)
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    for event, bare, _ in BRAIN:
        (written,) = commands(settings, event)
        assert _exit_status(written, env) == 0, written
        assert _exit_status(bare, env) == 2   # without the guard the same binary blocks
