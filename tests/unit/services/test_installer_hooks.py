"""Tests for hook registration in agent_notes.services.installer."""
import json
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from agent_notes.services.settings_writer import has_hook, install_hook
from agent_notes.constants import Hooks
from agent_notes.services.installer import _install_session_hook, _uninstall_session_hook


@pytest.fixture
def mock_backend(tmp_path):
    backend = MagicMock()
    backend.global_home = tmp_path
    backend.local_dir = str(tmp_path)
    backend.name = "claude"
    backend.layout = {
        "config": "CLAUDE.md",
        "agents": "agents",
        "rules": "rules",
        "skills": "skills",
        "commands": "commands",
    }
    return backend


@pytest.fixture(autouse=True)
def patch_deps(tmp_path):
    # _install_session_hook imports these locally inside its body, so we patch
    # at the source module level rather than the installer namespace.
    with patch("agent_notes.services.session_context.write_context"), \
         patch("agent_notes.registries.skill_registry.default_skill_registry") as mock_reg, \
         patch("agent_notes.services.state_store.load_state") as mock_state, \
         patch("agent_notes.config.get_version", return_value="0.0.0-test"), \
         patch("agent_notes.services.installer.load_state") as mock_state2:
        mock_reg.return_value.all.return_value = []
        mock_state.return_value = None
        mock_state2.return_value = None
        yield


LEGACY_HOOKS = (("SessionStart", Hooks.MEMORY_BRIDGE), ("PreCompact", Hooks.PRECOMPACT_MEMORY_BRIDGE),
                ("PostToolUse", Hooks.MEMORY_BRIDGE))


def _seed_legacy_hooks(settings_path):
    for event, command in LEGACY_HOOKS:
        install_hook(settings_path, event, command)
        install_hook(settings_path, event, Hooks.fail_open(command))


class TestInstallInstallsNoMemoryHooks:
    def test_builtin_installs_no_memory_hooks(self, mock_backend, tmp_path):
        settings_path = tmp_path / "settings.json"

        _install_session_hook(mock_backend, "global", memory_backend="builtin")

        for event, command in LEGACY_HOOKS:
            assert not has_hook(settings_path, event, Hooks.fail_open(command))
        assert not has_hook(settings_path, "UserPromptSubmit", Hooks.fail_open(Hooks.BRAIN_PROMPT))


class TestInstallRegistersCostReport:
    def test_registers_stop_hook_when_cost_report_enabled(self, mock_backend, tmp_path):
        settings_path = tmp_path / "settings.json"

        with patch(
            "agent_notes.services.user_config.load_user_config",
            return_value={"enabled_plugins": {"cost-report": True}},
        ):
            _install_session_hook(mock_backend, "global", memory_backend="builtin")

        assert has_hook(settings_path, "Stop", Hooks.COST_REPORT)

    def test_no_stop_hook_when_cost_report_disabled(self, mock_backend, tmp_path):
        settings_path = tmp_path / "settings.json"

        with patch(
            "agent_notes.services.user_config.load_user_config",
            return_value={},
        ):
            _install_session_hook(mock_backend, "global", memory_backend="builtin")

        assert not has_hook(settings_path, "Stop", Hooks.COST_REPORT)


class TestInstallCleansUpLegacyMemoryBridgeHooks:
    @pytest.mark.parametrize("backend", ["builtin", "brain"])
    def test_removes_both_forms_on_all_three_events(self, mock_backend, tmp_path, backend):
        settings_path = tmp_path / "settings.json"
        _seed_legacy_hooks(settings_path)

        _install_session_hook(mock_backend, "global", memory_backend=backend)

        for event, command in LEGACY_HOOKS:
            assert not has_hook(settings_path, event, command)
            assert not has_hook(settings_path, event, Hooks.fail_open(command))


class TestUninstallRemovesAllHooks:
    def test_removes_legacy_memory_bridge(self, mock_backend, tmp_path):
        settings_path = tmp_path / "settings.json"
        _seed_legacy_hooks(settings_path)

        _uninstall_session_hook(mock_backend, "global")

        for event, command in LEGACY_HOOKS:
            assert not has_hook(settings_path, event, Hooks.fail_open(command))

    def test_removes_cost_report(self, mock_backend, tmp_path):
        settings_path = tmp_path / "settings.json"
        with patch(
            "agent_notes.services.user_config.load_user_config",
            return_value={"enabled_plugins": {"cost-report": True}},
        ):
            _install_session_hook(mock_backend, "global", memory_backend="builtin")
        assert has_hook(settings_path, "Stop", Hooks.COST_REPORT)

        _uninstall_session_hook(mock_backend, "global")

        assert not has_hook(settings_path, "Stop", Hooks.COST_REPORT)


class TestSwitchingFromBrainToBuiltin:
    def test_the_brain_cli_allow_entry_goes(self, mock_backend, tmp_path):
        settings_path = tmp_path / "settings.json"
        _install_session_hook(mock_backend, "global", memory_backend="brain", memory_path=str(tmp_path / "b"))
        assert Hooks.BRAIN_ALLOW in json.loads(settings_path.read_text())["permissions"]["allow"]

        _install_session_hook(mock_backend, "global", memory_backend="builtin")

        assert Hooks.BRAIN_ALLOW not in json.loads(settings_path.read_text())["permissions"]["allow"]
