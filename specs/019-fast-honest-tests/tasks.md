# 019 — Fast and Honest Tests: Tasks

This is the ticket index for `spec.md`. Requirement and Success Criteria numbers refer to `spec.md`.

- Paths are relative to the agent-notes repo root, unless they start with `/private/tmp/` (scratch files, read-only input).
- Each ticket that changes code ends green: `uv run pytest tests/ -q`, `uv run python -m agent_notes build`, `uv run python -m agent_notes validate`.
- Tickets do not push, open a PR or create a branch. Pushing and the CI check (SC-008) need the owner's approval (T24).
- A deleted or merged test is named in the ticket with the test that still covers the behaviour (spec L3).
- Open items in `spec.md` must be resolved before the ticket that depends on them closes. Each ticket records its result in its report.
- Owner roles: `coder`, `debugger`, `reviewer`, `tech-writer`, `lead`.

## Phase A — Spec and lock race (T01, T02, T03)

- [x] **T01 Spec** (spec: whole file)
  - Owner: tech-writer. Blocked by: none.
  - Files: `specs/019-fast-honest-tests/spec.md`, `specs/019-fast-honest-tests/tasks.md`.
  - Changes: write the spec from the owner's brief and the 2026-12-12 audit, checked against the code at `b917c3e`.
  - Acceptance: both files exist. Every code claim names a file and line that were read. Items not confirmed are listed under Open items.

- [x] **T02 Lock race root cause** (Req 2a; D2)
  - Owner: debugger. Blocked by: T01.
  - Files: none changed. Reads `agent_notes/data/skills/review/scripts/pr/run-checks.sh` (`:158`, `:172-188`, `:193-200`, `:210-230`), `agent_notes/data/skills/review/scripts/state.mjs` if it takes part, and `tests/node/review/runChecksLock.test.mjs:217-247`.
  - Changes: find why two suites ran at once on CI run 48917589383. Write the cause with file and line in the ticket notes.
  - Acceptance: the cause is named with file and line, and a reproduction is recorded (a loop that fails on the current code). No code is changed.
  - Result: root cause (debugger, 2026-12-15): in `run-checks.sh`, `take_lock`'s `mkdir "$lock"` ran outside the `.takeover` mutex, which only excluded other reapers. `reap_stale` re-judged under the mutex and then ran `rm -rf "$lock"` on whatever was at the path by then. Interleaving: the holder releases (`rm -rf`) while reaper P1 holds the mutex; P1's re-judge reads the dying holder (`kill -0` ok, `ps -o lstart=` empty so the start differs, pgid dead) and finds it stale; P2 mkdirs a fresh lock and writes its files; P1's `rm -rf` deletes P2's fresh lock; P1 mkdirs, so two suites run. Repro: 6 copies of the six-starter test at once plus 14 busy loops (`scratchpad/t02/stress.sh`): the original failed in 6 of 12 copies (1 with the CI message, 5 with a missing `pid.tmp`). Also the comment above `reap_stale` was misleading.

- [x] **T03 Lock race fix** (Req 2b, 2c; D2)
  - Owner: coder. Blocked by: T02.
  - Files: `agent_notes/data/skills/review/scripts/pr/run-checks.sh`; `agent_notes/data/skills/review/scripts/state.mjs` only if T02 names it. The stress test `tests/node/review/runChecksLock.test.mjs:217-247` is not changed.
  - Changes: fix the cause. Keep the stale-holder check at `run-checks.sh:182-186`.
  - Acceptance: `runChecksLock.test.mjs` passes 20 runs in a row locally. The Node suite passes. Mutation 5 in `spec.md` Verification (remove the stale-holder check) still fails the suite. The stress test diff is empty.
  - Result: creating the lock (mkdir plus the pr/lstart/started/pid files) and judging and removing a stale one now run under the same `.takeover` mutex (`reap_stale` became `take_mutex`/`drop_mutex`). A starter that cannot get the mutex sleeps 0.02 s and retries without counting toward `waited`, printing "waiting" or exiting 4. A live pid whose start time cannot be read is not stale. The 30 s mutex breaker, stale-holder check, no-pid grace, exit codes and `RUN_CHECKS_WAIT_SECONDS` are unchanged; comments updated. Stress (6 copies + 14 busy loops): fixed 0 failed in 3 batches (18 copies), pre-fix 3 of 12 copies failed in 2 batches. `runChecksLock.test.mjs` 20 of 20 passes in a row (machine loaded, load average about 20). Mutation 5 (delete the live-holder check) fails `six starters on a lock whose holder is dead, twenty rounds`. The test file is unchanged.

## Phase B — Hermetic suite (T04, T05, T06)

- [x] **T04 Session build and build copies** (Req 1a, 1b, 1c; C-1, C-2)
  - Owner: coder. Blocked by: T01.
  - Files: `tests/conftest.py` (`pytest_configure` `:20-29`, `pytest_sessionstart` `:40-53`); `tests/functional/brain/test_switch_memory.py` (`Sandbox`, `:18-29`); `tests/functional/test_install_review_pty.py` (`:5` docstring and its build call).
  - Changes: the session build runs with HOME and XDG_CONFIG_HOME set to a session scratch folder. A copy of `agent_notes/` (without `dist/`) is made once per session. `Sandbox` and the PTY test run from that copy.
  - Acceptance: after `uv run pytest tests/ -q` with Brain configured in the real HOME, `agent_notes/dist` equals the output of a blank-HOME `agent-notes build` (sha of the tree). The two subprocess tests pass. Output of the run is shown in the ticket.
  - Result: session build runs in a scratch HOME/XDG dirs, skipped in xdist workers; new session fixture `package_copy_root` (copy of `agent_notes/` without dist) feeds `Sandbox` and the PTY test via PYTHONPATH. Dist tree sha after a full run with the real HOME (Brain set) equals the blank-HOME build (5767159...); `## Memory` count in `dist/claude/agents/coder.md` is 0 (was 1).

- [x] **T05 Stale fixtures and the machine-dependent catalog test** (Req 1d, 1e; C-5, C-9)
  - Owner: coder. Blocked by: T01.
  - Files: the 23 literal `"backend": "local"` fixtures in these files: `tests/functional/commands/test_config_command.py`, `test_doctor_command.py`, `test_doctor_fix_safety.py`, `test_info_command.py`, `test_install_flags_confirm.py`, `test_regenerate_command.py`, `test_uninstall_command.py`; `tests/unit/commands/test_build_fails_loudly.py`, `test_config_role_model_index.py`, `test_config_wizard_non_fatal.py`, `test_doctor_brain.py`, `test_install_state_fail_closed.py`, `test_regenerate_fresh_package.py`, `test_set_role.py`; `tests/unit/services/test_generate_agent_files_pins.py`. Also `tests/unit/services/test_installer_credential_guard.py` (8 lines, after reading `_install_session_hook`). `tests/unit/registries/test_catalog_class_tiers.py:21`.
  - Changes: `"local"` becomes `"builtin"`. Line 21 passes `overrides_path=` a path that does not exist (`catalog_loader.py:249-251`).
  - Acceptance: `grep -rn '"backend": "local"' tests/` finds nothing. The suite passes. The catalog test passes with a user override file present in the test's `USER_OVERRIDES_PATH`.
  - Result: 21 literal `"backend": "local"` plus 2 `MemoryConfig(backend="local")` (23) became `builtin`. The 8 `memory_backend="local"` in the installer guard test were only a stand-in for "not brain" (`_install_session_hook` falls back to saved state on an empty value, and passes the value to `install_memory_hooks`), so they became `builtin` too. `test_catalog_class_tiers.py` passes `_NO_USER_OVERRIDES`. Proof (local check, not committed): with HOME holding a `models.yaml` that sets a haiku price_in to 1000, the file passes with the fix and fails 14 tests without it.

- [x] **T06 Node cleanup flake** (Req 1f; C-7)
  - Owner: coder. Blocked by: T01 and the root-cause check in `spec.md` Open items 1.
  - Files: `tests/node/review/captureHostile.test.mjs` (`:64` cleanup).
  - Changes: add the retry option to the cleanup once Open item 1 names the source of ENOTEMPTY. If the source is something else, change that instead and record it.
  - Acceptance: the 1100-file test (`:497-520`) passes 20 runs in a row.
  - Result: Open item 1 resolved. The failure is not an `rmSync` race on its own. Running the 1100-file test alone, unloaded, gave `ENOTEMPTY` at the cleanup (`:64`) in 10 of 10 runs, and 0 of 22 runs after the fix; the debugger's `git add -A ... unable to create temporary file: Invalid argument` (2 of 20 under load) has the same family of cause and did not recur. Cause (inferred from the 10 of 10 to 0 of 22 change, the gc process itself was not observed): the fixture holds enough loose objects for `git commit` to start a detached `git gc --auto`, which rewrites `.git` while the test runs and while its directory is removed. Fix at the cause: `makeRepo` sets `gc.auto=0` and `maintenance.auto=false`. No retry and no `maxRetries` were added. After the fix: 10 unloaded and 12 under 14 busy loops, 22 of 22 passed.

## Phase C — CI (T07, T08)

- [x] **T07 Node marker** (Req 3b)
  - Owner: coder. Blocked by: T01.
  - Files: `tests/integration/review/test_review_node.py` (add `pytestmark = pytest.mark.node`); `pyproject.toml` (`markers` list, `:59-62`).
  - Changes: register the `node` marker. Mark the module.
  - Acceptance: `uv run pytest tests/ -q -m node` runs the wrapper tests. `uv run pytest tests/ -q` still runs them. `uv run pytest tests/ -q -m "not node and not requires_network and not requires_clean_repo and not requires_build"` does not run them and does not run `requires_build` tests.
  - Result: `node` marker registered and set as `pytestmark` in the wrapper. `-m node` runs 3 passed, 1 skipped; the full-marker `-m` string collects 3504/3522 and none of the wrapper or `test_install_methods` tests; a plain collect still includes the wrapper (3 tests).

- [x] **T08 CI workflows** (Req 3a, 3c, 3d, 3e, 3f, 3g, 3h, 3j; D5; SC-001, SC-006)
  - Owner: coder. Blocked by: T07.
  - Files: `.github/workflows/validate.yml`; `.github/workflows/update-models.yml` (`:18-20`, `:22`, `:61-67`); `tests/unit/scripts/test_catalog_gate.py` (`:133-136`) only if the step order or versions change.
  - Changes:
    - `validate.yml`: `concurrency:` block (group by workflow and ref, cancel in progress). Checkout with `fetch-depth: 0`. setup-uv with `enable-cache: true`. Node 24 kept. zsh install removed from the `test` job. `-q` in place of `-v`. The `test` job runs `-m "not node and not requires_network and not requires_clean_repo and not requires_build"`. The build and validate steps stay.
    - New `node-review` job (Python 3.13): checkout with `fetch-depth: 0`, setup-uv with cache, `uv sync`, Node 24, zsh install, `uv run pytest tests/ -q -m node`.
    - `update-models.yml`: checkout with `fetch-depth: 0`. setup-uv with `enable-cache: true`. The test step is unchanged.
  - Acceptance: both files parse (`python -c "import yaml,sys; yaml.safe_load(open(sys.argv[1]))"` with the file path). `test_catalog_gate.py` passes. The CI run on the branch is green after the owner pushes (T24).
  - Result: `validate.yml` has the concurrency block, `fetch-depth: 0`, `enable-cache: true`, `-q` with the full `-m` string, no zsh in `test`, and a new `node-review` job. `update-models.yml` has `fetch-depth: 0` and `enable-cache: true`; step order and versions are unchanged, so `test_catalog_gate.py` is unchanged and passes (12). Local runs of the two job commands: Python `3504 passed, 1 skipped, 18 deselected`; Node `3 passed, 1 skipped, 3519 deselected`. CI itself is unchecked until T24.

## Phase D — Product changes (T09, T10)

- [x] **T09 YAML loader** (Req 4a; D3a)
  - Owner: coder. Blocked by: T01.
  - Files: `agent_notes/registries/_base.py` (`:5` import, `:11` `safe_load`); a new test file under `tests/unit/registries/`.
  - Changes: `getattr(yaml, "CSafeLoader", yaml.SafeLoader)` in place of `yaml.safe_load`. The new test loads every YAML file under `agent_notes/data/` with both loaders and asserts the results are equal.
  - Acceptance: the new test passes. The suite passes. `agent-notes build` output is unchanged (sha of `agent_notes/dist` before and after the change).
  - Result: `_base.load_yaml_file` uses `getattr(yaml, "CSafeLoader", yaml.SafeLoader)`; new `tests/unit/registries/test_yaml_loader_equivalence.py` (15 data files plus a non-empty check). libyaml is present here (`yaml.__with_libyaml__` True). Blank-HOME `build` median 0.21 s before, 0.17 s after (3 runs each). Dist sha unchanged (5767159...).

- [x] **T10 Exported `main` and grace knob** (Req 4b, 4c; D3b, D3c)
  - Owner: coder. Blocked by: T03 (both edit `run-checks.sh` and the engine).
  - Files: `agent_notes/data/skills/review/scripts/report.mjs` (`:903`); `agent_notes/data/skills/review/scripts/check.mjs` (`:529`); `agent_notes/data/skills/review/scripts/pr/run-checks.sh` (`:11`, `:71`, `:97`, `:139-151`); the generated engine (rebuilt with `engine/build.mjs`); a test that asserts the default grace is 5 (in `tests/node/review/`, the ticket picks the file).
  - Changes: `export function main`. `RUN_CHECKS_KILL_GRACE_SECONDS` replaces both 5 s graces, default 5. Comments updated.
  - Acceptance: `test_generated_engine_is_current` passes (`tests/integration/review/test_review_node.py:39-44`). The grace default test passes and fails if the default changes. The Node suite passes.
  - Result: `export function main` in `report.mjs` and `check.mjs` (entry guards unchanged). `RUN_CHECKS_KILL_GRACE_SECONDS` (whole number, at least 1, default 5, invalid falls back to 5) is read once by `run-checks.sh`, exported, and used by the `kill_group` loop (`kill_grace * 10` steps of 0.1 s) and the perl wrapper's `alarm($kill_grace)`. Default test: new `tests/node/review/runChecksKillGrace.test.mjs` (2 tests, source assertions on both defaults; changing the default to 6 makes one fail). The generated engine does not include these scripts, so `engine/build.mjs --check` reports it up to date and `review.js` is unchanged. A behavioural check of the knob at 1 s comes with T14.

## Phase E — Speed (T11 to T14)

- [x] **T11 World template** (Req 5a; spec area 4 F1)
  - Owner: coder. Blocked by: T04.
  - Files: `tests/functional/commands/cleanup_world.py` (`:17-32`); a new `tests/functional/commands/conftest.py`; the 13 files that use `World(`: `test_install_fresh_render.py`, `test_install_flags_idempotent.py`, `test_upgrade_replaces_old_review.py`, `test_synced_skills_protection.py`, `test_synced_protection_everywhere.py`, `test_copy_reinstall_renamed_reference_files.py`, `test_uninstall_safe.py`, `test_review_confirm_removals.py`, `test_install_honest_backups.py`, `test_install_flags_confirm.py`, `test_install_error_paths.py`, `test_install_cleanup_placement_order.py`, `test_build_prunes_dist.py` (all under `tests/functional/commands/`).
  - Changes: one dist build per session into a template folder. Each `World` copies the template. The `world` fixture is shared through the new `conftest.py`. Assertions do not change.
  - Acceptance: the suite passes. The functional commands time falls (recorded in T22).
  - Result: the session builds the dist once into a template; each `World` copies it (`copytree`). One shared `world` fixture in `tests/functional/commands/conftest.py` replaces 13 copies. F2 held: the input-validation tests use a `World` without dist. The 13 files: 53.7 s -> 44.6 s (median of 3, loaded machine).

- [x] **T12 Brain tests** (Req 5b, 5c, 5d; L5; SC-009)
  - Owner: coder. Blocked by: T04 (both edit `tests/conftest.py`).
  - Files: `tests/conftest.py` (`make_repo` `:88-97`, `brain_env` `:131-147`); `tests/unit/commands/test_brain_command.py` (`:186-196`, 30 notes); `tests/unit/brain/test_redact.py` (`:139`, 50_000 characters).
  - Changes: `make_repo` copies a template repo built once per session. The output-cap test writes 30 notes. The redact linearity test uses 50_000 characters.
  - Acceptance: the suite passes. The output-cap test fails when `OUTPUT_CAP` (`agent_notes/brain/recall.py:9`) is removed (checked in T22). The redact test fails on a planted quadratic pattern at the smaller size (checked in T22).
  - Result: `make_repo` copies a session template repo (no hand-written `.git`). Output-cap test: 21 notes (the minimum for more than 20 hits and more than 8000 characters: 8640), the limit test folded in; it fails with the cap removed (`assert 8640 <= 8000`). Redact linearity at 50_000 characters fails on a planted `[-a]+(?:Z|Y)` pattern (26.2 s against the 2.0 s bound). Brain hook and command tests run in-process through `tests/functional/brain/conftest.py`; a real subprocess is kept for raw "" and "not json" on 3 hooks, a good payload on 3, folder gone on 3, `test_hook_commands`, the `test_brain_cli` round trip and `test_concurrency`. Brain test files: 47.1 s -> 29.1 s.

- [x] **T13 Node repo and env templates** (Req 5e, 5f, 5g; spec area 5 S1, S2, S4)
  - Owner: coder. Blocked by: T10.
  - Files: `tests/node/review/capture.test.mjs` (`twoCommitRepo`, `:97`, 47 call sites); `tests/node/review/prepare.test.mjs` (`makeEnv`, `:36`); `tests/node/review/batch.test.mjs` (`makeEnv`, `:21`); `tests/node/review/state.test.mjs`.
  - Changes: one template per file, copied with `cpSync`. Tests that call `check.mjs` or `report.mjs` through `node` call `main` in-process. Each end-to-end CLI test keeps one spawn. The list of kept spawns goes in the ticket.
  - Acceptance: the Node suite passes. A `set-url` is used only where Open item 8 confirms it does not change what is measured. Per-file times are recorded (T22).
  - Result: Node suite 741 pass; whole-suite wall 30 s -> 25 s (loaded machine, `node --test tests/node/review/*.test.mjs`). Per-file medians of 3 (ms, before -> after): capture 21165 -> 14655, state 21225 -> 16087, prepare 23131 -> 20596, report 7791 -> 5035, liveRun 5012 -> 2922, verdict 2047 -> 253.
    - `capture.test.mjs`: `twoCommitRepo` builds one template and `cpSync`s it (timestamps kept) for its 47 call sites.
    - Open item 8: `prepare.test.mjs` and `state.test.mjs` `makeEnv` build one template (bare origin, seed, root clone, stubs) and copy it; the copy's `origin` URL is set to its own bare repo with `git remote set-url` in `seed` and `root`. Checked first: neither file reads or asserts on a remote URL (`grep remote|set-url` finds nothing), the call logs start empty, and the scripts only fetch from `origin`. `batch.test.mjs` `makeEnv` runs no git (a few `mkdir` and file writes), so it was left alone.
    - Open item 9 / 5g: new `tests/node/review/inProcess.mjs` (`runMain`) calls the exported `main` of `report.mjs` and `check.mjs` and captures stdout, stderr and status. Used for the helpers in `report.test.mjs` (render, previous, `check report`), `liveRun.test.mjs` (verdict line, render, `--out`) and `verdict.test.mjs` (the `verdict` helper). Spawns kept as end-to-end CLI checks: `liveRun.test.mjs` `--usage` refusal (exit 2 and stderr), `verdict.test.mjs` usage-error and `check.mjs findings` ESC tests, and every spawn of `check.mjs` in `evidence`, `pipeline`, `confinement`, `rules` and `parts`, and of `finish.mjs` and `capture.mjs` in `finish.test.mjs` (left as they are).
    - The target of 22 s for the whole suite (SC-004) is not reached here (25 s); the remaining time is in `runChecksLock` (20 s, mostly the untouched stress test), `prepare` (20 s, spawns of `prepare.mjs`), `finish`, `capture` and `captureHostile`.

- [x] **T14 Node lock test speed** (Req 5h, 5i, 5j; spec area 5 S6, S7, S8)
  - Owner: coder. Blocked by: T03, T10.
  - Files: `tests/node/review/runChecksLock.test.mjs` (`:256` `pauseFor(1200)`, `:257` grace 1 s, holder pauses at `:108`, `:126`, `:137`, `:310`, `:324`). The stress test at `:217-247` is not changed.
  - Changes: the old-lock test sets the lock directory's mtime into the past with `utimesSync` (`:256`). The grace knob replaces the 5 s wait. Holder pauses are shortened only where at least 0.5 s margin remains (L5).
  - Acceptance: the lock file passes 20 runs in a row. The diff touches no line in `:217-247`. Each change to a pause is recorded with its margin.
  - Result: `runChecksLock.test.mjs` 20 of 20 passes in a row; its file time 27.2 s -> 20.7 s (median of 3; the 20-round stress test is most of the rest and is untouched, no diff hunk in `:217-247`). Changes, each with its margin:
    - `:256` `pauseFor(1200)` replaced by `utimesSync` back-dating the lock by 5 s (grace 1 s): saves 1.2 s.
    - The TERM-ignoring test passes `RUN_CHECKS_KILL_GRACE_SECONDS: "1"` (and asserts the run ended in under 5 s, so a default 5 s would fail it): saves 4 s. Retitled "killed after the kill grace".
    - `:108`, `:126`, `:137`, `:310`, `:324`: the fixed 250 to 300 ms waits for the holder to take the lock became `until(first suite start mark)`. They were waits for the holder to start, not holder sleeps: faster and more robust, and the holder's remaining time is longer than before.
    - Holder suite duration `:134` (waiter limit 1 s) 3000 -> 2000 ms and `:307` (waiter limit 1 s) 2500 -> 2000 ms: the waiter gives up about 1.2 s after the holder started, so at least 0.8 s margin remains. `:321` stays at 1500 ms.
    - Open item 10: the holder sleeps are the `setup(t, config, pauseMs)` suite durations; the waits at `:108/:126/:137/:310/:324` are not.

## Phase F — Size (T15 to T17)

- [x] **T15 Unit deletions and rewrites** (Req 6a, 6d, 6e, 6f; C-4, D2, G3)
  - Owner: coder. Blocked by: T01.
  - Files and changes:
    - `tests/unit/services/test_state_store.py` `:255-263`: rewrite without the sleep. The test fails if `updated_at` is not refreshed (`agent_notes/services/state_store.py:72-76`). Covering test: itself.
    - `tests/unit/cost/test_opencode_backend_pricing.py` `:60-73`: delete. Covering test: `:75` `test_opencode_run_uses_normalized_model` (confirm it asserts the Opus rate first, Open item 5).
    - `tests/unit/services/test_deletion_safety.py` `:397-402`: delete. Covering test: `tests/unit/services/test_install_ownership.py:247-251`.
    - `tests/unit/commands/test_guard_credentials.py` `:622`, `:630`, `:642`: delete. Covering tests: `:338`, `:341`, `:377`. `:646` stays.
    - `tests/unit/brain/test_redact.py` `:70-75`: delete. Covering test: `:133-142` (inputs at `:136`).
  - Acceptance: each deletion has its covering test named in the ticket. The suite passes. Test count and line totals are recorded.
  - Result: 7 tests deleted, 1 rewritten; suite 3523 -> 3516 tests; tests/ lines +7 -56 (`git diff --numstat`). Covering tests (L3):
    - `test_state_store.py::test_save_updates_updated_at_for_global` rewritten: fixed old `updated_at`, no sleep. It fails when `state_store.py:72-76` does not refresh it (`assert '2000-01-01T00:00:00Z' != '2000-01-01T00:00:00Z'`, checked by a local mutation, reverted).
    - `test_opencode_backend_pricing.py::test_opus_dash_form_uses_opus_rate_not_legacy` deleted (it compared `get_price` with itself). Covered by `test_opencode_run_uses_normalized_model`, which asserts the $5.00 Opus rate and no $15.00 for 1M input tokens (Open item 5 confirmed).
    - `test_hook_constant.py::test_cost_report_subcommand_is_registered_in_argparse` deleted (a string slice compared with a literal). Covered by `tests/unit/commands/test_cost_report_subcommand.py::TestCostReportSubcommand::test_cost_report_subcommand_routes_to_module`, which runs `cli.main()` with argv `cost-report` and expects dispatch to `cost_report.main` (Open item 5).
    - `test_deletion_safety.py::test_a_plain_file_is_still_the_sha_256_of_its_bytes` deleted. Covered by `test_install_ownership.py::TestTreeSha::test_a_file_is_its_sha256`.
    - `test_guard_credentials.py`: the three later `*_denied` tests for `cat` of the plain env file, its `.production` form and the `sudo` form are deleted. Covered by `test_cat_dotenv`, `test_cat_env_production` and `test_sudo_cat_dotenv` in `TestBashReadsCredential`. The single-quote `bash -c` test stays.
    - `test_redact.py::test_url_credential_pattern_is_linear_on_hostile_input` deleted. Covered by `test_every_pattern_is_linear_on_hostile_input` (its list holds `://a` and `http://localhost:3000,`).

- [x] **T16 Cost pins, version pin and plugin guard** (Req 6b, 6c, 6g; C-4, C-6, L4)
  - Owner: coder. Blocked by: T01 (and T11 for `test_plugins_cli.py` if it uses the template).
  - Files and changes:
    - `tests/unit/cost/test_cache_write_pricing.py` `:52-68`: delete the three literal rate pins. Covering test: named in the ticket (Open item 6). If none exists, keep the pins and say so.
    - `tests/unit/cost/test_hook_constant.py` `:22-30`: delete. Covering test: the cost-report CLI test (name in Open item 5). `:14-20` stay.
    - `tests/unit/scripts/test_review_eval.py` `:843-851`: delete (L4).
    - `tests/integration/install/test_install_methods.py` `:38-39`: replace `== "2.3.0"` with a format check (`^\d+\.\d+\.\d+$`). Move `:23-35` out of the `requires_build` module.
    - `tests/functional/commands/test_plugins_cli.py` `:256-289` (`TestHermeticityGuard`), and `_real_home_config` (`:51-53`) if unused. Covering test: the autouse guard at `tests/conftest.py:66-85`.
  - Acceptance: each deletion is named with its covering test. The version format test passes. The two pyproject tests run without `-m requires_build`. The suite passes.
  - Result: Open item 6: covered by `test_pricing_cache_rates.py::test_cache_rate_follows_convention`; the 3 cache-rate pins are deleted. The R4 archive-figure test is deleted (L4). `TestHermeticityGuard` is deleted (covered by the autouse real-HOME guard). The version pin became a format check; the pyproject and version tests moved to `tests/integration/install/test_package_metadata.py` and run by default, which exposed and fixed a stale `cost-report` console-script assertion. 20 undated price rows and tests are deleted (covered by `test_pricing_seed_divergence.py::test_pricing_yaml_matches_seed`); dated-glob, legacy, unknown-id and row-order tests are kept. Valid classes and families are derived from `rules.yaml`. Known gap: the claude-haiku-4.5 id-to-row lookup is no longer pinned.

- [x] **T17 Unverified audit items, area 1 and area 2** (spec Open items 11 and 12)
  - Owner: coder, then reviewer. Blocked by: T01.
  - Files: the files named in spec Open items 11 and 12 (area 1 `tests/unit/services/`; area 2 `tests/unit/commands/`, `tests/unit/test_import_health.py`, `tests/unit/registries/test_cli_registry.py`, the memory tests named in Open item 12).
  - Changes: the coder reads each cited line first and applies the change only if the claim holds. For each item the coder records applied (with the covering test) or dropped (with the reason). The reviewer checks the recorded results.
  - Acceptance: each Open item 11 and 12 has a recorded result: applied (with covering test) or dropped (with reason). The suite passes.
  - Result: applied S1, S2, D1, D3 (roundtrip kept: the only brain serialization test), D4, D5, G6, G7 (roundtrip doctor test rewritten with real state assertions; cost_report trivial tests), T1, M1-M3 (two deleted), D2 (live id replaced by a seed-derived id). Dropped: S5 (claim false), T3 and T2 (the AST walker skips plain `import x`), G1 and G2 (credential guard, L1), G5, M4 and M1-M5 services (parametrize only, no test removed), test_install_command idempotent (it can fail).

- [x] **T18 Unverified audit items, area 3 and area 4** (spec Open items 13 and 14)
  - Owner: coder, then reviewer. Blocked by: T01.
  - Files: the files named in spec Open items 13 and 14 (`tests/unit/scripts/`, `tests/unit/cost/`, `tests/unit/registries/`, `tests/unit/plugins/`, `tests/unit/claude/`, `tests/functional/brain/`, `tests/functional/commands/`).
  - Changes: as T17 (read first, record applied or dropped per item, reviewer checks). Price-related deletions follow D4. Keep the dated-glob rows, the legacy-rate rows and the unknown-id fallback tests.
  - Acceptance: each Open item 13 and 14 has a recorded result. The suite passes. The catalog workflow test run (`update-models.yml`) is not made to fail by any deletion (checked with a local catalog change).
  - Result: applied R1, R2, R3, the C-items in `test_opencode_backend_pricing` (4 duplicates), K1 (one test per plugin file, messages name the check, about 420 items fewer, shared `tests/plugins/frontmatter.py`), E1, F8 (plugins CLI 25 -> 6 tests, about 35 -> 14 spawns, the CLI -> yaml round trip kept), F9 (live-id pin replaced), F15 (merged), F16 (6 existence tests). Dropped: F10 (no exact duplicate), F11 and F11b (no assertion-free test found), F13 (parametrize only), G1 and G2 registries (not subsets). A local catalog change (adding a model to `seed.json`) now fails only the plugin-agents regeneration test.

- [x] **T19 Unverified audit items, area 5** (spec Open items 15)
  - Owner: coder, then reviewer. Blocked by: T13, T14.
  - Files: `tests/node/review/captureHostile.test.mjs` (`:979-990` loop), `tests/node/review/capture.test.mjs`, the files named in Open item 15.
  - Changes: as T17 (read first, record applied or dropped per item, reviewer checks). Do not change the lock, hostile-input or confinement tests unless the item is an exact duplicate (L1).
  - Acceptance: each Open item 15 has a recorded result. The Node suite passes.
  - Result (Open item 15):
    - S3 tier 1, applied: `finish.test.mjs` builds the repository the fixture cites once and copies it; `capture.mjs` still runs for every `capturedRun()` (tier 2, the cached capture, stays out, L6). File time 13.5 s -> 10.8 s.
    - S5, applied: `captureHostile.test.mjs` `plainRepo()` builds its two-commit repository once and copies it (16 call sites). The hostile fixtures that build their own repositories are unchanged. File time 11.7 s -> 9.2 s.
    - D1, dropped: the five `capture.test.mjs` credential tests are not exact duplicates of the hostile table (L1). They assert the leak per output file (`diff.patch`, `material.md`, `changed-files.txt`, `history.txt`, `commits.txt`), the exact withheld lists and the empty-diff refusal reason through the CLI, which the table's views do not check one for one.
    - D2, dropped: the secrets loop at `captureHostile.test.mjs:979-990` only checks that fixture secrets are absent from every driver's view. The four `capture.test.mjs` credential tests also pin the withheld paths, the policy heading and the retained non-credential content, so none is made redundant by it.

## Phase G — Parallel runs (T20, T21)

- [x] **T20 Add pytest-xdist** (Req 7a, 7b; D1)
  - Owner: coder. Blocked by: T04, T05, T16, T11 (the session build and the shared build copies must be done first).
  - Files: `pyproject.toml` (`[project.optional-dependencies] dev` `:34-35`, `[dependency-groups] dev` `:37-38`); `uv.lock`; `tests/integration/install/test_install_methods.py` (the wheel build at `:15-18` builds into a temp folder, not `REPO_ROOT/dist`).
  - Changes: add `pytest-xdist` to both dev lists. Regenerate `uv.lock`. Change the wheel build to a temp folder.
  - Acceptance: `uv run pytest tests/ -n auto -q` passes. `uv run pytest tests/ -q` passes. No file under `dist/` or `agent_notes/dist/` changes during either run (sha check).
  - Result: `pytest-xdist>=3.5` added to both dev lists, `uv.lock` regenerated (adds `execnet` 2.1.2 and `pytest-xdist` 3.9.0). `built_wheel` builds into a temp folder (`--outdir`); `-m requires_build` runs pass (4) and leave the repo `dist/` unchanged. The session build is guarded by `workerinput`, so it runs once in the controller. After a `-n auto` run no file outside `agent_notes/dist` changed, and the dist sha equals the blank-HOME build (788f7a70...). Serial runs 3052 passed twice (113 s, 117 s); `-n auto` 3052 passed (37.7 s and 41.8 s). No fixed shared path was found in tests.

- [x] **T21 Parallel CI job** (Req 3i, 7c, 7d)
  - Owner: coder. Blocked by: T20, T08.
  - Files: `.github/workflows/validate.yml` (the `test` job's pytest command).
  - Changes: add `-n auto` to the `test` job.
  - Acceptance: the workflow parses. The parallel and serial local runs both pass (7d).
  - Result: the `test` job in `validate.yml` runs `uv run pytest tests/ -q -n auto -m "not node and not requires_network and not requires_clean_repo and not requires_build"`; `node-review` stays serial (`-m node`). The file parses; the exact Python job command ran locally: 3049 passed, 1 skipped in 28.3 s. `test_catalog_gate.py` 12 passed.

## Phase H — Proof and docs (T22, T23, T24)

- [x] **T22 Measurements and mutation checks** (Verification; SC-001 to SC-007, SC-009)
  - Owner: reviewer. Blocked by: T03, T04, T05, T06, T07, T08, T09, T10, T11, T12, T13, T14, T15, T16, T17, T18, T19, T20, T21.
  - Files: none changed. Scratch output goes to `/private/tmp/claude-501/s/563006346515/scratchpad/`.
  - Changes:
    - Run the baseline in a `git worktree` at `b917c3e` and the final suite at the branch tip, on the same machine, with the commands of spec Open item 20 (serial and with `-n auto`). The Node suite uses `node --test <file>` per file with a scratch HOME.
    - Node suite wall time and per-file times.
    - CI job times from `gh run view`, after T24.
    - Test count and total line count before and after (SC-005).
    - Zero CI skips for review-eval tests (SC-006), checked on the CI log.
    - Hermetic dist sha check (SC-007).
    - Mutation checks from `spec.md` Verification, items 1 to 5. Each is made on a scratch branch and reverted. Each must fail the suite.
  - Acceptance: a table of before and after numbers, with the command used for each. Each mutation shows a failing test name. Any missed target is reported with the measured number and reason.
  - Result: measured 2026-12-15 on the same machine, alternating before (`b917c3e` worktree) and after (branch tip), 2 runs each; the machine was not quiet (load average 7 to 20 during the serial runs, 17 to 49 during the `-n auto` runs, and one unrelated process held a core throughout). Numbers and the SC verdicts are in `spec.md` under "Results". Mutations 1 to 5 each fail the suite (names below). Hermetic dist sha after a full `-n auto` run equals the blank-HOME build. SC-001, SC-006 and SC-008 need the pushed CI run (T24). Mutations: (1) `OUTPUT_CAP = 10**9`: `test_brain_command.py::test_search_limit_and_output_cap_over_more_hits_than_the_limit`; (2) `updated_at` not refreshed: `test_state_store.py::TestSaveState::test_save_updates_updated_at_for_global`; (3) `_bash_reads_credential` returns False at its last line (`_guard.py:185`): `test_guard_credentials.py::TestBashReadsCredential::test_cat_dotenv` (first of many, run with -x); (4) planted `re.sub(r"[-a]+(?:Z|Y)", ...)` at the start of `redact`: 3 `test_redact.py::test_redaction_is_linear_on_hostile_input[...]` cases fail; (5) stale-holder check removed from `lock_is_stale`: `runChecksLock.test.mjs` `six starters on a lock whose holder is dead, twenty rounds`. Each mutation reverted; `git status` clean.

- [x] **T23 Docs and changelog** (Req 8a, 8b, 8c)
  - Owner: tech-writer. Blocked by: T21, T22.
  - Files: `README.md` (`:515`, `:533`, `:581`); `CHANGELOG.md` (`## [Unreleased]`, `:5`).
  - Changes: one line in the README test instructions for `-m node` and `-n auto`. A changelog entry under `## [Unreleased]` that names the hermetic build, the CI job split, the lock race fix, the YAML loader and the grace knob. `docs/superpowers` and older specs are not changed.
  - Acceptance: the changelog entry exists. README lines name the commands that work. No file outside `README.md` and `CHANGELOG.md` changes in this ticket.
  - Result: `README.md` test lines keep `pytest -q` and add `-n auto` and `-m node`; `CHANGELOG.md` has one `Unreleased` entry (Changed: hermetic build, CI split, full history, cancel, cache, parallel job, smaller suite, libyaml loader, `RUN_CHECKS_KILL_GRACE_SECONDS`; Fixed: the lock race). No other file changed.

- [x] **T24 CI green twice** (SC-008)
  - Owner: lead. Blocked by: T22, T23, and the owner's approval to push.
  - Files: none changed by this ticket.
  - Changes: after the owner approves, push the branch and wait for two green `validate.yml` runs in a row.
  - Acceptance: two consecutive green runs on the branch. Job times recorded for T22.
  - Result: CI green twice in a row on PR #90: runs 49443182166 (0e65360) and 49443719709 (df81ef4). Job times run 1: test 3.11 53 s, test 3.13 44 s, node-review 62 s; run 2: 45 s, 54 s, 60 s (before: about 4.5 min per job). Skips with -rs: test_install_review_pty.py (pexpect not installed, by design; reported in both jobs because the module skips at collection) and 3 x test_install_ownership.py:332 (case-sensitive filesystem, Linux). No review-eval test is skipped (before: about 20).

## Review round 1

Fixed after the review of the first full build:

- R1 to R3 (lock rework): the takeover mutex is now an fcntl lock on `<lock>.takeover` (`zsystem flock`), taken with a timeout equal to the remaining wait budget. The 30 s age breaker and the directory mutex are gone. An unusable lock directory (missing or not writable) exits 2 at once with a message naming it (documented in the script header). A mutex held for the whole budget gives the usual "another run held the lock" message and exit 4. The kernel drops the lock when its holder dies, and the script releases it before the suite runs (the descriptor is also close-on-exec). `zsystem flock` checked on zsh 5.9 (arm64 macOS) and zsh 5.9 (aarch64 Ubuntu 24.04 from `apt`, in Docker; ubuntu-latest CI also ships 5.9): same return codes (0 held, 1 cannot open, 2 timed out), integer timeouts only, the file must already exist, so the script creates it first. New tests in `runChecksLock.test.mjs` (unusable TMPDIR, live takeover holder with `RUN_CHECKS_WAIT_SECONDS=2`, SIGKILLed takeover holder); `:217-247` untouched. Stress (6 copies, 14 busy loops): 3 batches 0 of 18 failed; the pre-fix copy failed 3 of 6. 20 of 20 runs of the file. Mutation 5 still fails `six starters on a lock whose holder is dead`.
- R4: `normalise_kill_grace` (one to four digits, decimal, 1 to 3600, else 5) is used by the shell and the perl wrapper; cases in `runChecksKillGrace.test.mjs`.
- R5: `cancel-in-progress` is true only for pull requests.
- R6: `pytest_sessionstart` is `tryfirst`, so the controller's build ends before xdist starts workers (`-n auto`: 3052 passed, dist sha equals the blank-HOME build).
- R7: `test_pricing_seed_divergence.py` asserts a pricing row exists for every billed id; removing the Claude Haiku 4.5 row from `pricing.yaml` fails `test_pricing_yaml_matches_seed[anthropic/claude-haiku-4-5]`.

Not changed: the CSafeLoader tab-after-colon difference (the T09 equality test fails on any data file where the loaders disagree); `uv.lock` revision 3 to 5 (CI uses a current uv); the `requires_build` wheel test still writes `build/` and `egg-info` (git-ignored, deselected by default); coverage-review minor items m1 (real-process framing only for session-start), m2 (redact load 50k, the planted pattern is still caught), m5 (classes from `rules.yaml` by design, D4) and nits. Reviewer claims M1 and m3 were checked and are wrong: `tree_sha` is pinned at `test_install_ownership.py:227-231`, and the cache rates are covered by `test_cache_rate_follows_convention` over every row.

Round 2 (`run-checks.sh` review): Q1 to Q4 fixed. The mutex wait is made of one-second `zsystem flock` slices against a deadline, so TERM and INT act within a second; the budget is clamped to a day, so a huge `RUN_CHECKS_WAIT_SECONDS` is safe; the takeover file is created again before each slice; a symbolic link at `<lock>.takeover` exits 2. New tests: TERM during a mutex wait, a symlinked takeover file, a huge wait value (each fails on c3c080f's script). Not changed: the one-second minimum budget, and the time spent waiting for the mutex is not counted in `waited`.

## Dependencies

| Ticket | Blocked by |
|---|---|
| T01 | — |
| T02 | T01 |
| T03 | T02 |
| T04 | T01 |
| T05 | T01 |
| T06 | T01, spec Open item 1 |
| T07 | T01 |
| T08 | T07 |
| T09 | T01 |
| T10 | T03 |
| T11 | T04 |
| T12 | T04 |
| T13 | T10 |
| T14 | T03, T10 |
| T15 | T01 |
| T16 | T01 (T11 for `test_plugins_cli.py` if it uses the template) |
| T17 | T01 |
| T18 | T01 |
| T19 | T13, T14 |
| T20 | T04, T05, T11, T16 |
| T21 | T08, T20 |
| T22 | T03 to T21 |
| T23 | T21, T22 |
| T24 | T22, T23, owner approval to push |

**Order:**
1. T01 (done).
2. T02, T04, T05, T07, T09, T15 in any order after T01. T06 after spec Open item 1.
3. T03 after T02. T08 after T07. T12 and T11 after T04.
4. T10 after T03. T13 and T14 after T10.
5. T16, T17, T18, T19 after their Open items are read.
6. T20 after T04, T05, T11 and T16. T21 after T08 and T20.
7. T22 after everything above. T23 after T21 and T22.
8. T24 only after the owner approves the push.
