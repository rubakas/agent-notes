# 014 — Vendor-Docs Model Catalog (Claude + Codex): Tasks

This is the ticket index for `spec.md`. The design is in `plan.md`.

- Paths are relative to the repo root unless they start with `agent_notes/`, `tests/`, `scripts/`, `.github/` or are a repo-root file. Line numbers are as of 2026-11-25; edit by content if a line has moved.
- Each ticket ends green: `uv run pytest tests/ -q` plus `agent-notes build`.
- Do not run `agent-notes models freeze` before T03 is merged. Until then the old ranking reads `coding_index`, and a refreshed seed has no scores.
- Owner confirmation gates T05 (cost fallback, spec R6) and the scout decision in T06 (spec 7f).

## Phase A — Sources and catalog (T01–T03)

- [x] **T01 Vendor-doc parsers and fixtures** (Req 1, 2a, 2e)

  **Files**:
  - `agent_notes/registries/vendor_docs.py` (new);
  - `tests/fixtures/vendor_docs/` (new directory; saved copies of S1, S2, S3 and S4);
  - `tests/unit/registries/test_vendor_docs.py` (new).

  **Changes**:
  - Pure parsers for S1–S4, per `plan.md` section 5. Each raises a source-shape error that names the URL and the missing anchor.
  - Fixtures are copied from the session scratchpad `vendor/` directory with `cp`, not retyped.
  - The id regex and printable-name guards are kept.

  **Acceptance**:
  - S1 yields 15 rows. Mythos rows (limited availability) and retired rows (no link) are excluded.
  - `From $0.10 / MTok` gives 0.10; `1M tokens` gives 1000000; `200K tokens` gives 200000.
  - S2 suffix `-YYYYMMDD` is stripped. Deprecated sets `deprecated: true`, Active sets false, Retired excludes the model.
  - S3 yields 6 slugs. S4 reads only the Standard table: the Batch and Flex rows are not produced.
  - A page without its anchor, and a page yielding zero rows, each raise the source-shape error.

- [x] **T02 Refresh and freeze on the parsers; seed shape; remove OpenRouter** (Req 2, 3a–3b, 3c for `filter`)

  **Files**:
  - `agent_notes/commands/models.py` (`_OPENROUTER_URL` 55 and `_fetch_openrouter` 131-173 replaced; `_enrichment` 98-113 and `_rank` 116-128 removed; `refresh` 205-247 rewritten; `freeze` 250-268 unchanged);
  - `agent_notes/cli.py` (lines 319-326, only if `--provider` changes; see spec 2c);
  - `agent_notes/data/catalog/rules.yaml` (remove the `filter` block, lines 129-161);
  - `tests/unit/commands/test_models_command.py` (OpenRouter fake payloads replaced).

  **Changes**:
  - `refresh` fetches S1–S4 through T01's parsers.
  - Writes the spec 3a shape. Removes `coding_index`, `intelligence_index`, `rank` and `created_at`.
  - Removes the carry-over merge (`models.py:233-236`). A provider with zero rows fails the refresh.
  - Error contract per `plan.md` section 6.
  - `--dry-run` writes nothing.

  **Acceptance**:
  - Fixture pages produce the spec 3a shape.
  - A missing anchor prints the URL and the anchor, exits 1, and leaves the cache untouched.
  - A zero-row provider exits 1 and writes nothing.
  - A fetch error prints `fetch failed` and exits 1.
  - A Codex slug with no Standard-table row keeps the entry with a null price and prints a stderr warning.
  - A stale cache (older `fetched_at` than the seed) is not used. Test covers the rule in `catalog_loader`.
  - `grep openrouter.ai agent_notes/commands/models.py` returns no hits.

- [x] **T03 Tier and recency ranking** (Req 4, 2e, 3c for `provisional_coding_index`)

  **Files**:
  - `agent_notes/data/catalog/rules.yaml` (add `tiers`; remove `provisional_coding_index`, lines 56-78);
  - `agent_notes/domain/model.py` (remove `rank`, `coding_index`, `intelligence_index`, `created_at`, `provisional_coding_index` and the `rank_score` property at 28-35; add derived `tier` and `version`);
  - `agent_notes/registries/model_registry.py` (`_frontier_key`, 32-42, replaced by the sort in `plan.md` section 4);
  - `agent_notes/registries/catalog_loader.py` (`_merge_rules`, line 122, merges `tiers` from user overrides);
  - `agent_notes/services/model_resolver.py` (`_eligible`, 67-72);
  - `agent_notes/commands/list.py` (22-48);
  - `agent_notes/commands/config.py` (78-130);
  - `agent_notes/commands/models.py` (refresh warns on a model with no tier).

  **Changes**:
  - Tier rules and version per spec 4a and 4b.
  - Sort per `plan.md` section 4.
  - A model without a tier is not eligible for automatic selection (spec 4d).
  - `list models` and `config role-model` drop the score columns and the `*` legend. Replacement columns are a confirm-with-owner item.

  **Acceptance**:
  - A synthetic registry sorts by tier, then newer version, then id.
  - `claude-fable-5-2` ranks above `claude-fable-5-1`, which ranks above `claude-fable-5`.
  - `gpt-6.2-astra` gives version (6, 2).
  - A model with no tier is never returned by automatic selection.
  - Refresh warns on stderr with the id of a model that matches no tier rule.
  - `list models` and `config role-model` print no `coding` or `int` column.

## Phase B — Behaviour around the catalog (T04–T05)

- [x] **T04 Unknown-pin warning** (Req 5; after T02)

  **Files**:
  - `agent_notes/services/model_resolver.py` (pin branch, lines 200-203);
  - `tests/unit/services/test_model_resolver_pin_warning.py` (new).

  **Changes**:
  - A pinned id that is not in the catalog prints a stderr warning naming the role, the pinned id and the model used instead. The warning is printed once the fallback is chosen.
  - The fall-through order is unchanged: user config, then budget and rank.

  **Acceptance**:
  - A synthetic unknown pin produces the warning and the fallback model.
  - A valid pin produces no warning.

- [x] **T05 Cost fallback to catalog base rates** (Req 6, confirm with owner before starting)

  **Files**:
  - `agent_notes/cost/_pricing.py` (`get_price`, 37-50; `_ANTHROPIC_FALLBACK` at 30 and `_UNPRICED` at 34 removed or kept only for ids in neither source);
  - `tests/unit/cost/test_pricing_seed_divergence.py` (checks only models with a `pricing.yaml` row);
  - `tests/unit/cost/test_pricing_cache_rates.py` (no change in this ticket; T06 adds entries);
  - `tests/unit/cost/test_pricing_fallback.py` (new).

  **Changes**:
  - For an id with no `pricing.yaml` row, use the catalog base rates with the standard multiples in `plan.md` section 7, and print a stderr warning naming the model.
  - Owner decides the id-in-neither-source case (spec 6c).

  **Acceptance**:
  - A synthetic unpriced Claude id bills at catalog base rates with cache read 0.1x, write 5m 1.25x and write 1h 2x.
  - A synthetic unpriced OpenAI id bills cache writes at 0.
  - A `pricing.yaml` row wins over the fallback.
  - The warning is printed.

## Phase C — Data and tests (T06–T07)

- [x] **T06 Live refresh, freeze and data cleanup** (Req 7, 3d, 3e, 4f)

  **Files**:
  - `agent_notes/data/catalog/seed.json` (written by `freeze`, not by hand);
  - `agent_notes/data/pricing.yaml` (three rows added; rows for dropped models kept);
  - `agent_notes/data/catalog/rules.yaml` (remove the `gpt-5-6-sol` entry from `price_overrides`, lines 47-54; prune `deprecated`, lines 92-99; delete class rules that match no catalog model, lines 6-35);
  - `tests/unit/cost/test_pricing_cache_rates.py` (three `DECLARED_DEVIATIONS` entries: `("Anthropic", "Claude Fable 5.2")`, `("OpenAI", "GPT-6.2 Astra")`, `("OpenAI", "GPT-6.2 Sol")`, each with its vendor URL and quoted figure).

  **Changes**:
  - Run `XDG_CACHE_HOME=<new temp dir> agent-notes models refresh`, then `agent-notes models freeze`. Do not edit `seed.json` by hand.
  - Owner decides the scout result (spec 7f) before the freeze.
  - Pricing rows: `claude-fable-5-2` ($8 / $40; cache read $0.20; write 5m $10; write 1h $16), `gpt-6.2-astra` ($8 / $40; cached $0.40), `gpt-6.2-sol` ($2 / $10; cached $0.10).

  **Acceptance**:
  - The seed holds the 21 models of spec 7a, or each difference is recorded with its upstream cause.
  - Result: 20 models (14 Claude, 6 Codex), not 21. `claude-sonnet-4-5` is Retired on the deprecations page (2026-11-30), so refresh leaves it out; the other 20 match spec 7a.
  - The role table matches spec 7e, or the scout difference is recorded as the owner decided.
  - `agent-notes build` succeeds.
  - `test_pricing_cache_rates` passes (SC-007).
  - Pricing: `test_pricing_seed_divergence` passes for every model in the seed.

- [x] **T07 Test rewrite to invariants and synthetic fixtures** (Req 8; after T06)

  **Files**: the files listed in `plan.md` section 10.

  **Changes**:
  - Live ids, counts and default picks move out of unit tests into synthetic fixtures (spec 8a).
  - Delete `UNRATED_BY_DECISION` and the coding-index band tests in `tests/unit/registries/test_catalog_class_tiers.py`.
  - The deprecated-ladder test uses a synthetic deprecated model.
  - OpenRouter fake-payload tests are replaced by parser tests on the T01 fixtures.
  - Add the live invariants of spec 8e.

  **Acceptance**:
  - `uv run pytest tests/ -q` is green (SC-002).
  - The live invariants pass on the committed seed.
  - Grep for `UNRATED_BY_DECISION`, `coding_index`, `intelligence_index` and `provisional_coding_index` in `tests/` returns no hits outside fixtures that name them as removed fields (SC-010).

## Phase D — CI and closeout (T08–T09)

- [x] **T08 Workflow gate, PR body and refresh role table** (Req 9; after T02, T03)

  **Files**:
  - `.github/workflows/update-models.yml` (step name, line 26; gate, lines 31-47; PR body, lines 63-76; header comment, lines 33-35);
  - `scripts/dev/update-models` (header, line 2; echo, line 25);
  - `agent_notes/commands/models.py` (role table printed by `refresh` after the diff).

  **Changes**:
  - Gate per `plan.md` section 9: projection over `{id, deprecated, price_in, price_out}`.
  - PR body per `plan.md` section 9: refresh diff and the role table; curation text removed.
  - Keep triggers, permissions, gh CLI PR step, draft-on-red and fail-on-red (spec 9a).
  - `scripts/dev/update-models` keeps its shape: `refresh`, then `freeze`.

  **Acceptance**:
  - SC-008: the gate ignores `fetched_at`, entry order and `display_name`, and reacts to `price_in`, `price_out` and `deprecated` changes. Checked by a local run of the gate against two fixture seeds.
  - A local run of the PR-body step against a fixture refresh contains the diff and the three role tables.
  - The workflow file is valid YAML.

- [x] **T09 Docs, PR #50 closeout and verification run** (Req 10; after T01–T08)

  **Files**:
  - `CHANGELOG.md` (Unreleased entry);
  - `docs/ADD_MODEL.md` (lines 69-71 and 78, and the coding-score rules; per owner confirmation);
  - `docs/ADD_ROLE.md` (line 1, per owner confirmation);
  - `README.md` (no change unless the owner decides otherwise; see spec 10c).

  **Actions**:
  - Run the success criteria in `spec.md`: SC-001 (live sandbox refresh), SC-002, SC-003, SC-004 (simulated new model), SC-005 (simulated page restructure), SC-006 (role table), SC-007, SC-009 and SC-010 (grep gates).
  - Close PR #50 as superseded (SC-011). This is outward-facing: it needs the owner's go-ahead. Do not merge it.

  **Acceptance**:
  - Each SC is recorded with its result in this ticket's note.
  - PR #50 is closed, or the ticket records that it awaits the owner's go-ahead.

## T09 result note (2026-12-02)

Hardening added after batch 2: a `claude-*` class catch-all in `rules.yaml` (an unknown Claude family loads, stays untiered, and refresh warns); `test_effort_model_gating.py` no longer needs a live model id.

| SC | Result |
|---|---|
| SC-001 live refresh | Pass. Fresh `XDG_CACHE_HOME`, non-dry refresh: 14 Claude and 6 Codex models, no warnings. `scripts/ci/catalog-gate.py` of the committed seed against the new cache exits 0 (no model, price or deprecation difference). The set differs from spec 7a only by `claude-sonnet-4-5` (Retired on 2026-11-30; no link on the models page). |
| SC-002 suite | Pass. `uv run pytest tests/ -q` is green. |
| SC-003 build | Pass. `agent-notes build` succeeds. |
| SC-004 new model, no hand edit | Pass. `test_new_codex_slug_in_a_known_tier_resolves_with_no_rules_or_pricing_edit`, plus the unknown-Claude-family test. |
| SC-005 page restructure | Pass. With `## All models` renamed: exit 1, prints the URL and `missing heading '## All models'`, and a pre-existing cache file is byte-identical afterwards. |
| SC-006 role table | Pass. `models refresh` prints the before/after table for claude, codex and opencode; the live picks match 7e, with scout on `gpt-6-luna` (owner decision 7f). |
| SC-007 deviations | Pass. `test_pricing_cache_rates` passes with entries for Fable 5.2, GPT-6.2 Astra and GPT-6.2 Sol. |
| SC-008 gate | Pass. `tests/unit/scripts/test_catalog_gate.py` runs `scripts/ci/catalog-gate.py` on two fixture seeds: it ignores `fetched_at`, order, `display_name` and `context_length`, and reports a change to `price_in`, `price_out` or `deprecated` and an added or removed id. |
| SC-009 no OpenRouter in the catalog path | Pass. 0 hits for `openrouter.ai`, `_OPENROUTER_URL`, `_fetch_openrouter` in `agent_notes/` and `.github/`. The remaining `openrouter` matches in `agent_notes/` are the key-reveal rule in `lead.md` and `global-claude.md`, and a provider-name example in `commands/config.py`. |
| SC-010 score fields removed | Pass. 0 hits for `coding_index`, `intelligence_index`, `provisional_coding_index`, `UNRATED_BY_DECISION` in `agent_notes/` and `tests/`. |
| SC-011 PR #50 | Awaits lead. |

## Dependencies

| Ticket | Depends on |
|---|---|
| T01 | — |
| T02 | T01 |
| T03 | T02 |
| T04 | T02 |
| T05 | T02 |
| T06 | T03, T05 |
| T07 | T03, T04, T05, T06 |
| T08 | T02, T03 |
| T09 | T01–T08 |

**Order:**
1. T01, then T02.
2. T03, T04 and T05 after T02. T04 and T05 do not need T03. T05 waits for the owner's confirmation of spec R6.
3. T06 after T03 and T05. The owner decides the scout result (spec 7f) before the freeze.
4. T07 after T06.
5. T08 after T02 and T03.
6. T09 last: verification run and PR #50 closeout.
