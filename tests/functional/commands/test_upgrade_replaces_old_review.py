"""Upgrading from the release that shipped the `code-review` skill and the old `/review`
command to the one that ships the `review` skill leaves exactly one `/review`
(spec 016 SC-001, SC-010).

The previous release is the new tree plus `skills/code-review` and `commands/review.md`
and without `skills/review`. It is installed, then the tree is rebuilt as the new release
ships it and installed over it: the reinstall cleanup (spec 007) must remove what the
previous install placed and the new one drops, and nothing else."""
import shutil

import pytest

import agent_notes.commands.build as build_module
from agent_notes.commands.doctor import doctor
from agent_notes.services.state_store import load_state
from tests.functional.commands.cleanup_world import World, dangling

OLD_COMMAND = "Review the current changes for correctness, safety, clarity, and consistency.\n"
OLD_SKILL = "---\nname: code-review\ndescription: old\n---\n\n# Code review\n"


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def _previous_release(world):
    """The dist of the previous release: the old skill and command, no `review` skill."""
    old = world.dist / "skills" / "code-review"
    old.mkdir(parents=True)
    (old / "SKILL.md").write_text(OLD_SKILL)
    (world.dist / "claude" / "commands" / "review.md").write_text(OLD_COMMAND)
    shutil.rmtree(world.dist / "skills" / "review")


def _this_release(world):
    shutil.rmtree(world.dist / "skills" / "code-review")
    (world.dist / "claude" / "commands" / "review.md").unlink()
    build_module.build()


def _review_entries(world):
    claude = world.home / ".claude"
    return [p for p in (claude / "commands" / "review.md", claude / "skills" / "review", claude / "skills" / "code-review") if p.exists() or p.is_symlink()]


def test_the_new_tree_ships_no_old_entry(world):
    assert not (world.dist / "skills" / "code-review").exists()
    assert not (world.dist / "claude" / "commands" / "review.md").exists()
    assert (world.dist / "skills" / "review" / "SKILL.md").is_file()


def test_an_upgrade_removes_the_old_command_and_skill_and_leaves_one_review(world):
    world.use("owner")
    _previous_release(world)
    world.wizard()
    claude = world.home / ".claude"
    assert (claude / "commands" / "review.md").read_text() == OLD_COMMAND
    assert (claude / "skills" / "code-review" / "SKILL.md").is_file()
    assert not (claude / "skills" / "review").exists()
    mirror = world.paths("owner")["agents"] / "skills"
    assert (mirror / "code-review").is_symlink()

    _this_release(world)
    world.wizard()

    assert not (claude / "commands" / "review.md").exists() and not (claude / "commands" / "review.md").is_symlink()
    assert not (claude / "skills" / "code-review").exists() and not (claude / "skills" / "code-review").is_symlink()
    assert not (mirror / "code-review").exists() and not (mirror / "code-review").is_symlink()
    assert (claude / "skills" / "review" / "SKILL.md").is_file()
    assert _review_entries(world) == [claude / "skills" / "review"]
    assert sorted(p.name for p in (claude / "commands").iterdir()) == ["brainstorm.md", "debug.md"]
    assert dangling(claude) == [] and dangling(world.paths("owner")["agents"]) == []
    manifest = load_state().global_install.clis["claude"].installed
    assert "review" not in manifest.get("commands", {}) and "code-review" not in manifest.get("skills", {})
    assert "review" in manifest["skills"]
    assert doctor(local=False, fix=False) is True


def test_an_upgrade_keeps_a_review_command_the_user_wrote_and_agent_notes_did_not_place(world):
    """A user's own commands/review.md, never placed by agent-notes, is not agent-notes' to delete."""
    world.use("mine")
    world.wizard()
    claude = world.home / ".claude"
    (claude / "commands" / "review.md").write_text("my own review command\n")

    world.wizard()

    assert (claude / "commands" / "review.md").read_text() == "my own review command\n"


def test_an_edited_copy_of_the_old_command_is_kept(world):
    """A copy-mode install whose file the user edited is theirs now: cleanup keeps it."""
    world.use("copy")
    _previous_release(world)
    world.wizard(copy=True)
    claude = world.home / ".claude"
    (claude / "commands" / "review.md").write_text(OLD_COMMAND + "my addition\n")

    _this_release(world)
    world.wizard(copy=True)

    assert (claude / "commands" / "review.md").read_text() == OLD_COMMAND + "my addition\n"
    assert not (claude / "skills" / "code-review").exists()


def test_an_upgrade_removes_the_dead_mirror_link_a_second_global_install_still_lists(world):
    """Two global installs share ~/.agents/skills. The second one (a profile) still lists the dropped
    skill in its manifest, but its link is dead once the new release no longer ships the skill: it is
    nobody's, so reinstalling the first one removes it (while the live shared entries stay)."""
    world.use("owner")
    _previous_release(world)
    world.wizard()
    world.wizard(profile="work", folder_overrides={"claude": ".claude-work"}, global_home=str(world.home / ".claude-work"))
    mirror = world.paths("owner")["agents"] / "skills"
    assert (mirror / "code-review").is_symlink()

    _this_release(world)
    world.wizard()

    assert not (mirror / "code-review").is_symlink() and not (mirror / "code-review").exists()
    assert (mirror / "review").is_symlink() and (mirror / "review").exists()
    assert dangling(world.paths("owner")["agents"]) == []
