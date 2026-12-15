# 019 — Fast and Honest Tests

**Branch**: `spec/019-fast-honest-tests` (from `develop` at `b917c3e`)
**Created**: 2026-12-12
**Status**: Decisions D1 to D5 approved by the owner 2026-12-12 ("go, write spec 019 with all recommendations"). Lead defaults recorded below. Draft written 2026-12-12. Open items listed at the end must be resolved before their ticket closes.
**Input**: The owner's brief, 2026-12-12: "review the list of tests, make them smaller and faster, optimize test suite and ci run". The test audit of 2026-12-12 (`develop` at `b917c3e`, release 3.0.1). Audit figures are marked "(audit)" where they were measured by the audit and not re-measured here.

## Problem

- The suite has 3,507 tests and takes 152 s serially (106 s in test calls, 46 s in setup). 2,336 tests take under 10 ms. 203 tests take 200 ms or more and account for 116 s. (audit)
- Each CI Python job takes about 4.5 min. Tests take about 4 min of that. Both Python jobs run the Node review suite, which takes about 64 s in CI. (audit)
- The suite is not hermetic. The session start builds the repo's `agent_notes/dist` with the developer's real HOME, so the dist depends on the developer's memory choice (C-1).
- Some tests cannot fail (C-4). Some are always skipped in CI (C-3). One is machine dependent (C-5). One pins version `2.3.0` while `agent_notes/VERSION` reads `3.0.1` (C-6).
- A real race fails `tests/node/review/runChecksLock.test.mjs:217` on the `main` CI run 48917589383 (C-8).
- Several tests pin live prices or the model list. A legitimate catalog change breaks them, and the weekly "Update model catalog" workflow reports failures for it.

## Owner decisions

Approved by the owner on 2026-12-12.

1. **D1. pytest-xdist is a development dependency.** It is added to `[project.optional-dependencies] dev` and `[dependency-groups] dev` in `pyproject.toml`, and `uv.lock` is regenerated. It is adopted only after the suite is hermetic (Requirement 7).
2. **D2. The lock race is fixed first.** A debugger finds the root cause in `agent_notes/data/skills/review/scripts/pr/run-checks.sh` (and `state.mjs` if it takes part). A coder fixes it. The stress test is not weakened (Requirement 2).
3. **D3. Three small product changes.** (a) `agent_notes/registries/_base.py` loads YAML with `yaml.CSafeLoader` when libyaml is available. (b) `main` is exported from `report.mjs` and `check.mjs` so tests call them in-process. (c) A `RUN_CHECKS_KILL_GRACE_SECONDS` knob replaces the hard-coded 5 s grace in `run-checks.sh`. The default stays 5 (Requirement 4).
4. **D4. Tests that pin live prices or model lists are deleted** where a catalog-derived test already proves the rule. Dated-glob rows, legacy-rate rows and unknown-id fallbacks keep their tests. Goal: the weekly catalog workflow does not fail on a legitimate price or model change (Requirement 6).
5. **D5. CI checks out the full git history** (`actions/checkout` with `fetch-depth: 0`). About 20 review-eval tests are skipped in CI today because the clone is shallow (C-3). They run there after this change.

### Lead defaults

These are not owner decisions. The lead set them on 2026-12-12.

- **L1. Safety tests stay** unless an exact duplicate exists. This covers protected and synced paths, deletion safety, the credential guard, the real-HOME guard, lock and concurrency, hostile-input and confinement tests. Area 4 F12 (synced protection) is kept.
- **L2. Credential guard duplicates.** Area 2 G3 deletes only the three exact duplicates. The single-quote `bash -c 'cat .env'` case stays, because it differs from the double-quote case.
- **L3. Each deletion or merge names its covering test.** The ticket's file list names the test that still covers the behaviour.
- **L4. Archive-pinned cost figures are deleted.** Area 3 R4 is deleted.
- **L5. Lowered loads still fail on the defect they guard.** The brain output-cap test at 30 notes fails when the cap is removed. The redact linearity test at the smaller size fails on a planted quadratic pattern. Shortened lock waits keep at least 0.5 s margin over the holder.
- **L6. Not done.** Area 5 S3 tier 2 (cached capture, changes what is exercised). Area 5 S9 and S10 (wall-only concurrency and splits, not for CI).
- **L7. Node tests stay on the Python side of pytest.** They run through `tests/integration/review/test_review_node.py`, with a `node` marker (Requirement 3). No Node test is rewritten in Python.

## Investigation

Checked 2026-12-12 on `develop` at `b917c3e`. Every line number below was read on this date. Lines the audit cited that did not match are listed under "Audit corrections". Items that were not re-read are under Open items.

### Test harness (`tests/`)

- `tests/conftest.py:20-29` (`pytest_configure`) sets `XDG_CACHE_HOME` to a temp dir. It does not set HOME.
- `tests/conftest.py:40-53` (`pytest_sessionstart`) runs `python -m agent_notes build` with `cwd=REPO_ROOT` and the inherited environment. The real HOME is used.
- `tests/conftest.py:56-63` (`built_dist`, session, autouse) yields `DIST_DIR`.
- `tests/conftest.py:66-85` (`_no_test_touches_the_real_home`, autouse) sets HOME and XDG_CONFIG_HOME to scratch paths for each test, and points `AGENTS_HOME`, `BIN_HOME`, `CLAUDE_HOME`, `OPENCODE_HOME` and `GITHUB_HOME` into the scratch folder. `DIST_DIR` is not redirected.
- `tests/conftest.py:88-97` (`make_repo`) runs `git init`, and `git remote add` when a remote is given.
- `tests/conftest.py:131-147` (`brain_env`) calls `make_repo` at `:144`.
- `agent_notes/config.py:14` sets `PKG_DIR`. `config.py:26` sets `DIST_DIR = PKG_DIR / "dist"`. `config.py:45` builds the default brain folder from `Path.home()`.

### Functional tests

- `tests/functional/brain/test_switch_memory.py:18-29` (`Sandbox`) sets `HOME`, `XDG_CONFIG_HOME` and `PYTHONPATH=REPO_ROOT` (`:21-23`). `Sandbox.run` (`:27-29`) runs `python -m agent_notes` with `cwd=self.home`. Through `PYTHONPATH`, the subprocess imports the repo package, so `DIST_DIR` is the repo's `agent_notes/dist`.
- `tests/functional/test_install_review_pty.py:5` says it "renders into the repo's git-ignored agent_notes/dist/". (The docstring says so. The build call is not re-read.)
- `tests/functional/commands/cleanup_world.py:17-32` (`World.__init__`) sets the dist paths, and calls `build_module.build()` at `:32`. Every `World` construction builds a dist. `World(` is used in 13 files under `tests/functional/commands/` (grep, 2026-12-12).
- `tests/functional/commands/test_install_flags_idempotent.py:34` is `TestAFlagsReinstallIsIdempotent`. `:119` is `TestHomeAndFolderAreValidatedAtInput`.
- `tests/functional/commands/test_plugins_cli.py:51-53` (`_real_home_config`) reads `Path.home()`. `:256-289` (`TestHermeticityGuard`) has two tests. `Path.home()` is redirected by `conftest.py:66-85`, so these tests read the scratch home.
- `tests/functional/brain/test_hooks.py:13` is a `subprocess.run` helper. Its tests are at `:47-171`.
- `tests/integration/review/test_review_node.py:29-36` (`test_node_tests_pass`) runs `node --test` on every `tests/node/review/*.test.mjs` file with `HOME` set to `tmp_path` (`:18-22`). `:39-44` (`test_generated_engine_is_current`) runs `engine/build.mjs --check`.
- `tests/integration/install/test_install_methods.py:12` sets `pytestmark = pytest.mark.requires_build`. `:15-20` (`built_wheel`) runs `python3 -m build --wheel` with `cwd=REPO_ROOT` and globs `REPO_ROOT / "dist"`. This writes to the repo's `dist/` when the tests run.
- `tests/integration/install/test_install_methods.py:23-35` are two pyproject tests. They are deselected by the module marker at `:12`. `:38-39` asserts `agent_notes/VERSION` equals `2.3.0`. The file reads `3.0.1`.

### Unit tests

- `tests/unit/registries/test_catalog_class_tiers.py:14` imports `load_catalog`. `:20-21` (`_seed_models`) calls `load_catalog(CATALOG_DIR)`. `:33` parametrizes over it. `agent_notes/registries/catalog_loader.py:249-251` takes `overrides_path: Optional[Path] = None`. `:273` falls back to `USER_OVERRIDES_PATH`. The user's overrides reach the test.
- `tests/unit/services/test_state_store.py:255-263` sleeps `1.1` s at `:259`, saves, and asserts `>=` at `:263`. The assertion cannot fail if `updated_at` is never refreshed. The code that sets it is `agent_notes/services/state_store.py:72-76`.
- `tests/unit/cost/test_opencode_backend_pricing.py:60-73` compares `get_price("claude-opus-4-8")` with itself at `:70-73`. `:65-68` asserts the Opus price is below the legacy price.
- `tests/unit/cost/test_hook_constant.py:14-20` asserts the constant's string. `:22-30` slices the constant and compares it with the literal. It imports `agent_notes.cli` at `:27` and never uses it.
- `tests/unit/cost/test_cache_write_pricing.py:24` is `TestPricingYamlStructure`. `:25-50` check that cache fields exist for every Anthropic model. `:52-56`, `:58-62` and `:64-68` pin literal cache rates for opus-4-8, sonnet-4.6 and haiku-4.5. `:70-75` checks the baseline has the cache fields.
- `tests/unit/brain/test_redact.py:70-75` runs redact on `"://a" * 100_000` and `"http://localhost:3000," * 20_000` with a 1.0 s bound. `:133-142` runs 21 unit strings, including `"://a"` and `"http://localhost:3000,"` (both at `:136`), each repeated to 400_000 characters (`:139`), with a 2.0 s bound.
- `tests/unit/commands/test_brain_command.py:186-196` writes 300 notes (`:187`) and asserts the output is at most 8000 characters (`:193`). `:178-183` asserts `limit=99` returns 20 hits.
- `agent_notes/brain/recall.py:9` sets `OUTPUT_CAP = 8000`. `agent_notes/brain/redact.py:62` defines `redact`.
- `tests/unit/scripts/test_review_eval.py:298-299`, `:682-683`, `:698-699` and `:1077` skip when a commit is missing (`have_commit` at `:623-624` runs `git cat-file -e`). `:843-851` pins measured token and cost figures from `specs/016-single-review-command/proof/runs`.
- `tests/unit/scripts/test_review_eval.py:1322-1327` (`traced_rule_lines`) runs `node check.mjs`. The test at `:1330` calls it (`:1346`, `:1356`, `:1357`). The Python jobs therefore need Node on PATH.
- `tests/unit/services/test_deletion_safety.py:397-402` and `tests/unit/services/test_install_ownership.py:247-251` each assert `tree_sha(file) == sha256(b"hello")`. They are the same test.
- `tests/unit/services/test_fs.py:32-37` and `:109-120` each assert a backup timestamp matches `_TS_RE`. `:32` calls `_timestamped_backup_path` directly. `:109` calls `handle_existing`.
- `tests/unit/commands/test_guard_credentials.py:70` is `TestIsCredentialPath`. `:335` is `TestBashReadsCredential`. In that class, `cat .env` is at `:338`, `cat .env.production` at `:341`, `sudo cat .env` at `:377`, `bash -c "cat .env"` (double quotes) at `:447`, and `bash -c 'cat .env'` (single quotes) at `:646`. Lines `:622`, `:630` and `:642` repeat `:338`, `:341` and `:377` exactly.
- `tests/unit/commands/test_models_command.py:51` is `TestRefresh`. `:76-77` asserts the codex pick `gpt-6.2-astra` inside a fake-fetch test. `:471` is `TestCatalogFreshness`.
- `tests/unit/test_import_health.py:137` is `TestDeferredImportsResolve`. `:172-175` has `TestDiagnosticsPackageImports::test_package_is_importable`. `:306-310` (`TestEveryImportedNameResolves`) is an AST walk.

### Node review suite (`tests/node/review/`)

- `runChecksLock.test.mjs:217-247` runs 20 rounds. Each round starts six runs on a lock whose holder is dead, and asserts that at most one runs at a time, that all six run, and that none is refused.
- `runChecksLock.test.mjs:249-259` writes a lock directory with no pid file, runs with `RUN_CHECKS_GRACE_SECONDS: "1"`, and waits `pauseFor(1200)` at `:256`. `pauseFor` is defined at `:14`.
- Other `pauseFor` and holder sleeps: `:28` (30 ms), `:108` (250 ms), `:126` (250 ms), `:137` (300 ms), `:310` (300 ms), `:324` (300 ms). `:53` is a `setTimeout` on the holder's `pause` argument.
- `captureHostile.test.mjs:64` is the cleanup that removes each temp dir (`rmSync(dir, {recursive, force})`). `:497-520` is the "rename detection skipped (1100 changed files)" test, which loops over 1100 files at `:505` and `:515`. `:979-990` checks the markers and the secrets for each driver.
- `capture.test.mjs:97` defines `twoCommitRepo`. It is called at 47 sites (grep: 48 matches, one of them is the definition).
- `prepare.test.mjs:36` and `batch.test.mjs:21` define `makeEnv`. `state.test.mjs` has 33 matches for `makeEnv`, `remote` and `set-url`. Its definition is not re-read.

### Product code

- `agent_notes/registries/_base.py:5` imports yaml. `:11` is `return yaml.safe_load(path.read_text()) or {}`.
- `agent_notes/data/skills/review/scripts/report.mjs:903` is `function main(argv)`. It is not exported. `:957-959` runs `main` when the file is the entry point.
- `agent_notes/data/skills/review/scripts/check.mjs:529` is `function main(argv)`. It is not exported. `:567-569` is the entry guard.
- `agent_notes/data/skills/review/scripts/pr/run-checks.sh`:
  - `:11` documents exit 5 for a command killed by the limit.
  - `:22` says the stale grace defaults to `RUN_CHECKS_GRACE_SECONDS` 10. `:131` reads it.
  - `:70-111` is the Perl wrapper (`group_run_code`). `:78` takes its arguments. `:97` is `alarm(5)`, the 5 s grace after TERM.
  - `:139-151` (`kill_group`) sends TERM, waits up to 50 times 0.1 s (`:144-147`), then sends KILL. This is a second 5 s grace.
  - `:172-188` (`lock_is_stale`) checks the holder's pid and start time (`:182-184`).
  - `:193-200` (`reap_stale`) removes a stale lock.
  - `:210-230` takes the lock. `:217` writes `lstart`. `:220` writes `pid` last.
- `agent_notes/commands/hook/_guard.py:149` is `_bash_reads_credential`. `:199` is `evaluate_credential_access`.
- `agent_notes/services/state_store.py:72-76` sets `updated_at` on save.

### CI

- `.github/workflows/validate.yml:1-33`:
  - `:9` job `test`, `:13` matrix Python 3.11 and 3.13.
  - `:15` `actions/checkout@v5`, with no `with:` block (shallow clone).
  - `:17` `astral-sh/setup-uv@v7`, with the Python version.
  - `:21` `uv sync`.
  - `:22-25` Node 24 with `actions/setup-node@v6`.
  - `:26-27` installs zsh when it is missing.
  - `:28-29` `uv run pytest tests/ -v`.
  - `:30-31` `uv run python -m agent_notes build`.
  - `:32-33` `uv run python -m agent_notes validate`.
  - No `concurrency:` key.
- `.github/workflows/update-models.yml`:
  - `:18-20` checkout with `ref: develop`, no `fetch-depth`.
  - `:22` `astral-sh/setup-uv@v7`.
  - `:53-57` Node 24. `:58-60` zsh (added in spec 018).
  - `:61-67` test step, `continue-on-error: true` at `:64`, runs `uv run pytest tests/ -q`.
  - `:125-127` fails the run when the test step failed.
- `tests/unit/scripts/test_catalog_gate.py:122` sets `WORKFLOW` to `update-models.yml`. `:133-136` pin `steps[0]` to `actions/checkout@v5`, `steps[1]` to `astral-sh/setup-uv@v7`, and `timeout-minutes` to 15. No test reads `validate.yml`.

### Packaging and docs

- `pyproject.toml:34-35` `[project.optional-dependencies] dev` and `:37-38` `[dependency-groups] dev` list `pytest>=7.0`, `build>=1.0` and `twine>=5.0`. No xdist.
- `pyproject.toml:56-64` `[tool.pytest.ini_options]`. `:57` `testpaths = ["tests"]`. `:59-62` the `markers` list. `:64` `addopts = "-m 'not requires_network and not requires_clean_repo and not requires_build'"`.
- `uv.lock` exists at the repo root.
- `README.md:515`, `:533` and `:581` tell the reader to run `pytest -q`. No `CONTRIBUTING.md` exists.
- `CHANGELOG.md:5` is `## [Unreleased]`, with no entries. `:7` is `## [3.0.1] - 2026-12-12`.
- `agent_notes/VERSION` reads `3.0.1`.

### Audit corrections

The audit at `/private/tmp/claude-501/s/563006346515/scratchpad/test-audit-2026-12-12.md` said the following. The file and line numbers here replace it.

1. C-2: `DIST_DIR` is `config.py:26`. The audit's `:15` is `VERSION_FILE`.
2. C-5: `_NO_USER_OVERRIDES` is defined in the sibling tests `tests/unit/registries/test_live_catalog_invariants.py:21` and `tests/unit/cost/test_pricing_seed_divergence.py:23`, and passed to `load_catalog(..., overrides_path=...)` at `test_live_catalog_invariants.py:27`. `test_catalog_class_tiers.py:20-21` does not pass it. The fix uses the same pattern.
3. C-6: `test_catalog_gate.py` pins `update-models.yml` at `:133-136`, not `validate.yml` at `:131-132`. No test reads `validate.yml`.
4. C-9: there are 23 literal `"backend": "local"` fixtures in 15 files (2 of them are `MemoryConfig(backend="local")`). There are also 8 `memory_backend="local"` arguments in `tests/unit/services/test_installer_credential_guard.py:63-131`. The audit said about 15 places.
5. C-7: the 1100-file test is at `captureHostile.test.mjs:497-520`. The audit's attribution of the ENOTEMPTY error to that test is not confirmed. The generic cleanup at `:64` is where a `maxRetries` option would go. See Open items.
6. C-8: `runChecksLock.test.mjs:217` is the test. The race is not located yet.
7. Area 2 G3: the three exact duplicates are at `test_guard_credentials.py:338`, `:341` and `:377` (the audit said 337, 340, 376). The double-quote `bash -c` case is at `:447` (the audit said 446).
8. Area 5 S1: `twoCommitRepo` has 47 call sites. The audit's 48 counts the definition.
9. Area 5 S6: the `pauseFor(1200)` is at `runChecksLock.test.mjs:256`. The audit gave `:249`, which is the start of the test.
10. Area 5 S7: there are two hard-coded 5 s graces (`run-checks.sh:97` and `:144-147`). The audit named one.
11. Area 4 F2: `test_install_flags_idempotent.py:119-216` is `TestHomeAndFolderAreValidatedAtInput`, not an idempotency class. See Open items.
12. Area 4 F3: the call is at `_base.py:11`, not `:12`.
13. Spec 018 T06 said `tests/unit/commands/test_models_command.py:341`. The codex pick assertion is now at `:76-77`, inside a fake-fetch test. Spec 018 is not changed by this spec.
14. The Python jobs need Node. `test_review_eval.py:1330` runs `check.mjs` through `node`. The Python jobs keep Node 24 and drop zsh (Requirement 3).
15. Area 3 C1 and C-4 name the same test. The audit gives the path only under C-4: `tests/unit/cost/test_hook_constant.py:22-30`.

## Functional Requirements

### Requirement 1 — Hermetic suite (C-1, C-2, C-5, C-7, C-9)

- **1a. Session build.** `tests/conftest.py:40-53` runs the build with HOME and XDG_CONFIG_HOME set to a scratch folder for the session, not the developer's HOME. The build runs only in the controller process (Requirement 7). The repo's `agent_notes/dist` is still the build output.
- **1b. Subprocess tests build into copies.** `tests/functional/brain/test_switch_memory.py` (`Sandbox`, `:18-29`) and `tests/functional/test_install_review_pty.py` run the package from a copy of `agent_notes/` made once per session. They never write the repo's `agent_notes/dist`.
- **1c. Dist is blank-HOME output.** After a full run, `agent_notes/dist` is byte-identical to the output of `agent-notes build` run with an empty HOME and XDG_CONFIG_HOME.
- **1d. Stale fixtures.** The 23 literal `"backend": "local"` fixtures become `"backend": "builtin"` (Audit correction 4). Spec 018 Requirement 2b loads `local` as builtin, so the tests pass either way. The change makes the data match the current value. The 8 `memory_backend="local"` arguments in `test_installer_credential_guard.py` are changed only after the ticket reads what the helper does with them [TO VERIFY: Open items 4].
- **1e. Machine-dependent catalog test.** `tests/unit/registries/test_catalog_class_tiers.py:21` passes `overrides_path=` a path that does not exist. The user's overrides do not reach the test. The fix follows the sibling pattern in `test_live_catalog_invariants.py:21,27` and `test_pricing_seed_divergence.py:23` (Audit correction 2).
- **1f. Flaky cleanup.** The temp-dir cleanup in `captureHostile.test.mjs:64` gets a retry option (`maxRetries`) for the ENOTEMPTY error. [TO VERIFY: the source of the error is confirmed first, Open items 1.]

**Acceptance:** after `uv run pytest tests/ -q` on a machine with a non-empty HOME (with Brain configured), `agent_notes/dist` matches the blank-HOME build from 1c. A test or script shows the sha of the dist tree is the same before and after the run. 1b is checked by `test_switch_memory.py` and `test_install_review_pty.py` passing with the repo dist file mtimes unchanged.

### Requirement 2 — Lock race fix (D2; C-8)

- **2a. Root cause.** A debugger finds the root cause of `runChecksLock.test.mjs:217` failing on `main` CI run 48917589383 (two suites ran at once in round r3). The code to read is `run-checks.sh` `slurp` and holder (`:158`), `lock_is_stale` (`:172-188`), `reap_stale` (`:193-200`), and the take-lock path (`:210-230`). `state.mjs` is read if it takes part. The root cause is written in the ticket notes.
- **2b. Fix.** A coder fixes the cause in `run-checks.sh` (and `state.mjs` if needed). The stress test is not weakened. The round count (20), the six starters, the 12 marks, the `most === 1` check and the "none refused" check at `:217-247` stay as they are.
- **2c. Stale-holder logic keeps working.** The liveness check at `run-checks.sh:182-186` still reaps a lock whose holder is dead. Verification mutation 5 (removing this check) must make the suite fail.

**Acceptance:** `runChecksLock.test.mjs` passes 20 runs in a row on the developer machine, and passes in the Node CI job. The debugger's root cause is recorded in the ticket.

### Requirement 3 — CI workflows (`validate.yml`, `update-models.yml`)

- **3a. Node review job.** A new job `node-review` runs on `ubuntu-latest`, Python 3.13. Its steps are checkout with `fetch-depth: 0`, setup-uv with `enable-cache: true`, `uv sync`, Node 24 (`actions/setup-node@v6`), `command -v zsh || sudo apt-get install -y zsh`, and `uv run pytest tests/ -q -m node`.
- **3b. Node marker.** `tests/integration/review/test_review_node.py` gets `pytestmark = pytest.mark.node`. The marker is added to the `markers` list in `pyproject.toml` (`:59-62`). The Python jobs run `uv run pytest tests/ -q -m "not node and not requires_network and not requires_clean_repo and not requires_build"`. The command-line `-m` replaces the `-m` in `addopts` (`pyproject.toml:64`), so the other three markers are repeated in the Python jobs. A local `uv run pytest tests/` still runs the Node wrapper, as it does today.
- **3c. Python jobs.** The `test` job keeps Python 3.11 and 3.13, checkout, setup-uv, `uv sync`, the build step (`validate.yml:30-31`) and the validate step (`:32-33`). It keeps Node 24 (`:22-25`), because `test_review_eval.py:1330` runs `node`. It drops the zsh install (`:26-27`), because no Python test outside the wrapper needs zsh.
- **3d. Quiet output.** The Python job runs pytest with `-q`, not `-v` (`validate.yml:29`).
- **3e. Superseded runs.** `validate.yml` gets a workflow-level `concurrency:` block with `group: ${{ github.workflow }}-${{ github.ref }}` and `cancel-in-progress: true`.
- **3f. uv cache.** Both `setup-uv` steps (`validate.yml:17`, `update-models.yml:22`) get `enable-cache: true`. The version stays `@v7`.
- **3g. Full history.** `actions/checkout@v5` in `validate.yml:15` and `update-models.yml:18-20` gets `with: fetch-depth: 0` (D5). The version and the step position stay the same, so the pins at `test_catalog_gate.py:133-134` still hold.
- **3h. Catalog workflow test run.** The full suite stays in `update-models.yml:61-67`, without a marker filter. Node and zsh are already installed there (`:53-60`). The run records the test result for the PR body, as it does today.
- **3i. Parallel run.** The Python job adds `-n auto` after Requirement 7 is complete.
- **3j. Workflow pins.** If `update-models.yml` changes its step order or versions, `tests/unit/scripts/test_catalog_gate.py:133-136` is updated in the same ticket.

**Acceptance:** the `node-review` job and the `test` job are both green on the branch. The longest job takes 2 minutes or less (SC-001). The Python job log has no `SKIPPED` lines for review-eval tests (SC-006). `test_catalog_gate.py` passes.

### Requirement 4 — Product changes (D3)

- **4a. YAML loader.** `agent_notes/registries/_base.py:11` uses `getattr(yaml, "CSafeLoader", yaml.SafeLoader)` in place of `yaml.safe_load`. The loaded values are the same. A new test loads every YAML file under `agent_notes/data/` with both loaders and asserts the results are equal.
- **4b. Exported `main`.** `report.mjs:903` and `check.mjs:529` change `function main(argv)` to `export function main(argv)`. The entry guards at `report.mjs:957-959` and `check.mjs:567-569` stay. The generated engine is rebuilt with `engine/build.mjs` so that `test_generated_engine_is_current` (`test_review_node.py:39-44`) still passes.
- **4c. Grace knob.** `RUN_CHECKS_KILL_GRACE_SECONDS` replaces both hard-coded 5 s graces: `run-checks.sh:97` (`alarm(5)` in the Perl wrapper, which reads the value from `$ENV{...}`) and `:144-147` (50 times 0.1 s). The default stays 5. The comments at `:11`, `:71` and `:139` are updated. A test asserts the default is 5 (the ticket chooses the assertion and records it).

**Acceptance:** `node --test` on the review suite passes. `test_generated_engine_is_current` passes. The YAML test passes. The grace default test passes.

### Requirement 5 — Speed: shared fixtures and in-process calls

- **5a. World template.** `tests/functional/commands/cleanup_world.py:17-32` builds the dist once per session into a template folder. Each `World` copies the template (`copytree`). The 13 files that use `World(` share a `world` fixture, defined in a new `tests/functional/commands/conftest.py`.
- **5b. Brain output cap, smaller.** `tests/unit/commands/test_brain_command.py:186-196` writes about 30 notes, not 300 (`:187`). The 8000-character check at `:193` stays. Lowered load rule L5: the test fails when `OUTPUT_CAP` (`agent_notes/brain/recall.py:9`) is removed.
- **5c. Git repo template.** `tests/conftest.py:88-97` (`make_repo`) copies a repo template built once per session, instead of running `git init` and `git remote add` on each call. `brain_env` (`:131-147`) keeps its behaviour. A hand-written `.git` is not used [TO VERIFY: Open items 7].
- **5d. Redact size.** `tests/unit/brain/test_redact.py:139` uses 50_000 characters, not 400_000. The planted quadratic pattern check (Verification) fails at the smaller size. The duplicate test at `:70-75` is deleted (Requirement 6).
- **5e. Node capture repo template.** `tests/node/review/capture.test.mjs:97` (`twoCommitRepo`) builds a template once and copies it with `cpSync` for each of its 47 call sites.
- **5f. Node env template.** `prepare.test.mjs:36` and `batch.test.mjs:21` (`makeEnv`) and `state.test.mjs` use one template per file. A remote is changed with `git remote set-url` only after the ticket checks that the remote is not what the test measures [TO VERIFY: Open items 8].
- **5g. In-process calls.** Tests that call `check.mjs` or `report.mjs` through `node` spawns call `main` from Requirement 4b instead. Each end-to-end test that checks the CLI entry point keeps one spawn. [TO VERIFY: the list of spawns that stay, Open items 9.]
- **5h. Lock stale test.** `runChecksLock.test.mjs:256` (`await pauseFor(1200)`) is replaced by setting the lock directory's mtime into the past with `utimesSync`. The assertions at `:253-259` stay the same.
- **5i. Grace in the lock test.** The same test uses the new knob (Requirement 4c) at 1 s, not the 5 s default.
- **5j. Holder pauses.** The pauses at `runChecksLock.test.mjs:108`, `:126`, `:137`, `:310` and `:324` (250 to 300 ms each) are shortened only where the test keeps at least 0.5 s between the holder's time and the waiter's limit (L5). [TO VERIFY: which of these are holder sleeps, Open items 10.] Each change is recorded in the ticket.

**Acceptance:** the Python serial time falls by at least 40% (SC-003). The Node wall time falls to 22 s or less (SC-004). The mutation checks in Verification fail on the lowered loads.

### Requirement 6 — Size: deletions and rewrites

Each item names the test that still covers the behaviour (L3). Only items confirmed by reading the file are here. The rest are under Open items.

- **6a. Cannot-fail tests (C-4).**
  - `tests/unit/services/test_state_store.py:255-263`: the `sleep(1.1)` and `>=` check are rewritten. The test sets a fixed old `updated_at`, saves, and asserts the loaded value differs from it and is recent. The mutation "`updated_at` is not refreshed" (`state_store.py:72-76`) must fail it.
  - `tests/unit/cost/test_opencode_backend_pricing.py:60-73` is deleted. Covering test: `test_opencode_run_uses_normalized_model` at `:75` [TO VERIFY that it asserts the Opus rate].
  - `tests/unit/cost/test_hook_constant.py:22-30` is deleted. Covering test: the cost-report CLI test [TO VERIFY name and file]. `:14-20` stay.
  - `tests/functional/commands/test_plugins_cli.py:256-289` (`TestHermeticityGuard`) is deleted, along with `_real_home_config` (`:51-53`) if nothing else uses it. Covering test: the autouse guard at `tests/conftest.py:66-85`.
- **6b. Live cache rates (D4).** `tests/unit/cost/test_cache_write_pricing.py:52-68` (three literal rate pins) is deleted. The structure tests at `:25-50` and `:70-75` stay. Covering test: [TO VERIFY the catalog-derived test that checks cache rates].
- **6c. Archive-pinned cost (L4).** `tests/unit/scripts/test_review_eval.py:843-851` is deleted. It pins figures from `specs/016-single-review-command/proof/runs`. It proves no behaviour.
- **6d. Same test twice.** `tests/unit/services/test_deletion_safety.py:397-402` is deleted. Covering test: `tests/unit/services/test_install_ownership.py:247-251`, the same assertion.
- **6e. Credential guard duplicates (L2).** `tests/unit/commands/test_guard_credentials.py:622`, `:630` and `:642` are deleted. Covering tests: `:338`, `:341` and `:377`. `:646` stays.
- **6f. Redact duplicate.** `tests/unit/brain/test_redact.py:70-75` is deleted. Its two inputs are in the list at `:136`, which `:133-142` runs.
- **6g. Version pin (C-6).** `tests/integration/install/test_install_methods.py:38-39` (`== "2.3.0"`) is replaced by a format check: `agent_notes/VERSION` matches `^\d+\.\d+\.\d+$`. The two pyproject tests at `:23-35` move out of the `requires_build` module, so they run by default.

**Acceptance:** each deleted test is named in its ticket with its covering test. Test count and total lines are reported before and after (SC-005). The suite passes.

### Requirement 7 — Parallel runs with pytest-xdist (D1)

- **7a. Dependency.** `pytest-xdist` is added to `pyproject.toml` `[project.optional-dependencies] dev` (`:34-35`) and `[dependency-groups] dev` (`:37-38`). `uv.lock` is regenerated.
- **7b. Adoption gate.** The dependency is added only after these are done: the session build runs once, in the controller (Requirement 1a); the subprocess tests build into copies (1b); and `tests/integration/install/test_install_methods.py:15-18`, which builds a wheel into `REPO_ROOT/dist`, builds into a temp folder instead. This test runs only with `-m requires_build`, but workers would run it in parallel.
- **7c. Parallel command.** `uv run pytest tests/ -n auto -q` runs locally and in the Python CI job (Requirement 3i).
- **7d. Serial and parallel both pass.** Both `uv run pytest tests/ -q` and `uv run pytest tests/ -n auto -q` pass on the same tree.

**Acceptance:** SC-002 and SC-003. Both runs pass (7d).

### Requirement 8 — Documentation and changelog

- **8a. Test instructions.** `README.md` lines 515, 533 and 581 keep `pytest -q`. One line each is added for `-m node` (Node suite) and `-n auto` (after Requirement 7). `CONTRIBUTING.md` does not exist and is not created.
- **8b. Changelog.** `CHANGELOG.md:5` (`## [Unreleased]`) gets one entry. It names the hermetic build, the CI job split, the lock race fix, the YAML loader and the `RUN_CHECKS_KILL_GRACE_SECONDS` knob. The entry says no user-visible behaviour changes apart from the lock fix and the loader speed-up (the loader gives the same results).
- **8c. History.** `docs/superpowers/plans/*` and older specs are not changed.

**Acceptance:** the changelog entry exists and names each change. README lines name the right commands.

## Success Criteria

- **SC-001 CI length.** The longest job of the CI workflow takes 2 minutes or less wall time. Today it takes about 4.5 minutes (audit).
- **SC-002 Local length.** `uv run pytest tests/ -n auto -q` takes 45 s or less on the owner's machine. Baseline: 152 s serially (audit).
- **SC-003 Serial Python time.** The serial Python time without the Node wrapper is at least 40% lower than the baseline. Baseline: about 123 s (audit: 152 s less the 29 s Node wrapper).
- **SC-004 Node wall time.** The Node review suite takes 22 s or less locally. Baseline: 29 s (audit; the durations run shows 29.13 s for `test_node_tests_pass`).
- **SC-005 No lost coverage.** No behaviour loses its only test. Each deletion names its covering test (Requirement 6). Test count and total line count are reported before and after. Baseline: 3,507 tests.
- **SC-006 No CI skips.** Zero review-eval tests are skipped in CI for a shallow clone. Baseline: about 20 skipped (C-3).
- **SC-007 Hermetic dist.** After a full run, `agent_notes/dist` equals a blank-HOME build (Requirement 1c).
- **SC-008 Stable CI.** `validate.yml` is green twice in a row on the branch.
- **SC-009 Teeth.** Each mutation in Verification makes the suite fail.

If a target is missed, the report gives the measured number and the reason.

## Verification

- `uv run pytest tests/ -q` passes.
- `uv run pytest tests/ -n auto -q` passes (after Requirement 7).
- `uv run python -m agent_notes build` passes.
- `uv run python -m agent_notes validate` passes.
- Measurements use the same commands as the baseline:
  - serial with per-test durations: `uv run pytest tests/ -q -p no:cacheprovider --durations=0 --durations-min=0` (Open item 20);
  - the Node suite: `node --test tests/node/review/*.test.mjs`, with wall time and per-file times;
  - CI job times from `gh run view`.
- Hermetic check: sha of `agent_notes/dist` before and after `uv run pytest tests/ -q`. Compare with a blank-HOME build (SC-007).
- Mutation checks. Each mutation is made on a scratch branch and reverted. Each must make the suite fail:
  1. Remove the brain output cap (`agent_notes/brain/recall.py:9`, `OUTPUT_CAP`) (Requirement 5b).
  2. Make `updated_at` not refresh (`agent_notes/services/state_store.py:72-76`).
  3. Break one credential-guard pattern (`agent_notes/commands/hook/_guard.py:149` or `:199`).
  4. Plant a quadratic regex in `redact` (`agent_notes/brain/redact.py:62`) and run at the smaller size (Requirement 5d).
  5. Remove the lock's stale-holder check (`run-checks.sh:182-186`).
- The lock stress test passes 20 runs in a row (Requirement 2).
- CI: `validate.yml` is green twice in a row on the branch (SC-008). Pushing is an owner step (see Out of Scope).

## Risks

- **The lock root cause may take longer than the rest.** Mitigation: the root cause is a separate ticket (T02). Other tickets do not depend on the fix.
- **Full history brings back skipped tests.** The commits named in `test_review_eval.py:298-299` and `:698-699` (`ff625c1`, `1666608`, `6c8d20c`) may be missing or changed in a future clone. Mitigation: the CI run after D5 shows the result. A skip-only test still shows as SKIPPED in the log.
- **Marker override trap.** The command-line `-m` replaces the `addopts` `-m` (`pyproject.toml:64`). A Python job with only `-m "not node"` would run the `requires_build` tests. Mitigation: Requirement 3b repeats all markers.
- **Lowered loads can hide a regression.** A shorter run may pass a defect that a longer run caught. Mitigation: L5 and the mutation checks.
- **Shortened lock waits can flake on CI.** Mitigation: at least 0.5 s margin (L5, Requirement 5j).
- **The YAML loader can change results.** Mitigation: the equality test on every data YAML (Requirement 4a).
- **Cancelling superseded runs hides results of the older push.** Mitigation: the newest run on the ref is the one that counts.
- **Parallel runs share the repo dist.** Mitigation: Requirements 1a, 1b and 7b are done before `-n auto`.
- **Timings are audit figures.** The baseline numbers come from the audit. They are re-measured in the proof ticket with the same commands.

## Out of Scope

- Area 5 S3 tier 2 (cached capture). It changes what is exercised (L6).
- Area 5 S9 and S10 (wall-only concurrency and splits) (L6).
- Redesigning the lock. Only the cause of C-8 is fixed (Requirement 2).
- Converting Node tests to Python.
- Pushing, opening a PR, or merging. Tickets do not push. The owner decides when to push.
- Changing the Brain, Obsidian or memory behaviour covered by specs 015 and 018.
- Deleting or changing `docs/superpowers` plans.

## Open items

Each item is [TO VERIFY] in the text above or an unconfirmed audit claim. Each must be resolved before its ticket closes. The ticket checks the claim against the code, then applies or drops it, and records the result.

1. **C-7 root cause.** The ENOTEMPTY source is not confirmed. Check `captureHostile.test.mjs:64` and `:497-520`, and run the 1100-file test in a loop. Requirement 1f.
2. **C-8 root cause.** Not located. Debugger ticket T02 (Requirement 2a).
3. **C-5 (catalog) and other machine-dependent tests.** Only `test_catalog_class_tiers.py` is confirmed. Check for others the same way.
4. **Requirement 1d helper.** The 8 `memory_backend="local"` arguments in `test_installer_credential_guard.py:63-131`. Read `_install_session_hook` to see what the argument does.
5. **Requirement 6a covering tests.** Confirm `test_opencode_run_uses_normalized_model` (`test_opencode_backend_pricing.py:75`) asserts the Opus rate. Name the cost-report CLI test that covers `test_hook_constant.py:22-30`.
6. **Requirement 6b covering test.** Name the catalog-derived test that proves the cache rates. If none exists, keep `:52-68` and report it.
7. **Requirement 5c hand-written `.git`.** Not adopted. Only a template repo is used. Check whether a hand-written `.git` satisfies `git rev-parse` and `git config get` before considering it (audit F7).
8. **Requirement 5f remote rewrite.** Check that `git remote set-url` does not change what `prepare`, `state` or `batch` measure (audit S2). `state.test.mjs` definitions are not read.
9. **Requirement 5g spawns.** List the end-to-end spawns that stay.
10. **Requirement 5j holder pauses.** Confirm which of the sleeps are holder sleeps and which waiter limits they must stay under (audit S8).
11. **Area 1 items, not re-read.** S1 `test_install_manifest_placement.py` `world` (audit cites `:18-38`). S2 `test_agent_rules_and_discoveries.py` (module scope). S5 `test_subagent_caps.py` `_install` (LIKELY). D1 `test_install_ownership.py` `TestIsLegacyDist`. D3 `test_state_store.py:526`, `:539-548` vs `test_memory_config_migration.py`. D4 `test_fs.py` `:32` vs `:109` (both assert the backup timestamp format; `:32` calls the helper directly and `:109` through `handle_existing`). D5 `test_model_resolver_characterization.py:227-234` vs `:197-203`. M1 to M5 merges. Keep `test_model_resolver_characterization` (only direct test of the precedence ladder).
12. **Area 2 items, not re-read.** S2 merge with `test_brain_command.py:178`. G1 and G2 parametrization of `TestIsCredentialPath` and `TestBashReadsCredential`. G4 `test_cli_registry` codex mirror. G5 `test_codex_frontmatter` parametrization. G6 and G7 cannot-fail tests: `test_install_roundtrip.py:132-162`, `test_install_command.py:124-139`, `test_codex_frontmatter` (`TestEmitFileReturnType`, `TestStripSections::test_does_not_strip_section_with_different_prefix`), `test_import_health.py:172-175` (body not read), `test_cost_report` (`pricing_yaml_loads`, `module_imports`). M1 to M3 `memory/test_brain_install.py` vs `test_hooks_fail_open.py`. M4 `test_two_memory_options` parametrize. T1 and T2 `test_import_health`. T3 `TestDeferredImportsResolve` is superseded by the AST walk at `:306-310` only if plain `import x` forms are covered. Check that first. D2 `TestCatalogFreshness` (`:471`) parametrize.
13. **Area 3 items, not re-read.** R1 `test_review_eval.py:263-338` materialise once per module. R2 `:691` vs `:605`. R3 `:1054` vs `:1243`. C3, C5, C6 and C8 in `test_cache_write_pricing` and `test_opencode_backend_pricing`. G1 and G2 `live_catalog_invariants` vs registries. K1 `plugins/test_skills.py` and claude/codex `test_agents.py` (about 450 items to about 63). E1 `skill_evals` helper tests and the `>= 24` skills pin. The undated price rows in the pricing tables and the hard-coded `valid_classes` set (D4 scope). Check each against the catalog-derived test before deleting.
14. **Area 4 items, not re-read.** F1 "about 205 tests" (the 13 files are confirmed). F2 `test_install_flags_idempotent.py:119-216` "never reads dist": the range is `TestHomeAndFolderAreValidatedAtInput`, so check the claim against that class. F4 "subprocess twice per test" (helper at `test_hooks.py:13` read; the count not). F5 `test_hook_exit.py`. F6 `test_leak.py` and `test_poisoning.py` shared conftest. F7 covered by item 7. F8 `test_plugins_cli.py` (25 tests, 35 spawns: not counted). F9 `test_install_fresh_render.py:56-76` into `:78-94`. F10 `test_install_honest_backups` duplicates. F11 and F11b vacuous tests. F13 parametrize. F15 `test_switch_memory` merge (only after Requirement 1b). F16 `build_output` existence tests. F12 kept (L1).
15. **Area 5 items, not re-read.** S3 tier 1 (finish `capturedRun` template). S5 `captureHostile` `plainRepo` template. D1 `capture.test.mjs` five tests duplicating the `captureHostile` table. D2 four credential tests (LIKELY); the secrets loop at `captureHostile.test.mjs:979-990` exists, but the duplicate claim is not confirmed.
16. **Python test files that need Node.** Confirmed: `test_review_eval.py:1330` and the wrapper. A grep of `tests/**/*.py` for `zsh`, `run-checks` and `node` found only these two files (2026-12-12). Re-run the grep when the tests change.
17. **Test-level CI skip count.** The audit reports 20 skipped review-eval tests in CI run 48917593739 (lead, from the CI log). Not re-read. Check after Requirement 3 runs.
18. **Measured numbers.** The 152 s, 29 s, 4.5 min, 64 s and 116 s figures are audit measurements. They are re-measured in the proof ticket.
19. **Mutation targets.** `redact` (`agent_notes/brain/redact.py:62`) and the credential guard (`agent_notes/commands/hook/_guard.py:149`, `:199`) are confirmed as definitions. Which pattern is broken in the mutation is chosen in the proof ticket.
20. **Baseline command (resolved by the lead).** The durations file was produced at `b917c3e` with `uv run pytest tests/ -q -p no:cacheprovider --durations=0 --durations-min=0` (that run: 3507 passed, 1 skipped, 15 deselected in 163.27 s wall; the per-test sum is 151.6 s). The Node per-file times came from `node --test <file>` per file with a scratch HOME. T22 measures before and after on the same machine with the same commands: the before side in a `git worktree` at `b917c3e`, the after side at the branch tip.

## Results

Measured 2026-12-15 on one machine, alternating before (`b917c3e`, own worktree) and after (branch tip). The machine was not quiet: load average before each run is in the last column, and an unrelated process used one core throughout. Same commands on both sides.

| Measure | Command | Before (run 1, run 2, mean) | After (run 1, run 2, mean) | Load before run |
|---|---|---|---|---|
| Serial wall | `uv run pytest tests/ -q -p no:cacheprovider --durations=0 --durations-min=0` | 172.9 s, 163.3 s, 168.1 s | 115.9 s, 117.8 s, 116.9 s | 19.9, 8.1 / 10.2, 6.8 |
| Per-test sum | same | 160.0 s, 156.0 s, 158.0 s | 104.8 s, 107.1 s, 106.0 s | same |
| Per-test sum without the Node wrapper | same | 130.7 s, 126.8 s, 128.8 s | 79.6 s, 82.3 s, 81.0 s | same |
| Parallel wall | `uv run pytest tests/ -q -p no:cacheprovider -n auto` | not applicable | 42.5 s, 42.4 s, 42.5 s | 17.4, 48.8 |
| Node suite wall | `node --test tests/node/review/*.test.mjs`, scratch HOME | 30.6 s, 29.9 s, 30.3 s | 26.6 s, 25.7 s, 26.2 s | 10.4, 18.8 / 14.5, 16.3 |
| Tests | pytest summary | 3507 passed, 1 skipped, 15 deselected | 3052 passed, 1 skipped, 12 deselected | |
| Node tests | `node --test` | 739 | 741 | |
| Test code lines | `find tests -name '*.py' -o -name '*.mjs' \| xargs cat \| wc -l` | 43742 | 43275 | |

| Criterion | Target | Measured | Result |
|---|---|---|---|
| SC-001 CI length | 2 min or less | longest job 62 s (node-review; test jobs 44 to 54 s), runs 49443182166 and 49443719709 | met |
| SC-002 local parallel | 45 s or less | 42.5 s (load 17 and 49) | met |
| SC-003 serial Python time | at least 40% lower | 128.8 s to 81.0 s without the Node wrapper: 37.1% lower (34% against the audit's 123 s) | not met |
| SC-004 Node wall | 22 s or less | 26.2 s (before 30.3 s) | not met |
| SC-005 no lost coverage | each deletion names its covering test | tests 3507 to 3052, lines 43742 to 43275; covering tests are named in `tasks.md` | met |
| SC-006 no CI skips | zero shallow-clone skips | 0 review-eval skips; remaining skips are test_install_review_pty.py (pexpect, by design) and 3 in test_install_ownership.py (case-sensitive filesystem) | met |
| SC-007 hermetic dist | dist equals the blank-HOME build | after a full serial and a full `-n auto` run with Brain configured in the real HOME, the dist tree sha equals the blank-HOME build | met |
| SC-008 stable CI | green twice | green twice: runs 49443182166, 49443719709 | met |
| SC-009 teeth | each mutation fails the suite | all 5 fail (see T22 in `tasks.md`) | met |

## Tickets

See `tasks.md`.
