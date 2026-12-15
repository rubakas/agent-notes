# 021 — Brain Knowledge Base: Tasks

Epic: #87

Built after spec 020 (OpenCode and Copilot removed). This is the ticket index for `spec.md`. Requirement, Success Criteria and Open item numbers refer to `spec.md`.

- Paths are relative to the agent-notes repo root, unless they start with `~/` (user files) or `~/.claude/`. Line numbers were read on 2026-12-15 in this worktree (`spec.md` Investigation). Edit by content if they have moved.
- Spec 018 is already applied in this worktree. Do not re-remove the Obsidian or local backends, the router, the `memory` command group, `discoveries.md`, or `memory_dir_for_backend`.
- Each code ticket ends green: `uv run pytest tests/ -v`, `uv run python -m agent_notes build`, `uv run python -m agent_notes validate`.
- Tickets do not push, open a PR or create a branch.
- Owner roles: `coder`, `tech-writer`, `reviewer`, `lead`, `owner`.
- Decisions needed before a ticket closes are named in that ticket's "Blocked by" line.

## Phase 0 — Checks and decisions (no code)

- [x] **C1 Allow-entry form** (Req 19c, 15b; Open item O2) — #66
  - Owner: lead. Blocked by: none.
  - Changes: read the Claude Code permissions documentation for an absolute `Read(...)` path. Decide between `Read(<abs>/**)` and `Read(//<abs>/**)`. Record the answer in spec Open item O2.
  - Result (2026-12-15): `Read(//<abs>/**)`. A single leading slash anchors at the settings source, not the filesystem root (https://code.claude.com/docs/en/permissions, "How path patterns match").
  - Done when: O2 is marked resolved with the doc URL and the exact entry form. (Met: O2 resolved 2026-12-15.)

- [x] **C2 Codex checks** (Req 14; Open items O4, O5, O6) — #67
  - Owner: lead. Blocked by: none. Answered from the official docs on 2026-12-15 (learn.chatgpt.com, spec Investigation, Check results). A run on the owner's machine is still needed for O24 (T12).
  - Changes:
    - (a) run `agent-notes brain write` from a Codex session in a folder outside the workspace, and see whether the default sandbox allows it. Record whether approval or config is needed.
    - (b) add a SessionStart hook in `hooks.json` that prints a marker, then check whether the model sees the marker.
    - (c) check how a skill is invoked by name in Codex, and whether a local-scope skill install reaches Codex.
  - Result (2026-12-15):
    - (a) Sandbox: blocked by default. Interactive use asks for approval; non-interactive use fails. Allowing the write: the owner chose Option 1, `writable_roots` (O4, decision 16, 2026-12-15).
    - (b) Hooks: yes. SessionStart stdout reaches the model as developer context once the hook is trusted (O5).
    - (c) Skills: invoked as `$brain-distil` or from `/skills`. Local-scope mirror still open (O6).
  - Done when: O5 is resolved, and O4 and O6 are recorded with the owner's decision. The instruction line of 14c is always written for Codex. (Met for O5. O4 and O6 stay open.)

- [x] **C3 Hook output cap** (Open item O8) — #68
  - Owner: lead. Blocked by: none.
  - Changes: confirm the Claude Code 10,000-character cap on hook output against the hooks documentation. The value is carried from spec 015 Hook facts, item 3.
  - Result (2026-12-15): 10,000 characters per hook string, measured on each hook on its own (https://code.claude.com/docs/en/hooks). O8 resolved; O9 resolved by the owner at 9,500 characters, frame included (2026-12-15).
  - Done when: O8 is resolved with the source. (Met: O8 resolved 2026-12-15.)

- [ ] **Decisions the owner must answer before the named tickets close:** O1 (skill name, T09), O3 (old scope and source guidance wording, T09), O6 (local-scope Codex skill mirror, T12), O7 (session id source, T02), O10 (size caps, T02, T11), O11 (history location, T03), O13 (suggestion scope, T08), O15 (index and history on uninstall, T07), O16 (superseding, T02), O19 (probe name, T11), O20 (suggestion wording, T08). Resolved by the owner on 2026-12-15: O4 (Option 1, decision 16), O9 (9,500 characters, frame included), O12 (no migrate command; the owner removes old files by hand), O14 and O21 (decision 12 revised, nothing deleted). Resolved by the checks of 2026-12-15: O2, O5, O8. Open checks by hand: O23 (before T17 closes), O24 (before T12 closes).

## Phase A — Core CLI and write gate (T01–T02)

- [ ] **T01 Note model: layout, schema, slugs, caps** (Req 1, 2, 3; SC-004 in part) — #69
  - Owner: coder. Blocked by: none.
  - Files: `agent_notes/brain/note.py` (`SCOPES` 13, `SOURCES` 14, `TYPES` 15, `REQUIRED_KEYS` 16 and `validate` 67-83 replaced by the page and record keys of spec 2a to 2e; `render` 90-109; `parse` 122-148; `filename` 151-156 replaced by the names of 2i); `agent_notes/brain/fs.py` (`GLOBAL_DIR` 17 and `REVIEW_DIR` 18 removed; `init_brain` 39-41 creates `_shared/` and `_inbox/` only; `note_folder` 27-36 replaced by layout paths; `create_note` 85-103 and `rewrite_note` 106-117 kept for records and pages); `agent_notes/brain/project.py` (`_RESERVED` 16 unchanged, with the note in Req 1e).
  - Changes:
    - Frontmatter per spec 2a to 2c. Required keys per 2d. Allowed values per 2e.
    - Slug rule for `<topic>`, `<slug>` (2f). Date rule (2g). Work-item rule (2h), in one function.
    - Filenames per 2i.
    - Size caps per Req 3 (one table in code, `CAPS`).
  - Tests: `tests/unit/brain/test_note.py` (rewrite), `tests/unit/brain/test_fs.py` (rewrite), `tests/unit/brain/test_project.py` (keep).
  - Done when: a unit test covers each rule of 2d, 2e, 2f, 2g, 2h and 2i, and each cap of Req 3. `project.py` tests pass unchanged.

- [ ] **T02 Write gate and CLI: `write`, `record`, `read`, `list`, `enabled`** (Req 4, 5; SC-001, SC-002, SC-004, SC-006, SC-010, SC-019, SC-020) — #70
  - Owner: coder. Blocked by: T01. Decisions: O7, O10, O16.
  - Files: `agent_notes/brain/gate.py` (new; the checks 5a to 5k in order); `agent_notes/commands/brain.py` (`add` 66-114 and `recall` 147-150 removed; `write`, `record`, `read`, `list`, `enabled` added; `_read_body` 25-33 kept; `NO_BRAIN` 16 kept); `agent_notes/cli.py` (brain subparser 305-331 rewritten to the forms of Req 4; `_exit_one_on_error` 165-170 kept; help text kept).
  - Changes:
    - Refusals print one line to stderr and exit 1.
    - `write` to `shared/...` writes `_inbox/<file>` with the frontmatter of 7a and prints `proposed: <path>`.
    - Identical text prints `unchanged: <page>` (5h).
    - `--session` goes through `safe_session_id` (`note.py:63-64`).
    - `record` is create-only (5f). `--supersedes` rewrites only the old record's `status` and `superseded_by` (2k). `record decision --date` accepts a past date (4f).
  - Tests: `tests/unit/commands/test_brain_command.py` (rewrite); `tests/functional/brain/test_brain_cli.py` (rewrite).
  - Done when: SC-001, SC-002 (the write side, `_shared/` unchanged), SC-004, SC-006 (the CLI no-op), SC-010 (write and record), SC-019 and SC-020 pass. `brain add` and `brain recall` exit 1 through the usage path.

## Phase B — History and inbox (T03–T04)

- [ ] **T03 Version history** (Req 6; SC-005, SC-021) — #71
  - Owner: coder. Blocked by: T02. Decisions: O11.
  - Files: `agent_notes/brain/history.py` (new; save, list, restore, retention of 20, store location of 6a); `agent_notes/brain/gate.py` (save before replace, 5g and 6c); `agent_notes/commands/brain.py` (`history`, `restore`).
  - Changes: store under `cache_dir()/brain/history/<brain key>/<page>/` (`config.py:38-41`, `index.py:86-87`). Folders at mode `0o700`. A failed save refuses the write.
  - Tests: `tests/unit/brain/test_history.py` (new).
  - Done when: SC-005 (write A, write B, restore, byte-equal A) and SC-021 (four parallel writes, one history entry per replaced version) pass.

- [ ] **T04 Inbox: terminal review, accept, reject, expiry** (Req 7; SC-003) — #72
  - Owner: coder. Blocked by: T02, T03.
  - Files: `agent_notes/brain/inbox.py` (new; list, diff, accept, reject, expiry of 7f); `agent_notes/commands/brain.py` (`inbox`); `agent_notes/brain/gate.py` (reuse of 5a to 5k for accept).
  - Changes: the terminal test is the one of `commands/brain.py:85` (both stdin and stdout). Accept writes the shared page through the gate, saves history, redacts again, deletes the proposal. Reject deletes the proposal. Expiry runs when `inbox` starts (30 days).
  - Tests: `tests/unit/brain/test_inbox.py` (new); `tests/functional/brain/test_poisoning.py` (rewrite, inbox part).
  - Done when: SC-003 passes (stdin not a terminal, exit 1, no file changed). Accept with a fixture on a pty changes `_shared/` and adds one history entry.

## Phase C — Index, session start (T05–T06)

- [ ] **T05 Index: pages and records; search, reindex, status** (Req 16; SC-016) — #73
  - Owner: coder. Blocked by: T01, T02.
  - Files: `agent_notes/brain/index.py` (`_SCHEMA` 26-35 replaced by 16b; `scan` 218-237 reads pages and records only; `search` 303-324 kept with the new columns; `recall` 327-347 removed; `_scope_condition` 289-300 replaced by project and shared rules); `agent_notes/commands/brain.py` (`search` 140-144, `reindex` 153-168, `status` 182-204 changed, status prints `inbox: N proposals`).
  - Changes: schema version bump forces a reindex. The count of files outside the layout is added in T10.
  - Tests: `tests/unit/brain/test_index.py` (rewrite).
  - Done when: SC-016 passes. Search returns a superseded decision with its status marked.

- [ ] **T06 Session start block** (Req 8, 3b, 3c; SC-007, SC-008, SC-018) — #74
  - Owner: coder. Blocked by: T01. O9 is resolved: the budget is 9,500 characters, frame included. C3: the cap is 10,000 characters per hook.
  - Files: `agent_notes/brain/startup.py` (new; the block of 8c, the budget of 8e, the truncation of 8g, the empty space of 8h); `agent_notes/brain/hooks.py` (`session_start` 42-56 rewritten; `prompt` 59-75 and `session_end` 78-84 removed; caps 14-17 changed to the budget); `agent_notes/brain/recall.py` (`FRAME_OPEN` 68 and `FRAME_NOTICE` 69-70 kept; `_escape` 74-75 used for page text).
  - Changes: the hook reads files, not the index (8a). It prints nothing and exits 0 on every failure (8i, 8m). The block does not depend on where it lands among the SessionStart outputs (8n).
  - Tests: `tests/unit/brain/test_recall_frame.py` (rewrite); `tests/functional/brain/test_hooks.py` (rewrite); `tests/functional/brain/test_leak.py` (rewrite, two remotes); `tests/functional/brain/test_poisoning.py` (rewrite, the frame part).
  - Done when: SC-007 (at most 9,500 characters with 60 topics and 300 decisions), SC-008 (no project A text in project B) and SC-018 (no superseded, inbox, report or history text) pass.

## Phase D — Hooks and install (T07)

- [ ] **T07 Remove the prompt and digest hooks; install and uninstall** (Req 9, 15; SC-009, SC-014, SC-015, SC-017) — #75
  - Owner: coder. Blocked by: T06, O15. C1 is answered: the `Read` entry takes the `//` form (15b).
  - Files:
    - `agent_notes/constants.py`: `BRAIN_PROMPT` 27 and `BRAIN_SESSION_END` 28 become legacy strings (9d); `BRAIN_SESSION_END_TIMEOUT` 39 removed; `fail_open` 31-35 kept; `BRAIN_FAST_TIMEOUT` 38 kept.
    - `agent_notes/memory/install.py`: `install_memory_hooks` 22-50 installs only `brain-session-start` (15a); `_remove_brain_hooks` 75-83 removes both forms of all three legacy and current strings; `uninstall_memory_hooks` 86-93 unchanged in shape; `install_memory_allow_entries` 96-127 writes `Read(//<brain root>/**)` (built at 127, 15b) and removes the single-slash brain Read entry of the same root (a new match: `brain_write_patterns` 176-178 covers only Write and Edit); `Bash(agent-notes brain *)` is unchanged; `init_brain` 189-200 creates the new folder set.
    - `agent_notes/services/installer.py`: uninstall keeps the `//` brain Read entry at 356-357 and removes a single-slash brain Read entry left by an earlier install (15d, lead proposal). The `Bash(agent-notes` sweep at 352-355 removes the `Bash(agent-notes brain *)` entry. The Write and Edit removal at 358-362 is kept.
    - `agent_notes/commands/hook/__init__.py`: dispatch 52-53 names only `brain-session-start`; `_brain_hook` 58-70 kept.
    - `agent_notes/cli.py`: hook help text 337-338 names only the kept hooks.
    - `agent_notes/brain/digest.py`: deleted (9b).
  - Tests: `tests/unit/brain/test_digest.py` (delete); `tests/unit/memory/test_brain_install.py` (rewrite); `tests/unit/memory/test_hooks_fail_open.py` (rewrite); `tests/unit/memory/test_auto_memory_setting.py` (keep, confirm); `tests/unit/services/test_installer_hooks.py` (rewrite); `tests/unit/services/test_installer_brain.py` (rewrite); `tests/functional/brain/test_hook_commands.py` (rewrite); `tests/functional/brain/test_hook_exit.py` (rewrite); `tests/functional/brain/test_switch_memory.py` (rewrite).
  - Done when: SC-009 (one brain hook after install), SC-014 (install, write, uninstall, install: the page is byte-identical and `brain status` exits 0 after reindex), SC-015 (uninstall removes the hook, the `Bash(agent-notes brain *)` entry and the key, keeps the `//` `Read` entry and the folder), SC-022 (install writes `Read(//<brain root>/**)` and no single-slash form), and SC-017 (old hook names exit 0 with stderr) pass.

## Phase E — Instructions and distil (T08–T09)

- [ ] **T08 Instructions text for both CLIs** (Req 11; SC-012 in part) — #76
  - Owner: coder. Blocked by: T06, O13, O20.
  - Files: `agent_notes/memory/instructions.py` (`_effective_backend` 21-26: the `brain_hooks` downgrade is removed; `_memory_reading_guide` 38-52 and `_memory_instructions` 55-72 replaced by the text of Req 11a and 11b); `agent_notes/data/agents/*.md` (no change; the 18 placeholders stay); `agent_notes/data/global-claude.md` (no change; the placeholder stays at 24).
  - Tests: `tests/unit/services/test_memory_instructions.py` (rewrite).
  - Done when: the built Claude output holds the new text in `lead.md` and `global-claude.md`, and built-in output holds none of it (spec 018 Requirement 9a). The suggestion line is rendered from `{{BRAIN_DISTIL_COMMAND}}`: `/brain-distil` in Claude Code output, `$brain-distil` in Codex output (11b, 14g; SC-024).

- [ ] **T09 Distil: guide command and `brain-distil` skill** (Req 10, 17; SC-006 in part) — #77
  - Owner: coder. Blocked by: T02, T04, T05, O1, O3 (guidance wording).
  - Files: `agent_notes/brain/guide.py` (new; the procedure of Req 10a and the section of Req 10g, printed by `brain guide distil`; the guide has no migrate form, decision 12); `agent_notes/commands/brain.py` (`guide`); `agent_notes/cli.py` (`guide` subcommand); `agent_notes/data/skills/brain-distil/SKILL.md` (new; frontmatter per Req 17c, body per 17d).
  - Changes: the guide exits 1 with the line of Req 17e when Brain is not the choice. The summary lines of 10a.12 come from `brain write` output.
  - Tests: `tests/unit/commands/test_brain_command.py` (guide cases); `agent-notes validate` passes for the new skill (`skill_validation.py:21-22`, `:24-25`, `:215-218`).
  - Done when: `agent-notes validate` passes. `brain guide distil` exits 1 under built-in and prints the procedure under Brain.

## Phase F — Existing notes (T10)

- [ ] **T10 Distil existing notes; report files outside the layout** (Req 10g, 12, 15h; SC-013) — #78
  - Owner: coder. Blocked by: T02, T05. (O12, O14 and O21 are resolved 2026-12-15: nothing is deleted by agent-notes.)
  - Files: `agent_notes/brain/outside.py` (new; the count of 12d: `.md` files under the brain folder that are neither a page, a record nor an inbox proposal; folders starting with a dot are ignored); `agent_notes/commands/brain.py` (the `files outside the layout: N` line of `status`). The section 10g text is in T09, not here.
  - Changes: no command deletes, moves or rewrites a file for migration, and no code detects old files for deletion (12a). The count never changes an exit code. No listing or deleting command for old notes, no migrate guide and no migrate skill is built.
  - Tests: `tests/unit/brain/test_outside.py` (new); `tests/functional/brain/test_outside_files.py` (new; SC-013 with SHA-256 checksums before and after write, record, reindex, search and status). `tests/unit/brain/test_legacy.py` is not written.
  - Done when: SC-013 passes. The owner's run of step 10 (distil of old notes, then the old files removed by hand) is recorded in T17.

## Phase G — Report filing (T11)

- [ ] **T11 Report filing: `record report`, `review` and `security-audit`** (Req 13; SC-011) — #79
  - Owner: coder. Blocked by: T02, O10, O19, O22.
  - Files:
    - `agent_notes/commands/brain.py`: `record report` takes `--kind` and `--work-item`; the work-item rule of 2h is used.
    - `agent_notes/data/skills/review/SKILL.md`: step 5 (line 58) gets a sub-step for filing. Read `references/output.md` (not read in this spec; the survey did not record its lines) and name the filing path there. [TO VERIFY] the line numbers before editing.
    - `agent_notes/data/skills/security-audit/SKILL.md`: a filing step after Phase 6 (lines 144-146), using `REPORT.md`, `--kind audit`, and the branch name from the allowed git form (line 75).
  - Changes: the skills test `brain enabled` (exit 0 files, exit 1 skips). They do not read `state.json`. Branch and range mode reads the work item from the capture output's `target` (`capture.mjs:636`, `SKILL.md:56`).
  - Tests: `tests/unit/commands/test_brain_command.py` (report cases); a fixture run for SC-011.
  - Done when: SC-011 passes for `pr-53` and for a branch named `spec/019-fast-honest-tests`. `agent-notes validate` passes for both skills. `reports/` is never printed at session start.

## Phase H — Codex adapter (T12)

- [ ] **T12 Codex parity** (Req 14; SC-012, SC-023) — #80
  - Owner: coder. Blocked by: O6 (local-scope mirror, owner or lead), O24 (by hand, on a Codex install), T07, T08. O4 is resolved: Option 1 (decision 16). C2 is answered: O5 resolved; 14b and 14c decided.
  - Files: `agent_notes/data/cli/codex.yaml` (add `brain_hooks: true`, 14a); `agent_notes/services/installer.py` (lines 290-291: the memory-hook gate uses `brain_hooks` and not `stop_hook` for the SessionStart brain hook, Req 14a); `agent_notes/services/install_plan.py` (`hooks.json` gets the second SessionStart command `agent-notes hook brain-session-start` with `timeout` 5 and an explicit `additionalContextLimit`, 14b); `agent_notes/services/settings_writer.py` (`install_hook` 130-162 passes `additionalContextLimit` for Codex, 14b); `agent_notes/data/global-codex.md` (add `{{MEMORY_INSTRUCTIONS}}`, 14d, and the AGENTS.md line of 14c, always written for Codex); `agent_notes/services/rendering.py` (621-623 blanking kept only for backends without brain text; `{{BRAIN_DISTIL_COMMAND}}` filled per CLI, 14g); a Codex config writer for the two `sandbox_workspace_write.writable_roots` entries in `~/.codex/config.toml` (14e, decision 16): with consent, removal on uninstall and on a switch to Built-in, and the printed manual instruction when the config uses permission profiles or `sandbox_mode` is not `workspace-write`.
  - Changes: install prints the one line that tells the user to open `/hooks` in Codex and trust the new hook (14b). The hook command string stays fixed across installs.
  - Tests: `tests/unit/services/test_installer_codex.py` (rewrite); `tests/unit/services/test_memory_instructions.py` (Codex case).
  - Done when: SC-012, SC-023 and SC-026 pass on a Codex install. The by-hand check O24 is recorded before this ticket closes.

## Phase I — Doctor, docs and changelog (T13–T14)

- [ ] **T13 Doctor** (Req 15h; SC-013 in part) — #81
  - Owner: coder. Blocked by: T07, T10.
  - Files: `agent_notes/commands/doctor.py` (`_check_brain` 145-195: `wanted` at 152-154 holds the SessionStart hook only; the timeout check at 165-171 keeps `BRAIN_FAST_TIMEOUT` only; a stale-hook check, the single-slash brain Read check (15h), the files-outside-the-layout line (12d) and the Codex trust note are added); `agent_notes/commands/doctor.py` (`_brain_index_problem` 197-215 kept).
  - Tests: `tests/unit/commands/test_doctor_brain.py` (rewrite).
  - Done when: each failure gives one issue with one fix hint. The files-outside-the-layout line appears with no fix hint and no exit change (12d). A single-slash brain Read entry gives `run: agent-notes install`. For Codex, the output says that the trust of the new hook cannot be checked (14b).

- [ ] **T14 Docs and changelog** (Req 18) — #82
  - Owner: tech-writer. Blocked by: T02 to T13 (the text must match the code).
  - Files: `README.md` (19 mentions); `docs/ARCHITECTURE.md` (6); `docs/CLI_CAPABILITIES.md` (1); `PRIVACY.md` (1); `docs/BRAIN-DEMO.md` (rewritten as the owner test script of `spec.md` Verification); `CHANGELOG.md` (8 mentions; a new entry under `## [Unreleased]` that names the removed commands and hooks, the new layout, the upgrade path, and that old notes stay on disk until the owner brings them over with the distil skill and removes them by hand).
  - Changes: keep older specs and `docs/superpowers` unchanged. The docs name the command for each CLI (`/brain-distil` in Claude Code, `$brain-distil` in Codex, 14g) and the Codex config step of decision 16.
  - Done when: no current doc names `brain add`, `brain recall`, `brain-prompt` or `brain-session-end` as current. The changelog entry names the upgrade path of decision 14.

## Phase J — Tests sweep, eval and owner run (T15–T17)

- [ ] **T15 Test sweep** (Req 20; SC-001 to SC-026 in part) — #83
  - Owner: coder. Blocked by: T01 to T14.
  - Files: every file in `spec.md` Requirement 20. Each is opened and its disposition (delete, rewrite or keep) is confirmed in the ticket note. The dispositions were chosen from file names, not contents.
  - Done when: `uv run pytest tests/ -v` passes. The grep of `spec.md` Verification finds only the legacy strings and the path names of 10g.

- [ ] **T16 Eval set and `brain-eval`** (Req 16; spec 015 Requirement 11c format kept) — #84
  - Owner: owner (questions), coder (script). Blocked by: T05, owner writes at least 20 questions for pages and records.
  - Files: `tests/eval/brain/questions.yaml` (rewrite); `scripts/dev/brain-eval` (rewrite: hit@5 over pages and records, the keyword baseline kept).
  - Done when: the script runs and prints hit@5 for brain and for the baseline.

- [ ] **T17 Owner test run** (`spec.md` Verification, owner test script) — #85
  - Owner: owner. Blocked by: T01 to T16, O23 (by hand: an agent can Read, Grep and Glob in the brain folder without a prompt after install).
  - Files: `docs/BRAIN-DEMO.md` (results section, one pass or fail for each of the 12 steps).
  - Done when: every step is recorded. Step 9 (uninstall and reinstall) and step 10 (distil of old notes, then the old files removed by hand) are recorded with the file counts. O23 is recorded. This ticket closes the spec.

## Dependencies

| Ticket | Blocked by |
|---|---|
| C1, C2, C3 | — (answered 2026-12-15) |
| T01 | — |
| T02 | T01 |
| T03 | T02 |
| T04 | T02, T03 |
| T05 | T01, T02 |
| T06 | T01 |
| T07 | T06, O15 |
| T08 | T06, O13, O20 |
| T09 | T02, T04, T05, O1, O3 |
| T10 | T02, T05 |
| T11 | T02, O10, O19, O22 |
| T12 | O6, O24, T07, T08 |
| T13 | T07, T10 |
| T14 | T02 to T13 |
| T15 | T01 to T14 |
| T16 | T05, owner's questions |
| T17 | T01 to T16, O23 |

**Order:**
1. C1, C2 and C3 are answered (2026-12-15).
2. T01, then T02 (core CLI and write gate).
3. T03 (history), then T04 (inbox).
4. T05 (index), then T06 (session start).
5. T07 (hook removal and install), after C1 (answered).
6. T08 (instructions), then T09 (distil guide and skill).
7. T10 (files outside the layout), then T11 (report filing).
8. T12 (Codex adapter), after O6 and O24.
9. T13 (doctor), then T14 (docs and changelog).
10. T15 (tests sweep), then T16 (eval set, owner questions).
11. T17 (owner test run) last. It needs the owner and O23.
