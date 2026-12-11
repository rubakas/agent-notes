import subprocess
import sys
from pathlib import Path


def run(brain_env, *args, stdin=""):
    return subprocess.run(
        [sys.executable, "-m", "agent_notes", "brain", *args],
        input=stdin, capture_output=True, text=True, env=brain_env.env, cwd=brain_env.repo,
    )


def test_add_search_recall_round_trip(brain_env):
    added = run(brain_env, "add", "Pick sqlite", "--type", "decision", "--body-file", "-",
                stdin="We pick sqlite for the index.")
    assert added.returncode == 0 and "Note saved:" in added.stdout
    found = run(brain_env, "search", "sqlite")
    assert found.returncode == 0 and "Pick sqlite" in found.stdout
    recalled = run(brain_env, "recall", "--json")
    assert recalled.returncode == 0 and '"title": "Pick sqlite"' in recalled.stdout


def test_search_without_index_exits_1(brain_env):
    result = run(brain_env, "search", "anything")
    assert result.returncode == 1
    assert "brain index missing; run: agent-notes brain reindex" in result.stderr


def test_deleted_index_is_rebuilt_by_reindex(brain_env):
    run(brain_env, "add", "Keep me", "--body-file", "-", stdin="durable body")
    next(Path(brain_env.env["XDG_CACHE_HOME"]).rglob("index.sqlite")).unlink()
    assert run(brain_env, "search", "durable").returncode == 1
    assert "indexed 1 notes" in run(brain_env, "reindex").stdout
    assert "Keep me" in run(brain_env, "search", "durable").stdout


def test_invalid_argument_does_not_write(brain_env):
    result = run(brain_env, "add", "t", "--type", "bogus", "--body-file", "-", stdin="b")
    assert result.returncode == 1
    assert not brain_env.root.exists()
