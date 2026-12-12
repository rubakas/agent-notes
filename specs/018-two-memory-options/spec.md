# 018 — Two Memory Options and CI Fixes (release 3.0.1)

**Branch**: `develop`
**Created**: 2026-12-12
**Status**: Approved by the owner 2026-12-12. Decision D1 resolved by the docs check, 2026-12-12. Open items 1 to 5 resolved 2026-12-12 (lead); open item 6 open.
**Input**: The owner's brief, 2026-12-12. Release 3.0.1 follows 3.0.0 (`agent_notes/VERSION` reads `3.0.0`).

## Problem

- agent-notes offers three memory backends: `local` (shown as built-in), `obsidian` and `brain`. The owner wants two: built-in (default) and Brain.
- On the install review screen, moving the Memory row off Brain and back resets a custom brain folder to `~/Obsidian/agent-notes-brain`. Proven on installed 3.0.0: Brain with a custom folder, then built-in, then Brain gives the default path. This silently moved the owner's brain on 2026-12-12.
- Session digests record background-task notices (`<task-notification>`) as user prompts.
- The "Update model catalog" workflow failed on the 3.0.0 merge to `develop` with two test failures. The CI workflow (`validate.yml`) passed on the same commit.

## Owner decisions

Accepted by the owner on 2026-12-12 as the recommended defaults.

1. **Two options only.** The Memory choice is Built-in (default) or Brain. The label is `Brain`, without "(preview)". No other choice exists.
2. **D1. Brain turns Claude Code's auto memory off.** When Brain is chosen, agent-notes writes `"autoMemoryEnabled": false` into the same `settings.json` where it installs the brain hooks. Agents keep `memory: user` unchanged. With auto memory off that key has no effect, and on built-in it is Claude Code's own agent memory. Switching from Brain to built-in, or uninstalling while Brain is on, removes the key. Status: resolved 2026-12-12 by the docs check (Requirement 8).
3. **D2. The `agent-notes memory` command group is removed.** The brain keeps `agent-notes brain`.
4. **D3. Draft PR #53 is not part of 3.0.1.** PR #53 adds `gpt-6.3-astra` to the catalog. Its CI run waits for maintainer approval.
5. **D4. Release number 3.0.1 is the owner's choice.** Removing Obsidian and `agent-notes memory` breaks their users. Their notes stay on disk.

## Investigation

Checked 2026-12-12 on `develop` at `a01765f`. Line numbers in this section were read on this date, except those marked (survey). Requirements 6, 7 and 10 cite the owner's survey line numbers, which were not all re-read. T02 and T03 re-check each one before editing.

### Install review and folder reset

- `agent_notes/commands/wizard/review.py:209` lists three options: built-in (`local`), Obsidian and Brain (preview).
- `review.py:233-244` (`set_backend`): when the value changes, the brain folder is set to the default (`review.py:239-241`). The Obsidian branch does the same (`:236-238`). Built-in clears the path (`:243-244`).
- `review.py:246-252` builds the row text. `review.py:218` builds the Brain label with the default folder when no path is stored.

### Digest

- `agent_notes/brain/digest.py:25` (`_INJECTED_PREFIXES`) lists four prefixes: `<command-`, `<local-command`, `<system-reminder` and `<user-prompt-submit-hook`. `<task-notification` is not listed.
- `digest.py:72-74` (`_is_prompt`) returns false when the text starts with a listed prefix. Any other non-empty text counts as a prompt.

### CI

- `.github/workflows/update-models.yml` runs on `ubuntu-latest`. Its steps are checkout, `setup-uv`, `uv sync`, refresh and freeze, the catalog diff, the test run, the PR step and a final failure step. It has no Node setup and no zsh install.
- The test step in `update-models.yml` has `continue-on-error: true`. The final step exits 1 when the test step failed (`update-models.yml:53-56`, `:117-119`).
- `.github/workflows/validate.yml:22-27` sets up Node 24 with `actions/setup-node@v6` and installs zsh when it is missing.
- `agent_notes/data/skills/review/scripts/pr/run-checks.sh:1` starts with `#!/bin/zsh`. On a runner without zsh, the subtests in `tests/node/review/scripts.test.mjs` (lines 114, 130, 144, 157; survey) get exit status `null`.
- `tests/unit/commands/test_models_command.py:341` asserts the codex orchestrator pick `gpt-6.2-astra`. The catalog refresh in `update-models.yml` runs before the tests, so a changed pick breaks this line. PR #53 changes the pick.

### Backends, paths and hooks

- `agent_notes/domain/state.py:9-12` (`MemoryConfig`): `backend` defaults to `local`, `path` and `strategy` (`single-brain` or `per-project`, Obsidian only).
- `agent_notes/services/state_store.py:205` writes the memory block. `:256` reads it with `data.get("memory", {})`.
- `agent_notes/config.py:38-39` defines `MEMORY_DIR` and `BACKUP_DIR`. `config.py:49` gives the brain default folder, built from `DEFAULT_VAULT_DIR` and `DEFAULT_BRAIN_NAME`. `config.py:52-66` (`memory_dir_for_backend`) holds the Obsidian branch.
- `agent_notes/constants.py:7` defines `DEFAULT_BRAIN_NAME`. `:10` starts the `Obsidian` class. `:29-30` hold the two memory hook command strings. `:40-43` (`fail_open`) appends `|| true` to a command.
- `agent_notes/memory/install.py:38-41` installs the SessionStart and PreCompact memory-bridge hooks for Obsidian. `:116` adds the allow entry `Bash(agent-notes hook memory-bridge)`. The docstring at `:99` says it is for Obsidian only.
- `agent_notes/memory/commands/_common.py:9` and `agent_notes/memory/memory_backend.py:68` define `_REMOVED_BACKENDS = {"wiki"}`.
- `agent_notes/cli.py:306` adds the `memory` subparser. `cli.py:447` dispatches it. `cli.py:316-318` adds the `brain` subparser. `cli.py:348` lists the hook subactions, including the two memory-bridge names.
- `agent_notes/commands/memory/__init__.py` re-exports `agent_notes.memory.commands`. The code lives in `agent_notes/memory/commands/`.
- `agent_notes/data/agents/agents.yaml` sets `memory: user` in seven entries (lines 26, 100, 115, 209, 227, 342, 357). `agent_notes/data/templates/frontmatter/claude.py:35-36` writes the `memory:` key into the frontmatter.
- The placeholder `{{MEMORY_READING_GUIDE}}` appears in 18 agent files under `agent_notes/data/agents/`. The placeholder `{{MEMORY_INSTRUCTIONS}}` appears in `agent_notes/data/agents/lead.md:20` and `agent_notes/data/global-claude.md:26`.
- `agent_notes/services/rendering.py:460-462` skips the `discoveries` include unless the backend is Obsidian. `agent_notes/data/agents/shared/discoveries.md` has no Obsidian text.
- `agent_notes/data/agents/shared/guardrails.md:9` (anti-pattern 7) and `:18-19` (Done Gate items 3 and 4) apply only to Obsidian. The owner's list did not name line 9. It is added here.
- Three skills set `requires_memory: obsidian`: `agent_notes/data/skills/obsidian-memory/SKILL.md:5`, `ingest/SKILL.md:6` and `migrate-memory/SKILL.md:6`. The key is carried by `agent_notes/domain/skill.py:16`, parsed in `agent_notes/registries/skill_registry.py`, allowed by `agent_notes/services/skill_validation.py:34`, and filtered by `agent_notes/memory/install.py:178` (`filter_skills_by_backend`). `services/installer.py:58` imports it as `_filter_skills_by_backend`, and `:274` calls it.
- `agent_notes/commands/doctor.py:55` lists the valid memory backends. `:64-80` checks `requires_memory` tokens. `:150-157` checks the SessionStart memory-bridge hook (`:152`).

### Brain (already shipped as preview)

- The brain package is `agent_notes/brain/`. Its tests are under `tests/unit/brain/` and `tests/functional/brain/`. Its behaviour is specified in spec 015. This spec does not change it, except as Requirements 3 and 8 state.

### Tests

- A grep of `tests/` for `obsidian`, `Obsidian`, `MEMORY_OPTIONS`, `memory_router`, `local_backend`, `requires_memory`, `memory_backend`, `memory_dir_for_backend`, `memory add`, `memory_init` and the memory package paths matched 56 files on 2026-12-12. The owner's survey counted about 45. Some matched files also test brain behaviour that stays. Each file is marked delete or update in `tasks.md` (T02 and T03).

### Docs and changelog

- `docs/CLI_CAPABILITIES.md:787-788` lists `autoMemoryEnabled` (boolean, default `true`) and `autoMemoryDirectory`. No code under `agent_notes/` reads either key. The Claude Code docs are the source for D1. Their wording is in Requirement 8.
- `CHANGELOG.md` has an `## [Unreleased]` section (line 5). Tag `v3.0.0` has the same section, so its entries shipped in 3.0.0 (lead, 2026-12-12). Entries at lines 25 and 31 describe the `agent-notes memory` commands on the brain backend and the brain preview. See Open items.

## Functional Requirements

### Requirement 1 — Two options (owner decision 1)

- **1a. Choices.** The install review Memory row, `agent-notes config memory` and `agent-notes config show` offer exactly two values: Built-in (default) and Brain. The Obsidian choice and the separate `local` choice are removed.
- **1b. Built-in adds nothing for memory.** No memory folder, no memory hooks, no memory allow entries and no memory instructions text. Claude Code's own memory works as shipped.
- **1c. Brain is unchanged** except as stated in Requirements 3 and 8. The brain folder prompt, hooks, allow entries and instructions stay as spec 015 built them, with the label `Brain`.

### Requirement 2 — Stored values, migration and legacy cleanup (owner acceptance 2)

- **2a. Stored value.** The built-in value is `builtin`. The state file stores `builtin` for built-in.
- **2b. Old values load as built-in.** A stored `brain` or `builtin` keeps its path: a stored `builtin` path is a remembered brain folder, because only 3.0.1 writes `builtin`. Every other value (`local`, `obsidian`, `none`, `wiki`, an empty value or an unknown value) loads as `builtin` with an empty path. Loading does not fail. The next save stores `builtin`. Reason (lead, review round 1, 2026-12-12): otherwise an old Obsidian or local folder was offered and used as the brain folder (review finding, reproduced by the reviewer).
- **2c. Legacy cleanup on the next install or regenerate.** The install or regenerate removes:
  - the SessionStart hook `agent-notes hook memory-bridge`;
  - the PreCompact hook `agent-notes hook precompact-memory-bridge`;
  - the allow entries `Bash(agent-notes memory *)` and `Bash(agent-notes hook memory-bridge)`;
  - the Read, Write and Edit path entries for the old default Obsidian root `~/Obsidian/agent-notes/projects/<one folder>/**` (the root itself and each one-level folder under it). Entries for a custom vault stay, because the old path is no longer kept in state (lead, review round 1, 2026-12-12).
  - the brain folder entries, matched exactly as `<root>/**`, for the default brain folder and the stored brain folder. A root that is `/`, the home folder or a parent of the home folder is never used (lead, review round 1, 2026-12-12).
- **2d. Old hook entries before the next install.** Until the next install, an old hook entry runs a hook name that no longer exists. `agent-notes hook <unknown>` prints `agent-notes hook: unknown hook` to stderr (`agent_notes/commands/hook/__init__.py:60-61`). The memory hook entries are also written through `Hooks.fail_open`, which appends `|| true` (`constants.py:40-43`, `memory/install.py:38-41`; commit `421720f`). A stale entry therefore cannot block a session. The hook names `memory-bridge` and `precompact-memory-bridge` are removed with the Obsidian backend.
- **2e. Legacy strings.** The cleanup needs the old command strings. They stay as named legacy strings used only by the cleanup code. No other code uses them.
- **2f. Notes on disk are never touched.** No code path deletes or moves an Obsidian, `local` or memory folder.
- **2g. The `strategy` field** has no reader after this change. It is removed from `MemoryConfig`. An old stored `strategy` key is ignored on read.

### Requirement 3 — The brain folder is kept (owner acceptance 3)

- **3a.** Moving the Memory row off Brain and back keeps a custom brain folder. The default folder applies only when no folder is stored.
- **3b.** Every path that sets the memory backend follows the same rule. That includes the install review, `agent-notes config memory`, the config menu and the config review.

### Requirement 4 — Digests skip task notifications (owner acceptance 4)

- **4a.** A message whose text starts with `<task-notification` is not a prompt. `agent_notes/brain/digest.py:25` gets the prefix.
- **4b.** A test covers a transcript where a user message starts with `<task-notification`. The test asserts that the message does not appear as a prompt in the digest.

### Requirement 5 — CI (owner acceptance 5)

- **5a. Catalog workflow.** `.github/workflows/update-models.yml` gets the same Node 24 setup step and the same zsh install step as `validate.yml:22-27`.
- **5b. Decoupled models test.** The assertion at `tests/unit/commands/test_models_command.py:341` does not depend on which codex model the committed `seed.json` picks. It passes with the current seed and with PR #53's seed.
- **5c. Both workflows pass** on the branch and after the merge to `develop`.
- **5d. PR #53 is not merged** (D3). Its seed is swapped in only for the local check in Requirement 6.

### Requirement 6 — Remove the Obsidian backend (owner list, checked)

- **6a. Backend file.** `agent_notes/memory/obsidian_backend.py` is deleted. The `ObsidianBackend` class in `agent_notes/memory/memory_backend.py:35` is deleted.
- **6b. Install.** The Obsidian branches in `agent_notes/memory/install.py` are removed: the hook installs (`:37-41`), the allow entries (`:115-116`, `:121-128`, `:131-155`).
- **6c. Instructions.** The Obsidian branches in `agent_notes/memory/instructions.py` are removed (`:50`, `:65-75`, `:132-163`).
- **6d. Config and menu.** The Obsidian branches in `agent_notes/config.py:52-66` and in `agent_notes/commands/config.py:397-460` are removed. That range holds the menu and the strategy and vault prompts.
- **6e. Wizard.** In `agent_notes/commands/wizard/review.py`, `MEMORY_OPTIONS`, `memory_label`, `_default_vault` and `edit_obsidian` are removed or reduced to the two options. In `agent_notes/commands/wizard/__init__.py`, `_validate_vault_path` (`:51`), `_detect_obsidian_vaults` (`:61`) and the `__all__` entries are removed.
- **6f. Hooks and doctor.** The memory-bridge entries in `agent_notes/commands/hook/_memory.py` and `agent_notes/commands/hook/__init__.py:131-166` are removed. The `Obsidian` check in `agent_notes/commands/doctor.py:150-157` is removed.
- **6g. Constants.** The `Obsidian` class (`constants.py:10-16`) is removed. `Hooks.MEMORY_BRIDGE` and `Hooks.PRECOMPACT_MEMORY_BRIDGE` (`:29-30`) stay only as the legacy strings in Requirement 2e. `DEFAULT_VAULT_DIR` stays, because the brain default folder uses it.
- **6h. Plugin.** `agent_notes/data/plugin/opencode-index.js.template` (`:12-16`) and `scripts/build-opencode-plugin.sh` (`:22-36`) lose their Obsidian parts.
- **6i. Services.** `agent_notes/services/rendering.py:459-462` (the discoveries include, see Requirement 9) and `:620-623` lose their Obsidian parts.

### Requirement 7 — Remove the local backend, the router and the `agent-notes memory` commands (owner decision 2)

- **7a. Local backend and router.** `agent_notes/memory/local_backend.py`, `memory_router.py` and `memory_backend.py` are deleted. The registry in `memory_backend.py` (`:62-100`) is removed with them.
- **7b. Command group.** The `memory` subcommand (`cli.py:306-314`, dispatch at `:447`) is removed. `agent_notes/commands/memory/` and `agent_notes/memory/commands/` are deleted.
- **7c. Constants.** `MEMORY_DIR` and `BACKUP_DIR` (`config.py:38-39`) are removed.
- **7d. Init calls.** The memory init calls are removed from `agent_notes/commands/wizard/execute.py:331-340`, `agent_notes/commands/config.py:241` and `agent_notes/commands/config_review.py:320-339`. Brain's init step (`execute.py:330-339`, spec 015 Requirement 10g) stays.
- **7e. The brain keeps `agent-notes brain`** (D2). No change to its commands.
- **7f. Unknown command.** After removal, `agent-notes memory` gets argparse's invalid-choice error and exits 2 (lead, 2026-12-12). No hook calls it.

### Requirement 8 — Brain turns auto memory off (D1, resolved 2026-12-12)

- **8a. Docs.** The Claude Code docs say:
  - Settings reference (https://code.claude.com/docs/en/settings-reference#automemoryenabled): "Turn auto memory on or off. When `false`, Claude doesn't read from or write to the auto memory directory." The key is a boolean, default `true`. "`CLAUDE_CODE_DISABLE_AUTO_MEMORY` takes precedence over this key for one session, in either direction."
  - Subagents (https://code.claude.com/docs/en/sub-agents#enable-persistent-memory): "Subagent memory is part of auto memory: if you turn auto memory off, with the `autoMemoryEnabled` setting or `CLAUDE_CODE_DISABLE_AUTO_MEMORY`, the `memory` field has no effect."
- **8b. Setting on.** When Brain is chosen, agent-notes writes `"autoMemoryEnabled": false` into the same `settings.json` where it installs the brain hooks.
- **8c. Agents unchanged.** Agents keep `memory: user`. With auto memory off it has no effect. On built-in it is Claude Code's own agent memory. No change to `agent_notes/data/agents/agents.yaml` or `agent_notes/data/templates/frontmatter/claude.py`.
- **8d. Setting off.** Switching from Brain to built-in, and uninstalling, remove the `autoMemoryEnabled` key from a settings file that still has the brain hooks (see 8g). Claude Code's default (on) applies again.
- **8e. Untouched by built-in.** A built-in install that was not previously Brain never writes or removes the key. A user's own setting is left alone.
- **8f. Accepted edge.** A user who set `autoMemoryEnabled` to `false` before choosing Brain gets the default back after switching away. This is accepted (lead, 2026-12-12).
- **8g. "The brain was on" is per settings file.** For a settings file, "the brain was on" means the brain SessionStart hook, in either form (with or without the fail-open wrapper), is present in that file. The saved state is not used. The key is removed only from a settings file that has that hook. This applies to switching to built-in and to uninstall. It fixes a local-scope case where the user's own key was removed (lead, review round 1, 2026-12-12).

### Requirement 9 — Rendered text

- **9a. Built-in text.** The built-in memory text in `agent_notes/memory/instructions.py` is empty. `{{MEMORY_READING_GUIDE}}` in the 18 agent files and `{{MEMORY_INSTRUCTIONS}}` in `agents/lead.md` and `global-claude.md` render nothing for built-in.
- **9b. Brain text.** The brain text stays as spec 015 Requirement 10i built it.
- **9c. Discoveries.** `agent_notes/data/agents/shared/discoveries.md` and its seven includes (coder, devops, integrations, refactorer, tech-writer, test-runner, test-writer) are removed. Rendering keeps them only for Obsidian (`agent_notes/services/rendering.py:459-462`), so no backend renders them after this change (lead, 2026-12-12).
- **9d. Done Gate.** In `agent_notes/data/agents/shared/guardrails.md`, Done Gate items 3 and 4 (`:18-19`) and anti-pattern 7 (`:9`) are removed. The Done Gate count and numbering in the text are fixed to match.
- **9e. No `## Memory` section for built-in.** Built-in renders no `## Memory` section in any agent. The heading `## Memory` and the line "Do not duplicate effort" live in the brain text (`agent_notes/memory/instructions.py`). The read-only agents keep their "surface it in your report so the lead can persist it" line. That line is a report instruction, not memory text (lead, review round 1, 2026-12-12).

### Requirement 10 — Skills, doctor and the `requires_memory` mechanism (owner list, checked)

- **10a. Skills.** The skills `obsidian-memory`, `ingest` and `migrate-memory` are removed from `agent_notes/data/skills/`.
- **10b. Mechanism.** The `requires_memory` mechanism has no other user after 10a. It is removed from:
  - `agent_notes/domain/skill.py:16`;
  - `agent_notes/registries/skill_registry.py:84-98` and `:139-147`;
  - `agent_notes/services/skill_validation.py:34` (the allowed key list);
  - `agent_notes/memory/install.py:178-193` (`filter_skills_by_backend`) and its import and call in `agent_notes/services/installer.py:58` and `:274`;
  - `agent_notes/commands/doctor.py:64-80`.
- **10c. Doctor.** `agent_notes/commands/doctor.py:55` lists `builtin` and `brain` only. The brain checks from spec 015 (10k) stay.

### Requirement 11 — Documentation and changelog (owner acceptance 6)

- **11a. Docs.** These are updated: `README.md` (lines 23, 229-231, 320-378, 471, 638), `docs/CLI_CAPABILITIES.md`, `docs/ARCHITECTURE.md`, `PRIVACY.md`, `.claude-plugin/README.md:62`. The generated `.claude-plugin/agents` are regenerated.
- **11b. History.** Older specs and the `docs/superpowers` plans stay as history.
- **11c. Changelog.** `CHANGELOG.md` has its `## [Unreleased]` section renamed to `## [3.0.0] - 2026-12-12`, with a new `## [Unreleased]` above it that holds this spec's changes. At release, the new section becomes `## [3.0.1]` (Open item 5).

### Requirement 12 — Tests

- **12a. Removed code.** Tests that cover removed code are deleted.
- **12b. Kept behaviour.** Tests that cover kept behaviour are updated. This includes the brain tests and the state tests.
- **12c. New tests.** New tests cover Requirements 1 to 5 and 8, as the tickets state.

### Requirement 13 — Release artifacts (owner decision 2026-12-12)

- **13a. Plugin agents are reproducible.** `scripts/build-claude-plugin.sh` always renders the plugin agents in a throwaway HOME (with its own XDG folders), so the caller's pins, memory choice and folders never reach `.claude-plugin/agents`. Models are the catalog's recommended pick per role, as `agent-notes install --yes` chooses them, always full versioned ids and never `sonnet`, `haiku` or `opus`. Efforts are the recommended efforts with the overrides in `agent_notes/data/plugin/claude.yaml` (`role_efforts`: scout is `high`). No model id is hard-coded. A test checks the committed agents against a fresh render.
- **13b. The wheel ships only `agent_notes`.** `[tool.setuptools.packages.find]` has `include = ["agent_notes*"]`. The 3.0.0 wheel installed a top-level `tests` package (207 entries of 534 in a build of the 3.0.0 tree; 326 entries after the fix, none under `tests/`).
- **13c. The release removes stale build output.** `scripts/release` removes `build/` and `*.egg-info` at the repo root before `build --outdir dist/`, so a git-ignored `build/lib` cannot ship deleted modules.

## Success Criteria

These are the owner's six acceptance criteria, with the checks that prove each one.

- **SC-001 Two options (AC 1).** The install review, `config memory` and `config show` offer exactly Built-in (default) and Brain. Checked in the sandbox install (Verification).
- **SC-002 Legacy values (AC 2).** A state file with backend `obsidian` loads as built-in. The next install strips the memory-bridge hooks and the old allow entries. No file under the notes folders changes.
- **SC-003 Folder kept (AC 3).** Brain (custom folder), then built-in, then Brain keeps the custom folder.
- **SC-004 Digests (AC 4).** A transcript with a `<task-notification` message produces no prompt from that message.
- **SC-005 CI (AC 5).** `validate.yml` and `update-models.yml` pass on the branch and after merge. The catalog workflow's test run passes with PR #53's seed swapped in.
- **SC-006 Gates (AC 6).** The full suite passes. `python -m agent_notes build` and `python -m agent_notes validate` pass. `CHANGELOG.md` has a 3.0.1 entry.

## Verification

- `uv run pytest tests/ -v` passes.
- `uv run python -m agent_notes build` passes.
- `uv run python -m agent_notes validate` passes.
- Sandbox install with a fake `HOME`:
  - Built-in creates no `~/.claude/agent-memory` and adds no memory hooks and no memory allow entries.
  - Brain adds the three brain hooks and the brain Read allow entry.
  - Brain (custom folder), then built-in, then Brain keeps the custom folder.
  - A `state.json` with backend `obsidian` loads as built-in. The next install strips the memory-bridge hooks and the old allow entries.
  - Brain writes `"autoMemoryEnabled": false` to `settings.json`. Switching to built-in removes the key. A built-in install that was never Brain leaves any `autoMemoryEnabled` value unchanged.
- `grep` of `agent_notes/` for `obsidian`, `MEMORY_DIR` and `agent-notes memory` finds only the legacy-removal list (Requirement 2e and the cleanup code).
- The full suite passes with PR #53's `seed.json` swapped in, locally only.
- Both workflows are green on the branch and after the merge to `develop`.

## Risks

- **Legacy cleanup needs the old strings.** Removing the constants without keeping the legacy strings would leave old hooks and allow entries in `settings.json`. Mitigation: Requirement 2e.
- **Brain turns off Claude Code's auto memory.** `autoMemoryEnabled: false` stops Claude Code from reading or writing its auto memory directory (Requirement 8a). A user who relied on that memory loses it while Brain is chosen. Mitigation: the brain is the one memory for that install; the key is removed on switching away (8d).
- **Users of Obsidian and `agent-notes memory` lose commands** (D4). Their notes stay on disk, and agent-notes does not read them after 3.0.1. Mitigation: the changelog entry names the removal. The `local` notes are the exception: see the next risk.
- **Built-in leaves `~/.claude/agent-memory/<agent>/` in place, and Claude Code may still read it.** That folder is where the old `local` backend wrote, and it is also where Claude Code's own `memory: user` agent memory lives. Under Built-in, Claude Code may still read the files there. agent-notes does not remove or move them. Mitigation: none in code; deleting old folders is the owner's decision (Out of Scope). The changelog entry says so (lead, review round 1, 2026-12-12).
- **Hook entries call removed subcommands until reinstall.** Mitigation: `|| true` (Requirement 2d).
- **Test breadth.** About 56 test files match the removal terms. A missed file fails the suite or hides a removed branch. Mitigation: each file is marked delete or update in T02 and T03.
- **Changelog history.** The 3.0.0 entries that describe removed commands stay under the renamed 3.0.0 section, as released. Mitigation: Requirement 11c.

## Out of Scope

- `install --yes` resets effort pins. Follow-up.
- `run-checks.sh` needs zsh at `/bin/zsh` on Linux. Follow-up.
- The generated `.claude-plugin/agents/*` files contain an absolute home-folder path. Follow-up. They are regenerated in T07 with the path unchanged.
- Digests from throwaway eval repositories land in the brain. Follow-up.
- Deleting old memory folders on the owner's machine. The owner decides this.
- PR #53 and its merge (D3).

## Open items

Each item is [TO VERIFY] or an owner decision. Each one must be resolved before its ticket closes.

1. **D1 docs check (Requirement 8).** Resolved 2026-12-12 (lead). Brain writes `autoMemoryEnabled: false`. Agents keep `memory: user`. T04 no longer needs the docs check.
2. **Value restored when switching back (Requirement 8d).** Resolved 2026-12-12 (lead). Switching from brain to built-in, and uninstall while brain is on, remove the key, so Claude Code's default (on) applies. A built-in install that was not previously brain never touches the key. Accepted edge (8f).
3. **`agent-notes memory` after removal (Requirement 7f).** Resolved 2026-12-12 (lead). Argparse's invalid-choice error, exit 2. No hook calls it. Stale `memory-bridge` hooks cannot block a session: `agent-notes hook <unknown>` prints to stderr and exits 0 (`agent_notes/commands/hook/__init__.py:60-61`), per Requirement 2d.
4. **Discoveries include (Requirement 9c).** Resolved 2026-12-12 (lead). `discoveries.md` and its seven includes are removed. Rendering keeps them only for Obsidian (`services/rendering.py:459-462`).
5. **Unreleased changelog (Requirement 11c).** Resolved 2026-12-12 (lead). Tag `v3.0.0` has the same `## [Unreleased]` section, so those entries shipped in 3.0.0. T07 renames that section to `## [3.0.0] - 2026-12-12` and adds a new `## [Unreleased]` above it with this spec's changes. At release it becomes `## [3.0.1]`.
6. **Test file count.** Resolved (lead, review round 1, 2026-12-12): 20 test files deleted, 36 updated for T02-T04 (+2 for T05/T06), 2 new. The survey count (about 45) and the grep count (56) are both superseded by this.

## Tickets

See `tasks.md`.
