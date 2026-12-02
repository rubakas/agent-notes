"""model_class must track capability, not name shape.

The class globs in rules.yaml are matched against the id alone, so a glob that
only fits today's naming can put a cheap, weak model in the most expensive tier
(this is what `gpt-*` -> opus did: 10 of 13 GPT ids classed opus, spanning
$10.00 down to $0.05 per 1M input tokens). The bound below is DERIVED from the
catalog's own small-tier (haiku) prices, not a hand-picked number.
"""

from __future__ import annotations

import pytest

from agent_notes.registries.catalog_loader import CATALOG_DIR, load_catalog


PREMIUM_CLASSES = ("opus", "fable")


def _seed_models():
    return load_catalog(CATALOG_DIR)


# A premium model must cost strictly more than every small-tier model. Derived
# rather than assumed: this is what rules out the bargain tier, and it is the
# same quantity the price-inversion test below uses.
PREMIUM_MIN_PRICE_IN = max(
    m.price_in for m in _seed_models()
    if m.model_class == "haiku" and m.price_in is not None
)


@pytest.mark.parametrize("model", _seed_models(), ids=lambda m: m.id)
def test_class_is_consistent_with_price(model):
    if model.model_class in PREMIUM_CLASSES:
        assert model.price_in is not None and model.price_in > PREMIUM_MIN_PRICE_IN, (
            f"{model.id} classes {model.model_class} at ${model.price_in}/M in — "
            f"no more than the ${PREMIUM_MIN_PRICE_IN}/M small tier, so it "
            "cannot be a premium tier"
        )


def test_premium_tier_does_not_undercut_the_small_tier():
    """Price must not invert across tiers. The old form of this test allowed a
    100x spread inside the premium tier, which was a number chosen to clear the
    75x the catalog happened to have, not a defended bound."""
    premium = [m for m in _seed_models() if m.model_class in PREMIUM_CLASSES]
    prices = [m.price_in for m in premium if m.price_in is not None]
    assert prices, "no premium-classed models found"
    assert min(prices) > PREMIUM_MIN_PRICE_IN, (
        f"the cheapest premium model costs ${min(prices)}/M in, no more than "
        f"the ${PREMIUM_MIN_PRICE_IN}/M small tier: "
        + ", ".join(f"{m.id}=${m.price_in}" for m in premium)
    )


def test_size_suffixed_gpt_ids_are_the_small_tier():
    """mini and nano are the small tier in every generation — nano used to have
    no rule at all and fell through to opus."""
    by_id = {m.id: m for m in _seed_models()}
    suffixed = [m for m in by_id.values()
                if m.id.endswith("-mini") or m.id.endswith("-nano")]
    assert suffixed
    for model in suffixed:
        assert model.model_class == "haiku", (
            f"{model.id} classes {model.model_class}, expected haiku"
        )
