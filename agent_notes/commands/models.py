"""models command — refresh and freeze the model catalog."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from ..registries import vendor_docs
from ..registries.catalog_loader import _apply_tier, _get_cache_path, _load_seed, _normalize_openai_id


def _get_seed_path() -> Path:
    from ..config import DATA_DIR
    return DATA_DIR / "catalog" / "seed.json"


def _load_rules() -> dict:
    from ..config import DATA_DIR
    import yaml
    rules_path = DATA_DIR / "catalog" / "rules.yaml"
    return yaml.safe_load(rules_path.read_text()) or {}


def _get_version() -> str:
    from ..config import get_version
    try:
        return get_version()
    except Exception:
        return "unknown"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_FETCH_TIMEOUT_S = 30
_MAX_PAGE_BYTES = 16 * 1024 * 1024


def _fetch_page(url: str) -> str:
    """GET *url* (no auth) and return the body as text; raise if it exceeds the size cap."""
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": f"agent-notes/{_get_version()}"})
    with urllib.request.urlopen(req, timeout=_FETCH_TIMEOUT_S) as resp:
        body = resp.read(_MAX_PAGE_BYTES + 1)
    if len(body) > _MAX_PAGE_BYTES:
        raise ValueError(f"{url} is larger than {_MAX_PAGE_BYTES} bytes")
    return body.decode("utf-8")


def _warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def _print_diff(old: dict, new_catalog: dict, providers: list[str]) -> None:
    """Print a human-readable diff of model changes per provider."""
    any_change = False
    for provider in providers:
        old_entries = {e["id"]: e for e in old.get("providers", {}).get(provider, [])}
        new_entries = {e["id"]: e for e in new_catalog.get("providers", {}).get(provider, [])}

        added = sorted(eid for eid in new_entries if eid not in old_entries)
        removed = sorted(eid for eid in old_entries if eid not in new_entries)
        changed = sorted(
            eid for eid in new_entries
            if eid in old_entries and new_entries[eid] != old_entries[eid]
        )

        if not (added or removed or changed):
            print(f"  {provider}: no changes")
            continue

        any_change = True
        for eid in added:
            label = new_entries[eid].get("display_name") or eid
            print(f"  + {provider}/{eid}  ({label})")
        for eid in removed:
            label = old_entries[eid].get("display_name") or eid
            print(f"  - {provider}/{eid}  ({label})")
        for eid in changed:
            print(f"  ~ {provider}/{eid}  (updated)")


def _fetch_providers() -> tuple[dict[str, list[dict]], list[str]]:
    """Fetch S1-S4 and join them into seed entries keyed by provider."""
    pages = {url: _fetch_page(url) for url in (
        vendor_docs.CLAUDE_MODELS_URL,
        vendor_docs.CLAUDE_STATUS_URL,
        vendor_docs.CODEX_MODELS_URL,
        vendor_docs.OPENAI_PRICING_URL,
    )}
    models, w1 = vendor_docs.parse_claude_models(pages[vendor_docs.CLAUDE_MODELS_URL])
    states, w2 = vendor_docs.parse_claude_status(pages[vendor_docs.CLAUDE_STATUS_URL])
    slugs, w3 = vendor_docs.parse_codex_slugs(pages[vendor_docs.CODEX_MODELS_URL])
    prices = vendor_docs.parse_openai_prices(pages[vendor_docs.OPENAI_PRICING_URL])
    anthropic, w4 = vendor_docs.claude_entries(models, states)
    openai, w5 = vendor_docs.codex_entries(slugs, prices)
    return {"anthropic": anthropic, "openai": openai}, w1 + w2 + w3 + w4 + w5


def _untiered_warnings(providers: dict[str, list[dict]], rules: dict) -> list[str]:
    """One warning per model that no `tiers` rule matches; it is kept but never auto-selected."""
    tiers = rules.get("tiers", [])
    return [
        f"{entry['id']}: matches no `tiers` rule in rules.yaml; it will not be auto-selected"
        for entries in providers.values()
        for entry in entries
        if _apply_tier(_normalize_openai_id(entry["id"]), tiers) is None
    ]


def refresh(dry_run: bool = False) -> None:
    """Fetch the model catalog from the vendor documentation pages (keyless), show the diff, write cache.

    - ``--dry-run``  print diff but write nothing
    No credentials are used; the pages are public. A page that lost the heading or
    table the parsers read fails the refresh and leaves the cache untouched.
    """
    # The newer of cache and seed — the same precedence the runtime catalog uses.
    old_catalog = _load_seed(_get_seed_path(), use_cache=True)

    print("Fetching vendor documentation...")
    try:
        fetched, warnings = _fetch_providers()
    except vendor_docs.SourceShapeError as exc:
        print(f"  source changed — {exc.url}: missing {exc.anchor}")
        sys.exit(1)
    except Exception as exc:  # network/size failure -> loud, non-zero (CI guard)
        print(f"  fetch failed — {type(exc).__name__}: {exc}")
        sys.exit(1)

    for warning in warnings + _untiered_warnings(fetched, _load_rules()):
        _warn(warning)
    for provider, entries in fetched.items():
        print(f"  {provider}: {len(entries)} models")

    new_catalog = {"fetched_at": _now_iso(), "providers": fetched}
    print("\nDiff:")
    _print_diff(old_catalog, new_catalog, list(fetched))

    if dry_run:
        print("\n(dry-run: nothing written)")
        return

    cache_path = _get_cache_path()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(new_catalog, indent=2))
    print(f"\nWrote {cache_path}")


def freeze() -> None:
    """Promote the live cache to the bundled seed.json.

    Workflow: ``models refresh`` → review diff → ``models freeze`` → commit.
    """
    cache_path = _get_cache_path()
    if not cache_path.exists():
        print("No cache found. Run `agent-notes models refresh` first.")
        sys.exit(1)

    try:
        data = json.loads(cache_path.read_text())
    except (json.JSONDecodeError, OSError) as exc:
        print(f"Cache is invalid: {exc}")
        sys.exit(1)

    seed_path = _get_seed_path()
    seed_path.write_text(json.dumps(data, indent=2) + "\n")
    print(f"Froze cache to {seed_path}")
