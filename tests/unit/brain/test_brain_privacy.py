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
