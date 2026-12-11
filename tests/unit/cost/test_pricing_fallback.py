"""A model with no pricing.yaml row is billed at the catalog's base rates."""
import pytest

from agent_notes.cost import _pricing
from agent_notes.domain.model import Model


def _model(model_id, family, price_in, price_out):
    return Model(id=model_id, label=model_id, family=family, model_class="opus",
                 aliases={"anthropic" if family == "claude" else "openai": model_id},
                 price_in=price_in, price_out=price_out)


@pytest.fixture()
def synthetic(monkeypatch):
    models = [
        _model("claude-test-1-0", "claude", 4.0, 20.0),
        _model("gpt-test-1-2-sol", "gpt", 2.0, 10.0),
        _model("claude-test-unpriced", "claude", None, None),
        _model("claude-test-rowed", "claude", 9.0, 90.0),
        _model("claude-test-free", "claude", 0.0, 0.0),
        _model("gpt-test-negative", "gpt", -1.0, 5.0),
        _model("claude-test-nan", "claude", float("nan"), 5.0),
    ]
    monkeypatch.setattr(_pricing, "_catalog_cache", {m.id: m for m in models})
    monkeypatch.setattr(_pricing, "_pricing_cache", {
        "baseline": {"label": "b", "price": {"in": 1, "out": 1}},
        "providers": [{"name": "Anthropic", "models": [{
            "name": "Rowed", "match": "*claude-test-rowed*",
            "price": {"in": 1.0, "out": 2.0, "cache_read": 0.5, "cache_write_5m": 1.5, "cache_write_1h": 2.5},
        }]}],
    })


def test_claude_id_bills_base_rates_with_standard_multiples(synthetic, capsys):
    price = _pricing.get_price("claude-test-1-0")

    assert price == {"in": 4.0, "out": 20.0, "cache_read": 0.4,
                     "cache_write_5m": 5.0, "cache_write_1h": 8.0}
    assert "claude-test-1-0" in capsys.readouterr().err


def test_openai_id_bills_no_cache_writes(synthetic):
    price = _pricing.get_price("gpt-test-1.2-sol")

    assert price == {"in": 2.0, "out": 10.0, "cache_read": 0.2,
                     "cache_write_5m": 0.0, "cache_write_1h": 0.0}


def test_vendor_prefix_and_date_suffix_still_find_the_catalog_model(synthetic):
    assert _pricing.get_price("github-copilot/claude-test-1.0")["in"] == 4.0
    assert _pricing.get_price("claude-test-1-0-20251101")["in"] == 4.0


def test_pricing_row_wins_over_the_catalog(synthetic, capsys):
    price = _pricing.get_price("claude-test-rowed")

    assert price["in"] == 1.0 and price["cache_read"] == 0.5
    assert capsys.readouterr().err == ""


def test_warning_names_the_model(synthetic, capsys):
    _pricing.get_price("gpt-test-1-2-sol")

    err = capsys.readouterr().err
    assert "gpt-test-1-2-sol" in err and "catalog base rates" in err


def test_id_in_neither_source_keeps_todays_fallbacks(synthetic, capsys):
    assert _pricing.get_price("claude-unlisted-9") == _pricing._ANTHROPIC_FALLBACK
    assert "Sonnet rates" in capsys.readouterr().err
    assert _pricing.get_price("gpt-unlisted-9") == _pricing._UNPRICED
    assert "$0.00" in capsys.readouterr().err


def test_catalog_model_without_a_price_keeps_todays_fallback(synthetic, capsys):
    assert _pricing.get_price("claude-test-unpriced") == _pricing._ANTHROPIC_FALLBACK
    assert "Sonnet rates" in capsys.readouterr().err


@pytest.mark.parametrize("model_id", ["claude-test-free", "claude-test-nan"])
def test_non_positive_or_non_finite_catalog_price_falls_through_to_sonnet(synthetic, capsys, model_id):
    assert _pricing.get_price(model_id) is _pricing._ANTHROPIC_FALLBACK
    assert "falling back to Sonnet rates" in capsys.readouterr().err


def test_negative_catalog_price_on_a_gpt_model_is_billed_at_zero(synthetic):
    assert _pricing.get_price("gpt-test-negative") is _pricing._UNPRICED
