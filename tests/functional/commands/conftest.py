import pytest

from tests.functional.commands.cleanup_world import World


@pytest.fixture
def world(tmp_path, monkeypatch, dist_template):
    return World(tmp_path, monkeypatch, dist_template)
