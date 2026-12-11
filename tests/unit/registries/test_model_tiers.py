"""Tier and version ranking: the registry order and the tier rules in rules.yaml."""

from __future__ import annotations

import json

import pytest

from agent_notes.domain.model import Model
from agent_notes.registries.catalog_loader import CATALOG_DIR, _merge_rules, load_catalog
from agent_notes.registries.model_registry import ModelRegistry


def _model(model_id: str, tier=None) -> Model:
    return Model(id=model_id, label=model_id, family="claude", model_class="opus",
                 aliases={"anthropic": model_id}, tier=tier)


class TestRegistryOrder:
    def test_sorts_by_tier_then_newer_version_then_id(self):
        registry = ModelRegistry([
            _model("claude-test-1-0", 3),
            _model("claude-test-2-0", 2),
            _model("claude-test-1-5", 3),
            _model("claude-test-2-1", 2),
            _model("claude-test-b-1", 2),
            _model("claude-test-a-1", 2),
        ])
        assert [m.id for m in registry.all()] == [
            "claude-test-2-1", "claude-test-2-0", "claude-test-a-1", "claude-test-b-1",
            "claude-test-1-5", "claude-test-1-0",
        ]

    def test_models_without_a_tier_come_last(self):
        registry = ModelRegistry([_model("claude-test-9-9"), _model("claude-test-1-0", 4)])
        assert [m.id for m in registry.all()] == ["claude-test-1-0", "claude-test-9-9"]

    def test_input_order_does_not_change_the_result(self):
        models = [_model("claude-test-1-0", 2), _model("claude-test-1-1", 2), _model("claude-test-2", 2)]
        forward = [m.id for m in ModelRegistry(models).all()]
        backward = [m.id for m in ModelRegistry(list(reversed(models))).all()]
        assert forward == backward == ["claude-test-2", "claude-test-1-1", "claude-test-1-0"]


class TestVersion:
    @pytest.mark.parametrize("model_id,version", [
        ("claude-opus-5-5", (5, 5)),
        ("claude-fable-5", (5,)),
        ("gpt-6-2-astra", (6, 2)),
        ("claude-test-cache-only", ()),
    ])
    def test_version_is_the_integers_in_the_id(self, model_id, version):
        assert _model(model_id).version == version

    def test_longer_version_with_the_same_prefix_is_newer(self):
        assert _model("claude-fable-5").version < _model("claude-fable-5-1").version


def _catalog(tmp_path, ids_by_provider: dict) -> dict:
    seed = {"fetched_at": "2026-01-01T00:00:00Z", "providers": {
        provider: [{"id": mid, "display_name": mid, "price_in": 1.0} for mid in ids]
        for provider, ids in ids_by_provider.items()
    }}
    (tmp_path / "seed.json").write_text(json.dumps(seed))
    (tmp_path / "rules.yaml").write_text((CATALOG_DIR / "rules.yaml").read_text())
    return {m.id: m for m in load_catalog(catalog_dir=tmp_path, overrides_path=tmp_path / "none.yaml")}


class TestTierRules:
    def test_claude_and_codex_names_map_to_tiers(self, tmp_path):
        by_id = _catalog(tmp_path, {
            "anthropic": ["claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"],
            "openai": ["gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"],
        })
        assert [by_id[i].tier for i in ("claude-fable-5-2", "claude-opus-5-5",
                                         "claude-sonnet-5-5", "claude-haiku-5-5")] == [1, 2, 3, 4]
        assert [by_id[i].tier for i in ("gpt-6-2-astra", "gpt-6-2-sol",
                                         "gpt-6-1-terra", "gpt-6-luna")] == [1, 2, 3, 4]
        assert by_id["gpt-6-2-astra"].version == (6, 2)

    def test_new_model_in_a_known_tier_needs_no_rules_edit(self, tmp_path):
        by_id = _catalog(tmp_path, {"openai": ["gpt-7-astra"], "anthropic": ["claude-fable-6"]})
        assert by_id["gpt-7-astra"].tier == 1 and by_id["claude-fable-6"].tier == 1

    def test_id_matching_no_rule_has_no_tier(self, tmp_path):
        by_id = _catalog(tmp_path, {"openai": ["gpt-7-nova"]})
        assert by_id["gpt-7-nova"].tier is None

    def test_user_override_rules_are_checked_first(self):
        base = {"tiers": [{"match": "gpt-*-sol", "tier": 2}]}
        merged = _merge_rules(base, {"tiers": [{"match": "gpt-*-nova", "tier": 1}]})
        assert merged["tiers"] == [{"match": "gpt-*-nova", "tier": 1}, {"match": "gpt-*-sol", "tier": 2}]
