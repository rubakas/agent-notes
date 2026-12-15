"""Tests for agent-notes models refresh / freeze command."""

from __future__ import annotations

import json
import re
import sys
import warnings
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# refresh — vendor documentation pages
# ---------------------------------------------------------------------------

_FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "vendor_docs"
_PAGES = {
    "https://platform.claude.com/docs/en/about-claude/models/overview.md": "s1_claude_models_overview.md",
    "https://platform.claude.com/docs/en/about-claude/model-deprecations.md": "s2_claude_model_deprecations.md",
    "https://developers.openai.com/codex/models.md": "s3_codex_models.md",
    "https://developers.openai.com/api/docs/pricing.md": "s4_openai_pricing.md",
}


def _fake_fetch(**replace):
    """A ``_fetch_page`` double serving the saved pages; *replace* maps a fixture
    file name to a ``(old, new)`` text substitution."""
    def fetch(url: str) -> str:
        name = _PAGES[url]
        text = (_FIXTURES / name).read_text()
        if name in replace:
            old, new = replace[name]
            assert old in text
            text = text.replace(old, new)
        return text
    return fetch


def _cache_file(cache_root: Path) -> Path:
    return cache_root / "agent-notes" / "catalog.json"


class TestRefresh:
    def test_writes_the_vendor_docs_shape(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        monkeypatch.setattr(models, "_fetch_page", _fake_fetch())
        models.refresh()

        written = json.loads(_cache_file(tmp_path).read_text())
        assert set(written) == {"schema", "fetched_at", "providers"}
        assert written["schema"] == 2
        assert set(written["providers"]) == {"anthropic", "openai"}
        fields = {"id", "display_name", "price_in", "price_out", "context_length", "deprecated"}
        for entries in written["providers"].values():
            assert entries and all(set(e) == fields for e in entries)

        by_id = {e["id"]: e for e in written["providers"]["anthropic"]}
        assert by_id["claude-fable-5-2"] == {
            "id": "claude-fable-5-2", "display_name": "Claude Fable 5.2",
            "price_in": 8.0, "price_out": 40.0, "context_length": 1_000_000, "deprecated": False,
        }
        assert by_id["claude-opus-4-5"]["deprecated"] is True
        assert by_id["claude-haiku-4-5"]["deprecated"] is False
        assert "claude-sonnet-4-5" not in by_id  # Retired on the deprecations page

        codex = {e["id"]: e for e in written["providers"]["openai"]}
        assert codex["gpt-6.2-astra"] == {
            "id": "gpt-6.2-astra", "display_name": "gpt-6.2-astra",
            "price_in": 8.0, "price_out": 40.0, "context_length": None, "deprecated": False,
        }

    def test_dry_run_writes_no_files(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        monkeypatch.setattr(models, "_fetch_page", _fake_fetch())
        models.refresh(dry_run=True)
        assert not _cache_file(tmp_path).exists(), "dry-run must write nothing"

    def test_fetch_error_exits_1_and_writes_nothing(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models

        def boom(url):
            raise TimeoutError("timed out")

        monkeypatch.setattr(models, "_fetch_page", boom)
        with pytest.raises(SystemExit) as ei:
            models.refresh()
        assert ei.value.code == 1
        assert "fetch failed" in capsys.readouterr().out
        assert not _cache_file(tmp_path).exists()

    def test_missing_anchor_names_url_and_anchor(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        monkeypatch.setattr(
            models, "_fetch_page",
            _fake_fetch(**{"s1_claude_models_overview.md": ("## All models", "## Every model")}),
        )
        with pytest.raises(SystemExit) as ei:
            models.refresh()
        assert ei.value.code == 1
        out = capsys.readouterr().out
        assert "https://platform.claude.com/docs/en/about-claude/models/overview.md" in out
        assert "## All models" in out
        assert not _cache_file(tmp_path).exists()

    def test_missing_anchor_leaves_an_existing_cache_untouched(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        _write_cache(tmp_path, {"schema": 2, "fetched_at": "2099-01-01T00:00:00Z", "providers": {}})
        before = _cache_file(tmp_path).read_text()
        from agent_notes.commands import models
        monkeypatch.setattr(
            models, "_fetch_page",
            _fake_fetch(**{"s3_codex_models.md": ("## Recommended models", "## Our picks")}),
        )
        with pytest.raises(SystemExit):
            models.refresh()
        assert _cache_file(tmp_path).read_text() == before

    def test_zero_row_provider_exits_1_and_writes_nothing(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        monkeypatch.setattr(
            models, "_fetch_page",
            _fake_fetch(**{"s3_codex_models.md": ('slug="', 'name="')}),
        )
        with pytest.raises(SystemExit) as ei:
            models.refresh()
        assert ei.value.code == 1
        assert "zero rows" in capsys.readouterr().out
        assert not _cache_file(tmp_path).exists()

    def test_oversized_page_is_a_fetch_failure(self, monkeypatch):
        from agent_notes.commands import models

        class _Big:
            def read(self, size=-1):
                return b"x" * size

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

        with patch.object(models, "_open", return_value=_Big()):
            with pytest.raises(ValueError, match="larger than"):
                models._fetch_page("https://example.invalid/page.md")

    def test_download_past_the_overall_deadline_fails(self):
        from agent_notes.commands import models

        class _Slow:
            def read(self, size=-1):
                return b"x"

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

        clock = iter(range(0, 10_000, 30))  # each read "takes" 30 s
        with patch.object(models, "_open", return_value=_Slow()), \
                patch.object(models.time, "monotonic", lambda: next(clock)):
            with pytest.raises(TimeoutError, match="took longer"):
                models._fetch_page("https://example.invalid/page.md")

    @pytest.mark.parametrize("target", [
        "http://platform.claude.com/x.md",
        "https://evil.example/x.md",
        "ftp://platform.claude.com/x.md",
    ])
    def test_redirect_off_https_or_host_is_refused(self, target):
        import urllib.error
        import urllib.request
        from agent_notes.commands import models

        handler = models._SameHostHttpsRedirect("platform.claude.com")
        req = urllib.request.Request("https://platform.claude.com/a.md")
        with pytest.raises(urllib.error.URLError, match="refused redirect"):
            handler.redirect_request(req, None, 302, "Found", {}, target)

    def test_redirect_to_a_vendor_https_host_is_followed(self):
        import urllib.request
        from agent_notes.commands import models

        handler = models._SameHostHttpsRedirect("developers.openai.com")
        req = urllib.request.Request("https://developers.openai.com/a.md")
        new = handler.redirect_request(req, None, 308, "Moved", {}, "https://learn.chatgpt.com/b.md")
        assert new.full_url == "https://learn.chatgpt.com/b.md"

    def test_non_https_url_is_refused(self):
        from agent_notes.commands import models

        with pytest.raises(ValueError, match="not an https URL"):
            models._fetch_page("http://platform.claude.com/x.md")

    def test_previously_priced_model_losing_its_price_fails_and_writes_nothing(
        self, tmp_path, monkeypatch, capsys
    ):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        monkeypatch.setattr(
            models, "_fetch_page",
            _fake_fetch(**{"s4_openai_pricing.md": ("| gpt-6-luna | $0.10 |", "| gpt-6-luna | TBD |")}),
        )
        with pytest.raises(SystemExit) as exc:
            models.refresh()
        assert exc.value.code == 1
        assert "gpt-6-luna (price_in)" in capsys.readouterr().out
        assert not _cache_file(tmp_path).exists()

    def test_an_implausible_price_counts_as_lost(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        monkeypatch.setattr(
            models, "_fetch_page",
            _fake_fetch(**{"s4_openai_pricing.md": ("| gpt-6-luna | $0.10 |", "| gpt-6-luna | $0.00 |")}),
        )
        with pytest.raises(SystemExit):
            models.refresh()
        assert "gpt-6-luna" in capsys.readouterr().out
        assert not _cache_file(tmp_path).exists()

    def test_codex_slug_without_a_price_row_keeps_a_null_price_and_warns(
        self, tmp_path, monkeypatch, capsys
    ):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        monkeypatch.setattr(
            models, "_fetch_page",
            _fake_fetch(**{"s3_codex_models.md": ('slug="gpt-6-luna"', 'slug="gpt-7-luna"')}),
        )
        models.refresh()

        written = json.loads(_cache_file(tmp_path).read_text())
        entry = next(e for e in written["providers"]["openai"] if e["id"] == "gpt-7-luna")
        assert entry["price_in"] is None and entry["price_out"] is None
        err = capsys.readouterr().err
        assert "gpt-7-luna: price_in" in err and "gpt-7-luna: price_out" in err

    def test_model_matching_no_tier_rule_warns_but_is_kept(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        monkeypatch.setattr(
            models, "_fetch_page",
            _fake_fetch(**{"s3_codex_models.md": ('slug="gpt-6-luna"', 'slug="gpt-6-nova"')}),
        )
        models.refresh()

        written = json.loads(_cache_file(tmp_path).read_text())
        assert "gpt-6-nova" in {e["id"] for e in written["providers"]["openai"]}
        err = capsys.readouterr().err
        assert "gpt-6-nova: matches no `tiers` rule" in err
        assert "gpt-6.2-astra: matches no" not in err

    def test_new_codex_slug_in_a_known_tier_resolves_with_no_rules_or_pricing_edit(
        self, tmp_path, monkeypatch, capsys
    ):
        """SC-004: a synthetic extra slug (page block plus Standard-table row) that
        matches an existing tier rule is written, warning-free, and becomes the
        codex orchestrator pick, with rules.yaml, pricing.yaml and tests untouched."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        from agent_notes.registries.catalog_loader import load_catalog
        from agent_notes.registries.cli_registry import load_registry
        from agent_notes.registries.model_registry import ModelRegistry
        from agent_notes.registries.role_registry import load_role_registry
        from agent_notes.services.model_resolver import select_model_for_role

        monkeypatch.setattr(models, "_fetch_page", _fake_fetch(**{
            "s3_codex_models.md": ("## Choosing a model",
                                   '<ModelDetails\n  slug="gpt-9-astra"\n/>\n\n## Choosing a model'),
            "s4_openai_pricing.md": ("| gpt-6.2-astra | $8.00 | $40.00 |",
                                     "| gpt-9-astra | $9.00 | $45.00 | $0.45 | - | - | - | - | - | - | - |\n"
                                     "| gpt-6.2-astra | $8.00 | $40.00 |"),
        }))
        models.refresh()
        assert capsys.readouterr().err == ""

        registry = ModelRegistry(load_catalog(overrides_path=tmp_path / "none.yaml"))
        pick, _ = select_model_for_role(
            registry.all(), load_role_registry().get("orchestrator"), load_registry().get("codex"))
        assert pick.id == "gpt-9-astra" and pick.price_in == 9.0

    def test_unknown_claude_family_warns_loads_and_changes_no_pick(self, tmp_path, monkeypatch, capsys):
        """An S1 row of a family no rule knows (no S2 row either) must not fail the
        build; it stays untiered, so no role pick moves."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        from agent_notes.registries.catalog_loader import load_catalog
        from agent_notes.registries.cli_registry import load_registry
        from agent_notes.registries.model_registry import ModelRegistry
        from agent_notes.registries.role_registry import load_role_registry
        from agent_notes.services.model_resolver import select_model_for_role

        def picks():
            registry = ModelRegistry(load_catalog(overrides_path=tmp_path / "none.yaml"))
            return {(b, r.name): select_model_for_role(registry.all(), r, load_registry().get(b))[0].id
                    for b in ("claude", "codex", "opencode") for r in load_role_registry().all()}

        monkeypatch.setattr(models, "_fetch_page", _fake_fetch())
        models.refresh()
        capsys.readouterr()
        before = picks()

        row = ("| [Claude Zephyr 6](https://platform.claude.com/docs/en/models/zephyr-6/overview)"
               " | 1M tokens | 128K tokens | $1 / MTok | $5 / MTok |\n")
        monkeypatch.setattr(models, "_fetch_page", _fake_fetch(**{
            "s1_claude_models_overview.md": ("| [Claude Fable 5.2]", row + "| [Claude Fable 5.2]"),
        }))
        models.refresh()

        err = capsys.readouterr().err
        assert "claude-zephyr-6: matches no `tiers` rule" in err
        registry = ModelRegistry(load_catalog(overrides_path=tmp_path / "none.yaml"))
        assert registry.get("claude-zephyr-6").tier is None
        assert picks() == before

    def test_prints_the_role_table_for_each_backend(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        monkeypatch.setattr(models, "_fetch_page", _fake_fetch())
        models.refresh(dry_run=True)

        out = capsys.readouterr().out
        table = out.split("Role picks (before -> after):")[1]
        for backend in ("claude", "codex", "opencode"):
            assert f"\n  {backend}\n" in table
        assert table.count(" -> ") == 12  # 4 roles x 3 backends
        assert re.search(r"orchestrator  gpt-\S+ -> gpt-6\.2-astra  \(\$8/M in\)", table)
        assert out.index("Diff:") < out.index("Role picks") < out.index("dry-run")

    def test_role_table_shows_the_change_between_old_and_new(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        from agent_notes.commands import models
        monkeypatch.setattr(models, "_fetch_page", _fake_fetch(**{
            "s1_claude_models_overview.md": ("| [Claude Fable 5.2]", "| [Claude Fable 5.2-gone]"),
        }))
        monkeypatch.setattr(models, "_load_seed", lambda *a, **k: {"providers": {}})
        models.refresh(dry_run=True)
        assert "orchestrator  — -> " in capsys.readouterr().out

    def test_provider_flag_is_gone(self, monkeypatch, capsys):
        from agent_notes import cli
        monkeypatch.setattr(sys, "argv", ["agent-notes", "models", "refresh", "--provider", "openai"])
        with pytest.raises(SystemExit) as ei:
            cli._main()
        assert ei.value.code == 2
        assert "--provider" in capsys.readouterr().err

    def test_stale_cache_is_not_the_diff_baseline(self, tmp_path, monkeypatch, capsys):
        """The old catalog is the newer of cache and seed, so a cache older than
        the seed must not appear in the diff as removed models."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        _write_cache(tmp_path, {"schema": 2, "fetched_at": "2020-01-01T00:00:00Z",
                                "providers": _CACHE_ONLY_MODEL})
        from agent_notes.commands import models
        monkeypatch.setattr(models, "_fetch_page", _fake_fetch())
        models.refresh(dry_run=True)
        assert "claude-sonnet-cache-only" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# catalog_loader — corrupt cache falls back to seed
# ---------------------------------------------------------------------------

class TestCatalogLoaderCorruptCache:
    def test_corrupt_cache_falls_back_to_seed(self, tmp_path, monkeypatch):
        """A corrupt cache emits a warning and loads from the bundled seed.json."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        cache_dir = tmp_path / "agent-notes"
        cache_dir.mkdir()
        (cache_dir / "catalog.json").write_text("{ this is not valid json !!! }")

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            from agent_notes.registries.catalog_loader import load_catalog
            models = load_catalog()

        assert len(models) > 0, "Should load from seed.json after corrupt cache"
        messages = [str(w.message) for w in caught]
        assert any("corrupt" in m.lower() or "invalid" in m.lower() for m in messages), (
            f"Expected a warning about corrupt cache. Got: {messages}"
        )

    def test_valid_cache_is_preferred_over_seed(self, tmp_path, monkeypatch):
        """A valid cache is loaded instead of seed.json."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        cache_dir = tmp_path / "agent-notes"
        cache_dir.mkdir()

        # Use an id that matches existing class/family rules (claude-* → claude family,
        # *sonnet* → sonnet class) so catalog_loader can build a Model from it.
        fake_catalog = {
            "schema": 2,
            "fetched_at": "2099-01-01T00:00:00Z",
            "providers": {
                "anthropic": [
                    {
                        "id": "claude-sonnet-99",
                        "display_name": "Claude Sonnet 99 (cache test)",
                        "created_at": "2099-01-01T00:00:00Z",
                    }
                ]
            }
        }
        (cache_dir / "catalog.json").write_text(json.dumps(fake_catalog))

        from agent_notes.registries.catalog_loader import load_catalog
        models = load_catalog()

        ids = [m.id for m in models]
        assert "claude-sonnet-99" in ids

    def test_explicit_catalog_dir_bypasses_cache(self, tmp_path, monkeypatch):
        """When catalog_dir is explicit, cache is not consulted."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))

        # Poison the cache with a different model
        cache_dir = tmp_path / "agent-notes"
        cache_dir.mkdir()
        poison = {
            "fetched_at": "2099-01-01T00:00:00Z",
            "providers": {"anthropic": [
                {"id": "poison-model", "display_name": "Poison", "created_at": None}
            ]}
        }
        (cache_dir / "catalog.json").write_text(json.dumps(poison))

        from agent_notes.config import DATA_DIR
        from agent_notes.registries.catalog_loader import load_catalog

        # Passing an explicit catalog_dir should use its seed.json, not the cache
        models = load_catalog(catalog_dir=DATA_DIR / "catalog")
        ids = [m.id for m in models]
        assert "poison-model" not in ids


# ---------------------------------------------------------------------------
# catalog_loader — the newer of cache and bundled seed wins
# ---------------------------------------------------------------------------

def _seed_fetched_at() -> str:
    from agent_notes.registries.catalog_loader import CATALOG_DIR
    return json.loads((CATALOG_DIR / "seed.json").read_text())["fetched_at"]


def _a_seed_model_id() -> str:
    """The id of a model the seed ships, so the tests name no live model."""
    from agent_notes.registries.catalog_loader import CATALOG_DIR
    seed = json.loads((CATALOG_DIR / "seed.json").read_text())
    return seed["providers"]["anthropic"][0]["id"]


def _write_cache(cache_root: Path, catalog: dict) -> None:
    cache_dir = cache_root / "agent-notes"
    cache_dir.mkdir()
    (cache_dir / "catalog.json").write_text(json.dumps(catalog))


_CACHE_ONLY_MODEL = {"anthropic": [
    {"id": "claude-sonnet-cache-only", "display_name": "Cache Only", "created_at": None},
]}


class TestCatalogFreshness:
    """A cache written by an old `models refresh` must not hide the models a
    newer package ships — that is how claude-opus-5-5 went missing from the
    install wizard on a machine with a 2026-09-09 cache."""

    def test_cache_older_than_seed_is_ignored(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        _write_cache(tmp_path, {"schema": 2, "fetched_at": "2020-01-01T00:00:00Z",
                                "providers": _CACHE_ONLY_MODEL})

        from agent_notes.registries.catalog_loader import load_catalog
        ids = [m.id for m in load_catalog()]

        assert "claude-sonnet-cache-only" not in ids
        assert _a_seed_model_id() in ids

    def test_cache_as_new_as_seed_is_used(self, tmp_path, monkeypatch):
        """A refresh run on the same snapshot the seed was frozen from is not stale."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        _write_cache(tmp_path, {"schema": 2, "fetched_at": _seed_fetched_at(),
                                "providers": _CACHE_ONLY_MODEL})

        from agent_notes.registries.catalog_loader import load_catalog
        ids = [m.id for m in load_catalog()]

        assert "claude-sonnet-cache-only" in ids

    def test_old_shape_cache_with_a_newer_fetched_at_is_ignored(self, tmp_path, monkeypatch):
        """A cache from the OpenRouter-era refresh has no schema marker: ignored however new."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        _write_cache(tmp_path, {"fetched_at": "2099-01-01T00:00:00Z",
                                "providers": _CACHE_ONLY_MODEL})

        from agent_notes.registries.catalog_loader import load_catalog
        with pytest.warns(UserWarning, match="old format"):
            ids = [m.id for m in load_catalog()]

        assert "claude-sonnet-cache-only" not in ids
        assert _a_seed_model_id() in ids

    def test_cache_without_fetched_at_loses_to_seed(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        _write_cache(tmp_path, {"schema": 2, "providers": _CACHE_ONLY_MODEL})

        from agent_notes.registries.catalog_loader import load_catalog
        ids = [m.id for m in load_catalog()]

        assert "claude-sonnet-cache-only" not in ids


# ---------------------------------------------------------------------------
# build makes no network call
# ---------------------------------------------------------------------------

class TestBuildNoNetworkCall:
    def test_build_never_calls_urlopen(self, tmp_path, monkeypatch):
        """agent-notes build must not invoke urllib.request.urlopen at all."""
        # Ensure no live cache (so catalog_loader uses seed.json)
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))

        def _forbidden(*args, **kwargs):
            raise AssertionError(
                "build() made a network call via urllib.request.urlopen — "
                "only `models refresh` may touch the network"
            )

        with patch("urllib.request.urlopen", side_effect=_forbidden):
            from agent_notes.commands.build import build
            build()  # must not raise


# ---------------------------------------------------------------------------
# freeze
# ---------------------------------------------------------------------------

class TestFreeze:
    def test_freeze_copies_cache_to_seed(self, tmp_path, monkeypatch):
        """freeze() writes the cache content to seed.json."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))

        cache_dir = tmp_path / "agent-notes"
        cache_dir.mkdir()
        fake = {"schema": 2, "fetched_at": "2099-01-01T00:00:00Z", "providers": {"anthropic": []}}
        (cache_dir / "catalog.json").write_text(json.dumps(fake))

        fake_seed = tmp_path / "seed.json"

        with patch("agent_notes.commands.models._get_seed_path", return_value=fake_seed):
            from agent_notes.commands.models import freeze
            freeze()

        written = json.loads(fake_seed.read_text())
        assert written["fetched_at"] == "2099-01-01T00:00:00Z"

    def test_freeze_refuses_an_old_shape_cache(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        _write_cache(tmp_path, {"fetched_at": "2099-01-01T00:00:00Z", "providers": {"anthropic": []}})
        fake_seed = tmp_path / "seed.json"

        with patch("agent_notes.commands.models._get_seed_path", return_value=fake_seed):
            from agent_notes.commands.models import freeze
            with pytest.raises(SystemExit) as exc_info:
                freeze()

        assert exc_info.value.code == 1
        assert not fake_seed.exists()
        assert "schema" in capsys.readouterr().out

    def test_freeze_exits_when_no_cache(self, tmp_path, monkeypatch):
        """freeze() exits with code 1 when no cache exists."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        # No cache file created

        with pytest.raises(SystemExit) as exc_info:
            from agent_notes.commands.models import freeze
            freeze()

        assert exc_info.value.code == 1
