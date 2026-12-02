# 014 — Vendor-Docs Model Catalog (Claude + Codex)

**Feature Branch**: `feat/vendor-docs-model-catalog`, cut from `develop`
**Created**: 2026-11-25
**Status**: Approved 2026-12-02
**Input**: The owner, 2026-11-25:
- "we have a ci issue during every week model update check. we need to fix this and update models list"
- "lets maybe change the flow how we get the latest model names. lets concentrate on codex and on claude only"

## Owner decisions

Approved 2026-11-25.

1. **Vendor documentation is the source.**
   - Model names and prices come from the vendor documentation pages (keyless Markdown).
   - OpenRouter is removed from the refresh path.
2. **Two providers.**
   - Scope is Claude (`anthropic` provider) and Codex (`openai` provider).
   - OpenAI models not offered in Codex leave the catalog.
   - OpenCode keeps consuming the same catalog; it accepts `anthropic` and `openai`.
   - Copilot needs no models.
3. **Tier and recency replace the benchmark score.**
   - Ranking uses the vendor tier first, then the version. The benchmark `coding_index` is no longer used.
   - Claude tiers, best to worst: fable > opus > sonnet > haiku.
   - Codex tiers, best to worst: astra > sol > terra > luna.
   - Within a tier, the newest version wins.
   - Role budgets in `agent_notes/data/roles/*.yaml` are unchanged: orchestrator unbounded, reasoner 5.0, worker 2.0, scout 1.0 USD per 1M input tokens.
4. **Breadth.**
   - Claude: every non-retired model in the "All models" table, excluding limited-availability rows (Claude Mythos).
   - Codex: the slugs under "Recommended models" on the Codex models page.

### Owner decisions on the open questions

Approved 2026-12-02.

- **R2d.** Models with a null `price_in` are excluded from automatic selection for every role, including unbounded ones.
- **R2c.** The `--provider` flag on `models refresh` is removed.
- **R1d.** Codex `context_length` is null.
- **R4g.** `list models` and `config role-model` show `tier` and `version` columns in place of the score columns.
- **R6.** Approved as written: catalog base rates, standard cache multiples and a warning. 6c (unknown to both) keeps today's behaviour.
- **7f.** Scout's budget is lowered from 1.0 to 0.5 USD per 1M input tokens in `agent_notes/data/roles/scout.yaml`, so Codex scout resolves to `gpt-6-luna`. This amends decision 3's "budgets unchanged" for scout only.
- **R10b.** `docs/ADD_MODEL.md` and `docs/ADD_ROLE.md` are rewritten.
- **SC-011.** PR #50 is closed by the lead.

## Investigation

Checked 2026-11-25 against the repo and the four vendor pages fetched the same day. Line numbers are as of the develop tip at the time of writing.

### Failing scheduled runs

`.github/workflows/update-models.yml` runs on `schedule` (Mondays 06:00 UTC), on `push` to `develop`, and on `workflow_dispatch`. Its job checks out `ref: develop`.

Six of the last eight scheduled runs failed: 2026-10-12, 10-19, 10-26, 11-02, 11-16 and 11-23. Runs on 2026-10-05 and 11-09 passed.

| Run | Date | Failure |
|---|---|---|
| 43894721669 | 2026-11-16 | Model set gained `claude-fable-5-2`. Two tests failed, 3164 passed: `tests/unit/cost/test_pricing_seed_divergence.py::test_pricing_yaml_matches_seed[anthropic/claude-fable-5-2]` ("has no pricing.yaml entry and fell back to Sonnet rates") and `tests/unit/registries/test_catalog_class_tiers.py::test_unrated_models_are_an_explicit_decision[claude-fable-5-2]`. The workflow opened draft PR #50. |
| 45230898994 | 2026-11-23 | Model set gained `claude-fable-5-2`, `gpt-6.2-astra` and `gpt-6.2-sol`. pytest aborted in session setup. `tests/conftest.py` `pytest_sessionstart` runs `python -m agent_notes build`, which failed with "Agent 'coder' has role='worker' but no model could be resolved for backend 'codex'". |

### Root causes

1. **The upstream score is null.** OpenRouter's `benchmarks.artificial_analysis.coding_index` is null for every curated model. Some models (for example `openai/gpt-5.5`) have no `artificial_analysis` block at all. `_eligible` in `agent_notes/services/model_resolver.py` (lines 67-68) returns False for any model whose `rank_score` is None. With no eligible model, the Codex backend resolves nothing.
   - PR #50's seed has 0 of 34 models rated.
   - develop's committed seed has 20 of 31 rated.
2. **Three hand edits per new model.** Each new upstream model needed a `pricing.yaml` row, a `rules.yaml` class or `provisional_coding_index` entry, and an `UNRATED_BY_DECISION` entry in `tests/unit/registries/test_catalog_class_tiers.py`. The gate went red on most releases.
3. **Silent carry-over.** `refresh` writes `{**old providers, **new providers}` (`agent_notes/commands/models.py:233-236`). A provider that returns no rows keeps its old entries, and no message is printed.
4. **The PR gate compares ids only.** The workflow's "Detect model add/remove" step (lines 31-47) diffs the sorted id set. It cannot see a price or deprecation change.

### Current state on develop

- Users are not affected today. develop's committed `agent_notes/data/catalog/seed.json` still carries scores.
- PR #50 (draft, branch `automation/model-catalog-update`) must not be merged. It would null every score. It is closed as superseded when this spec lands.
- The committed seed has 31 ids.
  - anthropic (14): `claude-fable-5`, `claude-fable-5-1`, `claude-haiku-4-5`, `claude-haiku-5-5`, `claude-opus-4-5`, `claude-opus-4-6`, `claude-opus-4-7`, `claude-opus-4-8`, `claude-opus-5`, `claude-opus-5-5`, `claude-sonnet-4-5`, `claude-sonnet-4-6`, `claude-sonnet-5`, `claude-sonnet-5-5`.
  - openai (17): `gpt-5`, `gpt-5-mini`, `gpt-5-nano`, `gpt-5.1`, `gpt-5.2`, `gpt-5.4`, `gpt-5.4-mini`, `gpt-5.4-nano`, `gpt-5.5`, `gpt-5.6-luna`, `gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-6-astra`, `gpt-6-luna`, `gpt-6-sol`, `gpt-6.1-sol`, `gpt-6.1-terra`.
- Role defaults pinned in `tests/unit/services/test_model_resolver_characterization.py`:
  - `CLAUDE_DEFAULTS` (about lines 629-634): orchestrator `claude-fable-5-1`, reasoner `claude-opus-5-5`, worker `claude-sonnet-5-5`, scout `claude-haiku-5-5`.
  - `CODEX_DEFAULTS` (about lines 645-652): orchestrator `gpt-5.6-sol`, reasoner `gpt-5.6-sol`, worker `gpt-5.6-terra`, scout `gpt-5.6-luna`. None of these appears under "Recommended models" on the Codex page.
  - `OPENCODE_DEFAULTS` equals the Claude picks, rendered as aliases.

### Vendor sources

All four returned HTTP 200 without a key on 2026-11-25. Saved copies are under the session scratchpad `vendor/` directory.

| ID | Page | Section and table header used by the parser |
|---|---|---|
| S1 | https://platform.claude.com/docs/en/about-claude/models/overview.md | `## All models`. Header: `\| Model \| Capabilities: Context window \| Capabilities: Max output \| Base tokens: Input \| Base tokens: Output \|`. Available rows link to `https://platform.claude.com/docs/en/models/<slug>/overview`. Retired rows have no link. Limited-availability rows say "limited availability". |
| S2 | https://platform.claude.com/docs/en/about-claude/model-deprecations.md | `## Model status`. Header: `\| API model name \| Current state \| Deprecated \| Tentative retirement date \|`. States: Active, Deprecated, Retired. Names may carry a `-YYYYMMDD` suffix. |
| S3 | https://developers.openai.com/codex/models.md | `## Recommended models` holds MDX blocks with `slug="..."` attributes. Six today. `## Deprecated Codex models` is prose and is not parsed. |
| S4 | https://developers.openai.com/api/docs/pricing.md | `### Standard pricing data`. Header: `\| Model \| Short context input \| Short context output \| Short context cached input \| Short context 30m write \| Short context 12h write \| Long context input \| …`. The Batch, Flex, Fast and Ultrafast tables are ignored. |

Facts taken from the pages:

- **S1 "All models" today.** 21 rows: 15 are linked, available, and not limited (listed under Requirement 7). Three are retired without a link (Opus 4.1, Opus 4, Sonnet 4). Three are Mythos rows marked limited availability (Mythos 5.2, 5.1, 5). Haiku 5.5 price reads "From $0.10 / MTok" and "From $0.50 / MTok".
- **S2 status today.** `claude-opus-4-5` is Deprecated (2026-11-23), retirement 2027-01-22. `claude-sonnet-4-5` is Deprecated, retirement 2026-11-30. `claude-haiku-4-5` is Active. The page says the retirement "includes claude-opus-4-5, the same model's ID without a date".
- **S4 Standard table today (short context, USD per 1M tokens: input / output / cached input).** `gpt-6.2-astra` 8 / 40 / 0.40; `gpt-6.2-sol` 2 / 10 / 0.10; `gpt-6-astra` 10 / 50 / 1.00; `gpt-6.1-sol` 2 / 10 / 0.10; `gpt-6.1-terra` 1 / 5 / 0.05; `gpt-6-luna` 0.10 / 0.50 / 0.01; `gpt-6-sol` 2 / 10 / 0.20.
- **Claude cache rates** (https://platform.claude.com/docs/en/about-claude/pricing.md): Fable 5.2 cache hit $0.20 (0.025x), writes $10 (5m) and $16 (1h). Opus 5.5 and Sonnet 5.5 cache hits are 0.05x (already in `DECLARED_DEVIATIONS`).
- **OpenAI lifecycle** (https://developers.openai.com/api/docs/deprecations.md): no gpt-6.x model has a shutdown date. `gpt-5`, `gpt-5-mini` and `gpt-5-nano` shut down 2026-12-11. `gpt-5.1` and `gpt-5.4-nano` shut down 2027-04-01.
- **Codex page.** `gpt-5.5` retires from Codex with ChatGPT sign-in on 2026-10-14 (`## GPT-5.5 retirement`, and the Deprecated Codex models section).

### Code map

File and line references, verified 2026-11-25.

- `agent_notes/commands/models.py`:
  - `_OPENROUTER_URL` line 55.
  - `_enrichment` 98-113 and `_rank` 116-128 (removed by this spec).
  - `_fetch_openrouter` 131-173: 30 s timeout, 16 MiB read cap (`resp.read(16 * 1024 * 1024)`), User-Agent `agent-notes/<version>`, id filter with a comment on untrusted input.
  - `refresh` 205-247. Fetch error prints `fetch failed` and exits 1 (lines 219-221). An empty result prints `Nothing fetched.` and exits 1 (lines 229-231). Carry-over at lines 233-236.
  - `freeze` 250-268 copies the cache file to `seed.json` without changes.
- `agent_notes/registries/catalog_loader.py`: cache path `$XDG_CACHE_HOME/agent-notes/catalog.json`, else `~/.cache/agent-notes/catalog.json` (lines 22-25). `_merge_rules` at line 122. The newer of cache and seed is used (CHANGELOG line 31; `models.py:213`).
- `agent_notes/data/catalog/rules.yaml`:
  - `classes` lines 6-35.
  - `price_overrides` lines 47-54 (one entry, `gpt-5-6-sol`).
  - `provisional_coding_index` lines 66-78.
  - `deprecated` lines 92-99.
  - `filter` lines 132-161 (OpenRouter allow and exclude globs).
- `agent_notes/registries/model_registry.py`: `_frontier_key` lines 32-42 sorts by `(rank_score is None, -(rank_score or 0))`. `all()` at line 50 is the single order consumers use.
- `agent_notes/domain/model.py`: fields `rank`, `coding_index`, `intelligence_index`, `created_at`, `provisional_coding_index`. The `rank_score` property is at lines 28-35.
- `agent_notes/services/model_resolver.py`:
  - `select_model_for_role` at line 44.
  - `_eligible` at lines 67-72. An unbounded role (`budget is None`) returns True after the score check. A budgeted role also requires `price_in <= budget` (line 72).
  - Pinned id not in the catalog: `except KeyError: return None  # unknown model id — fall through` (lines 202-203).
  - `_from_budget_rank` at line 227.
- `agent_notes/cost/_pricing.py`: `get_price` lines 37-50. Unmatched Claude id uses `_ANTHROPIC_FALLBACK` (line 30: in 3.00, out 15.00, cache read 0.30, write 5m 3.75, write 1h 6.00) and prints a warning. Unmatched other ids use `_UNPRICED` (line 34: all zero) and print a warning. Data file: `agent_notes/data/pricing.yaml`.
- `agent_notes/commands/list.py` 22-48: sorts per provider by `.rank`; coding and intelligence columns; provisional `*` legend.
- `agent_notes/commands/config.py` 78-130: role-model numbered list, columns `#, model, int, coding, $/M in`.
- `agent_notes/cli.py` 319-326: `models refresh [--provider {anthropic,openai}] [--dry-run]` and `models freeze`.
- `agent_notes/data/roles/`: `orchestrator.yaml`, `reasoner.yaml`, `worker.yaml`, `scout.yaml`.
- `tests/conftest.py`: `pytest_sessionstart` (line 40) runs `agent-notes build`. `XDG_CACHE_HOME` is pinned before it (lines 21-29).
- `tests/unit/cost/test_pricing_cache_rates.py` `DECLARED_DEVIATIONS` lines 28-69. Keys are display names. Existing keys: `("Anthropic", "Claude Fable 5.1")`, `("Anthropic", "Claude Opus 5.5")`, `("Anthropic", "Claude Sonnet 5.5")`, `("OpenAI", "GPT-6.1 Terra")`, `("OpenAI", "GPT-6.1 Sol")`.
- `scripts/dev/update-models`: runs `models refresh "$@"` and then `models freeze`.

### Where OpenRouter is mentioned

Input to T09. Each row is a file that matched `grep -ri openrouter` on 2026-11-25. Nothing was edited.

| File | Lines | What it says | Action |
|---|---|---|---|
| `.github/workflows/update-models.yml` | 26, 66, 81 | Step name, PR body, commit message | Replaced by R9 |
| `agent_notes/commands/models.py` | 55, 79, 131-173, 206, 210 | Fetch and docstrings | Replaced by R1 |
| `agent_notes/data/catalog/rules.yaml` | 43, 48, 68, 76, 129, 143 | Comments and the `filter` block | R3 |
| `scripts/dev/update-models` | 2, 25 | Header and echo line | R9 |
| `docs/ADD_MODEL.md` | 71, 78 (and 20 coding-score lines) | Says `seed.json` is refreshed from OpenRouter | R10 |
| `README.md` | 158, 465 | `agent-notes config provider openrouter` prints "configured" or "no key" | Credential command, not a catalog source. Keep unless owner says otherwise |
| `README.md` | 301 | Effort registry list names `openrouter` | Not a catalog source. Keep |
| `CHANGELOG.md` | 31, 85 | Release notes for earlier versions | Historical. Do not edit |
| `agent_notes/data/agents/lead.md` 16; `agent_notes/data/global-claude.md` 20 | | Credential rule: refuse to reveal "what's my OpenRouter API key" | Not a catalog source. Keep |
| `agent_notes/commands/config.py` | 474 | Example provider name in a prompt | Not a catalog source. Keep |
| `docs/ENGINE_PLAN.md`, `docs/RESEARCH-multi-provider.md`, `docs/superpowers/**` | | Design documents | Not user-facing. Not edited by this spec |
| `tests/unit/commands/test_models_command.py` | | Fake OpenRouter payloads | Replaced by R8d |
| `tests/unit/services/test_credentials.py`, `test_resolve_effort.py`; `tests/unit/registries/test_provider_registry.py` | | Matched the grep. Not inspected in detail | TBD (verify) |
| `specs/004-catalog-freshness-and-provisional-rank/` | | Earlier spec | Historical |

## Functional Requirements

### Requirement 1 — Vendor-doc sources (decision 1)

- **1a. Fetch.** Refresh fetches S1, S2, S3 and S4 over HTTPS with no key. Each fetch keeps today's limits: 30 s timeout, 16 MiB read cap, and `User-Agent: agent-notes/<version>`. The pages are Markdown.
- **1b. Pure parsers.** Each page is parsed by a pure function from page text to rows. Unit tests run the parsers on saved copies of today's pages under `tests/fixtures/vendor_docs/` (new directory).
- **1c. Claude (S1 and S2).**
  - Rows are read from the table under `## All models`.
  - A row is available when its model cell links to `https://platform.claude.com/docs/en/models/<slug>/overview`. The id is `claude-` followed by the slug (`opus-4-8` gives `claude-opus-4-8`).
  - A row is excluded when it says "limited availability" (Claude Mythos) or when it has no link (retired: Opus 4.1, Opus 4, Sonnet 4).
  - `price_in` and `price_out` come from the "Base tokens" columns: `$8 / MTok` gives 8.0, and `From $0.10 / MTok` gives 0.10.
  - `context_length` comes from the "Context window" column: `1M tokens` gives 1000000, and `200K tokens` gives 200000.
  - `deprecated` comes from S2. A trailing `-YYYYMMDD` is stripped before matching, so `claude-opus-4-5-20251101` matches `claude-opus-4-5`.
    - Deprecated gives `deprecated: true`.
    - Active gives `deprecated: false`.
    - Retired excludes the model.
  - S2 rows whose id is not in S1 are ignored.
  - An S1 model with no S2 row is kept as `deprecated: false`, and refresh prints a stderr warning naming the id.
- **1d. Codex (S3 and S4).**
  - Ids are the `slug="..."` attributes of the MDX blocks under `## Recommended models`.
  - `display_name` is the slug.
  - `price_in` and `price_out` come from the "Short context input" and "Short context output" columns of the `### Standard pricing data` table, matched by model name. Later tables are not read.
  - `deprecated` is false for every Recommended slug. The `## Deprecated Codex models` section is not parsed.
  - `context_length`: TBD (verify). See the open questions.
- **1e. Untrusted input.** Three guards from `_fetch_openrouter` carry over: the id regex (`[A-Za-z0-9.\-]+`), printable display names, and the size cap. A row dropped by a guard is reported on stderr. Today it is dropped silently.

### Requirement 2 — Error contract (decision 1)

- **2a. Source-shape failure.** If a page lacks its expected heading or table header, or a parser yields zero rows, refresh:
  - prints the URL and the missing anchor (heading or header text);
  - exits 1;
  - writes nothing to the cache.
- **2b. Fetch failure.** Unchanged. A network, timeout or size error prints `fetch failed — <type>: <message>` and exits 1 (`models.py:219-221`).
- **2c. No silent carry-over.** The merge with old providers (`models.py:233-236`) is removed. A provider that yields zero rows fails the refresh under 2a. Whether `--provider` stays is an open question. If it stays, the other provider's entries are kept and the output names the kept provider.
- **2d. Data gaps warn.** A row missing one field keeps the model with that field null, and refresh prints a stderr warning naming the id and the field. Example: a Codex slug with no Standard-table price row.
  - A budgeted role skips a model whose `price_in` is null (`model_resolver.py:72`).
  - An unbounded role does not check the price (`model_resolver.py:70-71`). See Risks.
- **2e. Ids without a tier.** A model whose id matches no tier rule (R4) is kept, and refresh warns on stderr naming the id.

### Requirement 3 — Seed shape and rules.yaml cleanup (decision 1)

- **3a. Entry fields.** The file carries a top-level `"schema": 2` marker, written by refresh and copied by freeze. A cache without it is ignored by the loader (one stderr warning) and refused by freeze, so an old-shape cache can never shadow the seed. The gate ignores it. Each seed entry carries `id`, `display_name`, `price_in`, `price_out`, `context_length` and `deprecated`. Illustrative shape:

  ```json
  // illustrative
  {
    "schema": 2,
    "fetched_at": "<ISO-8601 UTC>",
    "providers": {
      "anthropic": [
        {"id": "claude-fable-5-2", "display_name": "Claude Fable 5.2",
         "price_in": 8.0, "price_out": 40.0,
         "context_length": 1000000, "deprecated": false}
      ],
      "openai": [
        {"id": "gpt-6.2-astra", "display_name": "gpt-6.2-astra",
         "price_in": 8.0, "price_out": 40.0,
         "context_length": null, "deprecated": false}
      ]
    }
  }
  ```

- **3b. Removed fields.** `coding_index`, `intelligence_index`, `rank` and `created_at` are no longer written (today's entries carry them, `seed.json` lines 6-14).
- **3c. Removed rules.** `provisional_coding_index` (`rules.yaml` 66-78) and `filter` (132-161) are deleted.
- **3d. `deprecated:` list.** It stays in `rules.yaml` as a manual and user-override list, merged as a union by `catalog_loader._merge_rules`. Its current entries change:
  - `claude-sonnet-4-5` is removed, because S2 now provides its status.
  - `gpt-5`, `gpt-5-1`, `gpt-5-2`, `gpt-5-4-nano`, `gpt-5-mini` and `gpt-5-nano` match no model after R7, and are removed.
  - The list may be empty. Whether an empty list keeps its comment: TBD (verify).
- **3e. Price pins.** `price_overrides` keeps its mechanism. Its one entry, `gpt-5-6-sol`, is removed under R7.
- **3f. Kept.** `families`, `alias_transforms` and `capabilities` are unchanged. `classes` is handled by R4.

### Requirement 4 — Tier and recency ranking (decision 3)

- **4a. Tiers.** `rules.yaml` gains an ordered `tiers` mapping. Each rule is a glob on the normalized registry id (dots become dashes, as for `classes`, `rules.yaml` line 5) and a tier number. The first match wins. Illustrative shape:

  ```yaml
  # illustrative
  tiers:
    - {match: "*fable*",     tier: 1}
    - {match: "*opus*",      tier: 2}
    - {match: "*sonnet*",    tier: 3}
    - {match: "*haiku*",     tier: 4}
    - {match: "gpt-*-astra", tier: 1}
    - {match: "gpt-*-sol",   tier: 2}
    - {match: "gpt-*-terra", tier: 3}
    - {match: "gpt-*-luna",  tier: 4}
  ```

- **4b. Version.** The version is the sequence of integer groups in the normalized id:
  - `claude-opus-5-5` gives (5, 5);
  - `claude-fable-5` gives (5,);
  - `gpt-6.2-astra` gives (6, 2).

  Dated ids do not reach the catalog (1c strips the suffix), so no date digits are counted.
- **4c. Sort key.** The registry order is: a model with a tier before a model without one; lower tier first; within a tier, newer version first; then id. This replaces `_frontier_key` (`model_registry.py:32-42`). `ModelRegistry.all()` stays the single order that consumers use.
- **4d. No tier, no automatic selection.** A model without a tier is never auto-selected. This replaces "unrated". Refresh warns on stderr, naming the model (2e).
- **4e. Eligibility.** A model is eligible for automatic selection when it has a tier and, for a budgeted role, `price_in` fits the budget. The family and deprecation widening ladder in `select_model_for_role` is unchanged.
- **4f. Classes.** `classes` stays for its existing uses. Class rules that match no catalog model after R7 are deleted. The score-band comments in `rules.yaml` are removed with them.
- **4g. Display.** `list models` and `config role-model` drop the score columns and the `*` provisional legend. The replacement columns are TBD (confirm with owner). Proposed: tier and version.

### Requirement 5 — Pinned model not in the catalog (decision 5)

- **5a.** When a role pin names an id that is not in the catalog, the resolver prints a stderr warning naming the role, the pinned id and the model it used instead. The warning is printed once the fallback model is chosen.
- **5b.** Today this case falls through silently (`model_resolver.py:202-203`). The fall-through order is unchanged: user config, then budget and rank.
- **5c.** A user who pins a model dropped by R7 gets the warning on the next build or resolution.

### Requirement 6 — Cost reporting without a pricing row (confirm with owner)

- **6a. Today.** `get_price` (`agent_notes/cost/_pricing.py:37-50`) uses the `pricing.yaml` row when one matches. An unmatched Claude id is billed at `_ANTHROPIC_FALLBACK` (Sonnet rates) with a warning. An unmatched other id is billed at zero with a warning.
- **6b. New.** When no `pricing.yaml` row matches, `get_price` uses the catalog's base rates for that model (`price_in`, `price_out`) with standard cache multiples, and prints a warning naming the model:
  - Claude: cache read 0.1x, cache write 5m 1.25x, cache write 1h 2x.
  - OpenAI: cache read 0.1x, cache writes 0.
- **6c. Unknown to both.** An id that is in neither `pricing.yaml` nor the catalog: TBD (confirm with owner). Proposed: keep today's behavior.
- **6d. Deviations.** A `pricing.yaml` row remains the only way to declare a deviation. `test_pricing_seed_divergence` then checks only models that have a row.

### Requirement 7 — Models list update (decisions 2, 3 and 4)

This is the data change. It is produced by running the new refresh (T06), not by hand edits.

- **7a. Expected catalog from the 2026-11-25 pages.** 21 models.
  - Claude (15): `claude-fable-5-2` (new), `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5`, `claude-fable-5-1`, `claude-fable-5`, `claude-opus-5`, `claude-opus-4-8`, `claude-opus-4-7`, `claude-opus-4-6`, `claude-opus-4-5` (deprecated), `claude-sonnet-5`, `claude-sonnet-4-6`, `claude-sonnet-4-5` (deprecated), `claude-haiku-4-5`.
  - Codex (6): `gpt-6.2-astra` (new), `gpt-6.2-sol` (new), `gpt-6-astra`, `gpt-6.1-sol`, `gpt-6.1-terra`, `gpt-6-luna`.
  - Dropped (13): `gpt-5`, `gpt-5-mini`, `gpt-5-nano`, `gpt-5.1`, `gpt-5.2`, `gpt-5.4`, `gpt-5.4-mini`, `gpt-5.4-nano`, `gpt-5.5`, `gpt-5.6-luna`, `gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-6-sol`.
  - Against the develop seed: Claude adds one id and drops none; Codex keeps four and adds two.
- **7b. Pricing rows.** Add to `agent_notes/data/pricing.yaml`:
  - `claude-fable-5-2`: $8 input, $40 output; cache read $0.20 (0.025x); cache write 5m $10; cache write 1h $16.
  - `gpt-6.2-astra`: $8 input, $40 output; cached input $0.40 (0.05x).
  - `gpt-6.2-sol`: $2 input, $10 output; cached input $0.10 (0.05x).
  - Keep the rows of dropped models, because cost reports may contain historical usage of them.
- **7c. Deviations.** Each non-0.1x cache read gets a `DECLARED_DEVIATIONS` entry (`tests/unit/cost/test_pricing_cache_rates.py`) with a source URL and the quoted figure. Three entries are new: `("Anthropic", "Claude Fable 5.2")`, `("OpenAI", "GPT-6.2 Astra")` and `("OpenAI", "GPT-6.2 Sol")`. The existing entries cover Opus 5.5, Sonnet 5.5, GPT-6.1 Terra and GPT-6.1 Sol.
- **7d. Price pin.** Remove the `gpt-5-6-sol` entry from `price_overrides` (`rules.yaml` 47-54). Its model leaves the catalog.
- **7e. Role resolution after the change.**

  | Role | Claude and OpenCode: before (pinned default) | Claude and OpenCode: after | Codex: before (pinned default) | Codex: after |
  |---|---|---|---|---|
  | orchestrator (unbounded) | `claude-fable-5-1` | `claude-fable-5-2` | `gpt-5.6-sol` | `gpt-6.2-astra` ($8) |
  | reasoner (5.0) | `claude-opus-5-5` | `claude-opus-5-5` ($4) | `gpt-5.6-sol` | `gpt-6.2-sol` ($2; both astras exceed $5) |
  | worker (2.0) | `claude-sonnet-5-5` | `claude-sonnet-5-5` ($2) | `gpt-5.6-terra` | `gpt-6.2-sol` ($2) |
  | scout (1.0) | `claude-haiku-5-5` | `claude-haiku-5-5` ($0.10) | `gpt-5.6-luna` | `gpt-6.1-terra` ($1.00) (confirm with owner) |

  "Before" is the pinned value in the characterization test, not a live resolution. Prices are the S1 and S4 values.
- **7f. Scout (confirm with owner).** `gpt-6.1-terra` at $1.00 fits scout's $1.0 budget (the check is `price_in <= budget`, `model_resolver.py:72`).
  - It replaces `gpt-5.6-luna` at $0.20 (develop seed): five times the price.
  - It is ten times `gpt-6-luna` at $0.10, the luna price on the vendor page.
  - Options: keep the result, or lower scout's budget below $1.00 so that `gpt-6-luna` is selected.
- **7g. Upstream differences.** If a live refresh yields a different set from 7a, the difference and its cause are recorded in the T06 note. The spec does not force the set.

### Requirement 8 — Tests stop encoding the live catalog (decision 6)

- **8a. No live assertions.** No unit test asserts a specific live model id, count or default pick. Those cases move to synthetic fixtures. Known cases:
  - `tests/unit/commands/test_list_command.py` hard-codes the first four anthropic ids;
  - `tests/unit/commands/test_review_role_models.py` pins `recommended_choices` to live ids;
  - `tests/unit/commands/test_wizard_role_model_default.py` and `test_config_role_model_index.py`;
  - `tests/unit/registries/test_catalog_equivalence.py` has an `EXPECTED` list of 12 live models;
  - `tests/unit/services/test_model_resolver_characterization.py` has `TestRealRegistryResolution` and a deprecated-ladder test that uses live `claude-sonnet-4-5`.
- **8b. Delete.** `UNRATED_BY_DECISION` (`tests/unit/registries/test_catalog_class_tiers.py:68`) and the coding-index band tests in that file.
- **8c. Deprecated-ladder test.** Uses a synthetic deprecated model. `claude-sonnet-4-5` retires 2026-11-30 and leaves the catalog.
- **8d. OpenRouter tests.** The fake-payload tests in `test_models_command.py` are replaced by parser tests on the R1 fixtures.
- **8e. Live invariants.** These run against the committed seed:
  - every model has a tier and a parsable version;
  - every role resolves on the `claude`, `codex` and `opencode` backends to a non-deprecated model within its budget;
  - no duplicate ids;
  - the existing family and alias invariants.
- **8f. Other updates.** `tests/unit/registries/test_registries.py:75` asserts `rank_score` is not None; it becomes the tier invariant. `test_pricing_seed_divergence.py` checks only models that have a `pricing.yaml` row (R6d).

### Requirement 9 — CI workflow and dev script (decision 1)

- **9a. Kept.** `.github/workflows/update-models.yml` keeps its triggers (`push` to develop, the Monday schedule, `workflow_dispatch`), its `permissions`, the gh CLI PR step, draft-on-red, and fail-the-run-on-red.
- **9b. Gate.** The PR gate becomes a semantic diff over `{id, deprecated, price_in, price_out}` for each model. It ignores `schema`, `fetched_at`, entry order and `display_name`. Exit codes: 0 same, 10 differences, 2 error.
- **9c. PR body.** The body carries the refresh diff and a before-and-after role-resolution table for each backend (claude, codex, opencode). The curation text (`UNRATED_BY_DECISION`, `provisional_coding_index`, rules.yaml; workflow line 70) is removed. The first line (workflow line 66) names vendor docs, not OpenRouter.
- **9d. Refresh output.** `models refresh` prints the same role table after its diff.
- **9e. Dev script.** `scripts/dev/update-models` keeps its shape (`models refresh "$@"`, then `models freeze`). Its header and echo line (lines 2 and 25) change from OpenRouter to vendor docs.
- **9f. Timing.** Code changes take effect when merged, because the job checks out `develop`. Workflow YAML changes take effect for the schedule only once they are on `main`.

### Requirement 10 — Docs and OpenRouter references (decision 1)

- **10a.** Every user-facing mention of OpenRouter as the catalog source is updated. The list is in the Investigation section. Historical CHANGELOG entries are not edited.
- **10b.** `docs/ADD_MODEL.md` and `docs/ADD_ROLE.md` are rewritten where they describe `coding_index`, `provisional_coding_index` and score-based eligibility. This is outside the approved R10 scope and is subject to the owner's confirmation (see open questions).
- **10c.** The `README.md` credential commands (lines 158 and 465) are not catalog-source mentions and are kept unless the owner says otherwise.

## Success Criteria

- **SC-001 Live refresh.** In a sandbox (`XDG_CACHE_HOME` set to a new temp directory), `agent-notes models refresh` yields exactly the 21 models of Requirement 7a, or any difference is recorded with its upstream cause (7g).
- **SC-002 Suite.** `uv run pytest tests/ -q` is green.
- **SC-003 Build.** `agent-notes build` succeeds.
- **SC-004 No hand edits for a new model.** A fixture page with one extra Codex slug that matches an existing tier rule, and a matching Standard-table price row, gives a green suite with no change to `rules.yaml`, `pricing.yaml` or the tests. The slug is synthetic.
- **SC-005 Page restructure.** A fixture page with `## All models` renamed makes refresh exit 1, print the URL and the missing anchor, and leave the cache file absent or unchanged.
- **SC-006 Role table.** `models refresh` prints the role table for `claude`, `codex` and `opencode`. It matches Requirement 7e.
- **SC-007 Deviations.** Every model in the catalog whose cache read is not 0.1x has a `DECLARED_DEVIATIONS` entry with a cited source (`test_pricing_cache_rates` passes).
- **SC-008 Gate.** The workflow gate ignores `fetched_at`, entry order and `display_name`, and reacts to a change in `price_in`, `price_out` or `deprecated`. The check is a local run of the gate against two fixture seeds (method TBD in T08).
- **SC-009 No OpenRouter in the catalog path.** Grep returns 0 hits in `agent_notes/` and `.github/` for `openrouter.ai`, `_OPENROUTER_URL` and `_fetch_openrouter`. The credential commands in R10c are the only remaining matches.
- **SC-010 Score fields removed.** Grep returns 0 hits in `agent_notes/` and `tests/` for `coding_index`, `intelligence_index`, `provisional_coding_index` and `UNRATED_BY_DECISION`. Test fixtures that name them as removed fields are excluded.
- **SC-011 PR #50.** PR #50 is closed as superseded, after the owner's go-ahead. It is not merged.

## Risks

- **Vendor page restructure.** A renamed heading or column breaks a parser. Mitigation: 2a fails the refresh with exit 1 and no cache write. The fixtures in R1b catch the change in CI before it reaches users.
- **Vendor lists a model before its price.** A Codex slug can appear under Recommended models before its Standard-table row. Mitigation: 2d warns and keeps the model with a null price.
- **Unpriced model reaches an unbounded role.** `_eligible` returns True for an unbounded role without a price check (`model_resolver.py:70-71`). A tiered model with a null price, such as a new top-tier slug, can become the orchestrator's pick. Mitigation: the owner decides (open questions). The warning in 2d is the only guard until then.
- **Tier globs miss a new naming scheme.** A new id that matches no tier rule is never selected (4d). Refresh warns. The model stays unselectable until a `tiers` rule is added. This is the one remaining manual step for a new model.
- **Tiers share numbers across families.** Claude and GPT tiers both use 1 to 4, and version is compared across families in the global order. Mitigation: selection is per backend. The `_from_budget_rank` walk is over the full registry but considers only models the backend accepts (`model_resolver.py:17` docstring). The effect on `list models` ordering is TBD (verify).
- **Users who pin a dropped model.** A pinned `gpt-5.5` or `gpt-5.6-sol` no longer resolves from the catalog. Mitigation: R5 warns and falls back. Codex API-key users can still call `gpt-5.5` through the API, but it is no longer in the catalog.
- **Cost reports for unlisted models.** A model with no `pricing.yaml` row is billed at catalog base rates with standard multiples (R6). A deviation the vendor publishes but no row records is billed wrong without the warning being read. Mitigation: R6 warns on stderr.
- **Stale user cache.** A cache file written by the old refresh carries the removed fields. The newer of cache and seed is used (CHANGELOG line 31), so the new seed wins if its `fetched_at` is newer. Verify in T02 with a test.
- **Workflow change timing.** The schedule runs the workflow file on the default branch. A workflow edit does not change the scheduled run until it is on `main`.

## Out of Scope

- Copilot.
- OpenAI 30m and 12h cache-write pricing, and long-context pricing.
- The Claude Haiku 5.5 rate above 100K input tokens.
- Specs 012 (Playwright) and 013.
- `tests/unit/test_cache_isolation.py` writing to the real `~/.cache`.
- `conftest.py` `USER_OVERRIDES_PATH` using the real HOME.
- Bedrock and Vertex model ids.
- Rewriting `docs/ENGINE_PLAN.md`, `docs/RESEARCH-multi-provider.md` and `docs/superpowers/**`, which are design documents.

## Tickets

See `tasks.md`.
