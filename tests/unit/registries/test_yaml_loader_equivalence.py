"""The registries' YAML loader (libyaml when available) loads the shipped data exactly like SafeLoader."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from agent_notes.config import PKG_DIR
from agent_notes.registries import _base

DATA_DIR = PKG_DIR / "data"
YAML_FILES = sorted([*DATA_DIR.rglob("*.yaml"), *DATA_DIR.rglob("*.yml")])


def test_data_yaml_files_are_found():
    assert YAML_FILES


@pytest.mark.parametrize("path", YAML_FILES, ids=lambda p: str(p.relative_to(DATA_DIR)))
def test_loader_matches_safe_loader(path: Path):
    text = path.read_text()
    assert _base.load_yaml_file(path) == (yaml.load(text, Loader=yaml.SafeLoader) or {})
    assert yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) == yaml.load(text, Loader=yaml.SafeLoader)
