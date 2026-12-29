"""The project SessionStart hook prints only a regular context file, and the old form is migrated."""
import json
import shlex
import subprocess
from pathlib import Path

import pytest

import agent_notes.services.installer as installer
import agent_notes.services.settings_writer as settings_writer
from agent_notes.registries.cli_registry import load_registry

CONTEXT = ".claude/agent-notes-context.md"
OLD = f"cat {CONTEXT} 2>/dev/null || true"


@pytest.fixture
def project(tmp_path, monkeypatch):
    path = tmp_path / "project"
    (path / ".claude").mkdir(parents=True)
    monkeypatch.chdir(path)
    monkeypatch.setattr(installer, "load_state", lambda: None)
    settings_writer._backed_up.clear()
    return path


def claude():
    return load_registry().get("claude")


def commands(project):
    data = json.loads((project / ".claude" / "settings.json").read_text())
    return [h["command"] for e in data.get("hooks", {}).get("SessionStart", []) for h in e["hooks"]]


def run_hook(project):
    command = installer._session_hook_paths(claude(), "local")[2]
    return subprocess.run(["sh", "-c", command], cwd=project, capture_output=True, text=True)


def seed_old_hook(project):
    (project / ".claude" / "settings.json").write_text(json.dumps(
        {"keep": 1, "hooks": {"SessionStart": [{"matcher": "", "hooks": [{"type": "command", "command": OLD}]}]}}))


def test_hook_prints_a_regular_file_but_not_a_link(project, tmp_path):
    (project / CONTEXT).write_text("hello")
    assert run_hook(project).stdout == "hello"

    victim = tmp_path / "victim"
    victim.write_text("private")
    (project / CONTEXT).unlink()
    (project / CONTEXT).symlink_to(victim)
    result = run_hook(project)
    assert result.stdout == "" and result.returncode == 0

    (project / CONTEXT).unlink()
    assert run_hook(project).returncode == 0


def test_install_replaces_the_old_hook(project):
    seed_old_hook(project)

    installer._install_session_hook(claude(), "local")

    new = installer._session_hook_paths(claude(), "local")[2]
    assert OLD not in commands(project)
    assert commands(project).count(new) == 1


def test_uninstall_removes_the_old_hook(project):
    seed_old_hook(project)

    installer._uninstall_session_hook(claude(), "local")

    assert OLD not in commands(project)


def test_doctor_reports_the_old_hook_and_fix_rewrites_it(project, monkeypatch):
    from agent_notes.commands.doctor import _check_session_hook
    from agent_notes.services.diagnostics._display import print_issues
    monkeypatch.setattr("agent_notes.services.state_store.load_state", lambda: None)
    seed_old_hook(project)

    issues, actions = [], []
    _check_session_hook("local", issues, actions)

    assert [i.type for i in issues] == ["outdated_hook"]
    assert [a.action for a in actions] == ["_TRIGGER_INSTALL"]
    assert print_issues(issues) is False
    installer.sync_session_hook(claude(), "local")
    issues = []
    _check_session_hook("local", issues, [])
    assert issues == []


def test_session_discover_skips_a_linked_context_file(project, tmp_path, monkeypatch, capsys):
    from agent_notes.commands.hook._session import _session_discover
    from agent_notes.domain.state import BackendState, ScopeState, State
    state = State(source_path="", source_commit="", global_install=None,
                  local_installs={str(project.resolve()): ScopeState(
                      installed_at="", updated_at="", mode="symlink", clis={"claude": BackendState()})})
    monkeypatch.setattr("agent_notes.services.state_store.load_state", lambda: state)
    (tmp_path / "victim").write_text("private")
    (project / CONTEXT).symlink_to(tmp_path / "victim")

    _session_discover()

    assert "private" not in capsys.readouterr().out
