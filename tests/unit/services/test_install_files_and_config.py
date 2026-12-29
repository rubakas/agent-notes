"""Plan counting, atomic writes, the config directory and the reinstall advice."""
import json
import os
from collections import Counter

import pytest

import agent_notes.config as config
from agent_notes.services.install_plan import plan_install


@pytest.mark.parametrize("scope", ["global", "local"])
def test_the_plan_lists_every_target_once(scope):
    targets = Counter((str(a.dst), str(a.src)) for a in plan_install(scope, selected_clis={"claude"}))

    assert [t for t, count in targets.items() if count > 1] == []
    assert any("/skills/" in dst for dst, _src in targets)


def test_an_interrupted_write_keeps_the_old_config(tmp_path, monkeypatch):
    from agent_notes.services.user_config import save_user_config

    path = tmp_path / "config.yaml"
    path.write_text("kept: true\n")

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        save_user_config({"new": 1}, path)

    assert path.read_text() == "kept: true\n"
    assert list(tmp_path.iterdir()) == [path]


def test_a_linked_config_stays_a_link(tmp_path):
    from agent_notes.services.user_config import save_user_config

    real = tmp_path / "dotfiles.yaml"
    real.write_text("a: 1\n")
    link = tmp_path / "config.yaml"
    link.symlink_to(real)

    save_user_config({"a": 2}, link)

    assert link.is_symlink() and real.read_text() == "a: 2\n"


def test_freeze_does_not_truncate_the_seed_on_failure(tmp_path, monkeypatch):
    from agent_notes.commands import models

    cache = tmp_path / "catalog.json"
    cache.write_text(json.dumps({"schema": models.SCHEMA_VERSION, "providers": {}}))
    seed = tmp_path / "seed.json"
    seed.write_text("old")
    monkeypatch.setattr(models, "_get_cache_path", lambda: cache)
    monkeypatch.setattr(models, "_get_seed_path", lambda: seed)
    monkeypatch.setattr(os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))

    with pytest.raises(OSError):
        models.freeze()

    assert seed.read_text() == "old"


def test_model_overrides_are_read_from_the_xdg_config_dir(tmp_path, monkeypatch):
    from agent_notes.registries import catalog_loader

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "agent-notes").mkdir()
    override = tmp_path / "agent-notes" / "models.yaml"
    override.write_text("price_overrides: {}\n")
    read = []
    original = catalog_loader.yaml.safe_load

    def spy(stream):
        read.append(getattr(stream, "name", ""))
        return original(stream)

    monkeypatch.setattr(catalog_loader.yaml, "safe_load", spy)
    real_read = catalog_loader.Path.read_text

    def track(self, *a, **kw):
        read.append(str(self))
        return real_read(self, *a, **kw)

    monkeypatch.setattr(catalog_loader.Path, "read_text", track)

    catalog_loader.load_catalog(config.DATA_DIR / "catalog")

    assert str(override) in read


def test_reconfigure_is_accepted_but_not_advertised(monkeypatch, capsys):
    import sys
    from agent_notes import cli

    monkeypatch.setattr(sys, "argv", ["agent-notes", "install", "--help"])
    with pytest.raises(SystemExit):
        cli.main()

    assert "--reconfigure" not in capsys.readouterr().out


def test_a_link_planted_at_the_temp_name_is_not_written_through(tmp_path):
    """The name is predictable and a repository can commit a link there."""
    from agent_notes.services.state_store import atomic_write_text

    outside = tmp_path / "outside"
    outside.write_text("untouched")
    target = tmp_path / "file.md"
    (tmp_path / f".file.md.{os.getpid()}.tmp").symlink_to(outside)

    with pytest.raises(FileExistsError):
        atomic_write_text(target, "new")

    assert outside.read_text() == "untouched"
    assert not target.exists()


def test_the_temp_file_is_private_until_it_gets_its_final_mode(tmp_path, monkeypatch):
    from agent_notes.services.state_store import atomic_write_text

    seen = []
    real = os.fdopen
    monkeypatch.setattr(os, "fdopen", lambda fd, *a, **kw: (seen.append(os.fstat(fd).st_mode & 0o777),
                                                            real(fd, *a, **kw))[1])
    old = os.umask(0o022)
    try:
        atomic_write_text(tmp_path / "new", "x")
    finally:
        os.umask(old)

    assert seen == [0o600]
    assert (tmp_path / "new").stat().st_mode & 0o777 == 0o644
