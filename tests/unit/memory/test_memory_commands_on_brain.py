import io
import os
import stat
from argparse import Namespace

import pytest

from agent_notes import config
from agent_notes.brain import fs, index, note as notemod
from agent_notes.commands import brain as brain_cmd
from agent_notes.memory.commands import memory
from agent_notes.memory.commands._common import format_size


@pytest.fixture
def populated(brain_env):
    for title in ("first note", "second note"):
        created = "2026-12-08T10:15:02Z"
        fs.create_note(brain_env.root, notemod.Note(
            id=notemod.new_id(created), created=created, project=brain_env.slug, scope="project",
            source="agent", type="context", title=title, body=f"body of {title}"))
    index.reindex(brain_env.root)
    brain_env.files = sorted(brain_env.root.rglob("*.md"))
    assert len(brain_env.files) == 2
    return brain_env


def refused(action, name=None):
    with pytest.raises(SystemExit) as exc:
        memory(action, name)
    return exc.value.code


@pytest.mark.parametrize("answer,name", [("yes", None), ("y", "x"), ("yes", "_global"), ("y", "Review")])
def test_reset_never_deletes_brain_notes(populated, monkeypatch, capsys, answer, name):
    monkeypatch.setattr("builtins.input", lambda *a: answer)
    assert refused("reset", name) == 1
    assert all(f.exists() for f in populated.files)
    assert "not available for the brain" in capsys.readouterr().err


def test_reset_of_the_project_folder_name_is_refused_too(populated, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    assert refused("reset", populated.slug) == 1
    assert all(f.exists() for f in populated.files)


def test_export_and_import_write_nothing(populated, capsys):
    assert refused("export") == 1
    assert not config.BACKUP_DIR.exists()
    config.BACKUP_DIR.mkdir(parents=True)
    (config.BACKUP_DIR / "stale").mkdir()
    (config.BACKUP_DIR / "stale" / "n.md").write_text("old")
    assert refused("import") == 1
    assert [p.name for p in populated.root.iterdir()] == [populated.slug]
    assert not (populated.root / "stale").exists()
    assert "not available for the brain" in capsys.readouterr().err


def test_vault_describes_the_brain(populated, capsys):
    memory("vault")
    out = capsys.readouterr().out
    assert "Memory storage: brain" in out and str(populated.root) in out
    assert "local" not in out and "Initialized:    yes" in out


def test_index_rebuilds_the_brain_index_without_index_md(populated, capsys):
    index.index_path().unlink()
    memory("index")
    out = capsys.readouterr().out
    assert "Brain index rebuilt" in out and "Index.md" not in out
    assert not (populated.root / "Index.md").exists()
    assert index.connect(root=populated.root).execute("SELECT count(*) FROM notes").fetchone()[0] == 2


def test_size_reports_the_brain_folder(populated, capsys):
    (populated.root / "padding.bin").write_bytes(b"x" * 3000)
    expected = sum(p.stat().st_size for p in populated.root.rglob("*") if p.is_file())
    assert expected > 3000
    memory("size")
    out = capsys.readouterr().out
    assert "Total memory usage" in out
    assert f"  {format_size(expected)}" in out.splitlines()


def test_brain_add_refuses_a_credential_file_as_body(brain_env, monkeypatch, capsys, tmp_path):
    secret = tmp_path / "credentials.json"
    secret.write_text('{"token": "fake-value-123"}')
    args = Namespace(action="add", title="t", type="context", scope="project", source="agent",
                     project="", session="", description="", body_file=str(secret))
    assert brain_cmd.brain(args) == 1
    assert "credential" in capsys.readouterr().err
    assert not brain_env.root.exists() or not list(brain_env.root.rglob("*.md"))
    ok = tmp_path / "notes.txt"
    ok.write_text("plain body")
    args.body_file = str(ok)
    assert brain_cmd.brain(args) == 0


def test_cyrillic_note_is_found_by_a_cyrillic_query(tmp_path):
    root = tmp_path / "brain"
    fs.init_brain(root)
    created = "2026-12-08T10:15:02Z"
    fs.create_note(root, notemod.Note(
        id=notemod.new_id(created), created=created, project="proj-a", scope="project", source="agent",
        type="decision", title="Выбор базы данных", body="Мы выбрали встроенный поиск"))
    idx = tmp_path / "cache" / "index.sqlite"
    index.reindex(root, idx)
    assert index.query_terms("Какой ПОИСК выбрали?") == ["какой", "поиск", "выбрали"]
    hits = index.search(index.connect(idx), "какой поиск выбрали", "proj-a")
    assert [h.title for h in hits] == ["Выбор базы данных"]


def test_index_file_and_directory_are_owner_only(tmp_path):
    old = os.umask(0o022)
    try:
        root = tmp_path / "brain"
        fs.init_brain(root)
        idx = tmp_path / "cache" / "agent-notes" / "brain" / "index.sqlite"
        index.reindex(root, idx)
    finally:
        os.umask(old)
    assert stat.S_IMODE(idx.stat().st_mode) == 0o600
    assert stat.S_IMODE(idx.parent.stat().st_mode) == 0o700
    assert [p.name for p in idx.parent.iterdir()] == ["index.sqlite"]
