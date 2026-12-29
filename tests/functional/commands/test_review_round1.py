"""Review round 1: one directory under two names, global settings, implicit install choice."""
import json
import os
import sys

import pytest

from agent_notes.commands.config import config
from agent_notes.commands.doctor import doctor
from agent_notes.commands.install import install
from agent_notes.commands.plugins import disable_plugin, enable_plugin
from agent_notes.commands.regenerate import regenerate
from agent_notes.constants import Hooks
from agent_notes.services.settings_writer import has_hook
from agent_notes.services.state_store import load_state, record_install_state

MODEL = "claude-sonnet-4-6"


@pytest.fixture(autouse=True)
def _yes(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    monkeypatch.setattr("agent_notes.services.ui._safe_input", lambda prompt, default="": default)


def _assert_whole(home):
    """The install in *home* still has its guard, its context file and one context hook."""
    settings = home / "settings.json"
    assert (home / "agent-notes-context.md").exists()
    assert has_hook(settings, "PreToolUse", Hooks.GUARD_CREDENTIALS)
    commands = [h["command"] for group in json.loads(settings.read_text())["hooks"]["SessionStart"]
                for h in group["hooks"]]
    assert len([c for c in commands if "agent-notes-context" in c]) == 1
    assert list((home / "agents").glob("*.md"))
    assert all(p.exists() for p in (home / "agents").iterdir())


class TestOneDirectoryUnderTwoNames:
    def _linked_home(self, world):
        real = world.home / "dotfiles" / "claude"
        real.mkdir(parents=True)
        (world.home / ".claude").symlink_to(real)
        return real

    def test_naming_the_target_of_a_linked_home_removes_nothing(self, world):
        real = self._linked_home(world)
        world.wizard()

        install(global_home=str(real), assume_yes=True)

        _assert_whole(real)

    def test_going_back_to_the_link_removes_nothing(self, world):
        real = self._linked_home(world)
        install(global_home=str(real), assume_yes=True)

        world.wizard()

        _assert_whole(real)

    def test_a_linked_local_folder_removes_nothing(self, world):
        real = world.project / "real"
        real.mkdir()
        (world.project / ".claude").symlink_to(real)
        world.wizard(scope="local")

        install(local=True, folder="real", assume_yes=True)

        _assert_whole(real)

    def test_another_case_of_the_home_removes_nothing(self, world):
        (world.home / "probe").mkdir()
        if not (world.home / "PROBE").exists():
            pytest.skip("case-sensitive filesystem")
        install(global_home=str(world.home / ".claude-x"), assume_yes=True)

        install(global_home=str(world.home / ".Claude-X"), assume_yes=True)

        _assert_whole(world.home / ".claude-x")


class TestGlobalSettingsFromTheWizard:
    BRAIN_HOOK = Hooks.fail_open(Hooks.BRAIN_SESSION_START)

    def test_a_reinstall_that_changes_memory_reaches_the_other_installs(self, world):
        brain = ("brain", str(world.root / "brain"))
        world.wizard(memory=brain)
        world.wizard(memory=brain, profile="work", global_home="~/.claude-work")
        work = world.home / ".claude-work" / "settings.json"
        assert has_hook(work, "SessionStart", self.BRAIN_HOOK)

        world.wizard()

        assert not has_hook(work, "SessionStart", self.BRAIN_HOOK)

    def test_copy_installs_that_keep_old_text_are_named(self, world, capsys):
        brain = ("brain", str(world.root / "brain"))
        world.wizard(memory=brain)
        world.wizard(memory=brain, scope="local", copy=True)
        capsys.readouterr()

        world.wizard()

        assert "agent-notes regenerate --local" in capsys.readouterr().out

    def test_config_memory_names_the_copy_installs(self, world, monkeypatch, capsys):
        from agent_notes.commands.wizard.review import MEMORY_OPTIONS
        brain = ("brain", str(world.root / "brain"))
        world.wizard(memory=brain)
        world.wizard(memory=brain, scope="local", copy=True)
        number = str([value for _, value in MEMORY_OPTIONS].index("builtin") + 1)
        monkeypatch.setattr("agent_notes.services.ui._safe_input",
                            lambda prompt, default="": number if prompt.startswith("Choice") else default)
        before = (world.project / "CLAUDE.md").read_text()
        capsys.readouterr()

        config("memory")

        assert "agent-notes regenerate --local" in capsys.readouterr().out
        assert (world.project / "CLAUDE.md").read_text() == before


class TestPluginAdvice:
    def test_enable_names_the_regenerate_commands(self, world, capsys):
        world.wizard()
        world.wizard(profile="work", global_home="~/.claude-work")
        capsys.readouterr()

        enable_plugin("cost-report")

        out = capsys.readouterr().out
        assert "agent-notes regenerate" in out and "--profile=work" in out
        assert "agent-notes install" not in out

    def test_regenerate_applies_a_toggle(self, world):
        """What the advice promises."""
        world.wizard()
        disable_plugin("cost-report")
        regenerate()
        off = (world.home / ".claude" / "settings.json").read_text(), world.dist_files()

        enable_plugin("cost-report")
        regenerate()

        assert (world.home / ".claude" / "settings.json").read_text() != off[0]
        assert world.dist_files() != off[1]


class TestOldManifests:
    def test_a_manifest_without_skill_records_keeps_its_mirror(self, world):
        world.wizard(clis=("codex",))
        mirror = world.paths("main")["agents"] / "skills"
        count = len(list(mirror.iterdir()))
        state = load_state()
        for backend_state in state.global_install.clis.values():
            backend_state.installed.pop("skills", None)
            backend_state.installed.pop("skills_mirror", None)
        record_install_state(state)

        regenerate()

        mirrored = load_state().global_install.clis["codex"].installed["skills_mirror"]
        assert len(mirrored) == count > 0

    def test_an_empty_local_selection_stays_empty(self, world):
        world.wizard(scope="local", skills=[])

        regenerate(local=True)

        skills = world.project / ".claude" / "skills"
        assert not skills.exists() or list(skills.iterdir()) == []


class TestImplicitChoice:
    def _elsewhere(self, world, monkeypatch):
        other = world.root / "elsewhere"
        other.mkdir()
        monkeypatch.chdir(other)

    def test_another_projects_install_is_not_changed_unnamed(self, world, monkeypatch, capsys):
        world.wizard(scope="local")
        before = world.state_file.read_text()
        self._elsewhere(world, monkeypatch)

        with pytest.raises(SystemExit):
            config("role-model", ["worker", MODEL])

        assert world.state_file.read_text() == before
        assert str(world.project) in capsys.readouterr().out

    def test_the_only_global_profile_is_chosen_past_a_foreign_local(self, world, monkeypatch, capsys):
        world.wizard(scope="local")
        world.wizard(profile="work", global_home="~/.claude-work")
        self._elsewhere(world, monkeypatch)
        capsys.readouterr()

        config("role-model", ["worker", MODEL])

        out = capsys.readouterr().out
        assert "profile work" in out and str(world.home / ".claude-work") in out


class TestDoctorFixThatFails:
    @pytest.fixture
    def broken(self, world, monkeypatch):
        world.wizard()
        sorted((world.home / ".claude" / "agents").iterdir())[0].unlink()
        monkeypatch.setattr("agent_notes.commands.regenerate.regenerate",
                            lambda **kwargs: sys.exit("boom"))

    def test_it_returns_false(self, broken):
        assert doctor(fix=True) is False

    def test_the_command_exits_non_zero(self, broken, monkeypatch):
        from agent_notes import cli
        monkeypatch.setattr(sys, "argv", ["agent-notes", "doctor", "--fix"])

        with pytest.raises(SystemExit) as stop:
            cli.main()

        assert stop.value.code != 0


def test_model_overrides_fall_back_to_the_home_config_dir(world, monkeypatch, tmp_path):
    from agent_notes.registries import catalog_loader
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    override = world.home / ".config" / "agent-notes" / "models.yaml"

    assert catalog_loader.user_overrides_path() != override
    override.parent.mkdir(parents=True)
    override.write_text("{}\n")

    assert catalog_loader.user_overrides_path() == override


def test_the_config_screen_names_the_copy_installs(world):
    import copy
    from agent_notes.commands.config_review import InstallRef, apply_changes

    brain = ("brain", str(world.root / "brain"))
    world.wizard(memory=brain)
    world.wizard(memory=brain, scope="local", copy=True)
    working = copy.deepcopy(load_state())
    working.memory.backend = "builtin"

    notice = apply_changes(working, InstallRef("global", None), {}, {})

    assert any("agent-notes regenerate --local" in line for line in notice)


def test_config_memory_from_elsewhere_rewrites_no_project_files(world, monkeypatch, capsys):
    from agent_notes.commands.wizard.review import MEMORY_OPTIONS
    brain = ("brain", str(world.root / "brain"))
    world.wizard(memory=brain, scope="local", copy=True)
    number = str([value for _, value in MEMORY_OPTIONS].index("builtin") + 1)
    monkeypatch.setattr("agent_notes.services.ui._safe_input",
                        lambda prompt, default="": number if prompt.startswith("Choice") else default)
    other = world.root / "elsewhere"
    other.mkdir()
    monkeypatch.chdir(other)

    capsys.readouterr()

    config("memory")

    assert "Regenerating local" not in capsys.readouterr().out
    assert not has_hook(world.project / ".claude" / "settings.json", "SessionStart",
                        Hooks.fail_open(Hooks.BRAIN_SESSION_START))


class TestOneSettingsFileUnderTwoHomes:
    """settings.json itself is a link, so two homes share one file."""

    BRAIN_HOOK = Hooks.fail_open(Hooks.BRAIN_SESSION_START)

    def _link(self, home, target):
        home.mkdir(parents=True, exist_ok=True)
        (home / "settings.json").symlink_to(target)

    def _context_commands(self, settings):
        return [h["command"] for group in json.loads(settings.read_text())["hooks"]["SessionStart"]
                for h in group["hooks"] if "agent-notes-context" in h["command"]]

    def _assert_keeps_the_install(self, settings, home):
        data = json.loads(settings.read_text())
        assert has_hook(settings, "PreToolUse", Hooks.GUARD_CREDENTIALS)
        assert has_hook(settings, "SessionStart", self.BRAIN_HOOK)
        assert data["permissions"]["allow"] and data["env"]
        [command] = self._context_commands(settings)
        assert str(home / "agent-notes-context.md") in command

    def _brain(self, world):
        return ("brain", str(world.root / "brain"))

    def test_a_move_between_two_links_to_one_file(self, world):
        shared = world.home / "dotfiles" / "settings.json"
        shared.parent.mkdir(parents=True)
        shared.write_text("{}")
        old, new = world.home / ".claude-a", world.home / ".claude-b"
        self._link(old, shared)
        self._link(new, shared)
        world.wizard(global_home=str(old), memory=self._brain(world))

        world.wizard(global_home=str(new), memory=self._brain(world))

        self._assert_keeps_the_install(shared, new)
        assert not (old / "agent-notes-context.md").exists()

    def test_a_move_out_of_another_installs_file(self, world):
        world.wizard(memory=self._brain(world))
        default = world.home / ".claude"
        self._link(world.home / ".claude-x", default / "settings.json")
        world.wizard(memory=self._brain(world), profile="x", global_home="~/.claude-x")

        world.wizard(memory=self._brain(world), profile="x", global_home="~/.claude-new")

        self._assert_keeps_the_install(default / "settings.json", default)
        assert not (world.home / ".claude-x" / "agent-notes-context.md").exists()

    def test_uninstalling_the_owner_of_the_file(self, world):
        from agent_notes.commands.install import uninstall
        a, b = world.home / ".claude-a", world.home / ".claude-b"
        world.wizard(memory=self._brain(world), profile="a", global_home="~/.claude-a")
        self._link(b, a / "settings.json")
        world.wizard(memory=self._brain(world), profile="b", global_home="~/.claude-b")

        uninstall(global_=True, profile_label="a")

        self._assert_keeps_the_install(a / "settings.json", b)
        assert not (a / "agent-notes-context.md").exists()

    def test_a_context_file_another_install_links_to_stays(self, world):
        from agent_notes.commands.install import uninstall
        a, b = world.home / ".claude-a", world.home / ".claude-b"
        world.wizard(profile="a", global_home="~/.claude-a")
        b.mkdir()
        (b / "agent-notes-context.md").symlink_to(a / "agent-notes-context.md")
        world.wizard(profile="b", global_home="~/.claude-b")

        uninstall(global_=True, profile_label="a")

        assert (b / "agent-notes-context.md").is_file()


def test_another_case_of_a_claimed_home_keeps_its_links(world):
    from agent_notes.commands.install import uninstall
    (world.home / "probe").mkdir()
    if not (world.home / "PROBE").exists():
        pytest.skip("case-sensitive filesystem")
    world.wizard(profile="p", global_home="~/.claude-case")
    world.wizard(profile="q", global_home="~/.CLAUDE-CASE")
    agents = sorted((world.home / ".claude-case" / "agents").iterdir())

    uninstall(global_=True, profile_label="q")

    assert agents and all(path.exists() for path in agents)


def test_a_relative_global_home_is_recorded_as_absolute(world, monkeypatch):
    install(global_home="rel-home", assume_yes=True)

    recorded = load_state().global_install.clis["claude"].global_home_override

    assert recorded == os.path.abspath(world.project / "rel-home")


def test_the_wizard_records_a_relative_global_home_as_absolute(world):
    world.wizard(global_home="rel-home")

    recorded = load_state().global_install.clis["claude"].global_home_override

    assert recorded == os.path.abspath(world.project / "rel-home")


class TestSyncPastAFailedInstall:
    BRAIN_HOOK = Hooks.fail_open(Hooks.BRAIN_SESSION_START)

    @pytest.fixture
    def installs(self, world):
        brain = ("brain", str(world.root / "brain"))
        world.wizard(memory=brain)
        world.wizard(memory=brain, profile="bad", global_home="~/.claude-bad")
        world.wizard(memory=brain, profile="good", global_home="~/.claude-good")
        context = world.home / ".claude-bad" / "agent-notes-context.md"
        context.unlink()
        context.mkdir()   # writing it fails
        return world

    def _good_has_brain_hook(self, world):
        return has_hook(world.home / ".claude-good" / "settings.json", "SessionStart", self.BRAIN_HOOK)

    def test_config_memory_syncs_the_rest_and_fails(self, installs, monkeypatch, capsys):
        from agent_notes.commands.wizard.review import MEMORY_OPTIONS
        number = str([value for _, value in MEMORY_OPTIONS].index("builtin") + 1)
        monkeypatch.setattr("agent_notes.services.ui._safe_input",
                            lambda prompt, default="": number if prompt.startswith("Choice") else default)

        with pytest.raises(SystemExit) as stop:
            config("memory")

        assert stop.value.code != 0
        assert not self._good_has_brain_hook(installs)
        assert ".claude-bad" in f"{stop.value.code}{capsys.readouterr().out}"

    def test_the_wizard_reports_the_failure(self, installs, capsys):
        assert installs.wizard() is False

        assert ".claude-bad" in capsys.readouterr().out
        assert not self._good_has_brain_hook(installs)

    def test_an_unreachable_project_does_not_stop_the_sync(self, world, monkeypatch):
        import contextlib
        from agent_notes.services import installer
        brain = ("brain", str(world.root / "brain"))
        world.wizard(memory=brain)
        world.wizard(memory=brain, scope="local")

        def refuse(path):
            raise PermissionError(13, "Permission denied", str(path))

        monkeypatch.setattr(contextlib, "chdir", refuse)

        with pytest.raises(installer.HookInstallError) as error:
            installer.sync_recorded_installs(load_state())

        assert str(world.project) in str(error.value)


def test_commands_for_a_project_escape_control_characters_and_skip_gone_folders(world, capsys):
    from agent_notes.domain.state import ScopeState
    world.wizard()
    odd = world.root / "a\x1b[2Jb"
    odd.mkdir()
    state = load_state()
    state.local_installs[str(odd)] = ScopeState(mode="copy")
    state.local_installs[str(world.root / "gone")] = ScopeState(mode="copy")
    record_install_state(state)
    capsys.readouterr()

    enable_plugin("cost-report")

    out = capsys.readouterr().out
    assert "\x1b[2J" not in out and "gone" not in out
    from agent_notes.services.installer import stale_text_notice
    assert "\x1b" not in "\n".join(stale_text_notice(load_state(), None))


def test_saving_on_the_config_screen_says_which_install_it_changed(world, monkeypatch):
    from agent_notes.commands import config_review
    world.wizard(profile="work", global_home="~/.claude-work")

    line = config_review.saved_message(1, config_review.InstallRef("global", None, "work"),
                                       load_state(), [])

    assert "profile work" in line and str(world.home / ".claude-work") in line
