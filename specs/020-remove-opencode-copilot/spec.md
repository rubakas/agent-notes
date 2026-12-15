# 020 — Remove OpenCode and GitHub Copilot

**Branch**: `spec/020-021-two-providers-and-brain` (worktree `agent-notes-020-021`), cut from `develop`
**Created**: 2026-12-15
**Status**: Owner decisions 1 to 5 recorded 2026-12-15. Lead proposals P1 to P4 are marked "(lead, proposed 2026-12-15)" and are open until the owner accepts them. Built only after spec 019 (`spec/019-fast-honest-tests`, not yet on `develop`) has landed, because both touch many of the same test files.
**Input**: The owner's brief, 2026-12-15. `agent_notes/VERSION` reads `3.0.1` (`agent_notes/VERSION:1`).

## Problem

- agent-notes renders agent files for four CLI descriptors. Each one is a YAML file in `agent_notes/data/cli/`: `claude.yaml`, `codex.yaml`, `copilot.yaml` and `opencode.yaml`.
- The owner wants two CLIs only: Claude Code and Codex. Owner's reason: "codex is just a different provider for access to AI models; claude is the first we added, the second is codex, so it should have the same functionality as claude".
- OpenCode and GitHub Copilot add code in rendering, validation, cost reporting, the plugin build, the release script and about 49 test files (Investigation, Tests).
- Removing a CLI descriptor is not enough. Hard-coded fallbacks in `agent_notes/config.py` keep both CLIs' paths alive (Investigation, CLI descriptors).
- A state file that still names a removed CLI is read without error today, and some commands then look that CLI up in the registry and fail (Investigation, Stale state).

## Owner decisions

Recorded 2026-12-15.

1. **Two CLIs.** agent-notes supports Claude Code and Codex only. OpenCode and GitHub Copilot are removed completely: code, data, templates, the published OpenCode plugin, the OpenCode cost backend, tests and current docs. Feature parity work for Codex is spec 021, not this spec.
2. **No cleanup code.** No code removes files already installed for OpenCode or Copilot. The upgrade path is: `agent-notes uninstall` with the OLD version (it still knows both CLIs), then `pipx upgrade agent-notes`, then `agent-notes install`. Requirement 14 documents this order and the paths left on disk if the uninstall is skipped.
3. **No migration framework.** Migrations and an `agent-notes upgrade` command are a later, separate spec (Out of Scope, Open items).
4. **Order.** This spec is built after spec 019 has landed on `develop`.
5. **Spec order.** 020 (this spec) first, then 021 (brain knowledge base), which assumes a two-CLI app.

### P1. Stale state must not crash a command (lead, proposed 2026-12-15)

- A state file that still names a removed CLI does not crash any command.
- Such a CLI is skipped. The command prints one stderr line that names it and points to `agent-notes doctor`. Exit status is unchanged otherwise.
- `agent-notes doctor` already reports it as stale with a DELETE fix (Investigation, Stale state). That behaviour stays.
- Proposed wording for the stderr line: `agent-notes: state.json names CLI 'opencode', which this version no longer supports. Run 'agent-notes doctor'.` (lead, proposed 2026-12-15; see Open items.)

### P2. Remove the dead OpenCode branch from the Codex sandbox rule (lead, proposed 2026-12-15, revised)

- No new key. The branch at `agent_notes/data/templates/frontmatter/codex.py:77-80` reads `opencode.permission.edit == 'allow'`. It changes no Codex output today (Investigation, Codex output).
- The branch is deleted. The `claude.tools` rule is then the only rule for the Codex sandbox.
- Codex output must not change. The rendered Codex agent files (`dist/codex/agents/*.toml`) are byte-identical before the change, after it, and after the `opencode:` blocks are deleted, for every agent (Requirement 2c, SC-003). Tests prove the rule that remains (Requirement 2b).

### P3. History stays (lead, proposed 2026-12-15)

- Older specs, `docs/AUDIT-*.md`, `docs/RESEARCH-*.md`, `docs/PLAN-*.md`, `docs/ENGINE_PLAN.md`, `docs/REFACTOR_PLAN.md` and `docs/superpowers/` stay as history, as spec 018 Requirement 11b did.
- Current docs are updated (Requirement 12).
- Open item: delete or keep `docs/RESEARCH-opencode-plugin.md`. Recommendation: keep.

### P4. Release number (lead, proposed 2026-12-15)

- Removing two supported CLIs is a breaking change. The release number is the owner's choice at release time, as spec 018 decision D4 was. The changelog entry is written under `## [Unreleased]` (Requirement 14).

## Investigation

Checked 2026-12-15 in the worktree `agent-notes-020-021` on branch `spec/020-021-two-providers-and-brain`. Every line number below was read in this worktree on this date. Spec 019 is not in this worktree and its files were not read. Corrections to the earlier survey are listed under "Survey corrections".

### CLI descriptors and registry

- `agent_notes/data/cli/opencode.yaml:3-4` sets `global_home: ~/.config/opencode` and `local_dir: .opencode`. `:16` sets `frontmatter: opencode`. `:24-25` set `global_template: global-opencode.md` and `exclude_flag: opencode_exclude`. `:26` sets `accepted_providers: [anthropic, openai]`.
- `agent_notes/data/cli/copilot.yaml:1-2` set the name `copilot` and the label `GitHub Copilot`. `:3-4` set `global_home: ~/.github` and `local_dir: .github`. `:6` sets the config file `copilot-instructions.md`. `:17` sets `global_template: global-copilot.md`. `:18-20` hold a comment and `accepted_providers: [github-copilot]`.
- `agent_notes/data/cli/codex.yaml:27` sets `exclude_flag: codex_exclude`. `:28` sets `accepted_providers: [openai]`.
- `agent_notes/registries/cli_registry.py:44-56` loads every YAML file in `data/cli/`. No CLI name is hard-coded in the loader. `:31-33` (`get`) raises `KeyError` for an unknown name.
- `agent_notes/config.py:118-122` (`_FALLBACKS`) holds an `opencode` entry (`:120`) and a `copilot` entry (`:121`). `:125-130`, `:133-138` and `:141-146` call the registry and catch `KeyError` (`:129`, `:137`, `:145`), then return the fallback value. Deleting only the YAML files leaves these fallbacks in use.
- `agent_notes/config.py:149-157` defines `OPENCODE_HOME` (`:150`), `GITHUB_HOME` (`:151`), `DIST_OPENCODE_DIR` (`:153`), `DIST_GITHUB_DIR` (`:154`), `GLOBAL_OPENCODE_MD` (`:156`) and `GLOBAL_COPILOT_MD` (`:157`).

### Agent data

- `agent_notes/data/agents/agents.yaml` has 22 `opencode:` blocks, at lines 13, 28, 42, 62, 83, 102, 117, 131, 150, 169, 190, 211, 229, 258, 278, 297, 315, 344, 359, 374, 387 and 400.
- 19 of those blocks hold `permission:`. The other 3 hold only `exclude: true`: browser-tester (`:374-375`), review-step (`:387-388`) and review-prove (`:400-401`).
- No `copilot:` block exists. No `opencode_exclude` or `copilot_exclude` key exists. `claude_exclude: true` is set on `lead` (`:11`). `codex_exclude: true` is set on `lead` (`:12`). Each of the three exclude-only agents also has `codex: exclude: true` (`:376-377`, `:389-390`, `:402-403`).
- `edit: allow` appears in 8 agents: lead (`:15`), coder (`:30`), test-writer (`:104`), test-runner (`:119`), tech-writer (`:213`), devops (`:231`), integrations (`:346`) and refactorer (`:361`). 11 agents hold `edit: deny`.
- `agent_notes/registries/agent_registry.py:15` defines `NON_BACKEND_KEYS` (description, role, mode, color, effort, claude_exclude, stability). `:74-83` ignore a top-level key whose value is not a dict.
- `agent_notes/services/rendering.py:631-644` (`load_agents_config`) returns the raw `yaml.safe_load` dict (`:640`). The renderer reads `agent_config.get(exclude_flag)` on that dict (`rendering.py:484`) and passes it to the templates as `ctx['agent_config']` (`rendering.py:512`). A top-level boolean therefore reaches the templates.
- `agent_notes/commands/build.py:186` calls `load_agents_config()`.

### Codex output and the sandbox rule

- `agent_notes/data/templates/frontmatter/codex.py:62-82` (`_sandbox_mode`). `:68-75` return `workspace-write` when `claude.tools` names `Write` or `Edit`. `:77-80` return `workspace-write` when `opencode.permission.edit` is `allow`. `:82` returns `read-only`.
- The 7 Codex-rendered agents with `edit: allow` each list `Write` or `Edit` in their Claude tools: coder (`agents.yaml:25`), test-writer (`:99`), test-runner (`:114`), tech-writer (`:207`), devops (`:226`), integrations (`:341`) and refactorer (`:356`). Lead has no Claude block, but it is excluded from Codex by `codex_exclude` (`rendering.py:483-488`, `agents.yaml:12`).
- The 11 agents with `edit: deny` list no `Write` or `Edit` in their Claude tools: reviewer (`:40`), security-auditor (`:60`), explorer (`:80`), system-auditor (`:129`), database-specialist (`:148`), performance-profiler (`:167`), api-reviewer (`:188`), analyst (`:255`), architect (`:275`), devil (`:294`) and debugger (`:312`).
- Result: the `opencode.permission.edit` branch (`codex.py:77-80`) changes no Codex output today. Requirement 2 deletes it, and Codex output stays the same.
- `tests/unit/templates/test_codex_frontmatter.py:25-41` (helper with an `opencode_permission` argument), `:142-143` and `:259-264` test the OpenCode key.

### Templates and global files

- `agent_notes/data/templates/frontmatter/opencode.py` is the whole OpenCode frontmatter template (74 lines). `:3` imports `COLOR_TO_HEX`. `:33-34` read the OpenCode permission. `:58` uses `COLOR_TO_HEX`. `:66-73` (`post_process`) call `strip_sections`.
- `agent_notes/data/templates/frontmatter/base.py:12` defines `STRIP_PREFIXES`. `:14-32` define `COLOR_TO_HEX`. `:35-55` define `strip_sections`.
- `COLOR_TO_HEX` is used in two places: `base.py` and `opencode.py:58` (grep of `agent_notes/`). It has no other user.
- `strip_sections` is shared: `codex.py:3` and `opencode.py:3` import it. It stays.
- `agent_notes/services/rendering.py:138` loads a frontmatter template by name with `importlib`. `:140-144` raise `ValueError` when the module is missing. A CLI descriptor that names a deleted template therefore fails the build.
- `agent_notes/data/global-opencode.md` and `agent_notes/data/global-copilot.md` exist. The second begins with `# Global Copilot Instructions` (`global-copilot.md:1`).

### Renderer

- `agent_notes/services/rendering.py:77-80` is a comment that names OpenCode's documentation. `:81-85` define `_NEUTRAL_TOOL_NAMES`. `:86-98` define `_TOOL_NAMES`, which has a `claude` entry and an `opencode` entry (`:92-97`, with the `todowrite` line at `:96`). `:106` falls back to the neutral names for any other backend.
- `rendering.py:120` and `:135` name `opencode` in a docstring and an error message.
- `rendering.py:318-338` walk the model aliases when the routing provider has no effort entry. The code is generic. The comment at `:322-323` gives `github-copilot` as an example.
- `rendering.py:493` comments "like copilot". `:545` comments "(claude, opencode, …)".
- `rendering.py:570-573` import `GLOBAL_OPENCODE_MD`, `GLOBAL_COPILOT_MD`, `DIST_OPENCODE_DIR` and `DIST_GITHUB_DIR`.
- `rendering.py:591-596` write `dist/opencode/AGENTS.md`. `:598-603` write `dist/github/copilot-instructions.md`.
- `rendering.py:605-626` loop over the registry for every other backend. `:608` sets `_handled = {"claude", "opencode", "copilot"}`. Codex is written by that loop.

### Services and commands

- `agent_notes/services/install_plan.py:82-83` is a comment that names codex, opencode and copilot. `:183` has a docstring example `copilot-instructions.md`. `:366` calls `_one_backup_per_target`. `:369-372` document it with a project `AGENTS.md` shared by codex and opencode. The function is generic and stays.
- `agent_notes/commands/_install_helpers.py:8` imports `DIST_OPENCODE_DIR` and `DIST_GITHUB_DIR`. `:36-37` count `dist/opencode/AGENTS.md`. `:38-39` count `dist/github/copilot-instructions.md`.
- `agent_notes/commands/validate.py:37` imports both dist constants. `:83-108` validate `dist/opencode/agents/*.md`. `:152` comments the skill-name check "(OpenCode requirement)"; the check at `:153-154` applies to every skill. `:186-187` list the OpenCode and Copilot global files as required.
- `agent_notes/commands/doctor.py:12` and `:14` import `DIST_OPENCODE_DIR`, `DIST_GITHUB_DIR`, `OPENCODE_HOME` and `GITHUB_HOME`. The grep of the file finds no other use.
- `agent_notes/commands/install.py:131` and `agent_notes/commands/wizard/execute.py:342` print "Restart Claude Code / OpenCode to pick up changes."
- `agent_notes/commands/models.py:147` sets `_ROLE_TABLE_BACKENDS = ("claude", "codex", "opencode")`. `:161` loads the CLI registry. `:167-170` loop over the tuple and call `backends.get(backend_name)` (`:170`) with no guard. Deleting the YAML without editing the tuple raises `KeyError`.
- `agent_notes/cli.py:32` is a help example "(Claude + OpenCode, symlinks)". `:372` is the `--cli` help "claude / opencode / both". `--cli` has no `choices=` list (grep of `cli.py`).
- `agent_notes/domain/agent.py:18-20` comment names "opencode" and "copilot" as example keys.

### Stale state

- `agent_notes/services/state_store.py:35-36` (`state_file`) and `:28-32` (`state_dir`) give the path `~/.config/agent-notes/state.json`, or `$XDG_CONFIG_HOME/agent-notes/state.json` when that is set. `:277` reads every CLI name from the state file with no registry lookup. An unknown CLI key loads.
- `agent_notes/commands/regenerate.py:101-108` take the target CLIs from the state file (`:108`). `:110` loads the registry. `:113-126` loop over the CLIs: `:117` and `:123` call `registry.get(cli_name)` inside error messages, and `:126` calls it unguarded. `:144` calls it unguarded again. A state file naming `opencode` therefore raises `KeyError` here.
- `agent_notes/services/diagnostics/_checks.py:171-192` (`check_stale`): the `KeyError` at `:183` produces the issue "Backend ... no longer exists in agent-notes" (`:189-190`) and a DELETE fix (`:191`).
- `agent_notes/commands/_install_helpers.py:52-57` (`_verify_install`) report "CLI ... no longer in registry" for an unknown CLI.
- `agent_notes/services/install_cleanup.py` guards each registry lookup with `except KeyError`: `:118-122`, `:182-186`, `:197-201`, `:265-269`, `:312-322` and `:348-352`.
- `agent_notes/services/install_state_builder.py:102-104` build the next state from `registry.all()`. A removed CLI's records are dropped at the next install.
- `agent_notes/services/installer.py:140` (uninstall) loops over `registry.all()`. Uninstall therefore removes files only for CLIs the running version knows. This is why owner decision 2 needs the OLD version for the uninstall step.
- Other unguarded lookups that take CLI names from state or from the user (not verified as reachable with a stale state file; see Open items): `agent_notes/commands/config.py:104` and `:171`; `agent_notes/commands/set_role.py:77`, `:113`, `:126` and `:137`; `agent_notes/commands/config_review.py:119` and `:230`; `agent_notes/services/diagnostics/_display.py:90` and `:124`; `agent_notes/commands/wizard/execute.py:123`.

### Cost report and pricing

- `agent_notes/cost/_opencode_backend.py:1` is the docstring "Session cost report for OpenCode". `:9` sets the database path `~/.local/share/opencode/opencode.db`. The module is imported only by `agent_notes/cost/cost_report.py:7` and `:9`, and by tests.
- `agent_notes/cost/cost_report.py:7` imports `_opencode_backend`. `:9` imports `DB` as `_OPENCODE_DB`. `:12-13` define `_opencode_active()` from the `OPENCODE` and `OPENCODE_SESSION_ID` environment variables. `:31-34` compare modification times and print "No session data found (no Claude Code transcripts or OpenCode database)" (`:34`). `:37-49` select the OpenCode backend (`:49` calls `_opencode_backend.run()`). `:73-78` and `:84-91` repeat the OpenCode branch.
- `agent_notes/data/pricing.yaml:70-71` comment that `github-copilot` aliases are dotted and "reach get_price via _opencode_backend". `:99` comments that `github-copilot/gpt-5.4-mini` matches through the leading `*`. The price rules themselves are generic (see Requirement 8).
- `tests/unit/cost/test_opencode_backend_pricing.py:234-256`: class `TestGithubCopilotAliasPricing`. Its docstring (`:235-239`) names `_opencode_backend`. Its parametrized cases (`:241-256`) all use the `github-copilot/` prefix.

### Plugin, build and release

- `.opencode-plugin/index.js` and `.opencode-plugin/package.json` are committed generated files (both found by Glob).
- `agent_notes/data/plugin/opencode-index.js.template:2` is the header `agent-notes OpenCode plugin v{{VERSION}}`.
- `scripts/build-opencode-plugin.sh`: `:6` creates `.opencode-plugin`; `:22` and `:24` name the template; `:31` writes `index.js`; `:48` and `:57` write `package.json`.
- `scripts/build-plugins`: `:4` sets `CLI="both"`; `:8` is the help text; `:16-21` dispatch `claude`, `opencode` and `both`; `:22` rejects other values.
- `scripts/release:207` comments "(Claude + OpenCode)". `:209` runs `build-plugins`. `:216` runs `git add ... .opencode-plugin/`.
- `.github/workflows/update-models.yml` and `.github/workflows/validate.yml` contain no reference (grep of `.github/`).
- `pyproject.toml:8` (description) and `:14` (keywords, including `opencode` and `github-copilot`).
- `.claude-plugin/plugin.json:5` (description), `:14` (keyword `opencode`) and `:19` (keyword `github-copilot`).
- `.gitignore:35` ignores `.opencode/`.

### Skills

- Text that names OpenCode or Copilot in `agent_notes/data/skills/`: `chrome-test/SKILL.md:30`, `chrome-test/MANUAL-FALLBACK.md:3`, `codebase-design/DESIGN-IT-TWICE.md:21`, `review/SKILL.md:49` and `security-audit/SKILL.md:31`.
- Mirrors under `.claude-plugin/skills/` hold one match each in `chrome-test/SKILL.md`, `chrome-test/MANUAL-FALLBACK.md`, `codebase-design/DESIGN-IT-TWICE.md` and `review/SKILL.md`. The directory `.claude-plugin/skills/security-audit/` does not exist in this worktree.
- `THIRD_PARTY_SKILLS.yaml` is at the repo root, not under `agent_notes/`. Its lines `:126` and `:283` are provenance notes that name OpenCode tool names. They stay.

### Tests

- The grep of `tests/` for `opencode|copilot` (case-insensitive) matches 49 files. 3 are deleted and 46 are updated (Requirement 11).
- `tests/conftest.py:72` and `:84` set `config.OPENCODE_HOME` in the test scratch home. `tests/unit/test_conftest_guard.py:15` lists `OPENCODE_HOME` and `GITHUB_HOME` as guarded names.
- `tests/unit/synthetic_catalog.py:7` comments "claude and opencode".
- `tests/eval/review/cases/sqlite-not-closed/case.yaml:2` and `:7` hold a commit title `fix(opencode): ...`. `expected.yaml:5`, `:11` and `:15` expect a finding path `agent_notes/scripts/_opencode_backend.py`. That path is not in this tree (the module is `agent_notes/cost/_opencode_backend.py`). The eval case asserts on the review's output, not on removed code, so it is kept (Open items).

### Docs and changelog

- `README.md` matches 10 lines: `:3`, `:20`, `:24`, `:113` (a manual OpenCode plugin copy step), `:288`, `:305`, `:358`, `:446`, `:447` and `:547`. The upgrade section is at `:55-67` and covers in-place upgrades only (`pipx upgrade agent-notes && agent-notes install`, `:61`, and the pip command, `:66`).
- `CHANGELOG.md:5` is an empty `## [Unreleased]`. `CHANGELOG.md:7` is `## [3.0.1] - 2026-12-12`, which already exists. Matches at `:115`, `:153`, `:158` and `:216` are past entries and stay as released.
- `docs/CLI_CAPABILITIES.md` has 134 matches. Its sections are `## Claude Code` (`:10`), `## OpenCode` (`:974`) and `## Cross-CLI feature matrix` (`:1686`). The GitHub Copilot provider rows are at `:903` and `:927-928`.
- Match counts for the other current docs: `docs/ARCHITECTURE.md` 6, `docs/ADD_CLI.md` 12, `docs/ADD_MODEL.md` 8, `docs/ADD_ROLE.md` 2, `docs/ADD_WIZARD_CAPABILITY.md` 3 and `docs/WRITING_A_PLUGIN.md` 4.
- History matches stay: `docs/AUDIT-*.md`, `docs/RESEARCH-*.md` (including `RESEARCH-opencode-plugin.md`, 32 matches), `docs/PLAN-1.2.0.md`, `docs/PLAN-1.3.0.md`, `docs/ENGINE_PLAN.md`, `docs/REFACTOR_PLAN.md` and `docs/superpowers/specs/2026-07-31-wizard-capability-framework-design.md`.

### Survey corrections

The earlier survey was checked line by line. These differ from it:

- Survey said `_ROLE_TABLE_BACKENDS` lies at `models.py ~147`. Confirmed at `:147`.
- Survey said `install_cleanup.py` guards lie at `~120-122`, `~184-186`, `~199-201`, `~267-269`, `~314-322` and `~350-352`. Read values are `:118-122`, `:182-186`, `:197-201`, `:265-269`, `:312-322` and `:348-352`. Each lookup is still guarded.
- Survey said `install_plan.py ~370-383`. The function starts at `:369`.
- Survey said `codex.py ~72-80`. The rule is at `:77-80` inside `_sandbox_mode` (`:62-82`).
- Survey and brief said `THIRD_PARTY_SKILLS.yaml` is under the repo. It is at the repo root. The grep of `agent_notes/` therefore never sees it.
- The brief listed `agents.yaml` `opencode:` blocks in 22 agents with `permission:` in 19. Confirmed. The brief did not mention the `codex:` exclude blocks on the same three agents (`:376-377`, `:389-390`, `:402-403`). They stay.
- The brief said there are no `opencode_exclude` or `copilot_exclude` keys. Confirmed.
- `CHANGELOG.md` already holds a `## [3.0.1]` section (`:7`), so the Unreleased section is empty.
- `docs/superpowers/` and `PRIVACY.md` were not part of the survey list. `docs/superpowers/` holds one history match. `PRIVACY.md` and `.claude-plugin/README.md` hold no match.

### Spec 019

- Spec 019 is not in this worktree. Its files were not read. Requirement 11 counts test files from this worktree, not from 019's branch.

## Functional Requirements

### Requirement 1 — Remove the two CLI descriptors and their fallbacks (owner decision 1)

- **1a. Descriptors.** `agent_notes/data/cli/opencode.yaml` and `agent_notes/data/cli/copilot.yaml` are deleted. The registry then lists `claude` and `codex` only (SC-001).
- **1b. Fallbacks and constants.** In `agent_notes/config.py`, the `opencode` and `copilot` entries of `_FALLBACKS` (`:120-121`) are deleted. The constants `OPENCODE_HOME`, `GITHUB_HOME`, `DIST_OPENCODE_DIR`, `DIST_GITHUB_DIR`, `GLOBAL_OPENCODE_MD` and `GLOBAL_COPILOT_MD` (`:150-157`) are deleted. The helpers at `:125-146` keep their claude and codex behaviour.
- **1c. Model tuple.** `agent_notes/commands/models.py:147` becomes `("claude", "codex")`.
- **1d. Help text.** `agent_notes/cli.py:32` becomes "(Claude + Codex, symlinks)" (lead, proposed 2026-12-15). `:372` becomes "claude / codex / both" (lead, proposed 2026-12-15).
- **1e. Domain comment.** `agent_notes/domain/agent.py:18-20` is reworded with `claude` and `codex` as example keys.

### Requirement 2 — Remove the dead OpenCode branch from the Codex sandbox rule (P2, lead)

- **2a. Rule.** In `_sandbox_mode` (`agent_notes/data/templates/frontmatter/codex.py:62-82`), the `opencode.permission.edit` branch at `:77-80` is deleted. The `claude.tools` rule (`:68-75`) is unchanged and becomes the only rule: `Write` or `Edit` in `claude.tools` gives `workspace-write`, otherwise `read-only`. No new key is added to `agents.yaml` or to `NON_BACKEND_KEYS`.
- **2b. Tests.** `tests/unit/templates/test_codex_frontmatter.py:25-41` (helper) drops the OpenCode permission argument. `:142-143` and `:259-264` (the OpenCode cases) are deleted. One test documents the rule that remains: `Write` or `Edit` in `claude.tools` gives `workspace-write`, and tools without either gives `read-only`.
- **2c. Byte-identical output.** Before any change, the dist output is captured. After the branch is deleted, and again after the `opencode:` blocks are deleted, `dist/codex/agents/*.toml` is byte-identical to that capture for every agent (SC-003).
- **2d. Order.** Requirement 2 is done before any OpenCode block is deleted (Requirement 9).

### Requirement 3 — A state file that names a removed CLI does not crash (P1, lead)

- **3a. Regenerate.** In `agent_notes/commands/regenerate.py`, each CLI that the registry does not know is skipped at `:113-126` and `:144`. It prints one stderr line (P1 wording). The exit status is unchanged for the other CLIs.
- **3b. Other commands.** Each reachable unguarded lookup in the Investigation list (`config.py:104` and `:171`, `set_role.py:77` to `:137`, `config_review.py:119` and `:230`, `_display.py:90` and `:124`, `wizard/execute.py:123`) is checked with a state file that names a removed CLI. Each one that raises is guarded by the same rule (lead, proposed 2026-12-15). Open items list the checks.
- **3c. Doctor.** `agent_notes/services/diagnostics/_checks.py:180-192` keep the stale report and the DELETE fix. Behaviour is unchanged.
- **3d. Verify install.** `agent_notes/commands/_install_helpers.py:52-57` keep the "no longer in registry" line.
- **3e. Test.** A new test writes a state file that names an unknown CLI (a fake name such as `gone-cli`, so the test does not depend on the removal) and runs `regenerate`. It asserts one stderr line, no traceback and the same exit status for the known CLIs.

### Requirement 4 — Templates and global files

- **4a. OpenCode template.** `agent_notes/data/templates/frontmatter/opencode.py` is deleted.
- **4b. Shared constant.** `agent_notes/data/templates/frontmatter/base.py:14-32` (`COLOR_TO_HEX`) is deleted. Its only user is the deleted template (Investigation, Templates). `STRIP_PREFIXES` and `strip_sections` (`:12`, `:35-55`) stay, because Codex uses them.
- **4c. Global files.** `agent_notes/data/global-opencode.md` and `agent_notes/data/global-copilot.md` are deleted.
- **4d. Codex template.** `agent_notes/data/templates/frontmatter/codex.py` keeps its behaviour (Requirement 2). Its docstrings are checked for OpenCode text. The `post_process` docstring is unchanged.

### Requirement 5 — Renderer

- **5a. Tool names.** `agent_notes/services/rendering.py:92-97` (`_TOOL_NAMES["opencode"]`) is deleted. `:86-90` (`claude`) stay. Other backends use the neutral names (`:106`). The comment at `:77-80` is reworded to name Claude Code and Codex only.
- **5b. Global writes.** `rendering.py:591-596` (`dist/opencode/AGENTS.md`) and `:598-603` (`dist/github/copilot-instructions.md`) are deleted. The imports at `:570-573` lose the four constants.
- **5c. Handled set.** `rendering.py:607-608` become `_handled = {"claude"}`. The generic loop at `:611-626` writes Codex's `AGENTS.md` as before.
- **5d. Comments.** `rendering.py:120`, `:135`, `:322-323`, `:493` and `:545` are reworded. The alias walk at `:318-338` stays. It is generic (Investigation, Renderer).
- **5e. Tests.** Tests that expect rendered OpenCode or Copilot output are updated (Requirement 11).

### Requirement 6 — Plugin, build, release and packaging metadata

- **6a. Plugin template and script.** `agent_notes/data/plugin/opencode-index.js.template` and `scripts/build-opencode-plugin.sh` are deleted.
- **6b. Committed plugin.** `.opencode-plugin/index.js` and `.opencode-plugin/package.json` are deleted in the same commit as 6a.
- **6c. Build script.** `scripts/build-plugins` runs the Claude plugin only. `both` and `opencode` are removed from `CLI` (`:4`), the help (`:8`) and the dispatch (`:16-21`). The `--cli` flag accepts `claude` only (lead, proposed 2026-12-15; see Open items).
- **6d. Release.** `scripts/release:207` is reworded to "(Claude)". `:216` drops `.opencode-plugin/` from the `git add` list.
- **6e. Packaging metadata.** `pyproject.toml:8` and `.claude-plugin/plugin.json:5` are reworded to name Claude Code and Codex (lead, proposed 2026-12-15). `pyproject.toml:14` and `.claude-plugin/plugin.json:14` and `:19` lose `opencode` and `github-copilot`. Adding `codex` as a keyword is a lead proposal (2026-12-15); the owner may prefer no new keyword.
- **6f. Ignore rule.** `.gitignore:35` (`.opencode/`) is deleted (lead, proposed 2026-12-15; see Open items).
- **6g. Workflows.** `.github/workflows/` needs no change (grep found no reference).

### Requirement 7 — Services and commands

- **7a. Validation.** `agent_notes/commands/validate.py:37` drops the two dist constants. `:83-108` (OpenCode agents block) is deleted. `:152` is reworded. The name check at `:153-154` stays for every skill. `:186-187` are removed from `required_global`.
- **7b. Doctor.** `agent_notes/commands/doctor.py:12` and `:14` drop the four removed constants.
- **7c. Install helpers.** `agent_notes/commands/_install_helpers.py:8` drops the two dist constants. `:36-39` are removed from `count_global`.
- **7d. Plan comments.** `agent_notes/services/install_plan.py:82-83` and `:183` are reworded. `:369-372` are reworded to name Codex and Claude (`_one_backup_per_target` stays).
- **7e. Messages.** `agent_notes/commands/install.py:131` and `agent_notes/commands/wizard/execute.py:342` read "Restart Claude Code / Codex to pick up changes." (lead, proposed 2026-12-15; see Open items.)
- **7f. Models.** `agent_notes/commands/models.py:147` (Requirement 1c).

### Requirement 8 — Cost report and pricing

- **8a. Backend.** `agent_notes/cost/_opencode_backend.py` is deleted.
- **8b. Report.** `agent_notes/cost/cost_report.py:7-9`, `:12-13`, `:31-34`, `:37-49`, `:73-78` and `:84-91` are reduced to the Claude path. The message at `:34` names Claude Code transcripts only. Codex has no cost backend in this tree, so this removes no Codex behaviour.
- **8c. Pricing rules.** `agent_notes/data/pricing.yaml` price rules stay. The dotted `4.x` pins (`:72-76`, `:83-86`) and the leading `*` (`:99`) match dotted and prefixed ids. Only the comments at `:70-71` and `:99` are reworded to drop `github-copilot` and `_opencode_backend` (lead, proposed 2026-12-15).
- **8d. Test.** `tests/unit/cost/test_opencode_backend_pricing.py` is deleted. Its `TestGithubCopilotAliasPricing` rule (`:234-256`) moves to `tests/unit/cost/test_pricing_fallback.py` as `TestDottedAliasPricing`. The parametrized cases keep the dotted pricing checks and use a neutral prefix in place of `github-copilot/` (lead, proposed 2026-12-15; see Open items).
- **8e. Seed test.** `tests/unit/cost/test_pricing_seed_divergence.py:18-19` (`ALIAS_PREFIX`), `:55` and `:65-67` change to the neutral prefix.

### Requirement 9 — Agent data (agents.yaml)

- **9a. Blocks.** All 22 `opencode:` blocks (lines listed in Investigation, Agent data) are deleted from `agent_notes/data/agents/agents.yaml`. The `codex:` exclude blocks (`:376-377`, `:389-390`, `:402-403`) and `codex_exclude`/`claude_exclude` keys stay.
- **9b. Dependency.** Deletion is done only after Requirement 2 is in place. After Requirement 2, the Codex sandbox rule reads only `claude.tools`, so no Codex output depends on the `opencode:` blocks.
- **9c. Rendered output.** The Codex rendered agent files are unchanged by 9a (SC-003). The Claude rendered agent files are unchanged by 9a, because the Claude path does not read the `opencode:` key (the only readers are `codex.py:77-80`, deleted by Requirement 2, and `opencode.py`, deleted by Requirement 4a; Investigation, Templates).

### Requirement 10 — Skills text

- **10a. Source text.** `agent_notes/data/skills/chrome-test/SKILL.md:30`, `chrome-test/MANUAL-FALLBACK.md:3`, `codebase-design/DESIGN-IT-TWICE.md:21`, `review/SKILL.md:49` and `security-audit/SKILL.md:31` are reworded to name Claude Code and Codex only. The meaning of each rule stays. The review skill's rule at `:49` keeps "stop and tell the user" for a CLI without the Workflow tool.
- **10b. Mirrors.** `.claude-plugin/skills/` copies (`chrome-test`, `codebase-design`, `review`) are regenerated by the build. They are not hand-edited. Whether the build creates `.claude-plugin/skills/security-audit/` is [TO VERIFY] (Open items).
- **10c. Provenance.** `THIRD_PARTY_SKILLS.yaml:126` and `:283` stay (provenance, outside `agent_notes/`).

### Requirement 11 — Tests (49 files)

- **11a. Delete (3).** `tests/unit/cost/test_opencode_backend_pricing.py` (its rule moves per Requirement 8d), `tests/unit/cost/test_opencode_backend_connection.py` and `tests/unit/templates/test_opencode_frontmatter.py`.
- **11b. Update (46).** Each file changes only the OpenCode or Copilot cases, the fixtures and the assertions on removed output. Files and changes:
  - `tests/conftest.py` (`:72`, `:84`): drop `OPENCODE_HOME` and `GITHUB_HOME` from the scratch home setup.
  - `tests/unit/test_conftest_guard.py:15`: drop the two names from the guarded list.
  - `tests/functional/commands/cleanup_world.py:29-30`: drop the two `DIST_*` patches.
  - `tests/functional/commands/test_build_prunes_dist.py:21`: the stale-file fixture uses `claude`, not `opencode`.
  - `tests/functional/commands/test_config_command.py:120-143`: the `opencode` CLI case uses `codex`.
  - `tests/functional/commands/test_install_flags_idempotent.py:24` and `:80`: the shared project `AGENTS.md` test uses codex and a second CLI that stays (lead, proposed 2026-12-15; see Open items).
  - `tests/functional/commands/test_install_fresh_render.py:101-129`: the OpenCode render checks move to `codex`.
  - `tests/functional/commands/test_list_command.py:16`: the expected CLI names are `claude` and `codex`.
  - `tests/functional/commands/test_validate_command.py:30-35`: drop the OpenCode fake dist.
  - `tests/functional/commands/test_validate_path_filter.py:21-35`: drop the `opencode` and `github` fake dists.
  - `tests/functional/commands/test_validate_skill_rules.py:56`: drop the OpenCode patch.
  - `tests/integration/build_output/test_build_output.py:37-42`: delete the two OpenCode tests.
  - `tests/integration/plugin_builders/test_plugin_builders.py:8-64`: delete the OpenCode builder tests and the OpenCode line of the `--cli` check at `:23`.
  - `tests/unit/commands/test_config_role_model_index.py:101-221`: the OpenCode cases use `codex`.
  - `tests/unit/commands/test_config_wizard_non_fatal.py:9`: default CLI tuple is `("claude", "codex")`.
  - `tests/unit/commands/test_count_agents.py:62-67`: delete the Copilot case.
  - `tests/unit/commands/test_install_state_fail_closed.py:50-51`: drop the two `DIST_*` patches.
  - `tests/unit/commands/test_models_command.py:311` and `:339`: the backend tuple is `("claude", "codex")`.
  - `tests/unit/commands/test_regenerate_fresh_package.py:39-40`, `:118`, `:123-135`: drop the two patches, the path check and the loop over removed names.
  - `tests/unit/commands/test_review_role_models.py:57`: the count is `claude 3 + codex 4`.
  - `tests/unit/commands/test_wizard_role_ordering.py:70`: the fake CLI key is `codex`.
  - `tests/unit/cost/test_cost_report_scoping.py:378-403`: drop the `OPENCODE` environment cases.
  - `tests/unit/cost/test_pricing_fallback.py:51`: the case moves here per Requirement 8d.
  - `tests/unit/cost/test_pricing_seed_divergence.py:18-19`, `:55`, `:65-67`: neutral prefix (Requirement 8e).
  - `tests/unit/memory/test_brain_install.py:181`: the parametrized CLI list drops `opencode`.
  - `tests/unit/memory/test_two_memory_options.py:18`, `:30`, `:39`: drop the OpenCode dist and the OpenCode lead file.
  - `tests/unit/registries/test_live_catalog_invariants.py:56`: the backend list is `["claude", "codex"]`.
  - `tests/unit/registries/test_provider_registry.py:43-47`: the provider list no longer names `github-copilot` (lead, proposed 2026-12-15; see Open items).
  - `tests/unit/registries/test_registries.py:67`: the comment is reworded and the test asserts the registry names `claude` and `codex` only.
  - `tests/unit/scripts/test_review_eval.py:708-709`: [TO VERIFY] whether this asserts on a removed file (Open items).
  - `tests/unit/services/test_agent_rules_and_discoveries.py:58-62`: the OpenCode case is removed; the codex case stays.
  - `tests/unit/services/test_browser_tester_agent.py:25-28` and `:71-77`: the exclusion checks use `codex` only.
  - `tests/unit/services/test_build_functions.py:109-113`: the CLI set is `{"claude", "codex"}`.
  - `tests/unit/services/test_deletion_safety.py:458-465`: the profile case uses `codex` and a second kept CLI (lead; see Open items).
  - `tests/unit/services/test_generate_agent_files_pins.py:137-143`: the pin test uses `codex`.
  - `tests/unit/services/test_install_cleanup_stale.py:425`: the stale state uses a fake name.
  - `tests/unit/services/test_install_manifest_placement.py:33-34`, `:147-149`: drop the two patches; the install uses `codex`.
  - `tests/unit/services/test_lead_tool_names.py:24-41`, `:55`: the OpenCode lead-text tests are deleted; the list of backends is `["claude", "codex", "unknown"]`.
  - `tests/unit/services/test_model_resolver_characterization.py:635`, `:653`, `:673`: the OpenCode defaults are removed.
  - `tests/unit/services/test_rendering_includes.py:60-76`, `:108-124`: the OpenCode and Copilot globals are removed from the fixtures.
  - `tests/unit/services/test_resolve_effort.py:159-354`: the routing cases use a neutral provider name in place of `github-copilot`, and the `OpenCode` backend name becomes `codex` (lead, proposed 2026-12-15; see Open items).
  - `tests/unit/services/test_user_config_cost_report.py:241-242`: drop the `OPENCODE` environment variables.
  - `tests/unit/synthetic_catalog.py:7`: the comment names claude and codex.
  - `tests/unit/templates/test_codex_frontmatter.py`: the OpenCode permission argument and the two OpenCode cases are removed; one test documents the remaining `claude.tools` rule (Requirement 2b).
  - `tests/eval/review/cases/sqlite-not-closed/case.yaml` and `expected.yaml`: kept (see Open items).
- **11c. New tests.** Requirement 3e (stale state) is new. Requirement 2b adds one test for the remaining Codex sandbox rule. A new test in `tests/unit/registries/` asserts that the registry lists `claude` and `codex` only (SC-001).

### Requirement 12 — Current docs

- **12a. README.md.** Lines `:3`, `:20`, `:24`, `:113`, `:288`, `:305`, `:358`, `:446`, `:447` and `:547` are reworded to Claude Code and Codex. The Plugin section (`:110-120`) drops the OpenCode copy step at `:113`. The upgrade section is in Requirement 14.
- **12b. docs/CLI_CAPABILITIES.md.** `## OpenCode` (`:974` to the end of that section) is deleted. The cross-CLI matrix (`:1686`) drops the OpenCode and Copilot columns. The GitHub Copilot provider rows (`:903`, `:927-928`) are deleted.
- **12c. Other current docs.** `docs/ARCHITECTURE.md`, `docs/ADD_CLI.md`, `docs/ADD_MODEL.md`, `docs/ADD_ROLE.md`, `docs/ADD_WIZARD_CAPABILITY.md` and `docs/WRITING_A_PLUGIN.md` are reworded. Each occurrence is listed in T10 by line before the edit.
- **12d. Not touched.** The history files in Requirement 13 are not changed.

### Requirement 13 — History stays (P3, lead)

- **13a.** `docs/AUDIT-*.md`, `docs/RESEARCH-*.md`, `docs/PLAN-*.md`, `docs/ENGINE_PLAN.md`, `docs/REFACTOR_PLAN.md`, `docs/superpowers/` and older `specs/` stay unchanged.
- **13b.** `docs/RESEARCH-opencode-plugin.md` is kept unless the owner decides otherwise (Open items).

### Requirement 14 — Upgrade documentation and changelog (owner decision 2)

- **14a. Upgrade section.** `README.md:55-67` gets a new subsection, placed before "Update in place". It states the order for anyone who installed for OpenCode or Copilot:
  1. Run `agent-notes uninstall` with the OLD version (3.0.1, or the version that still lists both CLIs).
  2. Run `pipx upgrade agent-notes` (or `pip install --upgrade agent-notes`).
  3. Run `agent-notes install`.
- **14b. What is left on disk.** The subsection names the paths that stay if step 1 is skipped, so the user can delete them by hand:
  - `~/.config/opencode/` (`opencode.yaml:3`);
  - the project `.opencode/` folder (`opencode.yaml:4`);
  - `~/.github/copilot-instructions.md` (`copilot.yaml:3` and `:6`). `~/.github/` holds only this file for agent-notes;
  - the project `.github/copilot-instructions.md` (`copilot.yaml:4` and `:6`);
  - a plugin copy made by hand from `README.md:113`.
- **14c. Changelog.** `CHANGELOG.md` gets an entry under `## [Unreleased]` (`:5`). It names the removal, the upgrade order and the leftover paths. Past entries are not changed (SC-006).
- **14d. Breaking change.** The entry is marked as breaking. The release number is Open item P4.

## Success Criteria

- **SC-001 Two CLIs (decision 1).** `agent_notes/registries/cli_registry.py` `load_registry()` lists exactly `claude` and `codex`. A test in `tests/unit/registries/` asserts it. `agent-notes list` shows the same two.
- **SC-002 No references left.** `grep -ri -E 'opencode|copilot' agent_notes/ scripts/ .github/ .claude-plugin/ pyproject.toml .gitignore README.md docs/ARCHITECTURE.md docs/ADD_CLI.md docs/ADD_MODEL.md docs/ADD_ROLE.md docs/ADD_WIZARD_CAPABILITY.md docs/WRITING_A_PLUGIN.md CHANGELOG.md` returns nothing except the new Unreleased entry and past entries in `CHANGELOG.md`. The grep of `tests/` returns only the eval allow-list (`tests/eval/review/cases/sqlite-not-closed/`). `docs/CLI_CAPABILITIES.md` returns nothing. History files in Requirement 13 are out of the grep.
- **SC-003 Codex output unchanged (P2).** `dist/codex/agents/*.toml` is byte-identical before and after T01 and after T04 (Requirement 2c).
- **SC-004 Stale state does not crash (P1).** `agent-notes regenerate` with a state file that names `opencode` (on the final tree) and with a fake unknown CLI name (on T02) exits without a traceback. The stderr line names the CLI and points to `agent-notes doctor`. The exit status matches the run without that CLI (Requirement 3e).
- **SC-005 Gates.** `uv run pytest tests/ -v` passes. `uv run python -m agent_notes build` passes. `uv run python -m agent_notes validate` passes.
- **SC-006 Release scripts.** `scripts/build-plugins` and `scripts/release` contain no reference to the OpenCode plugin. `scripts/build-plugins --help` lists the claude option only. `git ls-files .opencode-plugin` lists nothing.
- **SC-007 Upgrade docs.** `README.md` upgrade section lists the three steps in Requirement 14a and the five leftover paths in Requirement 14b. `CHANGELOG.md` `## [Unreleased]` names the removal.
- **SC-008 History unchanged.** `git diff develop -- specs/ docs/AUDIT-* docs/RESEARCH-* docs/PLAN-* docs/ENGINE_PLAN.md docs/REFACTOR_PLAN.md docs/superpowers/` is empty, except for new files under `specs/020-remove-opencode-copilot/`.
- **SC-009 Sandbox install.** With a fake `HOME`, `agent-notes install` (claude and codex) creates no `~/.config/opencode`, no `~/.github/copilot-instructions.md`, no `.opencode/` and no `.github/copilot-instructions.md` in the project.

## Verification

- `uv run pytest tests/ -v` passes.
- `uv run python -m agent_notes build` passes.
- `uv run python -m agent_notes validate` passes.
- Codex byte-identity (SC-003), run before T01 and after T04. The capture goes to a scratch directory outside the repository:
  ```bash
  uv run python -m agent_notes build
  mkdir -p "$SCRATCH/codex-before" && cp -R dist/codex/agents "$SCRATCH/codex-before/"
  # ... after the change ...
  uv run python -m agent_notes build
  diff -r "$SCRATCH/codex-before/agents" dist/codex/agents
  ```
- Stale state (SC-004), with a state file that names `opencode`, in a fake config home:
  ```bash
  SCRATCH_HOME="$(mktemp -d)"
  mkdir -p "$SCRATCH_HOME/config/agent-notes"
  # write a state.json that lists "opencode" under clis (hand-written, valid otherwise)
  XDG_CONFIG_HOME="$SCRATCH_HOME/config" HOME="$SCRATCH_HOME" uv run python -m agent_notes regenerate; echo "exit=$?"
  ```
- Sandbox install (SC-009), with a fake `HOME`:
  ```bash
  SCRATCH_HOME="$(mktemp -d)"
  HOME="$SCRATCH_HOME" XDG_CONFIG_HOME="$SCRATCH_HOME/config" uv run python -m agent_notes install --yes
  test ! -e "$SCRATCH_HOME/.config/opencode" && test ! -e "$SCRATCH_HOME/.github/copilot-instructions.md" && echo OK
  ```
- Greps (SC-002) as listed in the success criteria.
- Sandbox check for the upgrade order is manual: install with the OLD version (3.0.1) under a fake `HOME`, run `agent-notes uninstall` with the old version, then `pipx upgrade` and `agent-notes install` with the new one. Recorded in T12.

## Risks

- **Users who skip the uninstall keep stale files.** `~/.config/opencode/`, `~/.github/copilot-instructions.md` and the project folders stay. Mitigation: the upgrade section names them (Requirement 14b). No cleanup code (decision 2).
- **`agent-notes doctor --fix` deletes stale files.** `_checks.py:191` (DELETE) is existing behaviour and is kept (P1). A user who runs `doctor --fix` with the new version and a stale state file removes the files listed in state. Mitigation: the upgrade text names the order; Open items ask whether to say so.
- **Codex sandbox regression.** A wrong edit to the rule or a missed test changes `dist/codex/agents/*.toml`. Mitigation: byte-identity capture (Requirement 2c, SC-003).
- **Later agents that edit without Write or Edit.** An agent added later that may edit files but lists no `Write` or `Edit` in its Claude tools renders read-only for Codex. Mitigation: the remaining test (Requirement 2b) pins the rule, and the coupling of the Codex sandbox to `claude.tools` is pre-existing and out of scope here (Open items 16).
- **Missed test file.** 49 files match. A missed file fails the suite or hides a removed branch. Mitigation: every file is listed in Requirement 11 and in T09's sweep.
- **Missed reference in a skill mirror.** `.claude-plugin/skills/` is generated. A hand edit is lost on the next build. Mitigation: edit the source only (Requirement 10b).
- **Release script.** `scripts/release` adds `.opencode-plugin/` to a commit. A missed line makes the release commit fail or add stale files. Mitigation: Requirement 6d and SC-006.
- **Stale state in other commands.** Unguarded lookups in Investigation may crash on a state file that names a removed CLI. Mitigation: Requirement 3b and T02.
- **Eval fixture path.** The eval case names `agent_notes/scripts/_opencode_backend.py`, which is not in the tree. The fixture is kept. A future eval run may report it differently.

## Out of Scope

- **Migrations and `agent-notes upgrade`.** A later spec. Inline cleanup rules are candidates to move there (owner decision 3). No migration framework is added here.
- **Codex feature parity.** Spec 021. This spec changes no Codex feature.
- **Deleting anything on users' machines.** This spec deletes source files in the repository only. No code path removes files on a user's machine (owner decision 2).
- **Count and validation of Codex global files.** `_install_helpers.py:36-39` and `validate.py:186-187` never counted or required the Codex `AGENTS.md`. Not changed here (see Open items).
- **Spec 019.** Built first, not changed here.

## Open items

Each item is [TO VERIFY] or an owner or lead decision. Each one names the ticket it blocks.

1. **P3 question. Delete or keep `docs/RESEARCH-opencode-plugin.md`.** Recommendation: keep (history, as spec 018 Requirement 11b). Blocks T10.
2. **P4. Release number.** Owner decides at release time. Breaking change. Blocks T11 (the changelog header) and the release itself; not a ticket of this spec.
3. **Reachability of unguarded lookups (Requirement 3b).** Each listed site was read, but none was run with a stale state file. [TO VERIFY] in T02. Blocks T02's done-when check.
4. **Restart message wording (Requirement 7e).** Lead proposal "Restart Claude Code / Codex". Owner may prefer other words. Blocks T05.
5. **`--cli` in `scripts/build-plugins` (Requirement 6c).** Lead proposal keeps the flag with `claude` only. The owner may prefer removing the flag. Blocks T07.
6. **`.opencode/` in `.gitignore` (Requirement 6f).** Lead proposal removes the line. Blocks T07.
7. **Neutral provider name in tests (Requirement 11b, `test_resolve_effort.py`, `test_provider_registry.py`, Requirement 8e).** Lead proposal: a neutral name in place of `github-copilot`. The code path is the generic alias walk (`rendering.py:318-338`). Blocks T09.
8. **Shared project `AGENTS.md` test (Requirement 11b, `test_install_flags_idempotent.py`, `test_deletion_safety.py`).** The tests use codex with a second CLI that stays. Only claude and codex remain, so the shared-file case needs a rewrite. Lead proposal. Blocks T09.
9. **`.claude-plugin/skills/security-audit/` mirror.** The directory is absent in this worktree. [TO VERIFY] whether `scripts/build-claude-plugin.sh` creates it. Blocks T08.
10. **Eval fixture (`tests/eval/review/cases/sqlite-not-closed/`).** Kept per the brief. It names a path that is not in the tree (`agent_notes/scripts/_opencode_backend.py`). [TO VERIFY] that the eval runner does not read the path as a removed-code assertion. Blocks T09.
11. **`tests/unit/scripts/test_review_eval.py:708-709`.** [TO VERIFY] whether the test copies `_opencode_backend.py` from a fixture or from the tree. If from the tree, it fails after Requirement 8a. Blocks T09.
12. **Upgrade command flags.** `agent-notes uninstall` is named in the brief. Its flags for local (project) installs were not read. [TO VERIFY] before the README text is final. Blocks T11.
13. **`doctor --fix` wording (Risks).** Whether the upgrade text says `doctor --fix` removes stale files. Owner decision. Blocks T11.
14. **Codex global file in counts and validation (Out of Scope).** Owner decision whether the Codex `AGENTS.md` should be counted and required. Not in this spec. Blocks nothing here.
15. **Spec 019 files.** Not read. Requirement 11 counts from this worktree. Re-check the file list when 019 lands. Blocks T01.
16. **Note for spec 021: Codex sandbox coupled to `claude.tools`.** `_sandbox_mode` (`codex.py:68-75`) decides `workspace-write` from the Claude tools list. This coupling is pre-existing and is not changed here. Spec 021 may want a Codex-native rule. Blocks nothing in spec 020.
