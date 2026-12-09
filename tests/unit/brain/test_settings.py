import json
import os
from pathlib import Path

import pytest

from agent_notes.brain.settings import BrainPathError, brain_settings, validate_brain_path


@pytest.mark.parametrize("raw", ["", "relative/brain", "brain", "~", "/", "..", ".claude/x"])
def test_unsafe_or_relative_paths_are_refused(raw):
    with pytest.raises(BrainPathError):
        validate_brain_path(raw)


def test_home_ancestors_and_settings_folders_are_refused():
    home = Path.home()
    for bad in (home, home.parent, home / ".claude", home / ".claude" / "notes",
                home / ".config", home / ".config" / "x"):
        with pytest.raises(BrainPathError):
            validate_brain_path(str(bad))


def test_a_path_inside_a_git_folder_is_refused(tmp_path):
    with pytest.raises(BrainPathError):
        validate_brain_path(str(tmp_path / "repo" / ".git" / "brain"))


def test_a_path_with_spaces_is_kept_absolute_and_resolved(tmp_path):
    spaced = tmp_path / "Obsidian Vault" / "Cortex"
    assert validate_brain_path(str(spaced)) == spaced.resolve()
    assert validate_brain_path("~/Obsidian Vault/Cortex") == Path.home().resolve() / "Obsidian Vault" / "Cortex"


def test_a_stored_relative_path_raises_so_hooks_do_nothing(brain_env):
    state = Path(os.environ["XDG_CONFIG_HOME"]) / "agent-notes" / "state.json"
    state.write_text(json.dumps({"memory": {"backend": "brain", "path": "relative/brain"}}))
    with pytest.raises(BrainPathError):
        brain_settings()
