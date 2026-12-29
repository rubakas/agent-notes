"""The cost report counts each response once, finds the project folder and prices cache writes."""
import json
import sqlite3
import time
from unittest.mock import patch

import pytest

from agent_notes.cost import _claude_backend, _opencode_backend

MODEL = "claude-opus-5-6"


def line(message_id=None, request_id="req-1", inp=1_000_000, outp=0):
    message = {"role": "assistant", "model": MODEL,
               "usage": {"input_tokens": inp, "output_tokens": outp}}
    if message_id:
        message["id"] = message_id
    return json.dumps({"type": "assistant", "timestamp": "2026-12-08T10:00:00Z",
                       "requestId": request_id, "message": message})


def report(tmp_path, monkeypatch, lines, folder="project", slug=None):
    """The rows the report renders for a transcript of *lines* for the project *folder*."""
    cwd = tmp_path / folder
    cwd.mkdir(parents=True, exist_ok=True)
    monkeypatch.chdir(cwd)
    home = tmp_path / "claude"
    slug = slug or _claude_backend.project_dir_name(cwd.resolve())
    (home / "projects" / slug).mkdir(parents=True)
    (home / "projects" / slug / "s1.jsonl").write_text("\n".join(lines) + "\n")
    with patch.object(_claude_backend, "_resolve_claude_homes", return_value=[home]), \
         patch.object(_claude_backend, "render_cost_table") as table:
        assert _claude_backend.run() == 0
    return table.call_args.args[0]


def test_one_response_on_three_lines_is_counted_once(tmp_path, monkeypatch):
    lines = [line("msg-1", outp=1), line("msg-1", outp=1), line("msg-1", outp=500)]

    [row] = report(tmp_path, monkeypatch, lines)

    assert (row[2], row[3]) == (1_000_000, 500)
    assert row[6] == pytest.approx(4.0, abs=0.05)


@pytest.mark.parametrize("lines", [
    [line("msg-1"), line("msg-2")],
    [line("msg-1", "req-1"), line("msg-1", "req-2")],
    [line(), line()],
])
def test_different_responses_are_both_counted(tmp_path, monkeypatch, lines):
    [row] = report(tmp_path, monkeypatch, lines)

    assert row[2] == 2_000_000


@pytest.mark.parametrize("folder,ending", [
    ("my.app", "-my-app"),
    ("my_app", "-my-app"),
    ("a/.claude/worktrees", "-a--claude-worktrees"),
])
def test_project_folder_is_found_as_claude_code_names_it(tmp_path, monkeypatch, folder, ending):
    import re
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(tmp_path.resolve())) + "-" + ending.lstrip("-")
    [row] = report(tmp_path, monkeypatch, [line("msg-1")], folder=folder, slug=slug)

    assert row[2] == 1_000_000


def test_the_recency_fallback_uses_the_same_folder_name(tmp_path, monkeypatch):
    from agent_notes.cost import cost_report
    cwd = tmp_path / "my.app_x"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    home = tmp_path / "claude"
    folder = home / "projects" / _claude_backend.project_dir_name(cwd.resolve())
    folder.mkdir(parents=True)
    (folder / "s1.jsonl").write_text(line("msg-1"))
    assert folder.name.endswith("-my-app-x")

    with patch.object(cost_report, "_resolve_claude_homes", return_value=[home]), \
         patch.object(cost_report, "_OPENCODE_DB", tmp_path / "absent"), \
         patch.object(_claude_backend, "run", return_value=7):
        assert cost_report._by_recency() == 7


def test_opencode_prices_cache_writes(tmp_path):
    db = tmp_path / "opencode.db"
    now = int(time.time() * 1000)
    conn = sqlite3.connect(db)
    conn.executescript("CREATE TABLE session (id TEXT, parent_id TEXT, time_created INTEGER);"
                       "CREATE TABLE message (id TEXT, session_id TEXT, data TEXT);")
    conn.execute("INSERT INTO session VALUES ('s', NULL, ?)", (now,))
    conn.execute("INSERT INTO message VALUES ('m', 's', ?)", (json.dumps({
        "role": "assistant", "modelID": MODEL, "time": {"created": now - 1, "completed": now},
        "tokens": {"input": 0, "output": 0, "cache": {"read": 0, "write": 1_000_000}}}),))
    conn.commit()
    conn.close()

    with patch.object(_opencode_backend, "DB", db), \
         patch.object(_opencode_backend, "render_cost_table") as table:
        assert _opencode_backend.run() == 0

    [row] = table.call_args.args[0]
    assert row[4] == 1_000_000
    assert row[6] == pytest.approx(_opencode_backend._pricing.calculate_cost(MODEL, 0, 0, 0, 1_000_000))
    assert row[6] > 0
