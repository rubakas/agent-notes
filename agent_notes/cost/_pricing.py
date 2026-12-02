"""Load pricing data and provide cost calculation helpers."""
import math
import re
import sys
from fnmatch import fnmatch
from importlib import resources

_pricing_cache = None
_catalog_cache = None


def _load() -> dict:
    global _pricing_cache
    if _pricing_cache is None:
        text = resources.files("agent_notes.data").joinpath("pricing.yaml").read_text()
        import yaml
        _pricing_cache = yaml.safe_load(text)
    return _pricing_cache


def _build_price_table(pricing: dict) -> list:
    rows = []
    for provider in pricing.get("providers", []):
        for model in provider.get("models", []):
            patterns = model["match"] if isinstance(model["match"], list) else [model["match"]]
            rows.append((patterns, model["price"]))
    return rows


# Fallback for an id that is in neither pricing.yaml nor the catalog. Anthropic's
# lineup clusters around the Sonnet rate, so it is a defensible guess for a Claude
# id and nothing else: an OpenAI id billed at $3.00/$15.00 would be wrong by up to
# 60x and look plausible.
_ANTHROPIC_FALLBACK = {"in": 3.00, "out": 15.00, "cache_read": 0.30, "cache_write_5m": 3.75, "cache_write_1h": 6.00}

# Any other vendor's unmatched id is billed at zero rather than at a guessed
# number, so the warning is the only thing that can explain a missing cost.
_UNPRICED = {"in": 0.00, "out": 0.00, "cache_read": 0.00, "cache_write_5m": 0.00, "cache_write_1h": 0.00}

# Cache rates as multiples of the catalog's input rate, for a model with no
# pricing.yaml row. OpenAI prices cached input but does not bill cache writes.
_CLAUDE_CACHE_MULTIPLES = {"cache_read": 0.1, "cache_write_5m": 1.25, "cache_write_1h": 2.0}
_OPENAI_CACHE_MULTIPLES = {"cache_read": 0.1, "cache_write_5m": 0.0, "cache_write_1h": 0.0}

_DATE_SUFFIX = re.compile(r"-\d{8}$")


def _row_for(model_id: str):
    """The pricing.yaml price for *model_id*, or None when no row matches."""
    for patterns, price in _build_price_table(_load()):
        if any(fnmatch(model_id, p) for p in patterns):
            return price
    return None


def _catalog_models() -> dict:
    """Catalog models keyed by normalized id (dots to dashes), loaded once."""
    global _catalog_cache
    if _catalog_cache is None:
        from ..registries.model_registry import load_model_registry
        _catalog_cache = {m.id: m for m in load_model_registry().all()}
    return _catalog_cache


def _catalog_model(model_id: str):
    """The catalog model a logged id refers to: vendor prefix, dots and a date suffix ignored."""
    bare = model_id.rsplit("/", 1)[-1].replace(".", "-")
    models = _catalog_models()
    return models.get(bare) or models.get(_DATE_SUFFIX.sub("", bare))


def _catalog_price(model_id: str):
    """Base rates from the catalog with standard cache multiples, or None when it has no price."""
    model = _catalog_model(model_id)
    if model is None:
        return None
    for value in (model.price_in, model.price_out):
        if value is None or not math.isfinite(value) or value <= 0:
            return None
    multiples = _CLAUDE_CACHE_MULTIPLES if model.family == "claude" else _OPENAI_CACHE_MULTIPLES
    price = {"in": model.price_in, "out": model.price_out}
    price.update({field: round(model.price_in * m, 6) for field, m in multiples.items()})
    return price


def get_price(model_id: str) -> dict:
    row = _row_for(model_id)
    if row is not None:
        return row
    catalog = _catalog_price(model_id)
    if catalog is not None:
        sys.stderr.write(
            f"Warning: no pricing entry for model '{model_id}'; billing at the catalog base rates "
            f"(${catalog['in']}/${catalog['out']} per MTok) with standard cache multiples — "
            f"add an entry to pricing.yaml if the vendor publishes other cache rates\n"
        )
        return catalog
    if "claude" in model_id:
        sys.stderr.write(f"Warning: no pricing entry for model '{model_id}', falling back to Sonnet rates\n")
        return _ANTHROPIC_FALLBACK
    sys.stderr.write(
        f"Warning: no pricing entry for model '{model_id}'; it is not an Anthropic id, "
        f"so it is billed at $0.00 rather than at Claude rates — add an entry to pricing.yaml\n"
    )
    return _UNPRICED


def calculate_cost(
    model_id: str,
    inp: int,
    outp: int,
    cache_read: int = 0,
    cache_write_5m: int = 0,
    cache_write_1h: int = 0,
) -> float:
    p = get_price(model_id)
    # Support old pricing entries that still have a flat "cache" key
    read_rate = p.get("cache_read", p.get("cache", 0.0))
    write_5m_rate = p.get("cache_write_5m", p.get("cache", 0.0))
    write_1h_rate = p.get("cache_write_1h", p.get("cache", 0.0))
    return (
        inp * p["in"]
        + outp * p["out"]
        + cache_read * read_rate
        + cache_write_5m * write_5m_rate
        + cache_write_1h * write_1h_rate
    ) / 1_000_000


def baseline_cost(
    inp: int,
    outp: int,
    cache_read: int = 0,
    cache_write_5m: int = 0,
    cache_write_1h: int = 0,
) -> float:
    pricing = _load()
    p = pricing["baseline"]["price"]
    read_rate = p.get("cache_read", p.get("cache", 0.0))
    write_5m_rate = p.get("cache_write_5m", p.get("cache", 0.0))
    write_1h_rate = p.get("cache_write_1h", p.get("cache", 0.0))
    return (
        inp * p["in"]
        + outp * p["out"]
        + cache_read * read_rate
        + cache_write_5m * write_5m_rate
        + cache_write_1h * write_1h_rate
    ) / 1_000_000


def baseline_label() -> str:
    return _load()["baseline"]["label"]
