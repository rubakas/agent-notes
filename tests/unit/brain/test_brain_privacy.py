"""What `agent-notes brain` prints, stores and reads stays private."""
import io
import json
import os
import stat
import subprocess
from argparse import Namespace

import pytest

from agent_notes.brain.project import remote_of
from agent_notes.commands import brain as cmd


def add_args(title, **over):
    base = dict(action="add", title=title, type="context", scope="project", source="agent",
                project="", session="", description="", body_file="-")
    base.update(over)
    return Namespace(**base)


def set_remote(repo, url):
    subprocess.run(["git", "-C", str(repo), "remote", "set-url", "origin", url], check=True)


@pytest.mark.parametrize("url,shown", [
    ("https://deploy:fake-value@example.com/acme/alpha.git", "https://example.com/acme/alpha.git"),
    ("https://fake-value@example.com/acme/alpha.git", "https://example.com/acme/alpha.git"),
    ("deploy:fake-value@example.com:acme/alpha.git", "example.com:acme/alpha.git"),
    ("https://example.com/acme/a@b.git", "https://example.com/acme/a@b.git"),
])
def test_remote_is_shown_without_userinfo(brain_env, capsys, url, shown):
    set_remote(brain_env.repo, url)

    assert remote_of(brain_env.repo) == shown
    cmd.brain(Namespace(action="status"))
    assert "fake-value" not in capsys.readouterr().out


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture
def umask():
    previous = os.umask(0o022)
    yield os.umask
    os.umask(previous)


@pytest.mark.parametrize("mask", [0o022, 0o000, 0o277])
def test_folders_and_notes_are_private(tmp_path, umask, mask):
    from agent_notes.brain import fs, note as notemod
    umask(mask)
    root = tmp_path / "parent" / "brain"
    note = notemod.Note(id="20261208T101502Z-3fa9c1", created="2026-12-08T10:15:02Z", project="proj-a",
                        scope="project", source="agent", type="context", title="t", body="b")

    fs.init_brain(root)
    path = fs.create_note(root, note)

    for folder in (root, root / "_global", root / "Review", path.parent):
        assert mode(folder) == 0o700
    assert mode(path) == 0o600
    path.chmod(0o644)
    assert mode(fs.rewrite_note(root, note)) == 0o600
