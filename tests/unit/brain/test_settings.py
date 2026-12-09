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


def test_a_differently_cased_home_folder_is_still_refused():
    home = Path.home()
    for bad in (home / ".CLAUDE", home / ".Config" / "x", home / ".SSH"):
        with pytest.raises(BrainPathError):
            validate_brain_path(str(bad))


@pytest.mark.parametrize("folder", [".ssh", ".aws", ".gnupg", ".kube", "Library"])
def test_credential_and_system_folders_in_home_are_refused(folder):
    with pytest.raises(BrainPathError):
        validate_brain_path(str(Path.home() / folder / "brain"))


@pytest.mark.parametrize("raw", ["/tmp/brain*", "/tmp/br?in", "/tmp/[ab]/x", "/tmp/a\0b"])
def test_glob_characters_and_nul_are_refused(raw):
    with pytest.raises(BrainPathError):
        validate_brain_path(raw)


def test_a_resolve_failure_becomes_a_brain_path_error(monkeypatch):
    def boom(self, *a, **k):
        raise RuntimeError("symlink loop")
    monkeypatch.setattr(Path, "resolve", boom)
    with pytest.raises(BrainPathError):
        validate_brain_path("/tmp/x/brain")


def test_regenerate_index_validates_the_path():
    from agent_notes.memory.memory_backend import get_backend
    with pytest.raises(BrainPathError):
        get_backend("brain").regenerate_index(Path("relative/brain"))
