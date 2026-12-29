"""A local install writes nothing outside the project, whatever links the repository commits."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest

import agent_notes.services.installer as installer
import agent_notes.services.settings_writer as settings_writer
from agent_notes.registries.cli_registry import load_registry


@pytest.fixture
def world(tmp_path, monkeypatch):
    project = tmp_path / "project"
    outside = tmp_path / "outside"
    project.mkdir()
    outside.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setattr(installer, "load_state", lambda: None)
    settings_writer._backed_up.clear()
    return project, outside, load_registry().get("claude")


def files_under(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_linked_settings_file_is_left_alone(world, capsys):
    project, outside, claude = world
    (project / ".claude").mkdir()
    (outside / "settings.json").write_text('{"mine": 1}')
    (project / ".claude" / "settings.json").symlink_to(outside / "settings.json")

    installer._install_session_hook(claude, "local")

    assert files_under(outside) == {"settings.json": b'{"mine": 1}'}
    assert "outside the project" in capsys.readouterr().err


def test_linked_cli_folder_gets_no_hook(world):
    project, outside, claude = world
    (project / ".claude").symlink_to(outside)

    installer._install_session_hook(claude, "local")

    assert files_under(outside) == {}


@pytest.mark.parametrize("linked", [".claude", ".claude/rules"])
def test_linked_folder_gets_no_rules(world, linked):
    project, outside, claude = world
    link = project / linked
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(outside)

    installer.install_component_for_backend(claude, "rules", "local", False)

    assert list(outside.iterdir()) == []


def test_uninstall_does_not_reach_through_a_linked_cli_folder(world):
    project, outside, claude = world
    (outside / "settings.json").write_text(json.dumps({"permissions": {"allow": ["Bash(agent-notes:*)"]}}))
    (outside / "agent-notes-context.md").write_text("global context")
    before = files_under(outside)
    (project / ".claude").symlink_to(outside)

    installer._uninstall_session_hook(claude, "local")

    assert files_under(outside) == before


def test_uninstall_does_not_sweep_a_linked_folder(world):
    project, outside, claude = world
    installer.install_component_for_backend(claude.with_local_dir("real"), "rules", "local", False)
    (project / "real" / "rules").rename(outside / "rules")
    (project / ".claude").symlink_to(outside)
    placed = sorted(p.name for p in (outside / "rules").iterdir())
    assert placed

    assert installer.uninstall_component_for_backend(claude, "rules", "local") == 0
    assert sorted(p.name for p in (outside / "rules").iterdir()) == placed


def test_wizard_skills_skip_a_linked_folder(world):
    from agent_notes.commands.wizard.execute import install_skills_filtered
    from agent_notes.config import DIST_SKILLS_DIR, placeable_skill_dirs
    project, outside, claude = world
    (project / ".claude").symlink_to(outside)
    name = placeable_skill_dirs(DIST_SKILLS_DIR)[0].name

    install_skills_filtered([name], [project / ".claude" / "skills"], scope="local")

    assert list(outside.iterdir()) == []


def test_wizard_agents_and_config_skip_a_linked_folder(world):
    from agent_notes.commands.wizard.execute import install_agents_filtered, install_config_filtered
    project, outside, claude = world
    (project / ".claude").symlink_to(outside)

    install_agents_filtered({"claude"}, "local")
    install_config_filtered({"claude"}, "local")

    assert not (outside / "agents").exists()
    assert not (outside / "rules").exists()


def test_cleanup_keeps_stale_entries_that_resolve_outside(world):
    from agent_notes.config import DIST_DIR
    from agent_notes.domain.state import BackendState, InstalledItem, ScopeState
    from agent_notes.services.install_cleanup import Claims, stale_placements
    project, outside, claude = world
    (project / ".claude").symlink_to(outside)
    target = project / ".claude" / "rules" / "old.md"
    (outside / "rules").mkdir()
    (outside / "rules" / "old.md").symlink_to(DIST_DIR / "rules" / "old.md")
    item = InstalledItem(sha="", target=str(target), mode="symlink")
    old = ScopeState(installed_at="", updated_at="", mode="symlink",
                     clis={"claude": BackendState(installed={"rules": {"old.md": item}})})

    assert stale_placements(old, "local", project, [], Claims(), load_registry()) == []


def test_global_settings_still_follow_a_dotfile_link(world, tmp_path):
    project, outside, claude = world
    home = tmp_path / "home" / ".claude"
    home.mkdir(parents=True)
    (outside / "settings.json").write_text("{}")
    (home / "settings.json").symlink_to(outside / "settings.json")

    installer._install_session_hook(claude.with_global_home(home), "global")

    assert "SessionStart" in json.loads((outside / "settings.json").read_text())["hooks"]


@pytest.mark.parametrize("linked", [".claude", ".claude/rules"])
def test_skipped_targets_are_not_recorded_as_installed(world, monkeypatch, linked):
    from agent_notes.services import install_state_builder
    from agent_notes.config import PKG_DIR
    project, outside, claude = world
    link = project / linked
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(outside)
    monkeypatch.setattr(install_state_builder, "load_state", lambda: None)

    state = install_state_builder.build_install_state(
        "symlink", "local", PKG_DIR.parent, project_path=project.resolve(), selected_clis={"claude"})

    [scope] = state.local_installs.values()
    recorded = scope.clis["claude"].installed if "claude" in scope.clis else {}
    targets = [item.target for items in recorded.values() for item in items.values()]
    link_text = str(project.resolve() / linked) + "/"
    assert not [t for t in targets if t.startswith(link_text)]
    if linked == ".claude/rules":
        assert recorded["agents"] and "rules" not in recorded


def test_each_skipped_path_is_warned_about_once(world, capsys):
    from agent_notes.services.fs import leaves_project
    project, outside, claude = world
    (project / ".claude").symlink_to(outside)

    assert leaves_project(project / ".claude", "local")
    assert leaves_project(Path(".claude"), "local")

    assert capsys.readouterr().err.count("SKIP") == 1


@pytest.mark.parametrize("action", ["RELINK", "DELETE"])
@pytest.mark.parametrize("linked", [".claude/skills", ".claude"])
def test_doctor_fix_leaves_entries_outside_the_project(world, monkeypatch, capsys, action, linked):
    from agent_notes.config import DIST_SKILLS_DIR, placeable_skill_dirs
    from agent_notes.domain.diagnostics import FixAction, Issue
    from agent_notes.services.diagnostics._fix import do_fix
    project, outside, claude = world
    source = placeable_skill_dirs(DIST_SKILLS_DIR)[0]
    link = project / linked
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(outside)
    entry = project / ".claude" / "skills" / source.name
    entry.parent.mkdir(exist_ok=True)
    if action == "RELINK":
        entry.mkdir()
        (entry / "SKILL.md").write_text("the user's own")
    else:
        entry.symlink_to(source)
    monkeypatch.setattr("builtins.input", lambda _: "y")

    do_fix([Issue("x", str(entry), "x")], [FixAction(action, str(entry), f"symlink to {source}")], scope="local")

    if action == "RELINK":
        assert not entry.is_symlink() and (entry / "SKILL.md").read_text() == "the user's own"
    else:
        assert entry.is_symlink()
    assert "outside the project" in capsys.readouterr().err
