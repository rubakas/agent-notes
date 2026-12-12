# 018 — Two Memory Options and CI Fixes: Tasks

This is the ticket index for `spec.md`. Requirement and Success Criteria numbers refer to `spec.md`.

- Paths are relative to the agent-notes repo root, unless they start with `~/` (user files; never edited by this work) or `~/.claude/`.
- Each ticket that changes code ends green: `uv run pytest tests/ -v`, `uv run python -m agent_notes build`, `uv run python -m agent_notes validate`.
- Tickets do not push, open a PR or create a branch. Draft PR #53 is out of scope (D3).
- Open items in `spec.md`: items 1 to 5 are resolved (lead, 2026-12-12). Item 6 (test file count) is open and is settled by the T02 and T03 file lists.
- Owner roles: `coder`, `tech-writer`, `reviewer`, `lead`.

## Phase A — Spec, digest and CI (T01, T05, T06)

- [x] **T01 Spec** (spec: whole file)
  - Owner: tech-writer. Blocked by: none.
  - Files: `specs/018-two-memory-options/spec.md`, `specs/018-two-memory-options/tasks.md`.
  - Changes: write the spec from the owner's brief, checked against the code at `a01765f`.
  - Acceptance: both files exist. Every code claim in the spec names a file and line that were read. Items not confirmed are listed under Open items.

- [x] **T05 Digest skips task notifications** (Req 4; SC-004)
  - Owner: coder. Blocked by: T01.
  - Files: `agent_notes/brain/digest.py` (line 25, `_INJECTED_PREFIXES`); the existing digest test file under `tests/unit/brain/`.
  - Changes: add the prefix `<task-notification` to the list. Add one test with a user message that starts with that tag, and assert it is not a prompt.
  - Acceptance: the new test passes. The suite passes.

- [x] **T06 CI parity and decoupled models test** (Req 5a, 5b; SC-005 in part)
  - Owner: coder. Blocked by: T01.
  - Files: `.github/workflows/update-models.yml` (add the Node 24 setup step and the zsh install step from `validate.yml:22-27`); `tests/unit/commands/test_models_command.py` (line 341).
  - Changes: the catalog workflow gets the same two steps as `validate.yml`. Line 341 stops depending on the codex pick in the committed `seed.json`.
  - Acceptance: the suite passes with the current seed. The suite also passes locally with PR #53's `seed.json` swapped in. The swap is not committed. The workflow change is checked in T08.

## Phase B — Remove and rebuild the memory model (T02, T03, T04)

- [x] **T02 Remove the Obsidian and local backends, the router, the memory commands, the Obsidian skills and `requires_memory`** (Req 6, 7, 10; D2)
  - Owner: coder. Blocked by: T01.
  - Files: the list in `spec.md` Requirements 6, 7 and 10. The removed modules are `agent_notes/memory/obsidian_backend.py`, `local_backend.py`, `memory_router.py`, and the memory command package `agent_notes/memory/commands/` and `agent_notes/commands/memory/`. The skills are `agent_notes/data/skills/obsidian-memory/`, `ingest/` and `migrate-memory/`.
  - Changes: delete the removed code. Remove the `agent-notes memory` subcommand from `cli.py`. Remove the `requires_memory` key and its filter. Keep the brain command and its code. Keep `DEFAULT_VAULT_DIR`.
  - Test files: the grep of `tests/` in `spec.md` (Investigation, Tests) matched 56 files. The ticket note lists each file as delete or update.
  - Acceptance: the grep in `spec.md` Verification finds only the legacy-removal list. The suite passes. Build and validate pass.

- [x] **T03 Two-option model: built-in value and migration, the review row, the config menu, the folder fix, legacy cleanup, rendered text** (Req 1, 2, 3, 9; SC-001, SC-002, SC-003)
  - Owner: coder. Blocked by: T02.
  - Files: `agent_notes/domain/state.py` (`MemoryConfig`); `agent_notes/services/state_store.py` (write at `:205`, read at `:256`); `agent_notes/commands/wizard/review.py` (`MEMORY_OPTIONS`, `set_backend`, `memory_row`); `agent_notes/commands/wizard/capabilities.py`; `agent_notes/commands/config.py` (menu and `config show`); `agent_notes/commands/config_review.py` (describe and apply); `agent_notes/commands/wizard/execute.py` (`_memory_line`, `MemoryConfig` construction); `agent_notes/memory/install.py` (cleanup of legacy hooks and allow entries; legacy strings from Requirement 2e); `agent_notes/memory/instructions.py`; `agent_notes/services/rendering.py` (lines 459-462 and the placeholders); `agent_notes/data/agents/shared/guardrails.md`; `agent_notes/data/agents/shared/discoveries.md` and its seven includes (delete).
  - Changes:
    - Two values: `builtin` and `brain`. A stored `brain` or `builtin` keeps its path. Every other value (`local`, `obsidian`, `none`, `wiki`, empty, unknown) gives `builtin` with an empty path (Req 2b, lead review round 1).
    - The Brain label drops "(preview)".
    - Set the brain folder only when none is stored (Req 3).
    - The install and regenerate cleanup removes the legacy hooks and allow entries (Req 2c). Obsidian Read, Write and Edit entries are removed only for the old default root `~/Obsidian/agent-notes/projects/<one folder>/**`; a custom vault's entries stay. Brain folder entries are removed by exact `<root>/**` match for the default and stored brain folders. Never `/`, the home folder or its parents (lead review round 1).
    - Built-in renders no memory text (Req 9a). Brain text stays.
    - Remove the strategy field from the model (Req 2g).
    - Delete `discoveries.md` and its seven includes, and the rendering branch at `services/rendering.py:459-462` (Req 9c).
    - Remove Done Gate items 3 and 4 and anti-pattern 7 from `guardrails.md` (Req 9d).
  - Acceptance: SC-001, SC-002 and SC-003 checked in the sandbox (Verification). The suite passes. Build and validate pass.

- [x] **T04 Brain turns auto memory off** (Req 8; D1, resolved 2026-12-12)
  - Owner: coder. Blocked by: T03.
  - Files: the settings writer that writes `settings.json` (`agent_notes/services/settings_writer.py`, `install_hook` at line 130, or a new key writer next to it); `agent_notes/services/installer.py` (the apply path used by install, regenerate and config, where the brain hooks are installed).
  - Changes: when Brain is chosen, write `"autoMemoryEnabled": false` into the same `settings.json` as the brain hooks. "The brain was on" means the brain SessionStart hook is present in that settings file; the saved state is not used (Req 8g). When the new choice is built-in, or on uninstall, and the brain was on in that file, remove the key. A built-in install that did not have the brain hooks in that file never writes or removes the key (Req 8d, 8e). Agent files are not changed: `memory: user` stays (Req 8c).
  - Acceptance: with Brain, `settings.json` has `autoMemoryEnabled: false`. Switching to built-in removes the key. A built-in install that was never Brain leaves any user value unchanged. Agent frontmatter is byte-identical to before this ticket. The suite passes.

## Phase C — Docs, review and release (T07, T08, T09)

- [x] **T07 Docs, CHANGELOG 3.0.1, regenerate `.claude-plugin`** (Req 11; docs and CHANGELOG done by tech-writer, the `.claude-plugin/agents` regeneration is still the lead's)
  - Owner: tech-writer. Blocked by: T03, T04.
  - Files: `README.md` (lines 23, 229-231, 320-378, 471, 638); `docs/CLI_CAPABILITIES.md`; `docs/ARCHITECTURE.md`; `PRIVACY.md`; `.claude-plugin/README.md` (line 62); the generated `.claude-plugin/agents/` (regenerated by the build script); `CHANGELOG.md`.
  - Changes: remove the Obsidian, `local` and `agent-notes memory` text. Describe the two options. In `CHANGELOG.md`, rename `## [Unreleased]` to `## [3.0.0] - 2026-12-12` (its entries shipped in 3.0.0, Open item 5). Add a new `## [Unreleased]` above it with this spec's changes. At release (T09) it becomes `## [3.0.1]`.
  - Acceptance: no current doc names Obsidian as a backend or `agent-notes memory` as a command. Older specs and `docs/superpowers` are unchanged. `CHANGELOG.md` has `## [3.0.0] - 2026-12-12` and a new `## [Unreleased]` above it with this spec's changes.

- [ ] **T08 Review round and sandbox verification** (SC-001 to SC-006; Verification) — in progress
  - Owner: reviewer and lead. Blocked by: T02, T03, T04, T05, T06, T07.
  - Files: none changed by this ticket, except fixes sent back to the owning ticket.
  - Changes: the reviewer checks the diff against `spec.md`. The lead runs the Verification list in `spec.md`, the sandbox install with a fake `HOME`, and the grep. The lead checks both workflows on the branch.
  - Acceptance: every item in `spec.md` Verification passes. Both workflows are green on the branch. Open item 6 is settled by the T02 and T03 file lists. Any other open item is listed in the report.

- [ ] **T09 Release 3.0.1** (Req 11c; D4)
  - Owner: lead. Blocked by: T08. Runs only after the owner confirms.
  - Files: `agent_notes/VERSION` (currently `3.0.0`); the release commits, as for 3.0.0 (`8d27f65`, `2ed52cc`).
  - Changes: set the version to 3.0.1 and make the release commit. The lead decides the merge steps with the owner.
  - Acceptance: both workflows are green after the merge to `develop`. The owner confirms the release.

## Phase D — Release artifacts (T10, T11, T12)

- [ ] **T10 Reproducible plugin agents** (Req 13a)
  - Owner: coder. Files: `scripts/build-claude-plugin.sh`, `agent_notes/commands/build_plugin.py`, `agent_notes/data/plugin/claude.yaml`, `.claude-plugin/agents/`, `tests/unit/registries/test_plugin_agents.py`.
  - Acceptance: every plugin agent has a full catalog model id, scout agents have effort `high`, the committed agents equal a fresh render, and `bash scripts/build-plugins` run twice leaves `git status` clean.

- [ ] **T11 Ship only the agent_notes package** (Req 13b)
  - Owner: coder. Files: `pyproject.toml`.
  - Acceptance: a wheel built from a clean `git archive` has no `tests/` entries and still holds `agent_notes/data/**`.

- [ ] **T12 Remove stale build output in the release** (Req 13c)
  - Owner: coder. Files: `scripts/release`.
  - Acceptance: the release script removes `build/` and `*.egg-info` before packaging.

## Dependencies

| Ticket | Blocked by |
|---|---|
| T01 | — |
| T02 | T01 |
| T03 | T02 |
| T04 | T03 |
| T05 | T01 |
| T06 | T01 |
| T07 | T03, T04 |
| T08 | T02, T03, T04, T05, T06, T07 |
| T09 | T08, and the owner's confirmation |

**Order:**
1. T01.
2. T02, T05 and T06 in any order after T01.
3. T03 after T02. T04 after T03.
4. T07 after T03 and T04.
5. T08 after all of the above.
6. T09 only after the owner confirms.
