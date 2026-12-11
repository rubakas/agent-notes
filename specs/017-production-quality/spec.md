# 017 — Production Quality

**Feature Branch**: `chore/production-quality`, cut from `develop` when approved (not yet created)
**Created**: 2026-12-08
**Amended**: 2026-12-09
**Status**: Draft — awaiting owner approval
**Input**: The owner, 2026-12-09, verbatim:

> "make a research about the proper and optimal, clean, minimal way to write such apps/packages in a modular, extendable way, with minimum dependencies, in a single way, without variations, strict codding pattern. without extra code, comments, custom solutions. correct intergrations, mcps, etc. this should be a production ready tool, we became an opensource solution. so we need to increase our quality. code, tests, dependencies, ci, autoupdate, update tools without reinstall, etc. research, spec, verification, execution, tests, proof of work"

The research is `docs/RESEARCH-production-quality.md`. This spec cites it by section (for example "research §1") and does not repeat its sources. Phase numbers here (0–15) replace research §2's numbering. Requirement 1 adapts research §1.

## Goal

Owner goal, 2026-12-09, verbatim:

> "a clean minimal tool, that could be easy extended with skills, agents, workflows. good architecture is a main vector. minimum variation maximum result"

Consequences:

- (a) Every kind of thing the tool ships has exactly one way to be added.
- (b) A change that adds a second way to do something already possible is rejected unless it removes the first.
- (c) Architecture rules are enforced by checks that can fail, not by convention.

## Owner decisions

Proposed 2026-12-09, awaiting owner approval.

1. **Standard.** Requirement 1 is the fixed engineering standard. Each decision has one check that can fail. Decisions with no tool check are marked REVIEW. The standard becomes `CONTRIBUTING.md` in Phase 14.
2. **Behaviour.** Phases 1–9 and 14 do not change behaviour. Phases 0, 10–13 change packaging, CI, release or the update path, and say so.
3. **Proof.** Each phase is done only when its exit check passes and its proof file is committed (Requirement 18).
4. **Dependencies.** Runtime stays at `pyyaml` and `tomli-w`. Dev tools are added only where a Requirement 1 check needs them.
5. **Updates.** The tool never installs anything itself. It prints a notice and the upgrade command (research §F).
6. **Scope.** No new user-facing features. Memory (spec 015) and review (spec 016) work is out of scope.
7. **Sequencing.** The repo-wide format commit (Phase 2) waits until the three open feature branches merge (Risks).
8. **MCP.** No MCP server is shipped. Registering MCP servers for the four CLIs is out of scope (Open question 10).

## Open questions

Each default below applies unless the owner answers otherwise. Status of all items: **awaiting owner**.

1. **Type checker.** Default: `ty==1.3.0`, pinned exact (research §C). Alternative: mypy with `strict = true` (research §4).
2. **Branch model.** Default: keep `develop` and `main`. This spec adds no change to branches. Alternative: trunk (research §E, §5 Q2).
3. **Windows.** Default: not supported. Document it in `README.md`. Replace `Operating System :: OS Independent` (`pyproject.toml:18`) with `Operating System :: POSIX` and `Operating System :: MacOS`.
4. **Update notice.** Default: on, with two opt-outs: env var `AGENT_NOTES_NO_UPDATE_CHECK=1` and config key `update_check: false` (both proposed). Documented in `PRIVACY.md`.
5. **Plugin distribution.** Default: keep building `.claude-plugin/`, add a CI drift check (Requirement 1 #28). No marketplace work in this spec.
6. **Layout.** Default: flat layout stays (research §4).
7. **Version source.** Default: `agent_notes/VERSION` stays (`pyproject.toml:44`). Changed only if Trusted Publishing work (Phase 11) shows a reason.
8. **Changelog.** Default: hand-written `CHANGELOG.md` with a tag-time check (Requirement 1 #32).
9. **Coverage floor.** Default: the first measured branch-coverage number, rounded down to a whole percent. No floor is chosen before it is measured (Phase 1).
10. **MCP.** Default: no server is shipped. Registering MCP servers for Claude Code, Codex, OpenCode and Copilot is out of scope and becomes a follow-up spec (research §G).
11. **Python 3.15.** Default: add 3.15 to the matrix only if `actions/setup-uv` resolves it on `ubuntu-latest`. TBD (verify) in Phase 10.
12. **`CLAUDE_CODE_SESSION_ID`.** Default: keep reading it, and document it in `README.md` as an unofficial input. Removing it is a follow-up (`agent_notes/cost/cost_report.py:82`).
13. **Skill script language.** Default: keep the JavaScript helper scripts already shipped by the `security-audit` and `review` skills (lead's recommendation, to avoid porting twice; to confirm in Phase 4 that `security-audit` ships them). Alternative: port them to Python now. Owner leaning recorded 2026-12-09: undecided. Applies to Requirement 19 c until the Phase 15 decision.
14. **Doctor on a missing skill runtime.** Question: should `agent-notes doctor` fail or warn when a skill's declared runtime is missing (Requirement 19 c)? Default: none chosen. Owner to choose.

## Investigation

Baseline measured 2026-12-08 on `develop` at `418c67d`. Commits after it (`f7f60f2`, `5ea3282`, `4be102e`) change docs only, so the source baseline still holds. Items marked **(read)** were checked by reading the file on 2026-12-09. Other items are **(as measured by the audit)** and are verified by the phase exit check named in Requirement 18.

### Size and tests

- 16,483 source lines; 30,483 test lines (as measured by the audit).
- 3,233 tests pass in about 75 s (as measured by the audit).
- No coverage is measured anywhere. `pyproject.toml` has no `[tool.coverage]` table (read).

### Lint, types, dead code

- ruff 0.17.6 default rules: 1,318 hits repo-wide, 265 in `agent_notes/`. 281 of 579 files would be reformatted (as measured by the audit).
- mypy default: 68 errors in 26 files (as measured by the audit). ty has not been run. Phase 1 records the first ty count.
- One undefined name: `agent_notes/commands/models.py:150` uses `Optional` and the file has no import for it (read).
- No vulture configuration (read).

### Layering and imports

- `domain` and `commands` have no cycles (as measured by the audit).
- Cycles exist among `config`, `registries`, `services` and `memory`. `agent_notes/config.py:11` imports `services.ui` (read). Four registry modules import `services.stability` (as measured by the audit).
- 346 function-local imports in 44 files (as measured by the audit).

### Variation (more than one way to do one thing)

- 538 `print(` calls in 39 files, against 21 uses of the helpers in `services/ui.py` (as measured by the audit).
- 14 `print(file=sys.stderr)` and 7 `sys.stderr.write` calls (as measured by the audit).
- 66 `sys.exit(` calls in 16 files, plus 24 `return 0` or `return 1` (as measured by the audit).
- 43 `except Exception` blocks and 4 unrelated custom exception classes (as measured by the audit).
- 50 `os.path` uses in 9 files, against `pathlib` (as measured by the audit).
- 3 atomic-write implementations, plus plain `write_text` calls (as measured by the audit).
- 8 direct `yaml.safe_load` sites and 4 frontmatter parsers (as measured by the audit).
- `Optional[` 232 times, `X | None` 8 times (as measured by the audit).
- 2 files use `unittest.TestCase` (as measured by the audit).
- 7 hard-coded backend-name branches in 5 files (as measured by the audit).
- CLI dispatch is a 15-branch `if/elif` chain inside a 232-line `_main` at `agent_notes/cli.py:219`. The chain runs to `cli.py:450` (read).

### Size and complexity

- 39 functions over 50 lines (as measured by the audit).
- 18 blocks with cyclomatic complexity over 20. Worst: `agent_notes/commands/wizard/execute.py:151` `_execute_install`, complexity 63 (as measured by the audit).

### Comments

- 811 comments, 665 docstrings, 74 spec or ticket references in code and tests, 312 banner comments (as measured by the audit).

### Packaging

- `pyproject.toml:52-53` sets `[tool.setuptools.packages.find] where = ["."]` with no include filter (read). The wheel is predicted to contain top-level `tests` and `scripts`. Phase 0 confirms by building.
- Dev dependencies are declared twice: `pyproject.toml:35` (`[project.optional-dependencies].dev`) and `pyproject.toml:38` (`[dependency-groups].dev`) (read).
- Classifiers list Python 3.11, 3.12 and 3.13 (`pyproject.toml:20-22`) (read). The installed CLI runs on 3.14 (as measured by the audit).
- Runtime dependencies are `pyyaml>=6.0` and `tomli-w>=1.0.0` (`pyproject.toml:13`) (read). Research §1 #10 agrees.

### CI and release

- Two workflows: `validate.yml` (one job) and `update-models.yml` (Monday cron; runs `models refresh`, then commits) (read).
- `validate.yml:13` matrix: `["3.11", "3.13"]` (read). 3.12 is classified but never tested.
- Actions are pinned by tag: `actions/checkout@v5` and `astral-sh/setup-uv@v7`, in both workflows (read).
- Three test markers are deselected by `addopts` (`pyproject.toml:58-63`): `requires_network`, `requires_clean_repo`, `requires_build` (read). The wheel and plugin-drift tests therefore never run in CI.
- No plugin drift check for the 59 generated `.claude-plugin/` files (as measured by the audit).
- Release is a 342-line local `scripts/release` ending in manual `twine upload` (`scripts/release` exists (read); size and upload step as measured by the audit).
- No update notice (as measured by the audit).

### Hygiene and docs

- Missing: `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `.github` issue and PR templates, Dependabot config. Present: `LICENSE`, `PRIVACY.md`, `README.md`, `CHANGELOG.md` (read, by directory listing).
- `README.md:427-428` says "(Phase 10+)" (read). `README.md:548` labels `tests/functional/` as "Unit tests" (read). The CLI table omits `build`, `models`, `plugins`, `hook` and `config` (as measured by the audit).
- About 5,300 lines of finished plans and audits under `docs/` (as measured by the audit).
- `agent_notes/cost/cost_report.py:82` reads `CLAUDE_CODE_SESSION_ID`, which is not documented (read).

### Open branches

Local heads `feat/single-brain-memory`, `feat/single-review-command` and `spec/013-pr-review-followups` exist (read, `.git/refs/heads`). They set the sequencing in Risks.

### Corrections to the audit baseline

- The audit says classifiers "list 3.12 but CI runs 3.11 and 3.13 only". The classifiers list 3.11, 3.12 and 3.13 (read). The defect is that 3.12 is declared and not tested.
- The audit's Open question 7 refers to a "POSIX/macOS" classifier. The classifier is `Operating System :: OS Independent` (`pyproject.toml:18`) (read). Open question 3 uses the real value.
- `update-models.yml` is a second workflow the audit did not list. It commits from CI. Its target branch is TBD (verify) and affects Phase 2 and the branch model.
- The audit's type count is from mypy. The Phase 3 target is ty, so Phase 1 records a ty baseline before any change.
- Research §D writes `[tool.pytest]`. This repo uses `[tool.pytest.ini_options]` (`pyproject.toml:55`) (read). Phase 9 keeps the existing table.

### Install and repair defects found on 2026-12-09

Found in one install of `develop` on the owner's machine. Items marked **(read)** were checked against the code on 2026-12-09. Items marked **(observed)** come from the owner's run that day and were not re-run for this section. Each "Requirement" line is the one sentence the defect implies; these lines are not numbered requirements.

1. **A reinstall resets saved settings.** (observed) `agent-notes install --yes` reset the global worker effort (high to medium) and scout effort (high to low) on the owner's machine. In a sandbox it reset the cost-report toggle (on to off). Only the memory choice was kept, by the fix in `1bfadaa`.
   - (read) Without a terminal, `_interactive_install` skips the review and installs the recommended setup (`agent_notes/commands/wizard/orchestrator.py:47-66`). `initial_choices` builds a new `InstallChoices` from the recommended efforts (`agent_notes/commands/wizard/review.py:57-63`, `:72-83`) and the toggle defaults (`review.py:82`). It reads no saved setting. `_execute_install` writes those choices into the new state (`agent_notes/commands/wizard/execute.py:293-307`) and saves the toggle values to user config (`execute.py:320-327`). The memory choice is seeded from the saved snapshot at `orchestrator.py:44-45`.
   - Requirement: a reinstall preserves every saved user setting unless a flag or the wizard changes it.

2. **`doctor --fix` crashes without a terminal.** (observed) `agent-notes doctor --fix </dev/null` ends in `EOFError` at the confirmation prompt.
   - (read) The prompt is `input("Proceed? [y/N] ")` at `agent_notes/services/diagnostics/_fix.py:58`, inside `do_fix` (`_fix.py:12`), called from `agent_notes/commands/doctor.py:325`. No `EOFError` handler exists in `agent_notes/cli.py`, `agent_notes/commands/doctor.py` or `_fix.py`. The `doctor` parser has only `--local` and `--fix` (`agent_notes/cli.py:272-274`).
   - Requirement: every command either works non-interactively with an explicit flag or fails with a clear message, never a traceback.

3. **`doctor --fix` and `regenerate` do not repair the universal skills mirror (`~/.agents/skills`).** (observed) The owner moved the pipx venv from Python 3.14 to 3.15 and reinstalled. 26 mirror links stayed broken, and doctor's own fix did not repair them.
   - (read) Doctor expects the mirror entries (`agent_notes/services/diagnostics/_checks.py:64-69`). A missing entry gets an `INSTALL` fix (`_checks.py:103-105`), which `doctor --fix` turns into a `regenerate` run (`agent_notes/services/diagnostics/_fix.py:111-123`; `agent_notes/commands/doctor.py:329-330`). A broken entry gets a `RELINK` fix with details `reinstall` (`_checks.py:129-136`). `_fix.py:90` relinks only when the details contain `symlink to `, so this fix has no branch and prints nothing. `agent_notes/commands/regenerate.py` does not reference the mirror. The mirror links are placed by `_install_universal_skills` (`agent_notes/services/install_executor.py:243-257`), re-exported at `agent_notes/services/installer.py:56` and called from `install_all` (`installer.py:77-92`).
   - Requirement: what doctor reports, `doctor --fix` repairs.

4. **A source install ships stale files.** (observed) `pipx install <checkout>` was built from a leftover, git-ignored `build/lib`. The installed package held files the repository had deleted long before (owner's list: `data/skills/docker/compose.md`, `data/skills/rails/*.md`). Installed `agent-notes validate` reported 7 errors; the source tree reports 0.
   - (read) `build/` is git-ignored (`.gitignore:11`). `build/lib/` still exists in this checkout and holds a `tests/` tree. `compose.md` is absent from both `agent_notes/data/skills/docker/` and `build/lib/agent_notes/data/skills/docker/`, and the `rails/` file list in `build/lib` matches the source tree. The owner's stale list is therefore not visible in the current `build/lib`. Build backend and package discovery are `pyproject.toml:1-3` and `:52-53` (no `include` filter, no build-directory setting). The code that reuses `build/lib` is not in this repository (location not confirmed).
   - Requirement: the build is reproducible from the tracked tree only.

5. **Source and release builds print the same version.** (observed) Both print `2.37.0`.
   - (read) `agent_notes/VERSION:1` is `2.37.0`. `pyproject.toml:43-44` takes the version from that file. `agent_notes/config.py:68-71` returns the file content. A search of `agent_notes/` for `git describe` and `+dev` found no match.
   - Requirement: a non-release build identifies itself.

6. **A successful install leaves doctor unclean.** (observed) After `install --yes`, doctor reports `Build stale` (owner's text: "config.yaml is newer than dist agents") until `agent-notes build` runs.
   - (read) The check compares the mtime of the user config (`agent_notes/services/user_config.py:9-12`, `config.yaml`) with the dist Claude agents (`agent_notes/services/diagnostics/_checks.py:403-413`). The issue text is at `_checks.py:411` ("user config is newer than dist agents — run: agent-notes build"). `agent_notes/services/diagnostics/_display.py:294` prints `Build stale:` with the file path. On the no-terminal install path, `_render` runs `build()` (`agent_notes/commands/wizard/orchestrator.py:56`, `:135-137`), then `_install` runs (`orchestrator.py:65`). The user config is saved after that (`agent_notes/commands/wizard/execute.py:320-327`). The order is read from the code; the cause was not reproduced.
   - Requirement: a successful install leaves doctor clean.

7. **`config` prints a Python `UserWarning` for an old-format cache.** (observed) `config` commands print a `UserWarning` that the model cache at `~/.cache/agent-notes/catalog.json` has an old format.
   - (read) The warning is raised at `agent_notes/registries/catalog_loader.py:54-58` in `_load_seed` (`catalog_loader.py:30`) when the cache `schema` differs from `SCHEMA_VERSION` (`catalog_loader.py:23`, value `2`). The `config` path is `role_model` (`agent_notes/commands/config.py:310`), which calls `_validate_model` (`config.py:336`, defined at `:50`). That calls `load_model_registry()` (`agent_notes/registries/model_registry.py:109-110`), then `load_catalog()` (`catalog_loader.py:262-267`). The cache directory is set at `agent_notes/config.py:42-45` (`$XDG_CACHE_HOME/agent-notes`, else `~/.cache/agent-notes`).
   - Requirement: an expected state is handled quietly or with a one-line product message, not a Python warning.

8. **Changing memory did not write hooks and permissions.** (observed) `config memory` changed the saved memory choice, but the session hooks and permissions in `settings.json` were not updated. The fix is `ec53013`. The owner reports that two code reviews and a green test suite missed it.
   - (read) The path is `interactive_config_memory` (`agent_notes/commands/config.py:515-519`), then `_wizard_memory` (`config.py:397`, call at `:459`), then `_apply_and_regenerate` (`config.py:239-266`), then `regenerate()` (`config.py:265-266`). `regenerate()` calls `installer.sync_session_hook` for each backend (`agent_notes/commands/regenerate.py:166-169`, call at `:167`), defined at `agent_notes/services/installer.py:99`. `tests/functional/brain/test_switch_memory.py` runs `python -m agent_notes` in subprocesses with a scratch HOME (`:21-28`). By contrast, 44 call sites in 9 test files call `_install_session_hook(` or `sync_session_hook(` directly (grep, 2026-12-09).
   - Requirement (process): each user-facing command sequence has at least one test that runs the real CLI in a temporary HOME, as `tests/functional/brain/test_switch_memory.py` does.

- (a) These came from one real install. They are evidence for this spec's theme: one strict pattern for state and commands.
- (b) Items 1, 3 and 6 share a root: `install`, `regenerate` and `doctor --fix` each apply saved state through a different code path.

### Hook commands in settings.json must fail open (found 2026-12-12)

- **Incident.** (observed) settings.json held `"command": "agent-notes hook brain-prompt"` on `UserPromptSubmit`. The installed binary was then replaced by 2.37.0, whose argparse has `choices` for `hook` without `brain-prompt`. argparse exited 2. Claude Code treats exit 2 from a `UserPromptSubmit` hook as "block the prompt", so every prompt in every session was blocked until the owner edited settings.json by hand.
- **Cause.** (read) The current binary is already safe: the `hook` subaction has no `choices` (`agent_notes/cli.py`) and `_brain_hook` catches everything (`agent_notes/commands/hook/__init__.py`). The command string was not: when an older, broken or half-installed binary answers it, its exit status decides whether the prompt runs.
- **Rule.** A hook command in settings.json that is not meant to block always ends in `|| true`; only `guard-credentials` may block (exit 2 denies a credential read). `Hooks.fail_open(command)` in `agent_notes/constants.py` builds that form for the memory-bridge, precompact-memory-bridge and the three brain hooks. `install` rewrites an older bare entry in place (position, matcher and timeout kept), removal drops both forms, and `doctor` reports a bare entry and repairs it through the same reinstall.
- **Test.** `test_an_older_binary_that_exits_2_cannot_block_a_prompt` in `tests/unit/memory/test_hooks_fail_open.py` puts a fake `agent-notes` that exits 2 first on `PATH`, runs the command string that install wrote through `/bin/sh -c`, and asserts exit 0; the same fake makes the bare string exit 2.

## Functional Requirements

### Requirement 1 — Engineering standard (fixed decisions)

Each line is one decision with its failing check. Checks run as `uv run <cmd>` and must exit 0. Tests named `tests/standard/...` are proposed and are created in Phase 1. "(TBD verify)" marks a tool detail not yet confirmed.

1. **Python versions.** Every non-EOL CPython in `requires-python`, classifiers and the CI matrix. Drop a version in the first minor release after its EOL (research §H). Check: `uv run pytest tests/standard/test_pyproject.py -q` fails when the classifiers and `validate.yml` matrix differ.
2. **Layers.** `commands → services → registries → domain`. A layer imports only lower layers. Check: `uv run lint-imports` exits 0 with the `layers` contract (runner name TBD verify; research §A).
3. **No cycles.** Check: `uv run lint-imports` exits 0 with an `acyclic_siblings` contract.
4. **No local imports.** Imports sit at module top. Exceptions are listed in `per-file-ignores`, not written as comments. Check: `uv run ruff check` with `PLC0415` (TBD verify rule stability in ruff 0.17.6).
5. **Absolute imports.** Check: `uv run ruff check` with `TID252` and `ban-relative-imports = "all"` (research §C).
6. **CLI parsing: argparse only.** Check: `TID251` bans `click` and `typer` (research §A).
7. **Output: one module**, `agent_notes/output.py` (proposed). Check: `uv run ruff check` with `T201` everywhere except that module, and `TID251` on `sys.stdout` and `sys.stderr` (TBD verify banned-api matches attribute access).
8. **Exit codes: `sys.exit` only in `cli.main`.** Commands return values or raise. Check: `TID251` bans `sys.exit`, with a per-file ignore for `agent_notes/cli.py` only.
9. **Errors: one base class**, `AgentNotesError` in `agent_notes/domain/errors.py` (proposed). Every exception class in `agent_notes/` subclasses it. `except Exception` appears only in `cli.main` and in the hook entry point: the function `hook` in `agent_notes/commands/hook.py`, which the `agent-notes hook …` subcommands call (`agent_notes/cli.py:444-445`). A hook must never break the host CLI's session, so a hook entry point logs to stderr without secret values and exits 0. Check: `uv run pytest tests/standard/test_rules.py -q` (AST test, proposed) allows `except Exception` only inside those two named functions; `uv run ruff check --select BLE001` exits 0 with `agent_notes/cli.py` and `agent_notes/commands/hook.py` in `per-file-ignores`. Whether the log line omits secret values is REVIEW. Whether every `hook` subcommand handler is reached only through `hook` is to confirm in Phase 5.
10. **Paths: `pathlib` only.** Check: `uv run ruff check --select PTH` exits 0.
11. **Subprocess: one module**, `agent_notes/services/process.py` (proposed). Check: `TID251` bans `subprocess`, with a per-file ignore for that module.
12. **Network: one module**, `agent_notes/services/network.py` (proposed), stdlib `urllib.request` only. It holds one URL constant. Check: `TID251` bans `urllib.request`, `http.client`, `requests` and `httpx`, with a per-file ignore; `test_rules.py` asserts one URL constant (proposed).
13. **File writes: one atomic writer**, `agent_notes/services/fs.py` (proposed). Check: `test_rules.py` (AST, proposed) fails on `write_text`, `write_bytes` or `open(..., "w")` outside that module.
14. **Config formats: one loader module**, `agent_notes/services/loaders.py` (proposed), for YAML and TOML reads. JSON stays on stdlib `json`. Check: `TID251` bans `yaml.safe_load`, `yaml.load`, `tomllib.load` and `tomllib.loads` outside that module.
15. **Frontmatter: one parser.** Check: `test_rules.py` asserts one definition of the frontmatter split (proposed).
16. **Type syntax: `X | None`.** Check: `uv run ruff check --select UP007` exits 0.
17. **Types: ty, pinned exact**, in `[dependency-groups] dev`, zero diagnostics. Check: `uv run ty check` exits 0; `test_pyproject.py` asserts a `ty==` pin.
18. **Lint and format: ruff only**, with the rule set in Requirement 4. Zero violations. No `# noqa` (RUF100). Check: `uv run ruff format --check . && uv run ruff check .` exits 0.
19. **Complexity.** A function has at most 50 statements and cyclomatic complexity 10 (research §C). Check: `uv run ruff check --select C901,PLR0915` exits 0.
20. **Dead code: vulture at 80% confidence.** Check: `uv run vulture` exits 0 (research §C).
21. **Comments.** No spec, ticket or requirement reference, no banner, no commented-out code. Check: `uv run ruff check --select ERA001,FIX001,FIX002,FIX003,FIX004` exits 0, and `test_rules.py` regex scan (proposed). Whether a "why" comment is needed is REVIEW.
22. **Runtime dependencies: `pyyaml` and `tomli-w` only, lower bounds only** (research §B). Check: `test_pyproject.py` (proposed).
23. **Dev dependencies: one `[dependency-groups] dev`.** No `[project.optional-dependencies] dev`. Check: `test_pyproject.py` (proposed).
24. **Lockfile.** `uv.lock` stays tracked (it is not in `.gitignore`). CI runs `uv lock --check` and `uv sync --locked`. Check: both exit 0 in CI.
25. **Wheel contents: `agent_notes/` only.** Check: `tests/standard/test_wheel.py` builds the wheel and lists it. It runs in CI and is not behind `requires_build`.
26. **Tests.** `--strict-config --strict-markers`; sockets disabled; a HOME guard fixture; no `unittest.TestCase`. Check: `uv run pytest -q` exits 0; `TID251` bans `unittest` under `tests/`.
27. **Coverage.** Branch coverage with a floor (Open question 9). 90% on changed lines (research §D). Check: `uv run coverage report` exits 0; on each PR, `uv run diff-cover coverage.xml --compare-branch=origin/develop --fail-under=90` exits 0.
28. **Generated files.** `.claude-plugin/` is rebuilt and diffed in CI. Check: `uv run python -m agent_notes build && git diff --exit-code -- .claude-plugin` exits 0 (TBD verify which tree `build` writes).
29. **Backend differences are data.** No `if backend ==` branch in `agent_notes/commands/` (research §G). Check: `test_rules.py` AST test (proposed).
30. **CI: SHA-pinned actions, `permissions: {}` at workflow level, `persist-credentials: false`** (research §E). Check: `uv run zizmor .github/workflows` exits 0 (zizmor invocation TBD verify).
31. **Release: tag-driven, PyPI Trusted Publishing, `id-token: write` at job level only, no PyPI token secret.** Check: zizmor exits 0; `tests/standard/test_release.py` (proposed) finds no `password:` or `PYPI_` in the release workflow.
32. **Version and changelog.** Version comes from `agent_notes/VERSION`. A tag has a `## [<version>]` section in `CHANGELOG.md`. Check: `tests/standard/test_version.py` (proposed) compares `importlib.metadata.version("agent-notes")` with the file; the release workflow runs `grep -q "## \[$VERSION\]" CHANGELOG.md`.

33. **Portable Python.** New and touched Python stays plain: functions and dataclasses; no metaclasses; no decorators beyond the standard library's; no dynamic attribute tricks; no reliance on import side effects. The core can then be ported to another language function by function. Reason: the owner intends a later port to JavaScript/TypeScript (stated 2026-12-09). Check: `tests/standard/test_rules.py` AST test (proposed) fails on any `metaclass=` keyword, any decorator whose name is not imported from a standard-library module (TBD verify with `sys.stdlib_module_names`), and any `__getattr__`, `__getattribute__` or `__init_subclass__` definition. The rest (no dynamic attribute tricks beyond those, no import side effects) is REVIEW.

Not adopted, with reasons in research §3: click, typer, pluggy, entry points, pydantic, jsonschema, the MCP SDK, a remote content channel, self-update, mutation testing as a gate, towncrier, release-please, mypy with ty and pyrefly together, ruff `ALL`, pre-commit as a gate.

### Requirement 2 — Phase rules and regression guards

- **2a. One phase, one PR (proposed).** Each phase is a PR from `chore/production-quality`. Commits inside a phase are free. A phase merges only when its exit check (Requirements 3–17, 19 and 20) passes.
- **2b. Guards.** Behaviour-preserving phases must run these guards and name them in their proof file. Guards are captured in Phase 1.
  - **G1.** `uv run pytest -q` exits 0 with at least 3,233 tests collected.
  - **G2.** `uv run python -m agent_notes build` leaves `git status --porcelain` empty for tracked files (TBD verify which files `build` writes).
  - **G3.** A golden install tree: `tests/functional/test_install_golden.py` (proposed) installs into a fake HOME and compares a sorted file list and SHA-256 per file with a committed snapshot.
  - **G4.** Golden CLI output: `list`, `info`, `doctor` and `validate` in a fake HOME. Stdout and stderr match a committed snapshot (proposed).
- **2c. Behaviour-changing phases.** Phases 0, 10, 11, 12 and 13 change behaviour. Their proof file names the changed behaviour and the test that covers it.

### Requirement 3 — Phase 0: hotfix (first, ships alone)

- **Work.** Restrict the wheel to `agent_notes`. Keep one dev group. Import `Optional` in `commands/models.py` so the undefined name is gone. Phase 6 removes that import again.
- **Files.** `pyproject.toml:52-53` (`[tool.setuptools.packages.find]` gains `include = ["agent_notes*"]`); `pyproject.toml:35` (delete the `optional-dependencies` dev list); `uv.lock` (regenerated with `uv lock`); `agent_notes/commands/models.py`; `tests/standard/test_wheel.py` (proposed).
- **Exit check.**
  - `uv build --wheel` then `uv run python -c "import zipfile,glob;n=zipfile.ZipFile(glob.glob('dist/agent_notes-*.whl')[0]).namelist();print(sorted({x.split('/')[0] for x in n}))"` prints `['agent_notes', 'agent_notes-<version>.dist-info']`. Before (predicted from config; TBD verify by building): `tests` and `scripts` are listed too.
  - `uv run ruff check --select F821 agent_notes/commands/models.py` exits 0. Before: 1 error.
  - `uv run pytest -q` passes (G1).
  - `grep -rnE "from scripts|import scripts|from tests|import tests" agent_notes` prints nothing. Exit 1 is the pass result.
- **Before → after.** Wheel top-level packages: `tests` and `scripts` included → excluded. Dev declarations: 2 → 1. F821 hits: 1 → 0.

### Requirement 4 — Phase 1: baseline config (behaviour-preserving)

- **Work.** Add the tool tables from research §C: `[tool.ruff]` with the rule set in research §C (lint selects E, W, F, I, N, UP, B, A, C4, C90, SIM, RET, ARG, PTH, ERA, PL, RUF, S, T20, TID, PT, BLE, PIE, FIX, PGH, PERF, FURB, DTZ, RSE, FBT); `[tool.ty]`; `[tool.importlinter]`; `[tool.vulture]`; `[tool.coverage]`. Record counts only, with no source edits. Capture the G2 and G3 baselines. Create `tests/standard/`.
- **Exit check.** `uv run ruff check --statistics > specs/017-production-quality/proof/phase-1.md`, plus `uv run ty check` output and `uv run coverage run -m pytest -q && uv run coverage report` output in the same file. Pass when the file contains a `Found N errors` line, a ty diagnostics count and a coverage total, and G1–G3 pass.
- **Before → after.** Coverage: not measured → measured. ty: not run → count recorded. Curated ruff count: recorded, becomes the Phase 2 starting point.

### Requirement 5 — Phase 2: format and lint (behaviour-preserving)

- **Work.** `ruff format` on the whole repo in one commit. `ruff check --fix` for safe fixes. Every remaining violation is fixed, or its file is listed in `per-file-ignores` with the reason written in the proof file. The format commit SHA goes into a new `.git-blame-ignore-revs`.
- **Sequencing.** Starts only after `feat/single-brain-memory`, `feat/single-review-command` and `spec/013-pr-review-followups` merge or close (Risks).
- **Exit check.** `uv run ruff format --check . && uv run ruff check .` exits 0 with "All checks passed!" (TBD verify wording). `git blame --ignore-revs-file .git-blame-ignore-revs agent_notes/cli.py` exits 0. G1 and G2 pass.
- **Before → after.** Ruff hits: 1,318 default (265 in `agent_notes/`) → 0 on the curated set. Files to reformat: 281 → 0.

### Requirement 6 — Phase 3: types (behaviour-preserving)

- **Work.** Pin `ty==1.3.0` in `[dependency-groups] dev` (Open question 1). Set `[tool.ty.rules]` with `unused-ignore-comment = "error"` (research §C). Annotate and fix in layer order: `domain`, then `registries`, `services`, `commands`, `memory`. Use `# type: ignore` nowhere.
- **Exit check.** `uv run ty check` exits 0 with zero diagnostics. G1 and G4 pass.
- **Before → after.** ty diagnostics: Phase 1 count → 0. mypy default (audit): 68 in 26 files (reference only).

### Requirement 7 — Phase 4: layers and cycles (behaviour-preserving)

- **Work.** Move `services/stability.py` to a layer below `registries` (proposed: `agent_notes/domain/stability.py`) if it has no service dependencies. Remove `config.py:11`'s import of `services.ui` by moving its shared output out (Requirement 8). Break the cycles that remain. Add the `layers` contract, the `acyclic_siblings` contract and the `TID252` absolute-import rule. Convert the 346 function-local imports to top-level imports, or list each exception in `per-file-ignores`. Add the extension contract from Requirement 19 (the three kinds, and the throwaway-extension test in 19 e).
- **Files.** `agent_notes/config.py`; the four registry modules importing `services.stability`; `agent_notes/services/stability.py`; `pyproject.toml`; `tests/standard/test_extension_contract.py` (proposed).
- **Exit check.** `uv run lint-imports` prints "0 broken" and exits 0. On a scratch branch, a deliberate upward import in `domain/` makes it exit 1 (proof file records both runs). `uv run pytest tests/standard/test_extension_contract.py -q` exits 0 (Requirement 19 e).
- **Before → after.** Import cycles: present → 0 (TBD count by ticket Q08). Registry-to-services imports: 4 → 0. Function-local imports: 346 → 0 outside the listed exceptions.

### Requirement 8 — Phase 5: output, errors and CLI dispatch (behaviour-preserving)

- **Work.**
  - Create `agent_notes/output.py` (proposed). Move `services/ui.py` helpers there. Replace 538 `print(` calls, 14 `print(file=sys.stderr)` calls and 7 `sys.stderr.write` calls. Output text stays the same (G4).
  - Create `agent_notes/domain/errors.py` (proposed) with `AgentNotesError` and an `exit_code` attribute. Map the 4 unrelated exception classes into it.
  - Replace the 66 `sys.exit` calls and 24 `return 0/1` exit paths with exceptions that `cli.main` maps to exit codes. Keep the exit code the same as before for each path. `cli.py:213-216` (exit 2 on an unreadable state file) is kept.
  - Replace the `_main` `if/elif` chain (`cli.py:219-450`) with a command table: name to parser builder and handler (proposed).
- **Exit check.** `uv run ruff check --select T201,TID251 agent_notes` exits 0 (the output module is the one per-file ignore). `uv run pytest tests/functional/test_cli_golden.py -q` (proposed) passes (G4). `uv run pytest tests/standard/test_rules.py -q` passes its error-family, `sys.exit` and `except Exception` tests.
- **Before → after.** `print(` outside output: 538 → 0. `sys.exit` outside `cli.main`: 66 → 0. `if/elif` branches in dispatch: 15 → table. `_main`: 232 lines → 30 lines or fewer (proposed). `except Exception` outside `cli.main` and the hook entry point (Requirement 1 #9): 43 → 0.

### Requirement 9 — Phase 6: loaders, writers, paths, types (behaviour-preserving)

- **Work.**
  - Create `agent_notes/services/loaders.py` (proposed) for YAML and TOML reads. Replace the 8 `yaml.safe_load` sites.
  - Keep one frontmatter parser. Replace the other 3 of the 4 parsers.
  - Create `agent_notes/services/fs.py` (proposed) with one atomic writer. Replace the 3 atomic-write implementations and the plain `write_text` calls.
  - Create `agent_notes/services/process.py` and `agent_notes/services/network.py` (proposed) as the only modules allowed to use `subprocess` and `urllib.request`.
  - Replace 50 `os.path` uses in 9 files with `pathlib`.
  - Replace 232 `Optional[X]` with `X | None`. Remove the Phase 0 import.
  - Replace the 7 hard-coded backend-name branches in 5 files with data in the backend YAML (Requirement 1 #29).
- **Exit check.** `uv run ruff check --select PTH,UP007,TID251 agent_notes` exits 0. `uv run pytest tests/standard -q` exits 0. G1–G4 pass.
- **Before → after.** `os.path`: 50 → 0. Atomic writers: 3 → 1. `yaml.safe_load` sites: 8 → 1 (in `loaders.py`). Frontmatter parsers: 4 → 1. `Optional[`: 232 → 0. Backend-name branches: 7 → 0.

### Requirement 10 — Phase 7: comments (behaviour-preserving)

- **Work.** Delete 312 banner comments, 74 spec and ticket references, all commented-out code and comments that restate the code. Keep a comment only when it states a constraint the code cannot show. Docstrings are not gated: the `D` rules stay unselected (research §C), and removing docstrings is REVIEW.
- **Exit check.** `uv run ruff check --select ERA001,FIX agent_notes tests` exits 0. `uv run pytest tests/standard/test_rules.py::test_no_spec_refs -q` (proposed) passes. `grep -rcE '^\s*#\s*[-=]{5,}' agent_notes tests | awk -F: '{s+=$2} END {print s}'` prints `0`.
- **Before → after.** Comments: 811 → at least 80% fewer (proposed). Banners: 312 → 0. Spec and ticket references: 74 → 0.

### Requirement 11 — Phase 8: size and complexity (behaviour-preserving)

- **Work.** Split the 39 functions longer than 50 lines. Reduce the 18 blocks above complexity 20. Start with `commands/wizard/execute.py:151` `_execute_install` (complexity 63). Each split keeps G3 and G4 identical.
- **Exit check.** `uv run ruff check --select C901,PLR0912,PLR0915 agent_notes` exits 0. G1, G3 and G4 pass.
- **Before → after.** Functions over 50 lines: 39 → 0. Blocks above complexity 20: 18 → 0. Worst complexity: 63 → 10 or less.

### Requirement 12 — Phase 9: tests (no behaviour change)

- **Work.**
  - Set `[tool.pytest.ini_options]` to `addopts = "--strict-config --strict-markers"` plus the existing markers (`pyproject.toml:55-63`).
  - Add `pytest-socket` and run with `--disable-socket`. Keep the three existing markers.
  - Add a HOME guard: an autouse fixture that points `HOME` and `XDG_*` at `tmp_path` and fails if the real HOME is written (proposed).
  - Convert the 2 `unittest.TestCase` files to pytest.
  - Set the coverage floor from the Phase 1 number (Open question 9).
  - Add `syrupy` snapshots for each backend's rendered files.
  - Not added here: `hypothesis` and `mutmut` (research §D). Each is a follow-up.
- **Exit check.** `uv run coverage run -m pytest -q && uv run coverage report` exits 0 at the floor. A canary test that writes to the real HOME, injected on a scratch branch, makes `uv run pytest -q` exit 1. Runtime stays at or below 90 s (proposed).
- **Before → after.** Coverage: none → measured, floor set. Tests: 3,233 → at least 3,233. `unittest.TestCase` files: 2 → 0. Socket isolation: none → enforced.

### Requirement 13 — Phase 10: CI hardening (behaviour-changing: CI only)

- **Work.**
  - Matrix `3.11`, `3.12`, `3.13`, `3.14`, plus `3.15` if Open question 11 resolves (`validate.yml:13`).
  - Pin every `uses:` to a full commit SHA (research §E). Set `permissions: {}` and `persist-credentials: false`.
  - Add a zizmor job (research §E).
  - Add `uv lock --check` and `uv audit` (research §B; TBD verify `uv audit` exists in the pinned uv version).
  - Add a CI job that runs `requires_build` tests (the wheel test, Requirement 1 #25) and a plugin-drift diff (Requirement 1 #28).
  - Add `.github/dependabot.yml` for the `uv` and `github-actions` ecosystems (research §B, §E).
  - CodeQL default setup: a repository setting, TBD verify whether it is available for this repo.
  - Check the update-models workflow's target branch (TBD verify) so its commits do not collide with the Phase 2 format commit.
- **Exit check.** `uv run zizmor .github/workflows` exits 0. `grep -rnE 'uses: [^@]+@v[0-9]' .github/workflows` prints nothing (exit 1). All matrix cells are green on the Phase 10 PR.
- **Before → after.** Python versions in CI: 2 → 4 (5 if 3.15 resolves). Tag-pinned `uses:` lines: 4 → 0 (read: two per workflow). Deselected tests run in CI: 0 → 3 markers. Dependabot config: none → present.

### Requirement 14 — Phase 11: release from tag (behaviour-changing: release only)

- **Work.** Add `.github/workflows/release.yml` triggered by a `v*` tag. Two jobs: build, then publish. Publish uses `pypa/gh-action-pypi-publish` with `id-token: write` at job level and a GitHub environment (research §E). Attestations come from that action by default. Keep `agent_notes/VERSION` as the version source (Open question 7). Add the changelog check from Requirement 1 #32. Retire the `twine upload` step in `scripts/release`. The rest of `scripts/release` is kept unless ticket Q26 shows otherwise (TBD verify).
- **Exit check.** `uv run pytest tests/standard/test_version.py tests/standard/test_release.py -q` exits 0. A rehearsal tag on TestPyPI (proposed) shows a published file with attestations. `uv run zizmor .github/workflows` exits 0.
- **Before → after.** Release path: local script with `twine upload` (342 lines, audit) → tag workflow with Trusted Publishing. Long-lived PyPI token: none in repo, owner to confirm in PyPI settings (owner action; not verifiable from the repo).

### Requirement 15 — Phase 12: upgrade proof (behaviour-changing: new test only)

- **Work.** `tests/integration/test_upgrade_n_minus_1.py` (proposed). In a fake HOME it installs the previous PyPI release (N-1, latest on the day Phase 12 starts), then the new wheel, and asserts: the state file migrates; every file the state file lists exists; no symlink dangles (research §D). It runs in its own CI job and is marked `requires_network`.
- **Exit check.** `uv run pytest tests/integration/test_upgrade_n_minus_1.py -q` exits 0. With a deliberately stale owned file added on a scratch branch, the same command exits 1.
- **Before → after.** Upgrade test: none → 1, failing when a stale owned file remains.

### Requirement 16 — Phase 13: update notice and re-render (behaviour-changing: update path)

- **Work.**
  - `services/network.py` sends `GET https://pypi.org/pypi/agent-notes/json` at most once per 24 hours. It caches the timestamp and the `ETag` under `$XDG_CACHE_HOME/agent-notes/`, the same location as the catalog cache (`agent_notes/registries/catalog_loader.py:27-30`) (read). Timeout 2 s (proposed).
  - The notice goes to stderr only on a TTY and outside CI (proposed: skip when `CI` is set).
  - Opt-outs: `AGENT_NOTES_NO_UPDATE_CHECK=1` and `update_check: false` in config (Open question 4).
  - The tool never installs. It prints one upgrade command: `uv tool upgrade agent-notes` or `pipx upgrade agent-notes`. Installer detection is a heuristic (research §F, unverified), so when unsure it prints both.
  - After an upgrade, the first command compares `state.json` version with the installed version and prints `agent-notes regenerate` (the command exists; `README.md:428`).
  - Document the request in `PRIVACY.md`.
- **Exit check.** `AGENT_NOTES_NO_UPDATE_CHECK=1 uv run pytest tests/functional/test_update_notice.py -q` exits 0 with sockets disabled. `grep -n "pypi.org" PRIVACY.md` prints at least one line.
- **Before → after.** Update notice: none → present with two opt-outs. Outbound requests: 0 → 1, documented.

### Requirement 17 — Phase 14: OSS hygiene and docs (no behaviour change)

- **Work.**
  - Add `SECURITY.md` (with GitHub private vulnerability reporting enabled by the owner, research §H), `CONTRIBUTING.md` (generated from Requirement 1), `CODE_OF_CONDUCT.md`, `.github/ISSUE_TEMPLATE` and a PR template.
  - Add `license-files` to `pyproject.toml` (research §H).
  - `README.md`: complete the CLI table, remove "(Phase 10+)" (`README.md:427-428`), relabel `tests/functional/` (`README.md:548`), describe Windows support per Open question 3, and document `CLAUDE_CODE_SESSION_ID` (Open question 12).
  - Move finished plans and audits under `docs/` to `docs/archive/` (proposed). No file is deleted without owner confirmation.
  - Classifier: replace `OS Independent` (Open question 3).
- **Exit check.** `grep -c "Phase 10+" README.md` prints `0`. `test -s SECURITY.md && test -s CONTRIBUTING.md && test -s CODE_OF_CONDUCT.md` exits 0. `uv run pytest tests/standard/test_readme.py -q` (proposed; every CLI subcommand from `agent-notes --help` appears in `README.md`) exits 0.
- **Before → after.** OSS files: 0 of 3 → 3 of 3. README stale strings: 2 → 0. CLI commands missing from README: 5 → 0.

### Requirement 18 — Proof of work

- **Evidence file.** Each phase commits `specs/017-production-quality/proof/phase-N.md` with: the commit SHA; each command, verbatim; its exit code; the output before and after (at most 20 lines each); the guards run (G1–G4); and any deviation with its reason. Phase 0 is the first file.
- **Scorecard.** Filled in by the Phase 14 proof file. Target column is the pass value. Any row not met is listed as a deviation with an owner decision.

| Metric | Before (2026-12-08) | Target | Phase |
|---|---|---|---|
| Wheel top-level packages | includes `tests`, `scripts` (predicted; TBD verify) | `agent_notes` only | 0 |
| Dev dependency declarations | 2 | 1 | 0 |
| Undefined names (F821) | 1 | 0 | 0 |
| Ruff hits, default rules | 1,318 (265 in `agent_notes/`) | 0 on curated set | 2 |
| Files ruff would reformat | 281 of 579 | 0 | 2 |
| Type errors | mypy 68 in 26 files; ty not run | ty 0 diagnostics | 3 |
| Import cycles | present (`config.py:11`, registries) | 0 | 4 |
| Registry-to-services imports | 4 modules | 0 | 4 |
| Function-local imports | 346 in 44 files | 0 outside listed exceptions | 4 |
| `print(` outside output | 538 in 39 files | 0 | 5 |
| stderr writes outside output | 14 + 7 | 0 | 5 |
| `sys.exit` outside `cli.main` | 66 in 16 files | 0 | 5 |
| Exit-code literals (`return 0/1`) | 24 | 0 outside `cli.py` | 5 |
| `except Exception` | 43 | 2 named functions: `cli.main` and `commands/hook.py:hook` (Requirement 1 #9) | 5 |
| Custom exception classes | 4 unrelated | 1 family, all subclass it | 5 |
| CLI dispatch | 15-branch `if/elif` in 232-line `_main` | command table, `_main` 30 lines or fewer | 5 |
| `os.path` uses | 50 in 9 files | 0 | 6 |
| Atomic-write implementations | 3 (plus plain `write_text`) | 1 | 6 |
| Direct `yaml.safe_load` sites | 8 | 1 (in `loaders.py`) | 6 |
| Frontmatter parsers | 4 | 1 | 6 |
| `Optional[` vs `X \| None` | 232 vs 8 | 0 vs all | 6 |
| Hard-coded backend-name branches | 7 in 5 files | 0 | 6 |
| Functions over 50 lines | 39 | 0 | 8 |
| Blocks with complexity over 20 | 18 (worst 63) | 0 (worst 10 or less) | 8 |
| Comments | 811 | at least 80% fewer | 7 |
| Banner comments | 312 | 0 | 7 |
| Spec and ticket references | 74 | 0 | 7 |
| Docstrings | 665 | not gated (REVIEW) | 7 |
| Coverage | not measured | measured; floor set; 90% on changed lines | 1, 9 |
| Tests passing | 3,233 in about 75 s | at least 3,233 in 90 s or less | 9 |
| `unittest.TestCase` files | 2 | 0 | 9 |
| Socket and HOME isolation | none | enforced | 9 |
| Python versions in CI | 3.11, 3.13 (3.12 classified, untested) | 3.11–3.14 (3.15 if resolved) | 10 |
| Tag-pinned `uses:` lines | 4 (two per workflow) | 0 | 10 |
| Deselected tests run in CI | 0 of 3 markers | 3 of 3 | 10 |
| Dependabot config | none | `uv` and `github-actions` | 10 |
| Plugin drift check | none | CI diff of `.claude-plugin/` | 10 |
| Release path | local `scripts/release`, manual `twine upload` (342 lines) | tag workflow, Trusted Publishing | 11 |
| Upgrade test (N-1 to N) | none | passing; fails on stale owned file | 12 |
| Update notice | none | cached, opt-out, documented in `PRIVACY.md` | 13 |
| Outbound requests | none | one, documented | 13 |
| `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md` | 0 of 3 | 3 of 3 | 14 |
| README stale strings | "(Phase 10+)" ×2, mislabelled tests dir | 0 | 14 |
| CLI commands missing from README | 5 | 0 | 14 |
| `docs/` finished plans | about 5,300 lines (audit) | moved to `docs/archive/` | 14 |
| Undocumented env var | `CLAUDE_CODE_SESSION_ID` | documented | 14 |
| Language decision record | none | written; owner choice recorded | 15 |

### Requirement 19 — Extension contract (no behaviour change; checked in Phase 4)

Serves the owner goal (Goal section, consequence a): one way to add each kind of extension.

- **a. Three kinds.** Each kind has one directory under `agent_notes/data/`, one manifest or frontmatter shape, and one validation command.
  - **Skill.** Directory `agent_notes/data/skills/` (cited by spec §Out of Scope; to confirm in Phase 4). Shape: frontmatter (to confirm in Phase 4). Validation: `agent-notes validate`.
  - **Agent.** Directory: to confirm in Phase 4. Shape: frontmatter (to confirm in Phase 4). Validation: `agent-notes validate`.
  - **Workflow.** Directory: to confirm in Phase 4. Shape: manifest (to confirm in Phase 4). Validation: `agent-notes validate`.
- **b. Adding one.** Add files in that one directory, run `agent-notes validate`, then run `agent-notes build`. No Python change is needed to add a skill, an agent or a workflow. A kind that needs a Python change is a defect; each such defect is listed in the Phase 4 proof file. Defects found: to confirm in Phase 4 (not measured by the audit).
- **c. Skill scripts.** A skill may carry scripts. The language is open (Open question 13). Whichever language is chosen, these rules hold:
  - no install step;
  - standard library or built-ins only;
  - each script has a test in the repository's test tree;
  - the skill declares its runtime requirement in frontmatter, so `agent-notes doctor` can report a missing runtime (fail or warn: Open question 14).
- **d. Workflows are JavaScript.** The host CLI runs workflows, so workflows are written in JavaScript. This is the one fixed exception to a single implementation language. Phase 15 does not reopen it.
- **e. Exit check.** `tests/standard/test_extension_contract.py` (proposed) writes one throwaway skill, one agent and one workflow into a temp data directory. It then runs `agent-notes validate` and `agent-notes build` against that directory. It passes when both commands pick up all three. The test writes only data files. Whether the data directory can be overridden without a Python change is to confirm in Phase 4.

### Requirement 20 — Phase 15: language decision (no shipped behaviour change)

- **Entry condition.** All earlier phases' exit checks pass (Requirements 3–17, 19).
- **Work.**
  - Record the measured core size: lines of source and tests, excluding `agent_notes/data/`.
  - Collect install problems reported by users since the open-source release.
  - Port ONE representative core module and its tests to TypeScript as a trial, on a throwaway branch. No trial code is merged.
  - The `/review` skill's helper scripts (spec 016) are already JavaScript. They are out of scope for this trial.
- **Output.** A one-page decision record, `specs/017-production-quality/proof/phase-15.md` (proposed). It compares the trial with the Python original on: lines, dependencies, test count and runtime, and hook start-up time. It ends with one recommendation: stay, port to TypeScript, or port to a single-binary language.
- **Exit check.** The decision record exists, and the owner has chosen. No port work starts inside spec 017. `test -s specs/017-production-quality/proof/phase-15.md` exits 0 and the record names the owner's choice.
- **Before → after.** Language decision: none → recorded, with the owner's choice.

## Success Criteria

- **SC-001 Wheel.** The Phase 0 wheel listing shows `agent_notes` only.
- **SC-002 Standard.** On the Phase 14 commit, every check in Requirement 1 exits 0 in CI.
- **SC-003 No behaviour change.** G1–G4 pass on every behaviour-preserving phase commit.
- **SC-004 Upgrade.** The Phase 12 test passes on the release commit.
- **SC-005 Release.** A tag rehearsal produces a file with attestations (Phase 11).
- **SC-006 Update notice.** With the opt-out variable set, the update test opens no socket. `PRIVACY.md` describes the one request.
- **SC-007 Proof.** Every phase has its proof file, and the scorecard has no row without a value or a recorded deviation.
- **SC-008 Scorecard.** Every row in Requirement 18 is met or listed as a deviation with an owner decision.

## Risks

- **Format commit conflicts with open branches.** Three branches touch the same files (`feat/single-brain-memory`, `feat/single-review-command`, `spec/013-pr-review-followups`). Mitigation: Phase 2 waits for them to merge or close. The format SHA goes into `.git-blame-ignore-revs`, and Phase 14 documents `git blame --ignore-revs-file`.
- **ty is young.** `ty` 1.0.0 shipped 2026-12-01 and minor releases may add errors (research §C, §4). Mitigation: exact pin. If the pin becomes painful, Open question 1 switches to mypy strict.
- **Refactor regressions.** Mitigation: guards G1–G4, one phase per PR, and behaviour-preserving phases limited to the named changes.
- **Update-models workflow.** `update-models.yml` commits from CI on a schedule (read). Its commits can collide with the Phase 2 format commit. Mitigation: TBD (verify) its target branch in Phase 10, and pause it during Phase 2 if it targets the same branch.
- **Standard ages.** Tool rules change between releases. Mitigation: pin ruff, ty and the other dev tools; review the rule list once per quarter (proposed; research §4).
- **Dev dependency growth.** The standard adds dev tools. Mitigation: dev-only, pinned in `uv.lock`, and each one has a Requirement 1 check. Runtime stays at two.
- **Auto-update trust.** A notice that installs or fetches instructions would be a supply-chain path (research §F). Mitigation: the tool never installs, the update check sends no data beyond the request, and content stays in the wheel.
- **Trusted Publishing needs owner action.** The PyPI project and GitHub environment settings are set by the owner. Mitigation: Phase 11 exit check is the rehearsal, and the owner step is listed in its proof file.
- **Installer detection is a guess.** Research §F could not confirm `pipx` paths. Mitigation: print both upgrade commands when unsure (Requirement 16).

## Out of Scope

- New features, commands or config keys beyond the update notice and its opt-out.
- Memory and review work: specs 015 and 016.
- Rewriting skill content under `agent_notes/data/skills/`.
- Any MCP server, or MCP registration for the four CLIs (Open question 10).
- Claude Code marketplace or Agent Plugins distribution (Open question 5).
- Windows support (Open question 3).
- Moving to `src/` layout (Open question 6).
- Branch model change (Open question 2).
- `hypothesis` property tests and `mutmut` (Requirement 12).
- Python 3.10 support (EOL, research §H).

## Tickets

See `tasks.md`.
