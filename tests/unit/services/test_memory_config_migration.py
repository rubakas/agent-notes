"""Tests for MemoryConfig: two backends, old values load as built-in, the path is kept."""
import pytest

from agent_notes.services.state_store import _state_from_dict, _state_to_dict
from agent_notes.domain.state import MemoryConfig, State


def _load(memory: dict):
    return _state_from_dict({"source_path": "", "source_commit": "", "global": None, "local": {},
                             "memory": memory})


class TestMemoryConfigMigration:
    @pytest.mark.parametrize("old", ["local", "obsidian", "none", "wiki", "", "surprise"])
    def test_old_and_unknown_backends_load_as_builtin(self, old):
        assert _load({"backend": old, "path": ""}).memory.backend == "builtin"

    def test_missing_memory_block_loads_as_builtin(self):
        assert _state_from_dict({}).memory.backend == "builtin"

    def test_brain_loads_as_brain(self):
        assert _load({"backend": "brain", "path": "/b"}).memory.backend == "brain"

    @pytest.mark.parametrize("backend", ["brain", "builtin"])
    def test_a_brain_or_builtin_path_is_kept(self, backend):
        assert _load({"backend": backend, "path": "/b"}).memory.path == "/b"

    @pytest.mark.parametrize("old", ["local", "obsidian", "none", "wiki", "", "surprise"])
    def test_the_path_of_an_old_backend_is_dropped(self, old):
        assert _load({"backend": old, "path": "/vault/projects"}).memory.path == ""

    def test_an_old_strategy_key_is_ignored(self):
        loaded = _load({"backend": "obsidian", "path": "/v", "strategy": "per-project"})
        assert not hasattr(loaded.memory, "strategy")

    def test_fresh_memory_config_is_builtin(self):
        assert MemoryConfig().backend == "builtin"

    def test_the_next_save_stores_builtin_and_no_strategy(self):
        data = _state_to_dict(_load({"backend": "obsidian", "path": "/v", "strategy": "per-project"}))
        assert data["memory"] == {"backend": "builtin", "path": ""}
