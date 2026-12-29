"""regenerate keeps what the install chose: its skills, and its own copies."""
from agent_notes.commands.regenerate import regenerate
from agent_notes.commands.set_role import set_role
from agent_notes.services.state_store import load_state


def _names(directory):
    return sorted(p.name for p in directory.iterdir()) if directory.exists() else []


class TestSkillSelection:
    def test_a_subset_stays_a_subset(self, world):
        subset = world.skills()[:1]
        world.wizard(skills=subset)

        regenerate()

        assert _names(world.home / ".claude" / "skills") == subset
        assert _names(world.paths("main")["agents"] / "skills") == subset
        installed = load_state().global_install.clis["claude"].installed
        assert sorted(installed["skills"]) == subset
        assert sorted(installed["skills_mirror"]) == subset

    def test_an_empty_selection_stays_empty(self, world):
        world.wizard(skills=[])

        regenerate()

        assert _names(world.home / ".claude" / "skills") == []
        assert _names(world.paths("main")["agents"] / "skills") == []

    def test_a_recorded_mirror_entry_is_placed(self, world):
        subset = world.skills()[:2]
        world.wizard(skills=subset, clis=("codex",))
        for entry in (world.paths("main")["agents"] / "skills").iterdir():
            entry.unlink()

        regenerate()

        assert _names(world.paths("main")["agents"] / "skills") == subset


class TestCopyInstall:
    def test_regenerate_then_set_role_backs_up_none_of_its_own_copies(self, world):
        world.wizard(scope="local", copy=True, skills=world.skills()[:2])

        regenerate(local=True)
        set_role("worker", "claude-haiku-4-5", local=True)

        assert list(world.project.rglob("*.bak.*")) == []

    def test_one_cli_at_a_time_backs_up_nothing(self, world):
        """set role --cli all regenerates CLI by CLI: the record of the CLI not
        yet placed must stay that of the files on disk."""
        world.wizard(scope="local", copy=True, clis=("claude", "opencode"), skills=[])
        state = load_state()
        from agent_notes.services.state_store import record_install_state
        scope_state = next(iter(state.local_installs.values()))
        for backend_state in scope_state.clis.values():
            backend_state.role_models = {"worker": "claude-haiku-4-5"}
        record_install_state(state)

        regenerate(local=True, cli="claude")
        regenerate(local=True, cli="opencode")

        assert list(world.project.rglob("*.bak.*")) == []
