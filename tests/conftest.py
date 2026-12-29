"""Shared test fixtures."""
import os
import shutil
import subprocess
import sys
import tempfile
import pytest
from pathlib import Path

from agent_notes.config import DIST_DIR

REPO_ROOT = Path(__file__).resolve().parent.parent

# What `git rev-parse --local-env-vars` lists, and what else can point git at a repository.
# A hook or `git rebase -x` exports them, and a test's `git init` would then write into the
# developer's repository. Dropped at import, before anything can start a subprocess.
GIT_REPO_VARIABLES = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CEILING_DIRECTORIES", "GIT_COMMON_DIR", "GIT_CONFIG",
    "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS", "GIT_DIR", "GIT_GRAFT_FILE",
    "GIT_IMPLICIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_INTERNAL_SUPER_PREFIX", "GIT_NAMESPACE",
    "GIT_NO_REPLACE_OBJECTS", "GIT_OBJECT_DIRECTORY", "GIT_PREFIX", "GIT_REPLACE_REF_BASE",
    "GIT_SHALLOW_FILE", "GIT_WORK_TREE",
)
for _name in GIT_REPO_VARIABLES:
    os.environ.pop(_name, None)

# Session-scoped temp dir used for cache isolation.  Set in pytest_configure
# (before pytest_sessionstart) so the shelled-out `agent-notes build` subprocess
# inherits XDG_CACHE_HOME and never reads the developer's personal cache.
_SESSION_CACHE_DIR: str | None = None


def pytest_configure(config):
    """Pin XDG_CACHE_HOME to a temp dir before any test infrastructure runs.

    This must happen before pytest_sessionstart (which shells out to
    ``agent-notes build``) so the subprocess inherits the isolation.
    An autouse fixture fires too late — the hook has already run by then.
    """
    global _SESSION_CACHE_DIR
    _SESSION_CACHE_DIR = tempfile.mkdtemp(prefix="agent-notes-test-cache-")
    os.environ["XDG_CACHE_HOME"] = _SESSION_CACHE_DIR


def pytest_unconfigure(config):
    """Remove the session cache isolation dir on teardown."""
    global _SESSION_CACHE_DIR
    if _SESSION_CACHE_DIR:
        shutil.rmtree(_SESSION_CACHE_DIR, ignore_errors=True)
        _SESSION_CACHE_DIR = None


@pytest.hookimpl(tryfirst=True)
def pytest_sessionstart(session):
    """Build dist before collection so module-level discovery in test files works.

    The build runs in a scratch HOME so the dist never depends on the developer's
    memory choice, and only in the controller process when pytest-xdist is used.
    """
    if hasattr(session.config, "workerinput"):
        return
    scratch = Path(tempfile.mkdtemp(prefix="agent-notes-test-build-"))
    try:
        env = dict(os.environ, HOME=str(scratch), XDG_CONFIG_HOME=str(scratch / "xdg"),
                   XDG_DATA_HOME=str(scratch / "data"))
        for name in ("CLAUDE_CONFIG_DIR", "AGENTS_HOME"):
            env.pop(name, None)
        result = subprocess.run(
            [sys.executable, "-m", "agent_notes", "build"],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    if result.returncode != 0:
        pytest.exit(
            f"agent-notes build failed during test session setup:\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}",
            returncode=1,
        )


@pytest.fixture(scope="session", autouse=True)
def built_dist():
    """Build dist once at suite start. If build fails, the entire suite errors loudly — no silent skips.

    Tests that need a built dist depend on this implicitly (autouse). Tests that don't
    consume it pay only the one-time build cost.
    """
    yield DIST_DIR


@pytest.fixture(scope="session")
def package_copy_root(tmp_path_factory):
    """Parent folder of a copy of agent_notes/ (without dist/), for subprocess tests that build.

    Put it on PYTHONPATH so `python -m agent_notes build` writes into the copy's dist,
    never into the repo's agent_notes/dist."""
    root = tmp_path_factory.mktemp("package_copy")
    shutil.copytree(REPO_ROOT / "agent_notes", root / "agent_notes",
                    ignore=shutil.ignore_patterns("dist", "__pycache__"))
    return root


@pytest.fixture(scope="session")
def dist_template(tmp_path_factory):
    """A dist rendered once, in a blank HOME, that tests copy instead of building their own."""
    from tests.functional.commands.cleanup_world import build_dist_template
    return build_dist_template(tmp_path_factory.mktemp("dist_template"))


@pytest.fixture(autouse=True)
def _no_test_touches_the_real_home(monkeypatch, tmp_path_factory):
    """Install, cleanup and uninstall sweep ~/.agents/skills and the CLI homes of the developer's
    real install, and read their agent-notes config. A test that forgets to pin one would delete
    from there, so every test gets a scratch HOME and XDG_CONFIG_HOME, and the config constants
    that were derived from the real HOME at import time (AGENTS_HOME,
    CLAUDE_HOME, OPENCODE_HOME, GITHUB_HOME) point into the scratch directory too.
    A test that needs its own values sets them after this fixture ran. Modules that did
    `from config import X` keep their import-time copy: such a module has to read it
    through `config` to be isolated."""
    import agent_notes.config as config
    scratch = tmp_path_factory.mktemp("guard")
    home = scratch / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(scratch / "xdg"))
    monkeypatch.setattr(config, "AGENTS_HOME", scratch / "agents_home")
    monkeypatch.setattr(config, "CLAUDE_HOME", home / ".claude")
    monkeypatch.setattr(config, "OPENCODE_HOME", home / ".config" / "opencode")
    monkeypatch.setattr(config, "GITHUB_HOME", home / ".github")


@pytest.fixture(scope="session")
def _repo_template(tmp_path_factory):
    """One `git init` (and one `git remote add`) per distinct remote for the whole session."""
    root = tmp_path_factory.mktemp("repo_templates")
    env = dict(os.environ, HOME=str(root), XDG_CONFIG_HOME=str(root / "xdg"))
    made: dict = {}

    def template(remote):
        if remote not in made:
            path = root / f"repo-{len(made)}"
            subprocess.run(["git", "init", "-q", str(path)], check=True, env=env)
            if remote:
                subprocess.run(["git", "-C", str(path), "remote", "add", "origin", remote],
                               check=True, env=env)
            made[remote] = path
        return made[remote]

    return template


@pytest.fixture
def make_repo(_repo_template):
    """Create a git repository, with an origin remote when one is given (a copy of a session template)."""
    def _make(path, remote=None):
        shutil.copytree(_repo_template(remote), path)
        return path
    return _make


@pytest.fixture
def transcript_lines():
    """Builders for hand-written transcript lines in the shape the cost backend reads."""
    import json
    from types import SimpleNamespace

    def user(text, blocks=False):
        content = [{"type": "text", "text": text}] if blocks else text
        return json.dumps({"type": "user", "timestamp": "2026-12-08T10:00:00Z",
                           "message": {"role": "user", "content": content}})

    def assistant(text="", tools=()):
        content = [{"type": "text", "text": text}] if text else []
        content += [{"type": "tool_use", "name": n, "input": i} for n, i in tools]
        return json.dumps({"type": "assistant", "timestamp": "2026-12-08T10:00:01Z",
                           "message": {"role": "assistant", "model": "m", "content": content,
                                       "usage": {"input_tokens": 1, "output_tokens": 1}}})

    def tool_result(text="ok"):
        return json.dumps({"type": "user", "toolUseResult": {"stdout": text},
                           "message": {"role": "user",
                                       "content": [{"type": "tool_result", "content": text}]}})

    def write(path, lines):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    return SimpleNamespace(user=user, assistant=assistant, tool_result=tool_result, write=write)


@pytest.fixture
def brain_env(tmp_path, monkeypatch, make_repo):
    """A configured brain under tmp_path, an isolated index cache, and cwd inside a repository."""
    import json
    from types import SimpleNamespace

    from agent_notes.brain.project import project_slug

    root = tmp_path / "brain"
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    state = Path(os.environ["XDG_CONFIG_HOME"]) / "agent-notes" / "state.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"memory": {"backend": "brain", "path": str(root)}}))
    repo = make_repo(tmp_path / "repo-a", "git@github.com:acme/alpha.git")
    monkeypatch.chdir(repo)
    env = dict(os.environ, PYTHONPATH=str(REPO_ROOT))
    return SimpleNamespace(root=root, repo=repo, slug=project_slug(repo), env=env)
