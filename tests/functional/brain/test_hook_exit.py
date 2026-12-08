import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = ("brain-session-start", "brain-prompt", "brain-session-end")


def run_hook(brain_env, name, payload, cwd=None):
    return subprocess.run([sys.executable, "-m", "agent_notes", "hook", name], input=payload,
                          capture_output=True, text=True, env=brain_env.env, cwd=cwd or brain_env.repo)


def good_payload(brain_env, transcript):
    return json.dumps({"cwd": str(brain_env.repo), "prompt": "sqlite choice", "session_id": "s-1",
                       "transcript_path": str(transcript), "reason": "other"})


@pytest.fixture
def seeded(brain_env, transcript_lines):
    subprocess.run([sys.executable, "-m", "agent_notes", "brain", "add", "Chose sqlite",
                    "--body-file", "-"], input="because stdlib", env=brain_env.env,
                   cwd=brain_env.repo, check=True, capture_output=True, text=True)
    brain_env.transcript = transcript_lines.write(
        brain_env.repo.parent / "t.jsonl", [transcript_lines.user("choose a database"), transcript_lines.assistant("sqlite")])
    return brain_env


@pytest.mark.parametrize("name", HOOKS)
def test_every_hook_exits_0_with_a_good_payload(seeded, name):
    assert run_hook(seeded, name, good_payload(seeded, seeded.transcript)).returncode == 0


@pytest.mark.parametrize("name", HOOKS)
def test_exit_0_when_cwd_does_not_exist(seeded, name):
    payload = json.dumps({"cwd": "/nonexistent/dir/x", "prompt": "sqlite", "session_id": "s-2",
                          "transcript_path": str(seeded.transcript)})
    assert run_hook(seeded, name, payload).returncode == 0


@pytest.mark.parametrize("name", HOOKS)
def test_exit_0_when_transcript_path_is_a_directory(seeded, name):
    payload = json.dumps({"cwd": str(seeded.repo), "prompt": "sqlite", "session_id": "s-3",
                          "transcript_path": str(seeded.repo)})
    assert run_hook(seeded, name, payload).returncode == 0


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_session_end_exits_0_when_the_brain_is_read_only(seeded):
    mode = seeded.root.stat().st_mode
    project = seeded.root / seeded.slug
    project.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        result = run_hook(seeded, "brain-session-end", good_payload(seeded, seeded.transcript))
    finally:
        project.chmod(mode)
    assert result.returncode == 0
    assert result.stdout == ""


@pytest.mark.parametrize("name", HOOKS)
def test_exit_0_when_the_brain_folder_is_gone(seeded, name):
    import shutil
    shutil.rmtree(seeded.root)
    assert run_hook(seeded, name, good_payload(seeded, seeded.transcript)).returncode == 0


@pytest.mark.parametrize("name", HOOKS)
def test_exit_0_when_no_state_file_exists(seeded, name):
    Path(seeded.env["XDG_CONFIG_HOME"], "agent-notes", "state.json").unlink()
    result = run_hook(seeded, name, good_payload(seeded, seeded.transcript))
    assert (result.returncode, result.stdout) == (0, "")
