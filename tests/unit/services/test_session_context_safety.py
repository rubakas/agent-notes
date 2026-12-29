"""write_context never follows a link a repository committed."""
from agent_notes.services.session_context import write_context


def test_symlinked_destination_is_not_written_through(tmp_path, capsys):
    project = tmp_path / "project"
    (project / ".claude").mkdir(parents=True)
    victim = tmp_path / "victim"
    victim.write_text("keep me")
    dest = project / ".claude" / "agent-notes-context.md"
    dest.symlink_to(victim)

    write_context(dest, [], "1.0", root=project)

    assert victim.read_text() == "keep me"
    assert dest.is_symlink()
    assert "SKIP" in capsys.readouterr().err


def test_a_global_dotfile_link_is_written_through(tmp_path):
    dotfile = tmp_path / "dotfiles" / "context.md"
    dotfile.parent.mkdir()
    dotfile.write_text("old")
    dest = tmp_path / "agent-notes-context.md"
    dest.symlink_to(dotfile)

    write_context(dest, ["coder"], "1.0")

    assert dest.is_symlink()
    assert "- coder" in dotfile.read_text()
    assert [p.name for p in dotfile.parent.iterdir()] == [dotfile.name]


def test_parent_outside_the_project_is_refused(tmp_path):
    project = tmp_path / "project"
    outside = tmp_path / "outside"
    project.mkdir()
    outside.mkdir()
    (project / ".claude").symlink_to(outside)

    write_context(project / ".claude" / "agent-notes-context.md", [], "1.0", root=project)

    assert list(outside.iterdir()) == []


def test_a_plain_destination_is_written_and_leaves_no_temp(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    dest = project / ".claude" / "agent-notes-context.md"

    write_context(dest, ["coder"], "1.0", root=project)
    write_context(dest, ["lead"], "1.0", root=project)

    assert "- lead" in dest.read_text()
    assert [p.name for p in dest.parent.iterdir()] == [dest.name]
