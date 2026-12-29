"""A reinstall keeps the saved plugin toggles, and does not look stale afterwards."""
from agent_notes.commands.wizard.orchestrator import interactive_install
from agent_notes.services.diagnostics import check_build_freshness
from agent_notes.services.user_config import load_user_config, save_user_config


def _install_without_terminal():
    interactive_install(session_factory=lambda: None, assume_yes=True)


def test_a_reinstall_keeps_the_saved_toggle(world):
    _install_without_terminal()
    save_user_config({"enabled_plugins": {"cost-report": True}})

    _install_without_terminal()

    assert load_user_config()["enabled_plugins"]["cost-report"] is True


def test_a_fresh_install_is_not_a_stale_build(world):
    _install_without_terminal()

    issues, fixes = [], []
    check_build_freshness(issues, fixes)

    assert [i.message for i in issues if "user config" in i.message] == []
