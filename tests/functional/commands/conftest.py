import pytest

from tests.functional.commands.cleanup_world import World, build_dist_template


@pytest.fixture(scope="session")
def dist_template(tmp_path_factory):
    return build_dist_template(tmp_path_factory.mktemp("dist_template"))


@pytest.fixture
def world(tmp_path, monkeypatch, dist_template):
    return World(tmp_path, monkeypatch, dist_template)
