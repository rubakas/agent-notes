"""Uninstall touches a project only when state records a local install for it."""
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from agent_notes.commands.install import uninstall

HAND_WRITTEN = json.dumps({"permissions": {"allow": ["Bash(agent-notes:*)"]}})
SCOPE = {"installed_at": "", "updated_at": "", "mode": "symlink", "clis": {"claude": {}}}


@pytest.fixture
def project(tmp_path, monkeypatch):
    path = tmp_path / "project"
    (path / ".claude").mkdir(parents=True)
    (path / ".claude" / "settings.json").write_text(HAND_WRITTEN)
    monkeypatch.chdir(path)
    return path


def record(global_=None, local=None):
    state = Path(os.environ["XDG_CONFIG_HOME"]) / "agent-notes" / "state.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"source_path": "", "source_commit": "", "global": global_,
                                 "local": local or {}, "memory": {"backend": "builtin", "path": ""}}))


def scopes_uninstalled(**flags):
    with patch("agent_notes.services.installer.uninstall_all") as run:
        uninstall(**flags)
    return [c.args[0] for c in run.call_args_list]


def test_plain_uninstall_leaves_an_unrecorded_project_alone(project):
    record(global_=SCOPE)

    uninstall()

    assert (project / ".claude" / "settings.json").read_text() == HAND_WRITTEN


@pytest.mark.parametrize("state_exists", [True, False])
def test_local_uninstall_of_an_unrecorded_project_removes_nothing(project, capsys, state_exists):
    if state_exists:
        record(global_=SCOPE)

    uninstall(local=True)

    assert (project / ".claude" / "settings.json").read_text() == HAND_WRITTEN
    assert "No local install is recorded for this project" in capsys.readouterr().out


@pytest.mark.parametrize("suffix", ["", "#work"])
def test_plain_uninstall_includes_a_recorded_project(project, suffix):
    record(global_=SCOPE, local={str(project.resolve()) + suffix: SCOPE})

    assert scopes_uninstalled() == ["global", "local"]


def test_local_uninstall_of_a_recorded_project_cleans_up(project):
    record(local={str(project.resolve()): SCOPE})

    uninstall(local=True)

    assert not (project / ".claude" / "settings.json").exists()
