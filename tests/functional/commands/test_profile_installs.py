"""config, set role and doctor see labelled profiles, not only the default install."""
import pytest

from agent_notes.commands.config import config
from agent_notes.commands.doctor import doctor
from agent_notes.commands.set_role import set_role
from agent_notes.services.settings_writer import has_hook
from agent_notes.services.state_store import load_state
from agent_notes.constants import Hooks

MODEL = "claude-sonnet-4-6"


@pytest.fixture(autouse=True)
def _yes(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    monkeypatch.setattr("agent_notes.services.ui._safe_input", lambda prompt, default="": default)


def _profile(world, label, scope="global"):
    if scope == "global":
        world.wizard(profile=label, global_home=f"~/.claude-{label}",
                     folder_overrides={"claude": f".claude-{label}"})
    else:
        world.wizard(scope="local", profile=label,
                     folder_overrides={"claude": f".claude-{label}"})


def _pin(state_scope):
    return state_scope.clis["claude"].role_models.get("worker")


class TestProfileOnlyInstall:
    def test_config_role_model_uses_the_only_install(self, world):
        _profile(world, "work")

        config("role-model", ["worker", MODEL])

        assert _pin(load_state().global_installs["work"]) == MODEL

    def test_set_role_uses_the_only_install(self, world):
        _profile(world, "work")

        set_role("worker", MODEL)

        assert _pin(load_state().global_installs["work"]) == MODEL

    def test_a_local_profile_is_found(self, world):
        _profile(world, "work", scope="local")

        config("role-model", ["worker", MODEL])

        [scope_state] = load_state().local_installs.values()
        assert _pin(scope_state) == MODEL

    def test_several_installs_ask_for_a_profile(self, world, capsys):
        _profile(world, "work")
        _profile(world, "home")

        with pytest.raises(SystemExit):
            config("role-model", ["worker", MODEL])

        out = capsys.readouterr().out
        assert "--profile" in out and "work" in out and "home" in out

    def test_the_named_profile_is_the_one_changed(self, world):
        _profile(world, "work")
        _profile(world, "home")

        set_role("worker", MODEL, profile_label="home")
        config("role-effort", ["worker", "low"], profile_label="home")

        state = load_state()
        assert _pin(state.global_installs["home"]) == MODEL
        assert _pin(state.global_installs["work"]) != MODEL

    def test_the_command_line_takes_a_profile(self, monkeypatch):
        import importlib
        import sys
        from agent_notes import cli
        set_role_module = importlib.import_module("agent_notes.commands.set_role")
        seen = {}
        monkeypatch.setattr("agent_notes.commands.config.config", lambda **kw: seen.update(config=kw))
        monkeypatch.setattr(set_role_module, "set_role",
                            lambda *a, **kw: seen.update(set=kw))

        for argv in (["config", "role-model", "worker", "x", "--profile", "work"],
                     ["set", "role", "worker", "x", "--profile", "work"]):
            monkeypatch.setattr(sys, "argv", ["agent-notes", *argv])
            cli.main()

        assert seen["config"]["profile_label"] == "work"
        assert seen["set"]["profile_label"] == "work"


class TestGlobalSettingsReachEveryInstall:
    def test_switching_memory_off_the_brain_updates_every_install(self, world, monkeypatch):
        brain = ("brain", str(world.root / "brain"))
        world.wizard(memory=brain)
        world.wizard(memory=brain, profile="work", global_home="~/.claude-work")
        homes = [world.home / ".claude", world.home / ".claude-work"]
        command = Hooks.fail_open(Hooks.BRAIN_SESSION_START)
        assert all(has_hook(h / "settings.json", "SessionStart", command) for h in homes)
        monkeypatch.setattr("agent_notes.services.ui._safe_input",
                            lambda prompt, default="": "1" if prompt.startswith("Choice") else default)
        from agent_notes.commands.wizard.review import MEMORY_OPTIONS
        number = str([value for _, value in MEMORY_OPTIONS].index("builtin") + 1)
        monkeypatch.setattr("agent_notes.services.ui._safe_input",
                            lambda prompt, default="": number if prompt.startswith("Choice") else default)

        config("memory")

        assert load_state().memory.backend == "builtin"
        assert not any(has_hook(h / "settings.json", "SessionStart", command) for h in homes)

    def test_the_config_screen_updates_every_install(self, world):
        import copy
        from agent_notes.commands.config_review import InstallRef, apply_changes

        brain = ("brain", str(world.root / "brain"))
        world.wizard(memory=brain)
        world.wizard(memory=brain, scope="local")
        settings = world.project / ".claude" / "settings.json"
        command = Hooks.fail_open(Hooks.BRAIN_SESSION_START)
        assert has_hook(settings, "SessionStart", command)
        working = copy.deepcopy(load_state())
        working.memory.backend = "builtin"

        apply_changes(working, InstallRef("global", None), {}, {})

        assert not has_hook(settings, "SessionStart", command)


class TestDoctorSeesProfiles:
    def test_a_local_profile_install_is_healthy(self, world, capsys):
        _profile(world, "work", scope="local")

        assert doctor(local=True) is True, capsys.readouterr().out

    def test_a_global_profile_install_is_healthy(self, world, capsys):
        _profile(world, "work")

        assert doctor() is True, capsys.readouterr().out

    def test_a_skill_subset_is_healthy(self, world, capsys):
        world.wizard(skills=world.skills()[:1])

        assert doctor() is True, capsys.readouterr().out

    def test_a_missing_file_in_a_global_profile_is_reported(self, world, capsys):
        world.wizard()
        _profile(world, "work")
        gone = sorted((world.home / ".claude-work" / "agents").iterdir())[0]
        gone.unlink()

        assert doctor() is False

        assert str(gone) in capsys.readouterr().out


class TestDoctorRepairs:
    def test_fix_repairs_a_broken_link(self, world, capsys):
        world.wizard()
        link = sorted((world.home / ".claude" / "agents").iterdir())[0]
        link.unlink()
        link.symlink_to(world.dist / "claude" / "agents" / "moved-away" / link.name)

        doctor(fix=True)

        assert link.exists(), capsys.readouterr().out

    def test_codex_agents_are_checked(self, world, capsys):
        world.wizard(clis=("codex",))
        gone = sorted((world.home / ".codex" / "agents").glob("*.toml"))[0]
        gone.unlink()

        assert doctor() is False

        assert str(gone) in capsys.readouterr().out


class TestHomeMove:
    @pytest.mark.parametrize("first, second", [("", "~/.claude-x"), ("~/.claude-x", "")])
    def test_nothing_of_ours_stays_in_the_old_home(self, world, first, second):
        from agent_notes.commands.install import install, uninstall

        def run(home):
            install(global_home=home, assume_yes=True) if home else world.wizard()

        run(first)
        old = world.home / (first[2:] if first else ".claude")
        assert (old / "agent-notes-context.md").exists()

        run(second)

        assert not (old / "agent-notes-context.md").exists()
        settings = old / "settings.json"
        assert not settings.exists() or "agent-notes" not in settings.read_text()
        uninstall(global_=True)
        assert not (old / "settings.json").exists()


class TestModelCompatibility:
    def test_config_role_model_refuses_a_model_the_cli_cannot_serve(self, world, capsys):
        world.wizard(clis=("claude",))
        from agent_notes.registries.cli_registry import load_registry
        from agent_notes.registries.model_registry import load_model_registry
        claude = load_registry().get("claude")
        foreign = next(m for m in load_model_registry().all()
                       if claude.first_alias_for(m.aliases) is None)

        with pytest.raises(SystemExit):
            config("role-model", ["worker", foreign.id])

        assert _pin(load_state().global_install) != foreign.id
        assert "not compatible" in capsys.readouterr().out

    def test_set_role_all_skips_a_cli_that_no_longer_exists(self, world, capsys):
        from agent_notes.domain.state import BackendState
        from agent_notes.services.state_store import record_install_state
        world.wizard()
        state = load_state()
        state.global_install.clis["gone-cli"] = BackendState()
        record_install_state(state)

        try:
            set_role("worker", MODEL, cli="all")
        except SystemExit:
            pass  # regenerate cannot render a CLI that is gone

        assert _pin(load_state().global_install) == MODEL
