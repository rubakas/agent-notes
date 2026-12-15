"""Built-in and Brain, the only two memory options: rendered text, legacy allow entries."""
import json
from unittest.mock import patch

import pytest

import agent_notes.config as config_mod
from agent_notes.domain.state import MemoryConfig, State
from agent_notes.memory import install as mem_install
from agent_notes.services.rendering import generate_agent_files, load_agents_config, render_globals


def render(tmp_path, memory):
    dist = tmp_path / "dist"
    with patch.dict("os.environ", {"XDG_CONFIG_HOME": str(tmp_path / "xdg")}), \
         patch.object(config_mod, "DIST_DIR", dist), \
         patch.object(config_mod, "DIST_CLAUDE_DIR", dist / "claude"), \
         patch.object(config_mod, "DIST_OPENCODE_DIR", dist / "opencode"), \
         patch.object(config_mod, "DIST_GITHUB_DIR", dist / "github"), \
         patch("agent_notes.services.user_config.load_user_config", return_value={}):
        generate_agent_files(load_agents_config(), memory=memory)
        render_globals(memory=memory)
    return dist


def test_builtin_renders_no_memory_text_and_no_empty_memory_heading(tmp_path):
    dist = render(tmp_path, MemoryConfig(backend="builtin"))
    claude_md = (dist / "claude" / "CLAUDE.md").read_text()
    assert "## Memory" not in claude_md
    lead = (dist / "opencode" / "agents" / "lead.md").read_text()
    assert "## Memory" not in lead and "agent-notes brain" not in lead
    coder = (dist / "claude" / "agents" / "coder.md").read_text()
    assert "agent-notes brain" not in coder and "{{MEMORY" not in coder
    assert "agent-notes memory" not in claude_md + lead + coder


def test_builtin_agents_carry_no_memory_section_and_no_blank_line_pile_up(tmp_path):
    dist = render(tmp_path, MemoryConfig(backend="builtin"))
    files = sorted((dist / "claude" / "agents").glob("*.md")) + [dist / "opencode" / "agents" / "lead.md"]
    assert len(files) > 15
    for f in files:
        text = f.read_text()
        assert "## Memory" not in text and "recent note" not in text, f.name
        assert "\n\n\n" not in text, f.name


def test_every_brain_agent_has_the_memory_heading_once(tmp_path):
    dist = render(tmp_path, MemoryConfig(backend="brain", path=str(tmp_path / "b")))
    guided = [f for f in sorted((dist / "claude" / "agents").glob("*.md"))
              if "{{MEMORY_READING_GUIDE}}" in (config_mod.AGENTS_DIR / f.name).read_text()]
    assert len(guided) == 18
    for f in guided:
        text = f.read_text()
        assert text.count("## Memory") == 1, f.name
        assert text.count("Do not duplicate effort.") == 1, f.name


def test_brain_renders_its_heading_once(tmp_path):
    dist = render(tmp_path, MemoryConfig(backend="brain", path=str(tmp_path / "b")))
    claude_md = (dist / "claude" / "CLAUDE.md").read_text()
    assert claude_md.count("## Memory") == 1 and "## Memory (single brain)" in claude_md
    assert f"`{tmp_path / 'b'}`" in (dist / "claude" / "agents" / "coder.md").read_text()


@pytest.fixture
def settings(tmp_path):
    return tmp_path / "settings.json"


def allow(settings):
    return json.loads(settings.read_text())["permissions"]["allow"]


def seed(settings, entries):
    settings.write_text(json.dumps({"permissions": {"allow": entries}}))


def test_legacy_allow_entries_go_and_other_entries_stay(settings, tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    old = tmp_path / "old-brain"
    obsidian = home / "Obsidian" / "agent-notes" / "projects"
    legacy = [f"{tool}({root}/**)" for tool in ("Read", "Write", "Edit") for root in (old, obsidian)]
    legacy += [f"{tool}({obsidian}/proj/**)" for tool in ("Read", "Write", "Edit")]
    keep = [f"Read({old}/proj/**)", f"Read({obsidian}/proj/deep/**)", f"Read({tmp_path}/other/**)",
            f"Write({old}x/**)", "Bash(my-tool)", "Bash(agent-notes cost-report)"]
    seed(settings, ["Bash(agent-notes memory *)", "Bash(agent-notes hook memory-bridge)", *legacy, *keep])
    state = State(memory=MemoryConfig(backend="builtin", path=str(old)))

    mem_install.install_memory_allow_entries(settings, "builtin", str(old), state)

    assert allow(settings) == keep


def test_the_default_brain_entry_goes_when_the_saved_state_is_builtin_with_no_path(settings, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    mem_install.install_memory_allow_entries(settings, "brain", "", None)
    state = State(memory=MemoryConfig(backend="builtin", path=""))

    mem_install.install_memory_allow_entries(settings, "builtin", "", state)

    assert allow(settings) == ["Bash(agent-notes brain *)"]


def test_the_remembered_brain_entry_goes_when_the_saved_state_is_builtin_with_a_path(settings, tmp_path):
    brain = tmp_path / "brain"
    mem_install.install_memory_allow_entries(settings, "brain", str(brain), None)
    assert f"Read(/{brain.resolve()}/**)" in allow(settings)
    state = State(memory=MemoryConfig(backend="builtin", path=str(brain)))

    mem_install.install_memory_allow_entries(settings, "builtin", "", state)

    assert f"Read({brain.resolve()}/**)" not in allow(settings)
    assert f"Read(/{brain.resolve()}/**)" not in allow(settings)


def test_the_home_folder_and_its_parents_are_never_a_root(settings, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    entries = [f"Read({home}/**)", f"Read({home}/code/**)", f"Read({tmp_path}/**)"]
    seed(settings, entries)
    state = State(memory=MemoryConfig(backend="builtin", path=str(home)))

    mem_install.install_memory_allow_entries(settings, "builtin", "", state)

    assert allow(settings) == entries


def test_leaving_brain_drops_its_cli_and_read_entries(settings, tmp_path):
    brain = tmp_path / "brain"
    mem_install.install_memory_allow_entries(settings, "brain", str(brain), None)
    assert allow(settings) == ["Bash(agent-notes brain *)", f"Read(/{brain.resolve()}/**)"]
    state = State(memory=MemoryConfig(backend="brain", path=str(brain)))

    mem_install.install_memory_allow_entries(settings, "builtin", str(brain), state)

    assert allow(settings) == ["Bash(agent-notes brain *)"]   # the installer purges its own Bash entries


def test_a_brain_with_the_default_folder_is_dropped_too(settings, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    mem_install.install_memory_allow_entries(settings, "brain", "", None)
    assert len(allow(settings)) == 2
    state = State(memory=MemoryConfig(backend="brain", path=""))

    mem_install.install_memory_allow_entries(settings, "builtin", "", state)

    assert allow(settings) == ["Bash(agent-notes brain *)"]


def test_the_memory_command_is_gone(monkeypatch, capsys):
    import sys
    from agent_notes import cli

    monkeypatch.setattr(sys, "argv", ["agent-notes", "memory", "list"])
    with pytest.raises(SystemExit) as exc:
        cli._main()
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_install_replaces_the_single_slash_brain_entry_an_earlier_version_wrote(settings, tmp_path):
    brain = tmp_path / "brain"
    root = brain.resolve()
    seed(settings, [f"Read({root}/**)", "Bash(my-tool)"])

    mem_install.install_memory_allow_entries(settings, "brain", str(brain), None)

    assert f"Read(/{root}/**)" in allow(settings)
    assert f"Read({root}/**)" not in allow(settings)
    assert "Bash(my-tool)" in allow(settings)


def test_switching_to_builtin_leaves_no_read_entry_for_the_brain_in_either_form(settings, tmp_path):
    brain = tmp_path / "brain"
    root = brain.resolve()
    mem_install.install_memory_allow_entries(settings, "brain", str(brain), None)
    seed(settings, allow(settings) + [f"Read({root}/**)"])
    state = State(memory=MemoryConfig(backend="brain", path=str(brain)))

    mem_install.install_memory_allow_entries(settings, "builtin", str(brain), state)

    assert not [e for e in allow(settings) if e.startswith("Read(")]


def test_the_double_slash_form_matches_the_same_roots_as_the_single_slash_form():
    exact = {"/a/brain"}
    assert mem_install._is_folder_entry("Read(/a/brain/**)", exact, "/obs")
    assert mem_install._is_folder_entry("Read(//a/brain/**)", exact, "/obs")
    assert not mem_install._is_folder_entry("Read(//some/other/place/**)", exact, "/obs")


def test_stale_brain_read_entries_lists_only_the_single_slash_form(settings, tmp_path):
    brain = tmp_path / "brain"
    root = brain.resolve()
    seed(settings, [f"Read(/{root}/**)"])
    assert mem_install.stale_brain_read_entries(settings, str(brain)) == []
    seed(settings, [f"Read({root}/**)"])
    assert mem_install.stale_brain_read_entries(settings, str(brain)) == [f"Read({root}/**)"]
