import errno
import os

import pytest

from agent_notes.brain import fs, note as n


def make(**over):
    base = dict(
        id="20261208T101502Z-3fa9c1", created="2026-12-08T10:15:02Z", project="proj-a",
        scope="project", source="agent", type="context", title="First note", body="body",
    )
    base.update(over)
    return n.Note(**base)


def test_layout_by_scope_and_source(tmp_path):
    assert fs.note_folder(tmp_path, make()) == tmp_path / "proj-a"
    assert fs.note_folder(tmp_path, make(scope="global", source="user")) == tmp_path / "_global"
    assert fs.note_folder(tmp_path, make(scope="global", source="agent")) == tmp_path / "Review"
    assert fs.note_folder(tmp_path, make(source="external")) == tmp_path / "Review"
    assert fs.note_folder(tmp_path, make(scope="private")) == tmp_path / "proj-a"


def test_create_writes_file_and_leaves_no_temp(tmp_path):
    path = fs.create_note(tmp_path, make())
    assert path.parent == tmp_path / "proj-a"
    assert n.parse(path.read_text()).title == "First note"
    assert [p.name for p in path.parent.iterdir()] == [path.name]


def test_name_clash_retries_with_new_suffix(tmp_path):
    first = fs.create_note(tmp_path, make())
    second = fs.create_note(tmp_path, make())
    assert first != second
    assert second.exists() and first.exists()


def test_clash_twice_raises(tmp_path, monkeypatch):
    fs.create_note(tmp_path, make())
    monkeypatch.setattr(n, "new_id", lambda created: "20261208T101502Z-3fa9c1")
    with pytest.raises(FileExistsError):
        fs.create_note(tmp_path, make())
    assert [p.name for p in (tmp_path / "proj-a").iterdir()] == [
        "20261208T101502Z_3fa9c1_first-note.md"
    ]


def test_link_failure_falls_back_to_replace(tmp_path, monkeypatch, capsys):
    def no_link(src, dst):
        raise OSError(errno.EPERM, "links unsupported")

    monkeypatch.setattr(os, "link", no_link)
    path = fs.create_note(tmp_path, make())
    assert path.exists()
    assert "hard links unavailable" in capsys.readouterr().err
    assert [p.name for p in path.parent.iterdir()] == [path.name]


def test_fallback_still_refuses_existing_file(tmp_path, monkeypatch):
    fs.create_note(tmp_path, make())

    def no_link(src, dst):
        raise OSError(errno.EPERM, "links unsupported")

    monkeypatch.setattr(os, "link", no_link)
    monkeypatch.setattr(n, "new_id", lambda created: "20261208T101502Z-3fa9c1")
    with pytest.raises(FileExistsError):
        fs.create_note(tmp_path, make())


def test_rewrite_replaces_in_place(tmp_path):
    note = make(type="session", session="abc-1", id="20261208T101502Z-aaaaaa")
    first = fs.rewrite_note(tmp_path, note)
    note.body = "second body"
    second = fs.rewrite_note(tmp_path, note)
    assert first == second
    assert "second body" in second.read_text()
    assert [p.name for p in second.parent.iterdir()] == ["session-abc-1.md"]


def test_note_files_skips_review_hidden_and_non_md(tmp_path):
    fs.init_brain(tmp_path)
    (tmp_path / "proj").mkdir()
    (tmp_path / "proj" / "a.md").write_text("x")
    (tmp_path / "proj" / "b.txt").write_text("x")
    (tmp_path / "Review" / "r.md").write_text("x")
    (tmp_path / ".obsidian").mkdir()
    (tmp_path / ".obsidian" / "o.md").write_text("x")
    (tmp_path / "_global" / "g.md").write_text("x")
    assert sorted(p.name for p in fs.note_files(tmp_path)) == ["a.md", "g.md"]


def test_note_folder_refuses_to_leave_the_brain(tmp_path):
    note = make()
    note.project = "../../outside"
    with pytest.raises(ValueError):
        fs.note_folder(tmp_path / "brain", note)


def test_other_link_errors_are_not_swallowed(tmp_path, monkeypatch):
    def broken(src, dst):
        raise OSError(errno.EIO, "disk error")

    monkeypatch.setattr(os, "link", broken)
    with pytest.raises(OSError):
        fs.create_note(tmp_path, make())
    assert list((tmp_path / "proj-a").iterdir()) == []
