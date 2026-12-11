"""Unit tests for agent_notes.memory.instructions."""
import pytest
from unittest.mock import MagicMock

from agent_notes.memory.instructions import _memory_instructions, _memory_reading_guide


def _make_state(backend: str, path: str = "/brain"):
    st = MagicMock()
    st.memory.backend = backend
    st.memory.path = path
    return st


class TestBuiltinRendersNothing:
    @pytest.mark.parametrize("render", [_memory_instructions, _memory_reading_guide])
    def test_builtin_text_is_empty(self, render):
        assert render(_make_state("builtin")) == ""

    @pytest.mark.parametrize("render", [_memory_instructions, _memory_reading_guide])
    def test_none_state_text_is_empty(self, render):
        assert render(None) == ""


class TestBrain:
    def test_instructions_name_the_brain_cli(self):
        result = _memory_instructions(_make_state("brain"))

        assert result.startswith("## Memory (single brain)")
        assert "agent-notes brain add" in result
        assert "agent-notes memory" not in result

    def test_reading_guide_names_the_folder_and_search(self):
        result = _memory_reading_guide(_make_state("brain", "/my/brain"))

        assert "`/my/brain`" in result
        assert "agent-notes brain search" in result
