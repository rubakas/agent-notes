"""The package metadata that needs no build: entry points, dynamic version, the VERSION file."""
import re
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_pyproject_declares_agent_notes_entry_point():
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_bytes().decode())
    scripts = data["project"]["scripts"]
    assert scripts["agent-notes"] == "agent_notes.cli:main"


def test_pyproject_dynamic_version():
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_bytes().decode())
    assert "version" in data["project"]["dynamic"]


def test_version_file_is_a_three_part_version():
    assert re.fullmatch(r"\d+\.\d+\.\d+", (REPO_ROOT / "agent_notes" / "VERSION").read_text().strip())
