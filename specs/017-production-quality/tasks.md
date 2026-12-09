# 017 — Production Quality: Tasks

Ticket index for `spec.md`. Requirements are cited by number from `spec.md`. Paths are relative to the repo root. Names marked "proposed" are created by the ticket that first needs them.

Each ticket ends green: `uv run pytest -q` (G1) and `uv run python -m agent_notes build` (G2) pass, plus the ticket's acceptance command. Branch `chore/production-quality`, cut from `develop`. One phase is one PR. Phase 2 (Q03) waits for `feat/single-brain-memory`, `feat/single-review-command` and `spec/013-pr-review-followups` to merge or close. "TBD (verify)" marks a detail the ticket confirms before it changes code.

## P0 — Hotfix (spec Requirement 3)

- [ ] **Q00 Wheel contains `agent_notes` only**
  - Files: `pyproject.toml` (lines 52-53), `tests/standard/test_wheel.py` (new).
  - Change: `[tool.setuptools.packages.find] include = ["agent_notes*"]`. Add a wheel-listing test.
  - Accept: the listing command in spec Requirement 3 prints `['agent_notes', 'agent_notes-<version>.dist-info']`.
- [ ] **Q01 One dev group; undefined name fixed**
  - Files: `pyproject.toml` (delete lines 34-35), `uv.lock` (regenerated), `agent_notes/commands/models.py`.
  - Change: remove `[project.optional-dependencies].dev`. Add `from typing import Optional` to `models.py`.
  - Accept: `uv lock --check` exits 0; `uv run ruff check --select F821 agent_notes/commands/models.py` exits 0.

## P1 — Baseline config (spec Requirement 4)

- [ ] **Q02 Tool config and recorded baselines**
  - Files: `pyproject.toml`, `tests/standard/` (new), `specs/017-production-quality/proof/phase-1.md` (new), golden snapshots under `tests/functional/golden/` (proposed).
  - Change: add `[tool.ruff]` (research §C rule set), `[tool.ty]`, `[tool.importlinter]`, `[tool.vulture]`, `[tool.coverage]`. Capture G3 and G4 snapshots. Add the portable-Python rule (spec Requirement 1 #33) to the standard, with its AST check in `tests/standard/test_rules.py`.
  - Accept: ruff statistics, `uv run ty check` and coverage report output are in `proof/phase-1.md`; G3 and G4 match on a second run.

## P2 — Format and lint (spec Requirement 5)

- [ ] **Q03 Format and lint, one commit**
  - Files: all `*.py` (format only), `.git-blame-ignore-revs` (new).
  - Change: `uv run ruff format .`, then `uv run ruff check --fix .`. Each remaining family is fixed or listed in `per-file-ignores`, with its reason in `proof/phase-2.md`. Add the format SHA to `.git-blame-ignore-revs`.
  - Accept: `uv run ruff format --check . && uv run ruff check .` exits 0; `git blame --ignore-revs-file .git-blame-ignore-revs agent_notes/cli.py` exits 0.

## P3 — Types (spec Requirement 6)

- [ ] **Q04 ty pinned; all layers typed**
  - Files: `pyproject.toml` (`ty==1.3.0` in dev group; `[tool.ty.rules]`), `agent_notes/domain/`, `registries/`, `services/`, `commands/`, `memory/`.
  - Change: annotate public functions in layer order. No `# type: ignore`.
  - Accept: `uv run ty check` exits 0 with zero diagnostics.

## P4 — Layers and cycles (spec Requirement 7)

- [ ] **Q05 Break cycles**
  - Files: `agent_notes/config.py` (line 11), `agent_notes/services/stability.py`, `agent_notes/domain/stability.py` (proposed), the four registry modules importing `services.stability`.
  - Change: move `stability` below `registries` if it has no service dependency. Move the output helpers `config.py` needs to `agent_notes/output.py` (Q08 completes this).
  - Accept: `grep -rn "services.stability" agent_notes/registries` prints nothing; `uv run python -c "import agent_notes.config, agent_notes.registries"` exits 0.
- [ ] **Q06 Layers and acyclic contracts; absolute imports**
  - Files: `pyproject.toml` (`[[tool.importlinter.contracts]]`, `TID252`), modules with relative imports.
  - Change: `layers` contract (`commands`, `services`, `registries`, `domain`); `acyclic_siblings`; `ban-relative-imports = "all"`.
  - Accept: `uv run lint-imports` exits 0 (runner name TBD (verify)); on a scratch branch an upward import in `domain/` makes it exit 1.
- [ ] **Q07 Function-local imports**
  - Files: the 44 files with function-local imports; `pyproject.toml` (`per-file-ignores`).
  - Change: move imports to module top. Each exception is listed in `per-file-ignores`, not commented.
  - Accept: `uv run ruff check --select PLC0415 agent_notes` exits 0.
- [ ] **Q29 Extension contract check (spec Requirement 19)**
  - Files: `tests/standard/test_extension_contract.py` (new, proposed); `agent_notes/data/` (read; skill, agent and workflow directories confirmed here); `proof/phase-4.md` (defects list).
  - Change: confirm the three directories, the frontmatter or manifest shape of each, and whether `agent-notes validate` and `agent-notes build` accept a data directory override (to confirm in this ticket). Any kind that needs a Python edit is listed as a defect in `proof/phase-4.md`. Add the throwaway-extension test (Requirement 19 e): one skill, one agent and one workflow in a temp data directory.
  - Accept: `uv run pytest tests/standard/test_extension_contract.py -q` exits 0; the test writes only data files; `uv run python -m agent_notes build` passes (G2).

## P5 — Output, errors, CLI (spec Requirement 8)

- [ ] **Q08 One output module**
  - Files: `agent_notes/output.py` (new), `agent_notes/services/ui.py`, every file with `print(` or `sys.stderr`, `pyproject.toml`.
  - Change: move helpers to `output.py`. Replace 538 `print(` calls, 14 `print(file=sys.stderr)` and 7 `sys.stderr.write`.
  - Accept: `uv run ruff check --select T201,TID251 agent_notes` exits 0; G4 unchanged.
- [ ] **Q09 One error family; exit codes in `cli.main` only**
  - Files: `agent_notes/domain/errors.py` (new), `agent_notes/cli.py` (207-216), the 16 files with `sys.exit`, the 4 custom exception modules, `agent_notes/commands/hook.py` (the `hook` entry point).
  - Change: `AgentNotesError` with `exit_code`. Replace `sys.exit` and `return 0/1` with raised errors. Exit 2 for an unreadable state file stays (`cli.py:213-216`). `except Exception` is allowed only in `cli.main` and in `commands/hook.py:hook` (spec Requirement 1 #9). The hook handler logs to stderr without secret values and exits 0; every other broad `except Exception` is removed.
  - Accept: `uv run ruff check --select TID251 agent_notes` exits 0 with `sys.exit` banned outside `cli.py`; `uv run pytest tests/standard/test_rules.py -q` exits 0, including its `except Exception` test that allows only the two named functions.
- [ ] **Q10 Command table replaces `_main` chain**
  - Files: `agent_notes/cli.py` (`_main` at line 219; chain to line 450).
  - Change: `COMMANDS` mapping of name to parser builder and handler. `_main` is 30 lines or fewer.
  - Accept: `uv run pytest tests/functional/test_cli_golden.py -q` exits 0 (G4).

## P6 — Loaders, writers, paths, types (spec Requirement 9)

- [ ] **Q11 Loaders and one frontmatter parser**
  - Files: `agent_notes/services/loaders.py` (new), the 8 `yaml.safe_load` sites, the 4 frontmatter parsers.
  - Change: YAML and TOML reads in `loaders.py`. One frontmatter parser.
  - Accept: `uv run ruff check --select TID251 agent_notes` exits 0 for the YAML and TOML bans; `uv run pytest tests/standard/test_rules.py -q` exits 0.
- [ ] **Q12 One atomic writer; process and network modules**
  - Files: `agent_notes/services/fs.py`, `services/process.py`, `services/network.py` (all new, proposed); the 3 atomic-write sites; every `subprocess` and `urllib.request` caller.
  - Change: one atomic writer. `subprocess` only in `process.py`; `urllib.request` only in `network.py`.
  - Accept: `uv run pytest tests/standard/test_rules.py -q` exits 0 (`write_text` and `open(..., "w")` are caught outside `fs.py`).
- [ ] **Q13 pathlib, `X | None`, backend data**
  - Files: the 9 files with `os.path`; the 232 `Optional[` sites; the 5 files with backend-name branches; backend YAML under `agent_notes/data/`.
  - Change: `os.path` to `pathlib`; `Optional[X]` to `X | None`; backend differences become YAML capability flags.
  - Accept: `uv run ruff check --select PTH,UP007 agent_notes` exits 0; `uv run pytest tests/standard/test_rules.py::test_no_backend_branches -q` exits 0.

## P7 — Comments (spec Requirement 10)

- [ ] **Q14 Remove banners, spec references, commented-out code**
  - Files: every `*.py` in `agent_notes/` and `tests/` with such comments.
  - Change: delete 312 banners, 74 spec and ticket references, commented-out code, and restating comments.
  - Accept: `uv run ruff check --select ERA001,FIX agent_notes tests` exits 0; `grep -rcE '^\s*#\s*[-=]{5,}' agent_notes tests | awk -F: '{s+=$2} END {print s}'` prints `0`.

## P8 — Size and complexity (spec Requirement 11)

- [ ] **Q15 Split long and complex functions**
  - Files: the 39 functions over 50 lines; the 18 blocks above complexity 20. First: `agent_notes/commands/wizard/execute.py:151` (`_execute_install`, complexity 63).
  - Change: split by responsibility; behaviour identical.
  - Accept: `uv run ruff check --select C901,PLR0912,PLR0915 agent_notes` exits 0; G3 and G4 pass.

## P9 — Tests (spec Requirement 12)

- [ ] **Q16 Strict pytest, socket and HOME isolation**
  - Files: `pyproject.toml` (`[tool.pytest.ini_options]`), `tests/conftest.py`, `tests/standard/test_home_guard.py` (new).
  - Change: `--strict-config --strict-markers`; `pytest-socket` with `--disable-socket`; autouse HOME guard.
  - Accept: `uv run pytest -q` exits 0; a canary test that writes to the real HOME, on a scratch branch, makes it exit 1.
- [ ] **Q17 Coverage floor, snapshots, unittest removed**
  - Files: `pyproject.toml` (`[tool.coverage.report] fail_under`), the 2 `unittest.TestCase` files, `tests/**/__snapshots__/` (syrupy, new).
  - Change: floor from the Phase 1 number, rounded down. Convert `unittest` tests to pytest. Snapshot each backend's rendered output.
  - Accept: `uv run coverage run -m pytest -q && uv run coverage report` exits 0; `uv run ruff check --select TID251 tests` exits 0 with `unittest` banned.

## P10 — CI hardening (spec Requirement 13; CI only)

- [ ] **Q18 Matrix, SHA pins, permissions, zizmor**
  - Files: `.github/workflows/validate.yml`, `.github/workflows/update-models.yml`, `.github/workflows/zizmor.yml` (new).
  - Change: matrix 3.11–3.14 (3.15 if resolved, Open question 11); full-SHA pins; `permissions: {}`; `persist-credentials: false`; zizmor job.
  - Accept: `uv run zizmor .github/workflows` exits 0; `grep -rnE 'uses: [^@]+@v[0-9]' .github/workflows` prints nothing; all matrix cells green.
- [ ] **Q19 Dependabot, drift check, build-test job**
  - Files: `.github/dependabot.yml` (new), `.github/workflows/validate.yml`.
  - Change: Dependabot for `uv` and `github-actions`. CI runs `uv run python -m agent_notes build && git diff --exit-code -- .claude-plugin` (TBD (verify) which tree `build` writes). A job runs `tests/standard/test_wheel.py` without the `requires_build` marker.
  - Accept: `uv lock --check` exits 0 in CI; a Dependabot PR appears; an edited `.claude-plugin` file fails the drift step on a scratch branch.

## P11 — Release (spec Requirement 14; release only)

- [ ] **Q20 Tag-triggered release with Trusted Publishing**
  - Files: `.github/workflows/release.yml` (new), `scripts/release` (remove the `twine upload` step).
  - Change: `v*` tag; build job, then publish job with `pypa/gh-action-pypi-publish`, `id-token: write` at job level, one GitHub environment.
  - Accept: `uv run zizmor .github/workflows` exits 0; a TestPyPI rehearsal tag (proposed) shows attestations on the file page.
- [ ] **Q21 Version and changelog checks**
  - Files: `tests/standard/test_version.py` (new), `CHANGELOG.md`, `.github/workflows/release.yml`.
  - Change: compare `importlib.metadata.version("agent-notes")` with `agent_notes/VERSION`; release step runs `grep -q "## \[$VERSION\]" CHANGELOG.md`.
  - Accept: `uv run pytest tests/standard/test_version.py -q` exits 0; a tag with no changelog section fails the release job on a rehearsal.

## P12 — Upgrade proof (spec Requirement 15)

- [ ] **Q22 N-1 to N install test**
  - Files: `tests/integration/test_upgrade_n_minus_1.py` (new), `.github/workflows/validate.yml` (separate job; `requires_network` marker).
  - Change: install the previous PyPI release into a fake HOME, then the new wheel. Assert the state file migrates, every listed owned file exists, and no symlink dangles.
  - Accept: `uv run pytest tests/integration/test_upgrade_n_minus_1.py -q` exits 0; with a stale owned file on a scratch branch, it exits 1.

## P13 — Update notice (spec Requirement 16; update path)

- [ ] **Q23 Cached, opt-out update check**
  - Files: `agent_notes/services/network.py`, `agent_notes/cli.py`, `PRIVACY.md`, `tests/functional/test_update_notice.py` (new).
  - Change: one GET per 24 hours to the PyPI JSON URL, cached under `$XDG_CACHE_HOME/agent-notes/`; 2 s timeout; stderr notice on a TTY outside CI; opt-outs `AGENT_NOTES_NO_UPDATE_CHECK=1` and `update_check: false`; prints both upgrade commands when unsure.
  - Accept: `AGENT_NOTES_NO_UPDATE_CHECK=1 uv run pytest tests/functional/test_update_notice.py -q` exits 0 with sockets disabled; `grep -n "pypi.org" PRIVACY.md` prints a line.
- [ ] **Q24 Re-render prompt after upgrade**
  - Files: `agent_notes/cli.py`, `agent_notes/services/state_store.py`, `tests/functional/test_rerender_after_upgrade.py` (new).
  - Change: when the `state.json` version differs from the installed version, the next command prints `agent-notes regenerate`. It does not regenerate on its own.
  - Accept: `uv run pytest tests/functional/test_rerender_after_upgrade.py -q` exits 0.

## P14 — OSS hygiene and docs (spec Requirement 17; no behaviour change)

- [ ] **Q25 Community files**
  - Files: `SECURITY.md`, `CONTRIBUTING.md` (generated from spec Requirement 1), `CODE_OF_CONDUCT.md`, `.github/ISSUE_TEMPLATE/`, `.github/PULL_REQUEST_TEMPLATE.md` (all new).
  - Change: as named. `SECURITY.md` points to private vulnerability reporting, which the owner enables in repo settings. `CONTRIBUTING.md` states the standard as amended: the hook exception in Requirement 1 #9 and the portable-Python rule in #33.
  - Accept: `test -s SECURITY.md && test -s CONTRIBUTING.md && test -s CODE_OF_CONDUCT.md` exits 0.
- [ ] **Q26 README corrections**
  - Files: `README.md` (lines 427-428, 548; CLI table), `tests/standard/test_readme.py` (new).
  - Change: complete the CLI table; remove "(Phase 10+)"; relabel `tests/functional/`; describe Windows support (Open question 3); document `CLAUDE_CODE_SESSION_ID` (Open question 12); describe the update check.
  - Accept: `grep -c "Phase 10+" README.md` prints `0`; `uv run pytest tests/standard/test_readme.py -q` exits 0.
- [ ] **Q27 Docs archive, classifier, license files**
  - Files: `docs/` (finished plans and audits), `pyproject.toml` (line 18 classifier; `license-files`).
  - Change: move finished plans to `docs/archive/` (no deletion without owner confirmation). Replace `OS Independent` with `POSIX` and `MacOS`. Add `license-files`.
  - Accept: `uv build --wheel` exits 0; `uv run python -c "import tomllib;print(tomllib.load(open('pyproject.toml','rb'))['project'].get('license-files'))"` prints a non-empty list.
- [ ] **Q28 Document `CLAUDE_CODE_SESSION_ID`**
  - Files: `README.md`; `agent_notes/cost/cost_report.py` (line 82, read only).
  - Change: document the variable as unofficial input (Open question 12). No code change.
  - Accept: `grep -n "CLAUDE_CODE_SESSION_ID" README.md` prints a line.

## P15 — Language decision (spec Requirement 20; no shipped change)

- [ ] **Q30 Language decision record**
  - Entry: Q00–Q29 exit checks pass.
  - Files: `specs/017-production-quality/proof/phase-15.md` (new, proposed); a throwaway trial branch (never merged).
  - Change: record the core size (source and test lines, excluding `agent_notes/data/`); list install problems reported by users since the open-source release; port ONE representative core module and its tests to TypeScript on the throwaway branch; compare the trial with the Python original (lines, dependencies, test count and runtime, hook start-up time); end with one recommendation: stay, port to TypeScript, or port to a single-binary language. The `/review` helper scripts (spec 016) are out of scope.
  - Accept: `test -s specs/017-production-quality/proof/phase-15.md` exits 0; the record names the owner's choice; no trial code is merged and no port work starts inside spec 017.

## Dependencies and order

| Ticket | Depends on | Phase |
|---|---|---|
| Q00 | — | 0 |
| Q01 | Q00 | 0 |
| Q02 | Q01 | 1 |
| Q03 | Q02; open branches merged or closed | 2 |
| Q04 | Q03 | 3 |
| Q05 | Q04 | 4 |
| Q06 | Q05 | 4 |
| Q07 | Q06 | 4 |
| Q08 | Q05 | 5 |
| Q09 | Q08 | 5 |
| Q10 | Q09 | 5 |
| Q11 | Q08 | 6 |
| Q12 | Q09 | 6 |
| Q13 | Q11, Q12 | 6 |
| Q14 | Q13 | 7 |
| Q15 | Q14 | 8 |
| Q16 | Q15 | 9 |
| Q17 | Q16 | 9 |
| Q18 | Q03 | 10 |
| Q19 | Q18 | 10 |
| Q20 | Q19 | 11 |
| Q21 | Q20 | 11 |
| Q22 | Q21 | 12 |
| Q23 | Q13 | 13 |
| Q24 | Q23 | 13 |
| Q25 | Spec Requirement 1 frozen | 14 |
| Q26 | Q23, Q27 | 14 |
| Q27 | Q20 | 14 |
| Q28 | Q26 | 14 |
| Q29 | Q06, Q07 | 4 |
| Q30 | Q00–Q29 (all earlier exit checks) | 15 |

Order: P0 through P15 in sequence. Exception (proposed): P10 (Q18, Q19) needs only Q03, so it may start once Q03 merges. Q29 is listed under P4 and runs after Q07, because it checks the layers that Q06 enforces.
