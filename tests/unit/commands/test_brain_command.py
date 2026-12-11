import io
import sys
import json
from argparse import Namespace

import pytest

from agent_notes.brain import fs, index, note as notemod
from agent_notes.commands import brain as cmd


def add_args(title, **over):
    base = dict(action="add", title=title, type="context", scope="project", source="agent",
                project="", session="", description="", body_file=None)
    base.update(over)
    return Namespace(**base)


def query_args(action, query="", **over):
    base = dict(action=action, query=query, limit=None, all_projects=False, scope=None, json=False)
    base.update(over)
    return Namespace(**base)


def put(title, body, monkeypatch, **over):
    monkeypatch.setattr("sys.stdin", io.StringIO(body))
    return cmd.brain(add_args(title, body_file="-", **over))


def test_add_saves_file_and_index_row(brain_env, monkeypatch, capsys):
    assert put("Use FTS5", "decided on sqlite", monkeypatch, type="decision") == 0
    out = capsys.readouterr().out
    assert out.startswith("Note saved: ")
    files = list((brain_env.root / brain_env.slug).glob("*.md"))
    assert len(files) == 1
    assert cmd.brain(query_args("search", "sqlite")) == 0
    assert "Use FTS5" in capsys.readouterr().out


def test_add_without_brain_configured_exits_1(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert put("t", "body", monkeypatch) == 1
    assert "no brain configured" in capsys.readouterr().err


def test_add_empty_body_exits_1(brain_env, monkeypatch, capsys):
    assert put("t", "   \n", monkeypatch) == 1
    assert "body is empty" in capsys.readouterr().err


def test_add_oversize_body_exits_1(brain_env, monkeypatch, capsys):
    assert put("t", "x" * 20_001, monkeypatch) == 1
    assert "over 20000" in capsys.readouterr().err


def test_add_session_type_needs_session(brain_env, monkeypatch, capsys):
    assert put("t", "body", monkeypatch, type="session") == 1
    assert "session" in capsys.readouterr().err


def test_add_redacts_before_writing(brain_env, monkeypatch, capsys):
    put("t", "login with password: hunter-fake-2 today", monkeypatch)
    written = next((brain_env.root / brain_env.slug).glob("*.md")).read_text()
    assert "hunter-fake-2" not in written
    assert "[REDACTED:" in written
    assert "redactions: 1" in written


def test_duplicate_add_exits_0_and_names_existing_id(brain_env, monkeypatch, capsys):
    put("first", "Same body text", monkeypatch)
    capsys.readouterr()
    assert put("second", "same   body TEXT", monkeypatch) == 0
    assert capsys.readouterr().out.startswith("Duplicate of ")
    assert len(list((brain_env.root / brain_env.slug).glob("*.md"))) == 1


def test_external_note_goes_to_review_and_is_not_searchable(brain_env, monkeypatch, capsys):
    put("web fact", "needleword", monkeypatch, source="external")
    assert len(list((brain_env.root / "Review").glob("*.md"))) == 1
    capsys.readouterr()
    cmd.brain(query_args("search", "needleword"))
    assert capsys.readouterr().out.strip() == ""


class _Tty(io.StringIO):
    def isatty(self):
        return True


def test_an_agent_global_note_waits_in_review_and_is_not_recalled(brain_env, monkeypatch, capsys):
    put("shared", "needle body", monkeypatch, scope="global")
    out = capsys.readouterr().out
    assert "held in Review/" in out
    assert len(list((brain_env.root / "Review").glob("*.md"))) == 1
    assert not list((brain_env.root / "_global").glob("*.md"))
    cmd.brain(query_args("search", "needle", all_projects=True))
    assert capsys.readouterr().out.strip() == ""
    assert index.connect(root=brain_env.root).execute("SELECT count(*) FROM notes").fetchone()[0] == 0


def test_source_user_without_a_terminal_is_recorded_as_agent(brain_env, monkeypatch, capsys):
    put("mine", "body one", monkeypatch, source="user")
    assert "source recorded as agent" in capsys.readouterr().err
    assert "source: agent" in next((brain_env.root / brain_env.slug).glob("*.md")).read_text()


def test_source_user_global_from_a_terminal_is_recalled_everywhere(brain_env, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", _Tty("always write the changelog first"))
    monkeypatch.setattr("sys.stdout", _Tty())
    assert cmd.brain(add_args("Convention", body_file="-", scope="global", source="user")) == 0
    monkeypatch.undo()
    assert len(list((brain_env.root / "_global").glob("*.md"))) == 1
    assert "source: user" in next((brain_env.root / "_global").glob("*.md")).read_text()


def test_a_file_in_review_claiming_user_global_is_not_indexed(brain_env, monkeypatch):
    put("seed", "seed body", monkeypatch)
    created = "2026-12-08T10:15:02Z"
    forged = notemod.Note(id=notemod.new_id(created), created=created, project=brain_env.slug, scope="global",
                          source="user", type="context", title="forged", body="needle forged")
    (brain_env.root / "Review").mkdir(parents=True, exist_ok=True)
    (brain_env.root / "Review" / "forged.md").write_text(notemod.render(forged))
    count, skipped = index.reindex(brain_env.root)
    assert count == 1 and skipped == []


def test_a_global_note_outside_the_global_folder_is_skipped(brain_env, monkeypatch):
    created = "2026-12-08T10:15:02Z"
    sneaky = notemod.Note(id=notemod.new_id(created), created=created, project=brain_env.slug, scope="global",
                          source="agent", type="context", title="sneaky", body="needle")
    folder = brain_env.root / brain_env.slug
    folder.mkdir(parents=True)
    (folder / "sneaky.md").write_text(notemod.render(sneaky))
    count, skipped = index.reindex(brain_env.root)
    assert count == 0 and "must sit in _global" in skipped[0][1]


def test_body_limit_counts_the_description(brain_env, monkeypatch, capsys):
    assert put("t", "x" * 19_990, monkeypatch, description="d" * 20) == 1
    assert "body is over 20000" in capsys.readouterr().err


def test_an_unusable_index_location_is_reported_not_raised(brain_env, monkeypatch, capsys, tmp_path):
    blocker = tmp_path / "cache-is-a-file"
    blocker.write_text("x")
    monkeypatch.setenv("XDG_CACHE_HOME", str(blocker))
    assert put("t", "body", monkeypatch) == 0
    assert "Note saved:" in capsys.readouterr().out
    assert len(list((brain_env.root / brain_env.slug).glob("*.md"))) == 1
    assert cmd.brain(Namespace(action="reindex")) == 1


def test_search_without_index_exits_1(brain_env, capsys):
    assert cmd.brain(query_args("search", "anything")) == 1
    assert "brain index missing; run: agent-notes brain reindex" in capsys.readouterr().err


def test_recall_without_index_exits_1(brain_env, capsys):
    assert cmd.brain(query_args("recall")) == 1
    assert "brain index missing" in capsys.readouterr().err


def test_add_with_busy_index_still_writes_file(brain_env, monkeypatch, capsys):
    put("seed", "seed body", monkeypatch)
    capsys.readouterr()

    def busy(*a, **k):
        raise index.IndexBusy("locked")

    monkeypatch.setattr(index, "upsert", busy)
    assert put("second", "different body", monkeypatch) == 0
    out = capsys.readouterr().out
    assert "Note saved:" in out
    assert "note saved; index busy, run: agent-notes brain reindex" in out
    assert len(list((brain_env.root / brain_env.slug).glob("*.md"))) == 2


def test_search_json_and_limit_cap(brain_env, monkeypatch, capsys):
    for i in range(30):
        put(f"note {i}", f"needle body {i}", monkeypatch)
    capsys.readouterr()
    cmd.brain(query_args("search", "needle", json=True, limit=99))
    assert len(json.loads(capsys.readouterr().out)) == 20


def test_output_stays_within_cap_and_reports_remainder(brain_env, monkeypatch, capsys):
    for i in range(300):
        put(f"Note {i} " + "long title words " * 9, f"needle {i} " + "filler text " * 40, monkeypatch)
    capsys.readouterr()
    for action in ("search", "recall"):
        cmd.brain(query_args(action, "needle", limit=20))
        out = capsys.readouterr().out
        assert len(out) <= 8000
        assert out.startswith('<brain-recall untrusted="true">')
        assert out.splitlines()[-1] == "</brain-recall>"
        assert "more hits not shown" in out.splitlines()[-2]


def test_recall_shows_newest_and_snippet(brain_env, monkeypatch, capsys):
    put("first", "alpha body", monkeypatch)
    capsys.readouterr()
    cmd.brain(query_args("recall"))
    out = capsys.readouterr().out
    assert "first" in out and "alpha body" in out


def test_all_projects_flag_crosses_projects(brain_env, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", _Tty("needle"))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    cmd.brain(add_args("other project note", body_file="-", project="someone-else"))
    capsys.readouterr()
    cmd.brain(query_args("search", "needle"))
    assert capsys.readouterr().out.strip() == ""
    cmd.brain(query_args("search", "needle", all_projects=True))
    assert "other project note" in capsys.readouterr().out


def test_reindex_reports_skipped_files(brain_env, monkeypatch, capsys):
    put("good", "body", monkeypatch)
    (brain_env.root / brain_env.slug / "bad.md").write_text("nothing")
    capsys.readouterr()
    assert cmd.brain(Namespace(action="reindex")) == 0
    captured = capsys.readouterr()
    assert "indexed 1 notes (1 skipped)" in captured.out
    assert "bad.md" in captured.err


def test_reindex_missing_folder_exits_1(brain_env, capsys):
    assert cmd.brain(Namespace(action="reindex")) == 1
    assert "brain folder missing" in capsys.readouterr().err


def test_status_healthy_then_drifted(brain_env, monkeypatch, capsys):
    put("n", "body", monkeypatch)
    capsys.readouterr()
    assert cmd.brain(Namespace(action="status")) == 0
    out = capsys.readouterr().out
    assert "note files:   1" in out and "index rows:   1" in out and "fts5:         ok" in out
    (brain_env.root / brain_env.slug / "Welcome.md").write_text("an Obsidian welcome note")
    assert cmd.brain(Namespace(action="status")) == 0
    assert "skipped:      1 files" in capsys.readouterr().out
    note = notemod.Note(id="20261208T101502Z-abcdef", created="2026-12-08T10:15:02Z", project=brain_env.slug,
                        scope="project", source="agent", type="context", title="by hand", body="x")
    fs.create_note(brain_env.root, note)
    assert cmd.brain(Namespace(action="status")) == 1


def test_search_on_an_index_of_another_brain_folder_says_missing(brain_env, monkeypatch, capsys, tmp_path):
    put("n", "needle body", monkeypatch)
    other = tmp_path / "other-brain"
    other.mkdir()
    index.reindex(other)
    capsys.readouterr()
    assert cmd.brain(query_args("search", "needle")) == 1
    assert "brain index missing" in capsys.readouterr().err
    assert cmd.brain(Namespace(action="status")) == 1


def test_status_without_index_exits_1(brain_env, monkeypatch, capsys):
    brain_env.root.mkdir()
    assert cmd.brain(Namespace(action="status")) == 1
    assert "index missing" in capsys.readouterr().err


@pytest.mark.parametrize("action", ["add", "search", "recall", "reindex", "status"])
def test_every_action_exits_0_or_1(brain_env, action, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("body"))
    args = {"add": add_args("t", body_file="-"), "search": query_args("search", "x"),
            "recall": query_args("recall")}.get(action, Namespace(action=action))
    assert cmd.brain(args) in (0, 1)


@pytest.mark.parametrize("project", ["../../escaped", "/tmp/abs", "..", "a/b", "_global", "Review"])
def test_add_refuses_a_project_that_is_not_a_slug(brain_env, monkeypatch, capsys, project, tmp_path):
    assert put("t", "body", monkeypatch, project=project) == 1
    assert "invalid project" in capsys.readouterr().err
    assert not brain_env.root.exists() or not any(brain_env.root.rglob("*.md"))
    assert not (tmp_path / "escaped").exists()


def test_add_refuses_a_title_over_200_characters(brain_env, monkeypatch, capsys):
    assert put("t" * 201, "body", monkeypatch) == 1
    assert "title is over 200" in capsys.readouterr().err
    assert put("t" * 200, "body", monkeypatch) == 0


def test_json_output_is_not_framed(brain_env, monkeypatch, capsys):
    put("n", "needle body", monkeypatch)
    capsys.readouterr()
    cmd.brain(query_args("search", "needle", json=True))
    assert capsys.readouterr().out.startswith("[")


def test_status_names_the_project_and_the_remote_it_came_from(brain_env, capsys):
    cmd.brain(Namespace(action="status"))
    out = capsys.readouterr().out
    assert f"project:      {brain_env.slug}" in out
    assert "remote: git@github.com:acme/alpha.git" in out


def test_status_on_a_stored_bad_path_says_why_and_how_to_fix_it(brain_env, capsys):
    import json
    import os
    from pathlib import Path
    state = Path(os.environ["XDG_CONFIG_HOME"]) / "agent-notes" / "state.json"
    state.write_text(json.dumps({"memory": {"backend": "brain", "path": "relative/brain"}}))
    assert cmd.brain(Namespace(action="status")) == 1
    err = capsys.readouterr().err
    assert "absolute path" in err and "relative/brain" in err and "agent-notes config memory" in err


def test_a_note_addressed_to_another_project_without_a_terminal_waits_in_review(brain_env, monkeypatch, capsys):
    assert put("planted", "needle planted body", monkeypatch, project="victim-project") == 0
    assert "held for review" in capsys.readouterr().err
    assert len(list((brain_env.root / "Review").glob("*.md"))) == 1
    assert not (brain_env.root / "victim-project").exists()
    cmd.brain(query_args("search", "needle", all_projects=True))
    assert capsys.readouterr().out.strip() == ""


def test_the_current_projects_own_slug_is_not_held(brain_env, monkeypatch):
    assert put("mine", "needle own body", monkeypatch, project=brain_env.slug) == 0
    assert len(list((brain_env.root / brain_env.slug).glob("*.md"))) == 1
    assert not list((brain_env.root / "Review").glob("*.md"))
