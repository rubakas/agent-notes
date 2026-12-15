Built only after spec 019 (`spec/019-fast-honest-tests`) has landed on `develop`. Spec 019 is not on `develop` yet, and both specs touch many of the same test files.

# 020 — Remove OpenCode and GitHub Copilot: Tasks

Epic: #86

This is the ticket index for `spec.md`. Requirement and Success Criteria numbers refer to `spec.md`.

- Paths are relative to the agent-notes repo root, unless they start with `~/` (user files; never edited by this work).
- Each ticket ends green: `uv run pytest tests/ -v`, `uv run python -m agent_notes build`, `uv run python -m agent_notes validate`. The suite stays green after every ticket, so each removal ticket updates the test files for its own area. T09 is the sweep for what is left.
- Tickets do not push, open a PR or create a branch.
- Owner roles: `coder`, `tech-writer`, `reviewer`, `lead`.
- Open items in `spec.md` name the ticket each one blocks.

## Phase A — Codex and stale state first (T01, T02)

- [ ] **T01 Delete the dead OpenCode branch from the Codex sandbox rule** (Req 2; SC-003) (lead, proposed 2026-12-15, revised) — #54
  - Owner: coder. Blocked by: spec 019 landed.
  - Files:
    - `agent_notes/data/templates/frontmatter/codex.py` (`_sandbox_mode`, delete the `opencode.permission.edit` branch at `:77-80`; the `claude.tools` rule at `:68-75` stays);
    - `tests/unit/templates/test_codex_frontmatter.py` (helper `:25-41` drops the OpenCode permission argument; the OpenCode cases `:142-143` and `:259-264` are deleted; one test documents the remaining rule).
  - Steps:
    1. Before any edit: `uv run python -m agent_notes build`, then copy `dist/codex/agents/` into a scratch directory outside the repo (`$SCRATCH/codex-before`).
    2. Delete the `opencode.permission.edit` branch in `_sandbox_mode`.
    3. Update the codex tests as listed. The one test that stays asserts: `Write` or `Edit` in `claude.tools` gives `workspace-write`, otherwise `read-only`.
    4. Rebuild and diff against the capture. The `agents.yaml` files are not changed by this ticket.
  - Tests: the updated codex tests (Req 2b).
  - Done when: `diff -r "$SCRATCH/codex-before/agents" dist/codex/agents` is empty (SC-003). The suite passes. The OpenCode blocks in `agents.yaml` are still present (they go in T04, and a second diff runs after T04).

- [ ] **T02 A state file that names a removed CLI does not crash** (Req 3; SC-004) (lead, proposed 2026-12-15) — #55
  - Owner: coder. Blocked by: T01.
  - Files:
    - `agent_notes/commands/regenerate.py` (`:113-126` and `:144`);
    - `agent_notes/commands/config.py` (`:104`, `:171`), `agent_notes/commands/set_role.py` (`:77`, `:113`, `:126`, `:137`), `agent_notes/commands/config_review.py` (`:119`, `:230`), `agent_notes/services/diagnostics/_display.py` (`:90`, `:124`), `agent_notes/commands/wizard/execute.py` (`:123`) (guard only those that raise on a stale name);
    - new `tests/functional/commands/test_regenerate_stale_cli.py`.
  - Steps:
    1. For each listed site, run its command with a state file that names `gone-cli` (a fake name). Record which ones raise `KeyError` (Open items 3).
    2. In `regenerate.py`, skip an unknown CLI at `:113-126` and `:144`. Print one stderr line that names it and points to `agent-notes doctor`. Keep exit status for the other CLIs.
    3. Guard each reachable site from step 1 with the same rule.
    4. Leave `_checks.py:180-192` (doctor DELETE fix) and `_install_helpers.py:52-57` unchanged.
  - Tests: the new test (Req 3e). It asserts one stderr line, no traceback and the same exit status for the known CLIs. A second case covers each guarded site from step 1.
  - Done when: the new test passes with `gone-cli`. `regenerate` on a state file that names `opencode` (still a known CLI at this point) passes unchanged.

## Phase B — Remove the two CLIs by area (T03 to T07)

- [ ] **T03 Remove the GitHub Copilot descriptor and its outputs** (Req 1a, 1b, 4c, 5b, 5c, 7b, 7c; SC-001 in part) — #56
  - Owner: coder. Blocked by: T02.
  - Files:
    - delete `agent_notes/data/cli/copilot.yaml` and `agent_notes/data/global-copilot.md`;
    - `agent_notes/config.py` (`_FALLBACKS` `:121`; constants `GITHUB_HOME` `:151`, `DIST_GITHUB_DIR` `:154`, `GLOBAL_COPILOT_MD` `:157`);
    - `agent_notes/services/rendering.py` (`:571-572` imports of `GLOBAL_COPILOT_MD` and `DIST_GITHUB_DIR`; `:598-603` the write; `:608` drop `copilot` from `_handled`; `:493` comment);
    - `agent_notes/commands/_install_helpers.py` (`:8` import of `DIST_GITHUB_DIR`; `:38-39` in `count_global`);
    - `agent_notes/commands/validate.py` (`:187`);
    - `agent_notes/commands/doctor.py` (`:12` the `DIST_GITHUB_DIR` name and `:14` the `GITHUB_HOME` name only).
  - Tests (Copilot cases only):
    - `tests/conftest.py` (`:72`, `GITHUB_HOME` in the scratch-home setup);
    - `tests/unit/test_conftest_guard.py` (`:15`, `GITHUB_HOME` only);
    - `tests/functional/commands/cleanup_world.py` (`:30`);
    - `tests/functional/commands/test_list_command.py` (`:16`);
    - `tests/functional/commands/test_validate_path_filter.py` (`:21`, `:26` and the `github` folder);
    - `tests/unit/commands/test_count_agents.py` (`:62-67`, delete the case);
    - `tests/unit/commands/test_install_state_fail_closed.py` (`:51`);
    - `tests/unit/commands/test_regenerate_fresh_package.py` (`:40`, and the Copilot entries at `:123-135`);
    - `tests/unit/commands/test_wizard_role_ordering.py` (`:70`, the fake CLI key becomes `codex`);
    - `tests/unit/registries/test_registries.py` (`:67`, comment);
    - `tests/unit/services/test_build_functions.py` (`:113`, Copilot entry);
    - `tests/unit/services/test_install_manifest_placement.py` (`:34`);
    - `tests/unit/services/test_lead_tool_names.py` (`:55`, the `copilot` parameter);
    - `tests/unit/services/test_rendering_includes.py` (Copilot fixtures `:65-74` and `:113-121`).
  - Steps:
    1. Delete the descriptor and the global file.
    2. Remove the Copilot fallback and constants; fix each importer listed above.
    3. Update the test files listed above.
  - Done when: `grep -ri copilot agent_notes/` returns only `rendering.py`'s alias comment, which T05 rewords (Req 5d), and `pricing.yaml` comments (T06). The suite passes. `agent-notes build` writes no `dist/github/`.

- [ ] **T04 Remove the OpenCode descriptor, template, renderer branch, agent blocks and commands** (Req 1, 4a, 4b, 5a, 5b, 5c, 7a, 7b, 7c, 7f, 9a, 9b; SC-001, SC-003) — #57
  - Owner: coder. Blocked by: T03.
  - Files:
    - delete `agent_notes/data/cli/opencode.yaml`, `agent_notes/data/templates/frontmatter/opencode.py`, `agent_notes/data/global-opencode.md`;
    - `agent_notes/data/templates/frontmatter/base.py` (`COLOR_TO_HEX`, `:14-32`);
    - `agent_notes/data/agents/agents.yaml` (delete the 22 `opencode:` blocks; keep `codex:` exclude blocks and `codex_exclude` keys);
    - `agent_notes/config.py` (`_FALLBACKS` `:120`; constants `OPENCODE_HOME` `:150`, `DIST_OPENCODE_DIR` `:153`, `GLOBAL_OPENCODE_MD` `:156`);
    - `agent_notes/services/rendering.py` (`:92-97` `_TOOL_NAMES["opencode"]`; `:571-572` OpenCode imports; `:591-596` the write; `:607-608` `opencode` in `_handled`; `:545` comment);
    - `agent_notes/commands/models.py` (`:147` tuple becomes `("claude", "codex")`);
    - `agent_notes/commands/validate.py` (`:37` import; `:83-108` OpenCode agent block; `:186` entry);
    - `agent_notes/commands/doctor.py` (`:12` and `:14`, the OpenCode names);
    - `agent_notes/commands/_install_helpers.py` (`:8` import; `:36-37` in `count_global`).
  - Tests (OpenCode cases; delete `tests/unit/templates/test_opencode_frontmatter.py`):
    - `tests/conftest.py` (`:72` comment, `:84` `OPENCODE_HOME`);
    - `tests/unit/test_conftest_guard.py` (`:15`, `OPENCODE_HOME`);
    - `tests/functional/commands/cleanup_world.py` (`:29`);
    - `tests/functional/commands/test_build_prunes_dist.py` (`:21`, the stale file uses `claude`);
    - `tests/functional/commands/test_install_fresh_render.py` (`:101-129`, the OpenCode render moves to `codex`);
    - `tests/functional/commands/test_validate_command.py` (`:30-35`);
    - `tests/functional/commands/test_validate_path_filter.py` (`:25`, `:35`);
    - `tests/functional/commands/test_validate_skill_rules.py` (`:56`);
    - `tests/unit/commands/test_install_state_fail_closed.py` (`:50`, the OpenCode patch);
    - `tests/functional/commands/test_config_command.py` (`:120-143`, the `opencode` CLI case uses `codex`);
    - `tests/integration/build_output/test_build_output.py` (`:37-42`, delete the two tests);
    - `tests/unit/commands/test_config_role_model_index.py` (`:101-221`, the OpenCode cases use `codex`);
    - `tests/unit/commands/test_config_wizard_non_fatal.py` (`:9`);
    - `tests/unit/commands/test_models_command.py` (`:311`, `:339`);
    - `tests/unit/commands/test_regenerate_fresh_package.py` (`:39`, `:118`, `:129`, `:135`, the OpenCode entries);
    - `tests/unit/commands/test_review_role_models.py` (`:57`, count becomes `claude 3 + codex 4`);
    - `tests/unit/registries/test_live_catalog_invariants.py` (`:56`, list becomes `["claude", "codex"]`);
    - `tests/unit/memory/test_brain_install.py` (`:181`);
    - `tests/unit/memory/test_two_memory_options.py` (`:18`, `:30`, `:39`);
    - `tests/unit/services/test_agent_rules_and_discoveries.py` (`:58-62`, the OpenCode case; the codex case stays);
    - `tests/unit/services/test_browser_tester_agent.py` (`:25-28`, `:71-77`);
    - `tests/unit/services/test_generate_agent_files_pins.py` (`:137-143`);
    - `tests/unit/services/test_install_manifest_placement.py` (`:33`, `:147-149`);
    - `tests/unit/services/test_model_resolver_characterization.py` (`:635`, `:653`, `:673`);
    - `tests/unit/services/test_rendering_includes.py` (OpenCode fixtures `:60-76` and `:108-124`);
    - `tests/unit/services/test_lead_tool_names.py` (`:24-41`, the OpenCode tests are deleted);
    - `tests/unit/services/test_build_functions.py` (`:109-113`, the OpenCode entry);
    - `tests/unit/services/test_install_cleanup_stale.py` (`:425`, use a fake name).
  - Steps:
    1. Delete the descriptor, template and global file. Remove `COLOR_TO_HEX` (its only user is the deleted template).
    2. Delete the 22 `agents.yaml` blocks. Confirm the Codex output is unchanged: diff against the T01 capture.
    3. Remove the OpenCode fallback, constants and importers. Fix `models.py` in the same step, or `models.py:170` raises `KeyError`.
    4. Update the tests listed above. Each file change is one assertion, fixture or patch line.
  - Done when: `grep -ri opencode agent_notes/` returns only the comments that T05 rewords. `agent-notes build` writes no `dist/opencode/`. The Codex capture from T01 is still byte-identical (SC-003). The suite passes.

- [ ] **T05 Remove OpenCode and Copilot from comments, help text and messages** (Req 1d, 1e, 5d, 7d, 7e) — #58
  - Owner: coder. Blocked by: T04.
  - Files:
    - `agent_notes/cli.py` (`:32` help example; `:372` `--cli` help);
    - `agent_notes/commands/install.py` (`:131`) and `agent_notes/commands/wizard/execute.py` (`:342`): message (lead, proposed 2026-12-15: "Restart Claude Code / Codex to pick up changes.");
    - `agent_notes/domain/agent.py` (`:18-20`);
    - `agent_notes/services/install_plan.py` (`:82-83`, `:183`, `:369-372`; `_one_backup_per_target` stays);
    - `agent_notes/services/rendering.py` (`:77-80` comment, `:120` and `:135` docstring and message, `:322-323` comment, `:493` comment);
    - `tests/unit/synthetic_catalog.py` (`:7`, comment);
    - `tests/unit/registries/test_registries.py` (`:67` comment, if T03 did not reword it).
  - Tests: any test that asserts on the old message text (grep `Restart Claude Code / OpenCode` in `tests/`) is updated.
  - Done when: `grep -ri -E 'opencode|copilot' agent_notes/` is empty. `agent-notes --help` shows the `codex` example.

- [ ] **T06 Remove the OpenCode cost backend and reword the pricing comments** (Req 8; SC-002 in part) — #59
  - Owner: coder. Blocked by: T05.
  - Files:
    - delete `agent_notes/cost/_opencode_backend.py`;
    - `agent_notes/cost/cost_report.py` (`:7`, `:9`, `:12-13`, `:31-34`, `:37-49`, `:73-78`, `:84-91`): Claude path only; the message at `:34` names Claude Code transcripts;
    - `agent_notes/data/pricing.yaml` (`:70-71` and `:99` comments only; price rules stay);
    - delete `tests/unit/cost/test_opencode_backend_pricing.py` (move `TestGithubCopilotAliasPricing`, `:234-256`, to `tests/unit/cost/test_pricing_fallback.py` as `TestDottedAliasPricing` with a neutral prefix; lead, proposed 2026-12-15);
    - delete `tests/unit/cost/test_opencode_backend_connection.py`;
    - `tests/unit/cost/test_cost_report_scoping.py` (`:378-403`, the `OPENCODE` environment cases);
    - `tests/unit/cost/test_pricing_fallback.py` (`:51`, and the moved class);
    - `tests/unit/cost/test_pricing_seed_divergence.py` (`:18-19`, `:55`, `:65-67`, `ALIAS_PREFIX` becomes a neutral prefix);
    - `tests/unit/services/test_user_config_cost_report.py` (`:241-242`).
  - Done when: `grep -ri opencode agent_notes/cost/` is empty. `cost_report` prints the Claude report or "No session data found" with the Claude-only message. The suite passes.

- [ ] **T07 Remove the OpenCode plugin, the build and release steps, and the packaging metadata** (Req 6; SC-006) — #60
  - Owner: coder. Blocked by: T06.
  - Files:
    - delete `agent_notes/data/plugin/opencode-index.js.template`, `scripts/build-opencode-plugin.sh`, `.opencode-plugin/index.js`, `.opencode-plugin/package.json`;
    - `scripts/build-plugins` (`:4`, `:8`, `:16-21`): Claude only; `--cli` accepts `claude` (lead, proposed 2026-12-15; Open items 5);
    - `scripts/release` (`:207` comment; `:216` drops `.opencode-plugin/`);
    - `pyproject.toml` (`:8`, `:14`);
    - `.claude-plugin/plugin.json` (`:5`, `:14`, `:19`);
    - `.gitignore` (`:35` `.opencode/`; lead, proposed 2026-12-15);
    - `tests/integration/plugin_builders/test_plugin_builders.py` (`:8`, `:23`, `:35-64`: delete the OpenCode builder tests).
  - Done when: `scripts/build-plugins --help` lists `claude` only. `grep -ri opencode scripts/ pyproject.toml .claude-plugin/ .gitignore` is empty. `git ls-files .opencode-plugin` is empty after the commit. The suite passes.

## Phase C — Skills, sweep and docs (T08 to T11)

- [ ] **T08 Reword the skill text that names OpenCode** (Req 10; SC-002 in part) — #61
  - Owner: coder. Blocked by: T07.
  - Files:
    - `agent_notes/data/skills/chrome-test/SKILL.md` (`:30`);
    - `agent_notes/data/skills/chrome-test/MANUAL-FALLBACK.md` (`:3`);
    - `agent_notes/data/skills/codebase-design/DESIGN-IT-TWICE.md` (`:21`);
    - `agent_notes/data/skills/review/SKILL.md` (`:49`);
    - `agent_notes/data/skills/security-audit/SKILL.md` (`:31`);
    - the mirrors under `.claude-plugin/skills/` are regenerated by the build, not hand-edited.
  - Steps: reword each line to name Claude Code and Codex. Keep the meaning of each rule. Run the build. Check whether the build creates `.claude-plugin/skills/security-audit/` (Open items 9).
  - Done when: `grep -ri opencode agent_notes/data/skills/ .claude-plugin/skills/` is empty. `THIRD_PARTY_SKILLS.yaml:126` and `:283` are unchanged (provenance). The suite passes.

- [ ] **T09 Sweep the leftover tests and the allow-list** (Req 11b leftovers; SC-002) — #62
  - Owner: coder. Blocked by: T08.
  - Files:
    - `tests/unit/services/test_resolve_effort.py` (`:159-164`, `:258-354`: the routing cases use a neutral provider name in place of `github-copilot`; `opencode` backend name becomes `codex`; lead, proposed 2026-12-15);
    - `tests/unit/registries/test_provider_registry.py` (`:43-47`: drop `github-copilot` from the unsupported list; lead, proposed 2026-12-15);
    - `tests/functional/commands/test_install_flags_idempotent.py` (`:24`, `:80`: the shared project `AGENTS.md` test needs a second CLI that stays; lead, proposed 2026-12-15);
    - `tests/unit/services/test_deletion_safety.py` (`:458-465`: same reason);
    - `tests/unit/scripts/test_review_eval.py` (`:708-709`: [TO VERIFY] Open items 11);
    - `tests/eval/review/cases/sqlite-not-closed/` (kept; Open items 10).
  - Done when: `grep -ri -E 'opencode|copilot' tests/` returns only `tests/eval/review/cases/sqlite-not-closed/` (SC-002). The suite passes.

- [ ] **T10 Update the current docs** (Req 12; SC-002 in part) — #63
  - Owner: tech-writer. Blocked by: T09.
  - Files:
    - `README.md` (`:3`, `:20`, `:24`, `:110-120` Plugin section and its OpenCode step at `:113`, `:288`, `:305`, `:358`, `:446-447`, `:547`);
    - `docs/CLI_CAPABILITIES.md` (`## OpenCode` `:974` to the end of that section; cross-CLI matrix `:1686`; GitHub Copilot provider rows `:903`, `:927-928`);
    - `docs/ARCHITECTURE.md` (6 matches), `docs/ADD_CLI.md` (12), `docs/ADD_MODEL.md` (8), `docs/ADD_ROLE.md` (2), `docs/ADD_WIZARD_CAPABILITY.md` (3), `docs/WRITING_A_PLUGIN.md` (4).
  - Steps: list each occurrence by line before the edit, then reword or delete it. Do not touch the history files in Req 13.
  - Done when: `grep -ri -E 'opencode|copilot' README.md docs/ARCHITECTURE.md docs/ADD_CLI.md docs/ADD_MODEL.md docs/ADD_ROLE.md docs/ADD_WIZARD_CAPABILITY.md docs/WRITING_A_PLUGIN.md docs/CLI_CAPABILITIES.md` is empty, except the upgrade section in T11. `git diff` touches no history file (SC-008).

- [ ] **T11 Upgrade section and changelog entry** (Req 14; SC-007; P4 open) — #64
  - Owner: tech-writer. Blocked by: T10.
  - Files:
    - `README.md` (`:55-67`, a new subsection before "Update in place");
    - `CHANGELOG.md` (`## [Unreleased]` at `:5`).
  - Steps:
    1. Confirm the uninstall flags for local installs, with the old version (Open items 12).
    2. Write the three-step order (Req 14a) and the five leftover paths (Req 14b).
    3. Add the changelog entry under `## [Unreleased]`. It names the removal, the upgrade order, the leftover paths and that the change is breaking. Do not change past entries.
  - Done when: SC-007 holds. The release number is not set here (Open items 2).

## Phase D — Final review and verification (T12)

- [ ] **T12 Final review and verification** (SC-001 to SC-009; Verification) — #65
  - Owner: reviewer and lead. Blocked by: T11.
  - Files: none changed by this ticket, except fixes sent back to the owning ticket.
  - Steps:
    1. Run the full Verification list in `spec.md`: `uv run pytest tests/ -v`, `uv run python -m agent_notes build`, `uv run python -m agent_notes validate`.
    2. The Codex byte-identity diff against the T01 capture (SC-003).
    3. The stale-state run with a state file that names `opencode` (SC-004), and the sandbox install with a fake `HOME` (SC-009).
    4. The greps in SC-002, and the release-script checks in SC-006.
    5. The upgrade order, run by hand: install the OLD version (3.0.1) under a fake `HOME`, run `uninstall` with the old version, then `pipx upgrade` and `agent-notes install` with the new one. Record the leftovers.
    6. Check `git diff develop -- specs/ docs/AUDIT-* docs/RESEARCH-* docs/PLAN-* docs/ENGINE_PLAN.md docs/REFACTOR_PLAN.md docs/superpowers/` (SC-008).
  - Done when: every SC-001 to SC-009 check passes, or each failure is listed in the report with the ticket that owns it. Open items are listed in the report.

## Dependencies

| Ticket | Blocked by |
|---|---|
| T01 | spec 019 landed (no new key; deletes the dead branch at `codex.py:77-80`) |
| T02 | T01 |
| T03 | T02 |
| T04 | T03 |
| T05 | T04 |
| T06 | T05 |
| T07 | T06 |
| T08 | T07 |
| T09 | T08 |
| T10 | T09 |
| T11 | T10 |
| T12 | T11 |

**Order:**
1. T01 (delete the dead Codex branch first, so the Codex output is captured and checked before any OpenCode block goes).
2. T02 (stale state tolerance, before any CLI is removed).
3. T03 (Copilot), then T04 (OpenCode). Each one keeps the suite green.
4. T05 (comments and messages).
5. T06 (cost), T07 (plugin, build, release), T08 (skills). These three do not depend on each other and may run in any order after T05.
6. T09 (sweep), then T10 (docs) and T11 (upgrade docs and changelog).
7. T12 (final review and verification) last.
