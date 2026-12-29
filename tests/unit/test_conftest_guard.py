"""The suite never reaches the developer's real home (tests/conftest.py)."""
import os
import pwd
import subprocess
import sys
from pathlib import Path

import pytest

import agent_notes.config as config
from agent_notes.services.user_config import config_path

REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)


@pytest.mark.parametrize("name", ["AGENTS_HOME",
                                  "CLAUDE_HOME", "OPENCODE_HOME", "GITHUB_HOME"])
def test_home_derived_constants_point_at_scratch(name):
    assert not Path(getattr(config, name)).is_relative_to(REAL_HOME), name


def test_xdg_config_home_is_scratch():
    assert not Path(os.environ["XDG_CONFIG_HOME"]).is_relative_to(REAL_HOME)
    assert not config_path().is_relative_to(REAL_HOME)


def test_home_is_scratch():
    assert not Path.home().is_relative_to(REAL_HOME)


def test_a_subprocess_of_a_test_does_not_inherit_the_git_repository(tmp_path):
    """A hook or `git rebase -x` exports GIT_DIR: a test's `git init` would then write there."""
    probe = ("import os, subprocess, sys; import tests.conftest; "
             "subprocess.run([sys.executable, '-c', "
             "'import os; print(os.environ.get(\"GIT_DIR\", \"unset\"))'], check=True)")
    env = dict(os.environ, GIT_DIR=str(tmp_path / "real.git"))

    result = subprocess.run([sys.executable, "-c", probe], cwd=Path(__file__).parents[2], env=env,
                            capture_output=True, text=True, check=True)

    assert result.stdout.strip() == "unset"


def test_every_repository_variable_of_git_is_dropped():
    from tests.conftest import GIT_REPO_VARIABLES

    listed = subprocess.run(["git", "rev-parse", "--local-env-vars"],
                            capture_output=True, text=True, check=True).stdout.split()

    assert set(listed) <= set(GIT_REPO_VARIABLES)
