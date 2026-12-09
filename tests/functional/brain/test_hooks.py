import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from agent_notes.brain import hooks, index


def run(brain_env, *args, stdin="", cwd=None):
    return subprocess.run(
        [sys.executable, "-m", "agent_notes", *args],
        input=stdin, capture_output=True, text=True, env=brain_env.env, cwd=cwd or brain_env.repo,
    )


def hook(brain_env, name, payload=None, raw=None, cwd=None):
    stdin = raw if raw is not None else json.dumps(payload or {})
    return run(brain_env, "hook", name, stdin=stdin, cwd=cwd)


def add(brain_env, title, body, *flags):
    result = run(brain_env, "brain", "add", title, "--body-file", "-", *flags, stdin=body)
    assert result.returncode == 0, result.stderr


def seed_heavy_notes(brain_env, count=12):
    """Notes whose snippets are all `<`, which the frame escapes to `&lt;`: four times the length."""
    from agent_notes.brain import fs, note as notemod

    fs.init_brain(brain_env.root)
    for n in range(count):
        created = f"2026-12-0{1 + n % 9}T10:{n:02d}:00Z"
        fs.create_note(brain_env.root, notemod.Note(
            id=notemod.new_id(created), created=created, project=brain_env.slug, scope="project",
            source="agent", type="context", title=f"Heavy note {n} <<<<<<<<",
            body="needle " + "<" * 600))
    index.reindex(brain_env.root)


def payload(brain_env, **extra):
    return {"cwd": str(brain_env.repo), "hook_event_name": "x", **extra}


def test_session_start_prints_framed_recall(brain_env):
    add(brain_env, "Chose sqlite", "because stdlib", "--type", "decision")
    result = hook(brain_env, "brain-session-start", payload(brain_env, source="startup"))
    assert result.returncode == 0
    assert result.stdout.startswith('<brain-recall untrusted="true">')
    assert "Chose sqlite" in result.stdout
    assert len(result.stdout) <= 6000


def test_session_start_stays_inside_its_cap_and_drops_notes_that_do_not_fit(brain_env):
    seed_heavy_notes(brain_env)
    out = hook(brain_env, "brain-session-start", payload(brain_env)).stdout
    assert len(out) <= 6000
    shown = out.count("Heavy note")
    assert 0 < shown < hooks.SESSION_START_LIMIT


def test_session_start_without_notes_prints_nothing(brain_env):
    assert hook(brain_env, "brain-session-start", payload(brain_env)).stdout == ""


def test_prompt_prints_nothing_without_a_hit(brain_env):
    add(brain_env, "Chose sqlite", "because stdlib")
    result = hook(brain_env, "brain-prompt", payload(brain_env, prompt="quantum gardening"))
    assert (result.returncode, result.stdout) == (0, "")


def test_prompt_prints_frame_with_a_hit(brain_env):
    add(brain_env, "Chose sqlite", "because stdlib is enough")
    result = hook(brain_env, "brain-prompt", payload(brain_env, prompt="why did we choose sqlite?"))
    assert result.returncode == 0
    assert result.stdout.startswith('<brain-recall untrusted="true">')
    assert "Chose sqlite" in result.stdout
    assert len(result.stdout) <= 2000


def test_prompt_stays_inside_its_cap_and_drops_notes_that_do_not_fit(brain_env):
    seed_heavy_notes(brain_env)
    out = hook(brain_env, "brain-prompt", payload(brain_env, prompt="needle")).stdout
    assert len(out) <= 2000
    shown = out.count("Heavy note")
    assert 0 < shown < hooks.PROMPT_LIMIT


def test_prompt_excludes_session_notes(brain_env):
    add(brain_env, "digest of work", "needleword", "--type", "session", "--session", "s-1")
    result = hook(brain_env, "brain-prompt", payload(brain_env, prompt="needleword"))
    assert result.stdout == ""


def test_prompt_recall_can_be_turned_off(brain_env):
    add(brain_env, "Chose sqlite", "because stdlib")
    state = Path(brain_env.env["XDG_CONFIG_HOME"]) / "agent-notes" / "state.json"
    data = json.loads(state.read_text())
    data["memory"]["prompt_recall"] = False
    state.write_text(json.dumps(data))
    assert hook(brain_env, "brain-prompt", payload(brain_env, prompt="sqlite")).stdout == ""
    assert "Chose sqlite" in hook(brain_env, "brain-session-start", payload(brain_env)).stdout


def test_session_end_writes_digest_from_payload(brain_env, transcript_lines):
    t = transcript_lines
    path = t.write(brain_env.repo.parent / "t.jsonl", [
        t.user("Implement the retry"), t.assistant("done", tools=[("Edit", {"file_path": "/r/a.py"})]),
    ])
    result = hook(brain_env, "brain-session-end", payload(
        brain_env, session_id="abc-123", transcript_path=str(path), reason="other"))
    assert result.returncode == 0 and result.stdout == ""
    note = brain_env.root / brain_env.slug / "session-abc-123.md"
    assert "Implement the retry" in note.read_text()
    assert "Implement the retry" in run(brain_env, "brain", "search", "retry").stdout


@pytest.mark.parametrize("name", ["brain-session-start", "brain-prompt", "brain-session-end"])
@pytest.mark.parametrize("raw", ["", "not json", "[]", "null", "{}", '{"prompt": 5, "session_id": 7, "cwd": 9}'])
def test_hooks_exit_0_on_any_payload(brain_env, name, raw):
    add(brain_env, "Chose sqlite", "because stdlib")
    assert hook(brain_env, name, raw=raw).returncode == 0


@pytest.mark.parametrize("name", ["brain-session-start", "brain-prompt", "brain-session-end"])
def test_hooks_exit_0_when_state_is_unreadable(brain_env, name):
    state = Path(brain_env.env["XDG_CONFIG_HOME"]) / "agent-notes" / "state.json"
    state.write_text("{ broken")
    result = hook(brain_env, name, payload(brain_env, prompt="x", session_id="s", transcript_path="/nope"))
    assert result.returncode == 0


@pytest.mark.parametrize("name", ["brain-session-start", "brain-prompt", "brain-session-end"])
def test_hooks_exit_0_when_index_is_corrupt(brain_env, name, transcript_lines):
    add(brain_env, "Chose sqlite", "because stdlib")
    index_file = next(Path(brain_env.env["XDG_CACHE_HOME"]).rglob("index.sqlite"))
    index_file.write_bytes(b"garbage" * 1000)
    transcript = transcript_lines.write(brain_env.repo.parent / "t.jsonl", [transcript_lines.user("hello there")])
    result = hook(brain_env, name, payload(brain_env, prompt="sqlite", session_id="s-9",
                                           transcript_path=str(transcript)))
    assert result.returncode == 0


@pytest.mark.parametrize("name,fn", [("brain-prompt", "search"), ("brain-session-start", "recall")])
def test_forced_error_inside_hook_still_returns(brain_env, monkeypatch, name, fn, capsys):
    add(brain_env, "Chose sqlite", "because stdlib")

    def boom(*a, **k):
        raise RuntimeError("forced")

    monkeypatch.setattr(index, fn, boom)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload(brain_env, prompt="sqlite"))))
    from agent_notes.commands.hook import hook as dispatch
    dispatch(name)
    assert "forced" in capsys.readouterr().err


def test_forced_digest_error_is_reported_on_stderr(brain_env, monkeypatch, capsys):
    from agent_notes.brain import digest

    monkeypatch.setattr(digest, "write_digest", lambda *a: (_ for _ in ()).throw(OSError("disk")))
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload(brain_env, session_id="s", transcript_path="/x"))))
    from agent_notes.commands.hook import hook as dispatch
    dispatch("brain-session-end")
    assert "disk" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["brain-session-start", "brain-prompt"])
def test_hooks_are_silent_when_the_index_belongs_to_another_folder(brain_env, name, tmp_path):
    add(brain_env, "Chose sqlite", "because stdlib")
    state = Path(brain_env.env["XDG_CONFIG_HOME"]) / "agent-notes" / "state.json"
    state.write_text(json.dumps({"memory": {"backend": "brain", "path": str(tmp_path / "another")}}))
    result = hook(brain_env, name, payload(brain_env, prompt="sqlite"))
    assert (result.returncode, result.stdout) == (0, "")
