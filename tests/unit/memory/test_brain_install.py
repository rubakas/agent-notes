import json
from pathlib import Path
from unittest.mock import patch

import pytest

from agent_notes.config import memory_dir_for_backend
from agent_notes.constants import Hooks
from agent_notes.domain.state import MemoryConfig, State
from agent_notes.memory import install as mem_install
from agent_notes.memory.memory_backend import get_backend
from agent_notes.services import settings_writer, state_store


@pytest.fixture
def settings(tmp_path):
    return tmp_path / "settings.json"


def hooks_of(settings, event):
    data = json.loads(settings.read_text()) if settings.exists() else {}
    return [h for entry in data.get("hooks", {}).get(event, []) for h in entry["hooks"]]


def commands(settings, event):
    return [h["command"] for h in hooks_of(settings, event)]


def allow(settings):
    return json.loads(settings.read_text()).get("permissions", {}).get("allow", [])


def test_install_hook_writes_timeout_only_when_given(settings):
    settings_writer.install_hook(settings, "SessionEnd", "cmd-a", timeout=30)
    settings_writer.install_hook(settings, "SessionEnd", "cmd-b")
    handlers = {h["command"]: h for h in hooks_of(settings, "SessionEnd")}
    assert handlers["cmd-a"]["timeout"] == 30
    assert "timeout" not in handlers["cmd-b"]


def test_brain_installs_three_hooks_with_timeouts_and_no_compaction_hook(settings):
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    by_event = {e: {h["command"]: h.get("timeout") for h in hooks_of(settings, e)}
                for e in ("SessionStart", "UserPromptSubmit", "SessionEnd", "PreCompact")}
    assert by_event["SessionStart"] == {Hooks.fail_open(Hooks.BRAIN_SESSION_START): 5}
    assert by_event["UserPromptSubmit"] == {Hooks.fail_open(Hooks.BRAIN_PROMPT): 5}
    assert by_event["SessionEnd"] == {Hooks.fail_open(Hooks.BRAIN_SESSION_END): 30}
    assert by_event["PreCompact"] == {}


def test_brain_hooks_need_the_cli_capability(settings):
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=False)
    assert commands(settings, "UserPromptSubmit") == []


def test_install_is_idempotent(settings):
    for _ in range(2):
        mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    assert commands(settings, "SessionStart") == [Hooks.fail_open(Hooks.BRAIN_SESSION_START)]


def test_brain_replaces_obsidian_hooks(settings):
    mem_install.install_memory_hooks(settings, "obsidian")
    assert commands(settings, "PreCompact") == [Hooks.fail_open(Hooks.PRECOMPACT_MEMORY_BRIDGE)]
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    assert commands(settings, "PreCompact") == []
    assert commands(settings, "SessionStart") == [Hooks.fail_open(Hooks.BRAIN_SESSION_START)]


@pytest.mark.parametrize("other", ["local", "obsidian"])
def test_leaving_brain_removes_its_hooks(settings, other):
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    mem_install.install_memory_hooks(settings, other, brain_hooks=True)
    for event in ("UserPromptSubmit", "SessionEnd"):
        assert commands(settings, event) == []
    assert Hooks.fail_open(Hooks.BRAIN_SESSION_START) not in commands(settings, "SessionStart")


def test_uninstall_removes_brain_hooks(settings):
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    mem_install.uninstall_memory_hooks(settings)
    for event in ("SessionStart", "UserPromptSubmit", "SessionEnd"):
        assert commands(settings, event) == []


def test_brain_allow_entries(settings, tmp_path):
    brain = tmp_path / "brain"
    mem_install.install_memory_allow_entries(settings, "brain", str(brain), None)
    entries = allow(settings)
    assert Hooks.BRAIN_ALLOW in entries
    assert f"Read({brain}/**)" in entries
    assert f"Write({brain}/**)" not in entries and f"Edit({brain}/**)" not in entries
    assert f"Bash({Hooks.MEMORY_BRIDGE})" not in entries


def test_brain_allow_entries_are_not_added_for_other_backends(settings):
    mem_install.install_memory_allow_entries(settings, "local", "", None)
    assert Hooks.BRAIN_ALLOW not in allow(settings)


def test_install_then_uninstall_leaves_folder_and_index(settings, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    brain = tmp_path / "brain"
    get_backend("brain").init(brain)
    mem_install.install_memory_hooks(settings, "brain", brain_hooks=True)
    mem_install.uninstall_memory_hooks(settings)
    assert (brain / "_global").is_dir() and (brain / "Review").is_dir()
    assert (tmp_path / "cache" / "agent-notes" / "brain" / "index.sqlite").is_file()


def test_memory_dir_for_brain_has_no_project_suffix(tmp_path):
    assert memory_dir_for_backend("brain", str(tmp_path / "b")) == tmp_path / "b"
    assert memory_dir_for_backend("brain", "") == Path.home() / "Obsidian" / "agent-notes-brain"


def test_state_round_trips_brain_backend(tmp_path):
    state = State(memory=MemoryConfig(backend="brain", path=str(tmp_path / "b")))
    data = state_store._state_to_dict(state)
    assert "prompt_recall" not in data["memory"]
    loaded = state_store._state_from_dict(data)
    assert (loaded.memory.backend, loaded.memory.path, loaded.memory.prompt_recall) == \
        ("brain", str(tmp_path / "b"), True)


def test_state_without_prompt_recall_key_loads_true():
    loaded = state_store._state_from_dict({"memory": {"backend": "local", "path": ""}})
    assert loaded.memory.prompt_recall is True


def test_prompt_recall_false_round_trips():
    state = State(memory=MemoryConfig(backend="brain", prompt_recall=False))
    data = state_store._state_to_dict(state)
    assert data["memory"]["prompt_recall"] is False
    assert state_store._state_from_dict(data).memory.prompt_recall is False


def test_backend_brain_is_unknown_to_the_old_registry_message():
    from agent_notes.memory.memory_backend import _REGISTRY
    saved = _REGISTRY.pop("brain")
    try:
        with pytest.raises(ValueError, match="Unknown memory backend"):
            get_backend("brain")
    finally:
        _REGISTRY["brain"] = saved


def test_config_memory_offers_brain_and_records_the_folder(tmp_path):
    from agent_notes.commands.config import _wizard_memory

    state = State()
    folder = tmp_path / "chosen"
    with patch("agent_notes.services.ui._safe_input", return_value="3"), \
         patch("agent_notes.services.ui._path_input", return_value=str(folder)), \
         patch("agent_notes.commands.config._apply_and_regenerate") as apply:
        assert _wizard_memory(state, "") is True
    apply.assert_called_once()
    assert (state.memory.backend, state.memory.path) == ("brain", str(folder))


@pytest.mark.parametrize("raw", ["relative/brain", "~", "/"])
def test_config_memory_refuses_an_unsafe_brain_folder_and_writes_nothing(raw, capsys):
    from agent_notes.commands.config import _wizard_memory

    state = State()
    with patch("agent_notes.services.ui._safe_input", return_value="3"), \
         patch("agent_notes.services.ui._path_input", return_value=raw), \
         patch("agent_notes.commands.config._apply_and_regenerate") as apply:
        assert _wizard_memory(state, "") is False
    apply.assert_not_called()
    assert state.memory.backend != "brain" and state.memory.path == ""
    assert "No changes made" in capsys.readouterr().out


def test_config_memory_menu_names_brain_preview(capsys):
    from agent_notes.commands.config import _wizard_memory

    with patch("agent_notes.services.ui._safe_input", return_value="9"):
        assert _wizard_memory(State(), "") is False
    assert "3) Brain (preview)" in capsys.readouterr().out


def test_memory_label_names_the_brain():
    from agent_notes.commands.wizard.review import memory_label

    assert memory_label(MemoryConfig(backend="brain", path="/x/brain")) == "Brain (preview) · /x/brain"


def test_memory_instructions_for_brain_point_at_brain_add():
    from agent_notes.memory.instructions import _memory_instructions, _memory_path

    state = State(memory=MemoryConfig(backend="brain", path="/x/brain"))
    assert "agent-notes brain add" in _memory_instructions(state)
    assert _memory_path(state) == "/x/brain"


def test_old_memory_commands_point_to_brain(brain_env, capsys):
    from agent_notes.memory.commands import notes

    notes.do_list()
    notes.do_show("x")
    assert capsys.readouterr().out.count("agent-notes brain") == 2
    with pytest.raises(SystemExit) as exc:
        notes.do_add("t", "b")
    assert exc.value.code == 1
    assert "agent-notes brain add" in capsys.readouterr().err


@pytest.mark.parametrize("cli,gets_brain_text", [("claude", True), ("codex", False), ("opencode", False)])
def test_brain_text_only_renders_for_clis_with_the_brain_hooks(cli, gets_brain_text):
    from agent_notes.memory.instructions import _memory_instructions, _memory_path, _memory_reading_guide
    from agent_notes.registries.cli_registry import load_registry

    backend = load_registry().get(cli)
    state = State(memory=MemoryConfig(backend="brain", path="/x/brain"))
    rendered = (_memory_instructions(state, backend), _memory_reading_guide(state, backend))
    assert any("agent-notes brain" in text for text in rendered) is gets_brain_text
    assert (_memory_path(state, backend) == "/x/brain") is gets_brain_text
    if not gets_brain_text:
        assert "native memory" in _memory_path(state, backend)
        assert "handled locally by your AI CLI" in rendered[0]
