"""The committed .claude-plugin/agents are the catalog's recommended pins on a blank install."""
import re
from pathlib import Path
from unittest.mock import patch

import pytest

import agent_notes.config as config_mod
from agent_notes.commands.build_plugin import plugin_pins
from agent_notes.registries.model_registry import load_model_registry
from agent_notes.services.rendering import generate_agent_files, load_agents_config

PLUGIN_AGENTS = Path(config_mod.PKG_DIR).parent / ".claude-plugin" / "agents"


def front(path: Path, key: str) -> str:
    return re.search(rf"^{key}: (.+)$", path.read_text(), re.M).group(1).strip()


def test_every_plugin_agent_pins_a_full_catalog_model():
    registry = load_model_registry()
    files = sorted(PLUGIN_AGENTS.glob("*.md"))
    assert files
    for f in files:
        model = front(f, "model")
        assert model in registry.ids(), (f.name, model)


def test_scout_agents_run_at_high_effort():
    scouts = {name for name, cfg in load_agents_config().items() if cfg.get("role") == "scout"}
    assert scouts
    for name in scouts:
        path = PLUGIN_AGENTS / f"{name}.md"
        if path.exists():
            assert front(path, "effort") == "high", name


def test_the_committed_plugin_agents_equal_a_fresh_render(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    dist = tmp_path / "dist"
    models, efforts = plugin_pins()
    with patch.object(config_mod, "DIST_DIR", dist), \
         patch("agent_notes.services.user_config.load_user_config", return_value={}):
        generate_agent_files(load_agents_config(), role_models=models, role_efforts=efforts, fresh=True)
    rendered = {f.name: f.read_text() for f in (dist / "claude" / "agents").glob("*.md") if f.name != "lead.md"}
    committed = {f.name: f.read_text() for f in PLUGIN_AGENTS.glob("*.md")}
    assert committed == rendered


def test_no_plugin_agent_carries_a_home_path_or_memory_text():
    for f in PLUGIN_AGENTS.glob("*.md"):
        text = f.read_text()
        assert "/Users/" not in text and "## Memory" not in text and "agent-notes brain" not in text, f.name


def test_the_scout_override_comes_from_the_plugin_yaml():
    _, efforts = plugin_pins()
    assert efforts["claude"]["scout"] == "high"
