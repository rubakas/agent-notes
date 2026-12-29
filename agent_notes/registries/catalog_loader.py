"""Catalog loader: compose seed.json + rules.yaml + user overrides into Model objects."""

from __future__ import annotations

import fnmatch
import json
import warnings
from pathlib import Path
from typing import Optional

import yaml

from ..domain.model import Model
from ..config import DATA_DIR, cache_dir, config_dir


CATALOG_DIR = DATA_DIR / "catalog"


# Shape of what `models refresh` writes and `models freeze` copies. A cache written
# by an older refresh has other fields (scores, ranks) and must not be loaded.
SCHEMA_VERSION = 2


def _get_cache_path() -> Path:
    return cache_dir() / "catalog.json"


def _load_seed(seed_path: Path, use_cache: bool) -> dict:
    """Load seed data, preferring the XDG cache when *use_cache* is True and the
    cache is at least as new as the bundled seed.json.

    Nothing expires the cache `models refresh` writes, so without the freshness
    check a single old refresh hides every model a later package release ships.
    ``fetched_at`` is ISO-8601 UTC with a ``Z`` suffix, so it orders as text; a
    cache without one loses.
    """
    with open(seed_path) as f:
        seed = json.load(f)
    if use_cache:
        cache_path = _get_cache_path()
        if cache_path.exists():
            try:
                cache = json.loads(cache_path.read_text())
            except (json.JSONDecodeError, OSError) as e:
                warnings.warn(
                    f"Model cache at {cache_path} is corrupt ({e}); "
                    "falling back to bundled seed.json",
                    stacklevel=4,
                )
            else:
                if cache.get("schema") != SCHEMA_VERSION:
                    warnings.warn(
                        f"Model cache at {cache_path} has an old format; ignoring it and "
                        "using bundled seed.json (run `agent-notes models refresh`)",
                        stacklevel=4,
                    )
                elif (cache.get("fetched_at") or "") >= (seed.get("fetched_at") or ""):
                    return cache
    return seed


def _match(pattern: str, model_id: str) -> bool:
    return fnmatch.fnmatch(model_id, pattern)


def _apply_family(model_id: str, families: list[dict]) -> str:
    for rule in families:
        if _match(rule["match"], model_id):
            return rule["family"]
    raise ValueError(f"No family rule matched '{model_id}'")


def _apply_class(model_id: str, classes: list[dict]) -> str:
    for rule in classes:
        if _match(rule["match"], model_id):
            return rule["class"]
    raise ValueError(f"No class rule matched '{model_id}'")


def _apply_tier(model_id: str, tiers: list[dict]) -> Optional[int]:
    """First matching tier rule wins; None when no rule matches."""
    for rule in tiers:
        if _match(rule["match"], model_id):
            return rule["tier"]
    return None


def _apply_capabilities(model_id: str, capabilities: dict) -> dict[str, bool]:
    caps: dict[str, bool] = dict(capabilities.get("default", {}))
    overrides = capabilities.get("overrides") or {}
    if model_id in overrides:
        caps.update(overrides[model_id])
    return caps


def _apply_price_overrides(model_id: str, entry: dict, price_overrides: dict) -> tuple:
    """Return (price_in, price_out) for *model_id*, with rules.yaml pins winning.

    The seed is machine-refreshed and its prices gate role-budget selection, so a
    pin here must survive a refresh that reintroduces a wrong number.
    """
    override = price_overrides.get(model_id) or {}
    price_in = override.get("price_in", entry.get("price_in"))
    price_out = override.get("price_out", entry.get("price_out"))
    return price_in, price_out


def _derive_openai_label(seed_id: str) -> str:
    """Derive display label from a dotted OpenAI seed id.

    'gpt-5.5'     → 'GPT-5.5'
    'gpt-5.4'     → 'GPT-5.4'
    'gpt-5.4-mini'→ 'GPT-5.4 Mini'
    """
    rest = seed_id[len("gpt-"):]          # "5.4-mini"
    parts = rest.split("-")               # ["5.4", "mini"]
    capitalized = [
        p.capitalize() if p and p[0].isalpha() else p
        for p in parts
    ]
    return "GPT-" + " ".join(capitalized)


def _normalize_openai_id(seed_id: str) -> str:
    """'gpt-5.4-mini' → 'gpt-5-4-mini'."""
    return seed_id.replace(".", "-")


def _load_yaml(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"Invalid YAML in {path}: {e}")


def _merge_rules(base: dict, overrides: dict) -> dict:
    """Merge user-override rules onto base rules. User entries have higher priority."""
    merged: dict = dict(base)

    # families / classes / tiers: user rules are prepended (checked first)
    for key in ("families", "classes", "tiers"):
        if key in overrides:
            merged[key] = list(overrides[key]) + list(base.get(key, []))

    # alias_transforms: user wins per provider
    if "alias_transforms" in overrides:
        merged["alias_transforms"] = {
            **base.get("alias_transforms", {}),
            **overrides["alias_transforms"],
        }

    # alias_overrides: deep merge, user wins
    if "alias_overrides" in overrides:
        base_ao: dict = {k: dict(v) for k, v in base.get("alias_overrides", {}).items()}
        for provider, models in overrides["alias_overrides"].items():
            base_ao.setdefault(provider, {}).update(models)
        merged["alias_overrides"] = base_ao

    # deprecated: union
    if "deprecated" in overrides:
        merged["deprecated"] = sorted(set(base.get("deprecated", [])) | set(overrides["deprecated"]))

    # price_overrides: deep merge per model, user wins
    if "price_overrides" in overrides:
        base_po: dict = {k: dict(v) for k, v in base.get("price_overrides", {}).items()}
        for mid, prices in overrides["price_overrides"].items():
            base_po.setdefault(mid, {}).update(prices)
        merged["price_overrides"] = base_po

    # capabilities: merge default and overrides dicts
    if "capabilities" in overrides:
        base_caps = dict(base.get("capabilities", {}))
        user_caps = overrides["capabilities"]
        if "default" in user_caps:
            base_caps["default"] = {**base_caps.get("default", {}), **user_caps["default"]}
        if "overrides" in user_caps:
            base_cap_ovr = dict(base_caps.get("overrides", {}))
            for mid, caps in user_caps["overrides"].items():
                base_cap_ovr[mid] = {**base_cap_ovr.get(mid, {}), **caps}
            base_caps["overrides"] = base_cap_ovr
        merged["capabilities"] = base_caps

    return merged


def models_from_seed(seed: dict, rules: dict) -> list[Model]:
    """Build Model objects from seed data and merged rules."""
    families = rules.get("families", [])
    classes = rules.get("classes", [])
    tiers = rules.get("tiers", [])
    alias_transforms = rules.get("alias_transforms", {})
    alias_overrides = rules.get("alias_overrides", {})
    deprecated_ids: set[str] = set(rules.get("deprecated", []))
    capabilities = rules.get("capabilities", {})
    price_overrides = rules.get("price_overrides", {}) or {}

    models: list[Model] = []

    for provider, entries in seed.get("providers", {}).items():
        for entry in entries:
            seed_id: str = entry["id"]

            if provider == "anthropic":
                model_id = seed_id
                label: str = entry.get("display_name") or seed_id
            elif provider == "openai":
                model_id = _normalize_openai_id(seed_id)
                label = _derive_openai_label(seed_id)
            else:
                model_id = seed_id
                label = entry.get("display_name") or seed_id

            family = _apply_family(model_id, families)
            model_class = _apply_class(model_id, classes)

            # Build alias using the transform template
            transform = alias_transforms.get(provider, "{id}")
            alias_value = transform.format(id=model_id, seed_id=seed_id)

            # Apply per-model alias override
            provider_overrides = alias_overrides.get(provider) or {}
            if model_id in provider_overrides:
                alias_value = provider_overrides[model_id]

            aliases: dict[str, str] = {provider: alias_value}

            caps = _apply_capabilities(model_id, capabilities)
            price_in, price_out = _apply_price_overrides(model_id, entry, price_overrides)

            models.append(Model(
                id=model_id,
                label=label,
                family=family,
                model_class=model_class,
                aliases=aliases,
                capabilities=caps,
                deprecated=model_id in deprecated_ids or bool(entry.get("deprecated")),
                tier=_apply_tier(model_id, tiers),
                price_in=price_in,
                price_out=price_out,
                context_length=entry.get("context_length"),
            ))

    return models


def user_overrides_path() -> Path:
    """The user's models.yaml: in the config dir, else where it was before XDG_CONFIG_HOME
    was honoured."""
    path = config_dir() / "models.yaml"
    legacy = Path.home() / ".config" / "agent-notes" / "models.yaml"
    return legacy if not path.exists() and legacy.exists() else path


def load_catalog(
    catalog_dir: Optional[Path] = None,
    overrides_path: Optional[Path] = None,
) -> list[Model]:
    """Load seed.json + rules.yaml + optional user overrides and return Model list.

    When *catalog_dir* is None (the default), the XDG cache at
    ``~/.cache/agent-notes/catalog.json`` is preferred over the bundled seed.json
    unless its ``fetched_at`` is older than the seed's (see :func:`_load_seed`).
    A corrupt or unparseable cache falls back to seed.json with a warning.
    When *catalog_dir* is explicitly supplied, the cache is bypassed and the
    given directory's seed.json is used directly (useful for tests).
    """
    use_cache = catalog_dir is None
    if catalog_dir is None:
        catalog_dir = CATALOG_DIR

    seed_path = catalog_dir / "seed.json"
    seed = _load_seed(seed_path, use_cache=use_cache)

    rules_path = catalog_dir / "rules.yaml"
    rules = _load_yaml(rules_path)

    # Apply user overrides if present
    _overrides_path = user_overrides_path() if overrides_path is None else overrides_path
    if _overrides_path.exists():
        user_rules = _load_yaml(_overrides_path)
        rules = _merge_rules(rules, user_rules)

    return models_from_seed(seed, rules)
