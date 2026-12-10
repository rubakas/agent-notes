"""Tests for individual build command functions in isolation."""
import importlib
import json
import pytest
from pathlib import Path
from unittest.mock import patch

# Must use importlib because agent_notes.commands exports a `build` function
# at package level, shadowing the submodule when accessed via attribute lookup.
_build_mod = importlib.import_module("agent_notes.commands.build")



def test_copy_skills_copies_all_skill_dirs(tmp_path):
    """copy_skills() should copy every skill directory to dist/skills/."""
    skills_src = tmp_path / "skills"
    skill_a = skills_src / "alpha"
    skill_b = skills_src / "beta"
    skill_a.mkdir(parents=True)
    skill_b.mkdir(parents=True)
    (skill_a / "SKILL.md").write_text("---\nname: alpha\n---\n")
    (skill_b / "SKILL.md").write_text("---\nname: beta\n---\n")

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()

    import agent_notes.config as config_mod

    def fake_find_skill_dirs():
        return sorted(d for d in skills_src.iterdir() if d.is_dir() and (d / "SKILL.md").exists())

    with patch.object(_build_mod, "DIST_DIR", dist_dir), \
         patch.object(config_mod, "find_skill_dirs", fake_find_skill_dirs):
        copied = _build_mod.copy_skills()

    assert len(copied) == 2
    names = {p.name for p in copied}
    assert "alpha" in names
    assert "beta" in names


def _copy_with_wip_skill(tmp_path, monkeypatch, enable=None):
    skills_src = tmp_path / "skills"
    for name, extra in (("stable", ""), ("wipped", "stability: wip\n")):
        (skills_src / name).mkdir(parents=True)
        (skills_src / name / "SKILL.md").write_text(f"---\nname: {name}\n{extra}---\n")
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    if enable is None:
        monkeypatch.delenv("AGENT_NOTES_ENABLE_WIP", raising=False)
    else:
        monkeypatch.setenv("AGENT_NOTES_ENABLE_WIP", enable)

    import agent_notes.config as config_mod

    def fake_find_skill_dirs():
        return sorted(d for d in skills_src.iterdir() if d.is_dir() and (d / "SKILL.md").exists())

    with patch.object(_build_mod, "DIST_DIR", dist_dir), \
         patch.object(config_mod, "find_skill_dirs", fake_find_skill_dirs):
        return {p.name for p in _build_mod.copy_skills()}


def test_copy_skills_skips_wip_skills(tmp_path, monkeypatch):
    assert _copy_with_wip_skill(tmp_path, monkeypatch) == {"stable"}


def test_copy_skills_ships_a_wip_skill_the_override_names(tmp_path, monkeypatch):
    assert _copy_with_wip_skill(tmp_path, monkeypatch, enable="wipped") == {"stable", "wipped"}


def test_no_shipped_skill_is_wip_by_accident(monkeypatch):
    from agent_notes.config import find_skill_dirs

    monkeypatch.delenv("AGENT_NOTES_ENABLE_WIP", raising=False)
    hidden = sorted(d.name for d in find_skill_dirs() if not _build_mod._skill_is_visible(d))
    assert hidden == [], "a skill left at stability: wip is not built or installed by default"


def test_copy_global_files_returns_list_of_paths(tmp_path):
    """copy_global_files() should return a list of Path objects without error."""
    result = _build_mod.copy_global_files()
    assert isinstance(result, list)
    for item in result:
        assert isinstance(item, Path)


# --- One-line build summary (replaces the per-file listing) ---

class TestFormatBuildSummary:
    def test_basic_summary(self):
        assert _build_mod.format_build_summary(96, 13748, 4) == \
            "Generated 96 files (13,748 lines) across 4 CLIs"

    def test_singular_forms(self):
        assert _build_mod.format_build_summary(1, 340, 1) == \
            "Generated 1 file (340 lines) across 1 CLI"

    def test_thousands_separator(self):
        assert "(1,000,000 lines)" in _build_mod.format_build_summary(2, 1_000_000, 2)


class TestCountDistClis:
    def test_counts_distinct_cli_dirs_only(self, tmp_path):
        dist = tmp_path / "dist"
        files = [
            dist / "claude" / "agents" / "coder.md",
            dist / "claude" / "CLAUDE.md",
            dist / "opencode" / "AGENTS.md",
            dist / "rules" / "safety.md",    # not a CLI dir
            dist / "skills" / "git" / "SKILL.md",  # not a CLI dir
        ]
        cli_names = {"claude", "opencode", "codex", "copilot"}
        assert _build_mod.count_dist_clis(files, dist, cli_names) == 2

    def test_ignores_files_outside_dist(self, tmp_path):
        dist = tmp_path / "dist"
        files = [tmp_path / "elsewhere" / "claude" / "x.md"]
        assert _build_mod.count_dist_clis(files, dist, {"claude"}) == 0

    def test_empty_file_list(self, tmp_path):
        assert _build_mod.count_dist_clis([], tmp_path / "dist", {"claude"}) == 0
