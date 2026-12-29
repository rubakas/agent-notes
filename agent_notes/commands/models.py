"""models command — refresh and freeze the model catalog."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from ..services.state_store import atomic_write_text
from ..registries import vendor_docs
from ..registries.catalog_loader import SCHEMA_VERSION, _apply_tier, _get_cache_path, _load_seed, _normalize_openai_id, models_from_seed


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
_FETCH_DEADLINE_S = 60
_MAX_PAGE_BYTES = 16 * 1024 * 1024
_CHUNK_BYTES = 64 * 1024


# Hosts a vendor page may legitimately redirect to besides the one asked for:
# the Codex models page now lives at learn.chatgpt.com.
_VENDOR_HOSTS = frozenset({"platform.claude.com", "developers.openai.com", "learn.chatgpt.com"})


class _SameHostHttpsRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects only over https, to the host the request started at or a vendor host."""

    def __init__(self, host: str):
        self._hosts = _VENDOR_HOSTS | {host}

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlparse(urllib.parse.urljoin(req.full_url, newurl))
        if target.scheme != "https" or target.hostname not in self._hosts:
            raise urllib.error.URLError(f"refused redirect to {target.scheme}://{target.hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(req: urllib.request.Request):
    host = urllib.parse.urlparse(req.full_url).hostname
    return urllib.request.build_opener(_SameHostHttpsRedirect(host)).open(req, timeout=_FETCH_TIMEOUT_S)


def _fetch_page(url: str) -> str:
    """GET *url* (no auth) and return the body as text.

    Raises when the body exceeds the size cap, the download takes longer than the
    overall deadline, or a redirect leaves https or the original host.
    """
    if urllib.parse.urlparse(url).scheme != "https":
        raise ValueError(f"{url} is not an https URL")
    req = urllib.request.Request(url, headers={"User-Agent": f"agent-notes/{_get_version()}"})
    deadline = time.monotonic() + _FETCH_DEADLINE_S
    chunks: list[bytes] = []
    total = 0
    with _open(req) as resp:
        while True:
            chunk = resp.read(_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > _MAX_PAGE_BYTES:
                raise ValueError(f"{url} is larger than {_MAX_PAGE_BYTES} bytes")
            if time.monotonic() > deadline:
                raise TimeoutError(f"{url} took longer than {_FETCH_DEADLINE_S}s to download")
            chunks.append(chunk)
    return b"".join(chunks).decode("utf-8")


def _warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def _print_diff(old: dict, new_catalog: dict, providers: list[str]) -> None:
    """Print a human-readable diff of model changes per provider."""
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
    prices, w6 = vendor_docs.parse_openai_prices(pages[vendor_docs.OPENAI_PRICING_URL])
    anthropic, w4 = vendor_docs.claude_entries(models, states)
    openai, w5 = vendor_docs.codex_entries(slugs, prices)
    return {"anthropic": anthropic, "openai": openai}, w1 + w2 + w3 + w4 + w5 + w6


_ROLE_TABLE_BACKENDS = ("claude", "codex", "opencode")


def _role_picks(catalog: dict, rules: dict) -> dict[tuple[str, str], tuple[str, Optional[float]]]:
    """(backend, role) -> (model alias, price_in) the resolver picks on *catalog*.

    A role with no pick, or a catalog the rules cannot load, gives ("—", None).
    """
    from ..registries.cli_registry import load_registry
    from ..registries.model_registry import ModelRegistry
    from ..registries.role_registry import load_role_registry
    from ..services.model_resolver import select_model_for_role

    roles = load_role_registry().all()
    backends = load_registry()
    try:
        models = ModelRegistry(models_from_seed(catalog, rules)).all()
    except (ValueError, KeyError, TypeError):
        models = []
    picks = {}
    for backend_name in _ROLE_TABLE_BACKENDS:
        for role in roles:
            with contextlib.redirect_stderr(io.StringIO()):  # the deprecated-widening warning
                model, resolved = select_model_for_role(models, role, backends.get(backend_name))
            picks[(backend_name, role.name)] = (resolved[1], model.price_in) if model else ("—", None)
    return picks


def _print_role_table(old_catalog: dict, new_catalog: dict, rules: dict) -> None:
    """Print each role's pick per backend, before and after this refresh."""
    from ..registries.role_registry import load_role_registry

    before, after = _role_picks(old_catalog, rules), _role_picks(new_catalog, rules)
    print("\nRole picks (before -> after):")
    for backend_name in _ROLE_TABLE_BACKENDS:
        print(f"  {backend_name}")
        for role in load_role_registry().all():
            old_id, _ = before[(backend_name, role.name)]
            new_id, price = after[(backend_name, role.name)]
            cost = "" if price is None else f"  (${price:g}/M in)"
            print(f"    {role.name:<13} {old_id} -> {new_id}{cost}")


def _untiered_warnings(providers: dict[str, list[dict]], rules: dict) -> list[str]:
    """One warning per model that no `tiers` rule matches; it is kept but never auto-selected."""
    tiers = rules.get("tiers", [])
    return [
        f"{entry['id']}: matches no `tiers` rule in rules.yaml; it will not be auto-selected"
        for entries in providers.values()
        for entry in entries
        if _apply_tier(_normalize_openai_id(entry["id"]), tiers) is None
    ]


def _price_regressions(old: dict, new: dict) -> list[str]:
    """Ids priced in *old* that come back from *new* with no price_in or price_out."""
    old_priced = {
        e["id"]: e for entries in old.get("providers", {}).values() for e in entries
    }
    lost = []
    for entries in new.get("providers", {}).values():
        for entry in entries:
            before = old_priced.get(entry["id"])
            if before is None:
                continue
            for field in ("price_in", "price_out"):
                if before.get(field) is not None and entry.get(field) is None:
                    lost.append(f"{entry['id']} ({field})")
    return lost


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

    rules = _load_rules()
    for warning in warnings + _untiered_warnings(fetched, rules):
        _warn(warning)
    for provider, entries in fetched.items():
        print(f"  {provider}: {len(entries)} models")

    lost = _price_regressions(old_catalog, {"providers": fetched})
    if lost:
        print(f"  price lost — previously priced, now unpriced: {', '.join(lost)}")
        print("  The vendor page format may have changed; nothing written.")
        sys.exit(1)

    new_catalog = {"schema": SCHEMA_VERSION, "fetched_at": _now_iso(), "providers": fetched}
    print("\nDiff:")
    _print_diff(old_catalog, new_catalog, list(fetched))
    _print_role_table(old_catalog, new_catalog, rules)

    if dry_run:
        print("\n(dry-run: nothing written)")
        return

    cache_path = _get_cache_path()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(cache_path, json.dumps(new_catalog, indent=2))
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

    if not isinstance(data, dict) or data.get("schema") != SCHEMA_VERSION:
        print(f"Cache has schema {data.get('schema') if isinstance(data, dict) else None!r}, expected {SCHEMA_VERSION}. "
              "Run `agent-notes models refresh` first.")
        sys.exit(1)

    seed_path = _get_seed_path()
    atomic_write_text(seed_path, json.dumps(data, indent=2) + "\n")
    print(f"Froze cache to {seed_path}")
