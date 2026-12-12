"""While the brain is on, Claude Code's auto memory is off: settings.json holds autoMemoryEnabled=false."""
import json

import pytest

from agent_notes.domain.state import MemoryConfig, State
from agent_notes.memory import install as mem_install
from agent_notes.services import state_store

KEY = "autoMemoryEnabled"


@pytest.fixture
def settings(tmp_path):
    return tmp_path / "settings.json"


def data(settings):
    return json.loads(settings.read_text())


def test_brain_writes_the_key_false_and_keeps_other_settings(settings):
    settings.write_text(json.dumps({"model": "x"}))
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    assert data(settings)[KEY] is False and data(settings)["model"] == "x"


def test_brain_overwrites_a_true_value(settings):
    settings.write_text(json.dumps({KEY: True}))
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    assert data(settings)[KEY] is False


def test_a_cli_without_the_brain_hooks_gets_no_key(settings):
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=False)
    assert not settings.exists()


def test_switching_to_builtin_removes_the_key_when_the_brain_hooks_are_installed(settings):
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    mem_install.install_memory_hooks(settings, "builtin", brain_hooks=True)
    assert KEY not in data(settings)


@pytest.mark.parametrize("value", [False, True])
def test_a_builtin_install_that_was_not_brain_leaves_the_users_value(settings, value):
    settings.write_text(json.dumps({KEY: value}))
    mem_install.install_memory_hooks(settings, "builtin", brain_hooks=True)
    mem_install.install_memory_hooks(settings, "builtin", brain_hooks=True)
    assert data(settings)[KEY] is value


def test_uninstall_while_brain_is_on_removes_the_key(settings):
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    mem_install.uninstall_memory_hooks(settings)
    assert KEY not in data(settings)


def test_uninstall_without_the_brain_leaves_the_users_value(settings):
    settings.write_text(json.dumps({KEY: False}))
    mem_install.uninstall_memory_hooks(settings)
    assert data(settings)[KEY] is False


def test_a_project_file_without_the_brain_hook_keeps_the_users_key_whatever_the_global_state(
        settings, monkeypatch):
    settings.write_text(json.dumps({KEY: False}))
    monkeypatch.setattr(state_store, "load_state", lambda: State(memory=MemoryConfig(backend="brain")))
    mem_install.install_memory_hooks(settings, "builtin", brain_hooks=True)
    mem_install.uninstall_memory_hooks(settings)
    assert data(settings)[KEY] is False


def test_any_one_brain_hook_counts_as_the_brain_being_on(settings):
    from agent_notes.constants import Hooks
    from agent_notes.services import settings_writer

    settings.write_text(json.dumps({KEY: False}))
    settings_writer.install_hook(settings, "UserPromptSubmit", Hooks.fail_open(Hooks.BRAIN_PROMPT))
    mem_install.install_memory_hooks(settings, "builtin", brain_hooks=True)
    assert KEY not in data(settings)
