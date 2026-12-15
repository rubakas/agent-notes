"""The restated rule block lands in every agent body, and no backend renders a Discoveries section."""
import tomllib

import pytest

import agent_notes.config as config_mod
from agent_notes.config import AGENTS_DIR
from agent_notes.domain.state import MemoryConfig
from agent_notes.services.rendering import generate_agent_files, load_agents_config

RULES = (AGENTS_DIR / "shared" / "agent_rules.md").read_text().strip()
DISCOVERY_WRITERS = (
    "coder", "test-writer", "test-runner", "devops", "tech-writer", "integrations", "refactorer",
)


def _render(tmp_path, backend, vault=None):
    dist = tmp_path / "dist"
    memory = MemoryConfig(backend=backend, path=str(vault) if vault else "")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
        mp.setattr(config_mod, "DIST_DIR", dist)
        mp.setattr("agent_notes.services.user_config.load_user_config", lambda *a, **k: {})
        generate_agent_files(load_agents_config(), memory=memory)
    return dist


@pytest.fixture(scope="module")
def local_dist(tmp_path_factory):
    return _render(tmp_path_factory.mktemp("local"), "builtin")


@pytest.fixture(scope="module")
def brain_dist(tmp_path_factory):
    vault = tmp_path_factory.mktemp("brain-folder")
    return _render(tmp_path_factory.mktemp("brain"), "brain", vault)


def test_rule_block_is_at_most_25_lines():
    assert len(RULES.splitlines()) <= 25


def test_claude_coder_restates_credentials_and_attribution(local_dist):
    text = (local_dist / "claude" / "agents" / "coder.md").read_text()
    assert "Credentials — absolute" in text and "Never read, open, cat, grep" in text
    assert "No AI attribution — absolute" in text and "Co-Authored-By" in text


def test_every_claude_agent_gets_the_block_exactly_once(local_dist):
    files = sorted((local_dist / "claude" / "agents").glob("*.md"))
    assert files
    for f in files:
        text = f.read_text()
        assert text.count(RULES) == 1, f.name
        assert text.count("\n\n## Rules that always apply") == 1, f.name
        assert "<!-- include:" not in text, f.name


def test_opencode_and_codex_agents_get_the_block_once(local_dist):
    opencode = sorted((local_dist / "opencode" / "agents").glob("*.md"))
    codex = sorted((local_dist / "codex" / "agents").iterdir())
    assert opencode and codex
    for f in opencode:
        expected = 0 if f.stem == "lead" else 1
        assert f.read_text().count(RULES) == expected, f.name
    for f in codex:
        body = tomllib.loads(f.read_text())["developer_instructions"]
        assert body.count("\n\n## Rules that always apply") == 1, f.name


@pytest.mark.parametrize("name", DISCOVERY_WRITERS)
def test_no_backend_renders_a_discoveries_section(local_dist, brain_dist, name):
    for dist in (local_dist, brain_dist):
        text = (dist / "claude" / "agents" / f"{name}.md").read_text()
        assert "## Discoveries" not in text
        assert "Report discoveries" not in text


@pytest.mark.parametrize("name", DISCOVERY_WRITERS)
def test_local_render_ends_with_a_single_newline(local_dist, name):
    text = (local_dist / "claude" / "agents" / f"{name}.md").read_text()
    assert text == text.rstrip() + "\n"
