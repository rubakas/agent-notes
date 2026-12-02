"""Invariants of the committed catalog (seed.json + rules.yaml).

They hold for any valid catalog, so a refresh never needs a test edit, and none of
them names a live model id. A refresh that breaks one fails here instead of at
the first `agent-notes build`.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_notes.registries.catalog_loader import CATALOG_DIR, load_catalog
from agent_notes.registries.cli_registry import load_registry
from agent_notes.registries.model_registry import ModelRegistry
from agent_notes.registries.role_registry import load_role_registry
from agent_notes.services.model_resolver import select_model_for_role

# A path that cannot exist, so the developer's own models.yaml is never merged in.
_NO_USER_OVERRIDES = Path(__file__).parent / "no-such-user-overrides.yaml"

SEED_FIELDS = {"id", "display_name", "price_in", "price_out", "context_length", "deprecated"}


def _models():
    return load_catalog(CATALOG_DIR, overrides_path=_NO_USER_OVERRIDES)


def _seed():
    return json.loads((CATALOG_DIR / "seed.json").read_text())


def test_seed_has_exactly_the_vendor_docs_shape():
    seed = _seed()
    assert set(seed) == {"schema", "fetched_at", "providers"}
    assert seed["schema"] == 2
    for provider, entries in seed["providers"].items():
        assert entries, f"{provider} has no models"
        for entry in entries:
            assert set(entry) == SEED_FIELDS, f"{provider}/{entry.get('id')}: {sorted(entry)}"


def test_every_model_has_a_tier_and_a_parsable_version():
    for model in _models():
        assert model.tier is not None, f"{model.id} matches no `tiers` rule in rules.yaml"
        assert model.version, f"{model.id} has no integer version in its id"


def test_every_model_has_a_price():
    """An unpriced model is never auto-selected, so one in the seed is dead weight."""
    unpriced = [m.id for m in _models() if m.price_in is None or m.price_out is None]
    assert not unpriced, f"models without a price: {unpriced}"


@pytest.mark.parametrize("backend_name", ["claude", "codex", "opencode"])
def test_every_role_resolves_to_a_priced_model_within_budget(backend_name):
    registry = ModelRegistry(_models())
    backend = load_registry().get(backend_name)
    for role in load_role_registry().all():
        model, resolved = select_model_for_role(registry.all(), role, backend)
        where = f"{backend_name}/{role.name}"
        assert model is not None and resolved is not None, f"{where} resolves to no model"
        assert not model.deprecated, f"{where} resolved to deprecated {model.id}"
        assert model.tier is not None, f"{where} resolved to untiered {model.id}"
        assert model.price_in is not None, f"{where} resolved to unpriced {model.id}"
        if role.budget is not None:
            assert model.price_in <= role.budget, (
                f"{where}: {model.id} costs ${model.price_in}/M in, over the ${role.budget}/M budget"
            )
