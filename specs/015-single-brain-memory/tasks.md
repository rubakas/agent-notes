# 015 — Single-Brain Memory (Phase 1 demo): Tasks

This is the ticket index for `spec.md`. Phase 2 is not ticketed (spec Requirement 13).

- Paths are relative to the repo root. `agent_notes/brain/` and all `brain` names are proposed. Line numbers are as of 2026-12-08; edit by content if moved.
- Each ticket ends green: `uv run pytest tests/ -q` plus `agent-notes build`. Branch `feat/single-brain-memory`, cut from `develop`.
- Hook facts are verified against the Claude Code docs (spec "Hook facts", 2026-12-08). Remaining TBD (verify), checked in the named ticket: transcript content-block shape (B05), FTS5 probe (B03), `os.link` on the vault filesystem (B03), Obsidian timestamp parsing (B09).
- Owner decisions gate B09 (the owner writes the question set and runs the demo) and its gate (spec Requirement 12).

## Phase A — Core (B01–B03)

- [x] **B01 Note model, schema check, redaction, duplicate check** (Req 2, 9a, 9b)

  **Files**:
  - `agent_notes/brain/__init__.py`, `agent_notes/brain/note.py`, `agent_notes/brain/redact.py` (new);
  - `tests/unit/brain/test_note.py`, `tests/unit/brain/test_redact.py` (new).

  **Changes**:
  - Schema and allowed values per spec 2a–2d. Filename per 2f, using `_slug` from `agent_notes/services/_memory_utils.py:8-11`.
  - Redaction patterns per spec 9a. Each match becomes `[REDACTED:<kind>]`.
  - Duplicate hash per spec 9b.

  **Acceptance**:
  - SC-004: a note with each missing required key is refused on write.
  - SC-005: one fixture per pattern in 9a is redacted, and a control string is unchanged.

- [x] **B02 Project identity** (Req 3)

  **Files**:
  - `agent_notes/brain/project.py` (new);
  - `tests/unit/brain/test_project.py` (new).

  **Changes**:
  - Repository root and `origin` lookup per spec 3a, with a 2-second timeout and fallback to the cwd.
  - Slug rules 3b and 3c.

  **Acceptance**:
  - SC-003: two repositories with the same basename and different remotes give different slugs. Two clones of one remote give the same slug.
  - A directory with no git repository gives `<basename>-<8 hex>`.
  - No slug is longer than 80 characters.

- [x] **B03 SQLite FTS5 index and file operations** (Req 5, 6e–6g)

  **Files**:
  - `agent_notes/brain/index.py` (new);
  - `agent_notes/brain/fs.py` (new, atomic create and rewrite);
  - `tests/unit/brain/test_index.py`, `tests/unit/brain/test_fs.py` (new).

  **Changes**:
  - Schema per 5b. Query terms per 5d. Column weights per 5c.
  - Write-through per 5e. Reindex through a temp file and `os.replace` per 5f.
  - WAL mode and a 2,000 ms busy timeout per 6d and 6f.
  - Create through `os.link`, with the fallback of 6g. Rewrite through `os.replace`.
  - FTS5 probe function, used by `brain status` (4e).

  **Acceptance**:
  - The FTS5 probe passes on the Python that `uv run` uses. Also run it on the owner's Python. TBD (verify).
  - `os.link` fallback path is tested with a monkeypatched `OSError`.
  - A reindex during a read leaves the reader on the old file.

## Phase B — Interface (B04–B05)

- [x] **B04 `agent-notes brain` CLI** (Req 4, 6a–6d)

  **Files**:
  - `agent_notes/cli.py` (new subparser beside the `memory` parser at 297-306);
  - `agent_notes/commands/brain.py` (new);
  - `tests/unit/commands/test_brain_command.py`, `tests/functional/brain/test_brain_command.py` (new).

  **Changes**:
  - `add`, `search`, `recall`, `reindex`, `status` per spec 4a–4e.
  - Output caps per 4b and 4c: 8,000 characters, hits capped at 10 by default and 20 at most.
  - Exit codes 0 and 1 only (4g).

  **Acceptance**:
  - With a 300-note fixture, `search` and `recall` output stays within 8,000 characters and shows the "more hits" line.
  - `search` with no index exits 1 and prints the missing-index message.
  - `add` with a busy index exits 0, writes the file and prints the busy message.
  - A duplicate `add` exits 0 and prints the existing id.

- [x] **B05 Claude Code hooks and session digest** (Req 7, 8, 9c–9e)

  **Status**: built and tested against hand-written fixture transcripts. Two checks remain open owner steps with a real session: the real transcript content-block shape, and whether `session_id` stays the same across `/clear` (see `docs/BRAIN-DEMO.md`, Owner-only checks).

  **Files**:
  - `agent_notes/brain/digest.py`, `agent_notes/brain/recall.py` (new);
  - `agent_notes/commands/hook/__init__.py` (dispatch at 48-57; new entry points beside 112-147);
  - `agent_notes/cli.py` (hook choices at 310);
  - `tests/unit/brain/test_digest.py`, `tests/unit/brain/test_recall_frame.py`, `tests/functional/brain/test_hooks.py` (new).

  **Changes**:
  - Read the payload from stdin in the way `hook/__init__.py:76-78` does. Fields per spec "Hook facts" items 1, 2, 4 and 5. Tolerate a missing field.
  - Output: plain stdout for `brain-session-start` and `brain-prompt` (spec 7a, 7b). No `hookSpecificOutput` form.
  - Digest per 8a–8d, with the 8 MB tail read and the format-tolerant parser (8a). Session rewrite per 8c, keyed by `session_id`.
  - Frame and escaping per 9d. Prompt query per 5d. `brain-prompt` excludes `session` notes.
  - Every hook path exits 0 (7d). Test forced errors in `brain-prompt`.
  - Transcript fixtures are captured from the owner's current Claude Code version.

  **Acceptance**:
  - SC-010: the digest uses the id from the payload when a newer transcript exists in the same directory.
  - Digest caps (8b) hold on a fixture with 50 prompts and 200 tool uses.
  - SC-013: a transcript of at least 50 MB produces a note in at most 5 s. Only the last 8 MB is read.
  - SC-014: mixed and invalid lines are skipped without error. No user prompt means no note.
  - `brain-prompt` prints nothing when there is no hit, and the frame is present when there is one.
  - SC-009: p95 timing for `brain-prompt` on 1,000 fixture notes is recorded in the ticket note.
  - The content-block shape is checked against a real transcript, and the result is recorded in the ticket note (the spec's remaining TBD).
  - Run a real session with `/clear` and then `/resume`. Record in the ticket note whether `session_id` stays the same across `/clear` (TBD, spec "Still not verified"), and how many session notes result.
  - No hook exits 2 (7d).

## Phase C — Install and checks (B06–B07)

- [x] **B06 Install row, config, state, hooks, allow entries, uninstall** (Req 10a–10j)

  **Files**:
  - `agent_notes/commands/wizard/review.py` (`MEMORY_OPTIONS` 208, `memory_label` 211-216, `memory_row` 225-252, `edit_obsidian` 255-282);
  - `agent_notes/commands/config.py` (`memory_dir_for_backend` 42-54; `_wizard_memory` 393-445);
  - `agent_notes/commands/wizard/execute.py` (`_memory_line` 144-148; init 330-339);
  - `agent_notes/domain/state.py` (`MemoryConfig` 8-12: add `prompt_recall`);
  - `agent_notes/services/state_store.py` (write 205, read 254-260; defaults only);
  - `agent_notes/memory/install.py` (hooks 20-41; allow entries 54-109);
  - `agent_notes/services/installer.py` (memory hooks 281-283; sweep and re-add 298-300; uninstall 338-349);
  - `agent_notes/services/settings_writer.py` (`install_hook` 107-123: optional `timeout` written to the handler entry; spec 10e);
  - `agent_notes/data/cli/claude.yaml` (add `brain_hooks` beside 25-27);
  - `agent_notes/memory/instructions.py` (`_memory_path` 28-37; `_memory_instructions` 91-97: brain branch);
  - `agent_notes/memory/memory_backend.py` (register a brain backend at 45-48);
  - `agent_notes/memory/commands/notes.py` (`do_add` pointer at 34-38; list and show pointers).

  **Changes**:
  - Spec 10a–10l, in the order listed there.
  - Brain hooks are added after the sweep at `installer.py:298`, so the sweep does not remove them.
  - Brain hooks use explicit timeouts: 5 s for `brain-session-start` and `brain-prompt`, 30 s for `brain-session-end` (spec 10e).
  - No PreCompact or PostCompact hook is added for the brain (spec 7h).
  - Uninstall removes hooks and `Bash(agent-notes …)` entries. The brain folder and index are kept.

  **Acceptance**:
  - SC-001: the wizard and `config memory` both offer Brain (preview). A state file with `backend: brain` round-trips.
  - An existing state file with no `prompt_recall` key loads with `prompt_recall` true.
  - A state file with `backend: brain` read by the old code fails with the expected message (10c). Recorded, not fixed.
  - Install then uninstall leaves the brain folder on disk.
  - Existing memory tests in `tests/unit/services/test_memory_*.py` and `tests/unit/test_memory_dir_for_backend.py` pass unchanged.

- [x] **B07 Doctor checks** (Req 10k, 10l)

  **Files**:
  - `agent_notes/commands/doctor.py` (`_VALID_MEMORY_BACKENDS` 55; new checks after 147-156);
  - `tests/unit/commands/test_doctor_brain.py` (new).

  **Changes**:
  - Three checks per 10k, active only for `brain`. Each failure is one issue with a fix hint.

  **Acceptance**:
  - With the brain backend off, the doctor output is unchanged.
  - Each of the three failure cases gives exactly one issue.

## Phase D — Tests and demo (B08–B09)

- [x] **B08 Leak, poisoning and concurrency tests** (Req 9c–9f, 11e, 11f; SC-006, SC-008)

  **Files**:
  - `tests/functional/brain/test_leak.py`, `tests/functional/brain/test_poisoning.py`, `tests/functional/brain/test_concurrency.py` (new).

  **Changes**:
  - Leak test per 11e, through both hooks in two temporary repositories.
  - Poisoning test per 11f.
  - Concurrency per SC-006: four processes, 200 notes.
  - Hook exit test: every error path in `brain-session-start`, `brain-prompt` and `brain-session-end` exits 0 (7d).

  **Acceptance**:
  - SC-006, SC-008 and the hook exit test pass.

- [ ] **B09 Recall evaluation, demo script and owner run** (Req 11, 12; SC-011)

  **Files**:
  - `tests/eval/brain/questions.yaml` (new; the owner writes at least 20 entries);
  - `scripts/dev/brain-eval` (new; hit@5 for brain and for the keyword baseline);
  - `docs/BRAIN-DEMO.md` (new; the 11a script and a results section).

  **Actions**:
  - The owner writes the question set (11c, 11d) and runs the 11a script, recording each step (11b).
  - Apply the Requirement 12 gate and write the result into this ticket's note.

  **Acceptance**:
  - SC-011: every step has a result, and the gate outcome (build Phase 2, change direction, or iterate) is recorded.
  - No Phase 2 ticket is created until the owner accepts the demo.

## Dependencies

| Ticket | Depends on |
|---|---|
| B01 | — |
| B02 | — |
| B03 | B01 |
| B04 | B01, B02, B03 |
| B05 | B02, B03, B04 |
| B06 | B04, B05 |
| B07 | B06 |
| B08 | B05, B06 |
| B09 | B06, B07, B08 |

**Order:**
1. B01 and B02 in parallel.
2. B03, then B04.
3. B05, after the transcript content-block shape is confirmed against a real transcript.
4. B06, then B07.
5. B08.
6. B09 last. It needs the owner.

- [ ] **B10 Bind a project slug to its first-seen repository root** (Req 9a-1; deferred)

  **Design note**:
  - Keep `<brain>/.projects.json` mapping slug to the first repository root that used it, written under the index lock discipline.
  - A different root presenting a known slug gets recall limited to `_global`, writes and digests in `<slug>~<8-hex of root>/`.
  - `brain status` lists each collision.
  - Touches `commands/brain.py` (add, search, recall, status), `brain/hooks.py`, `brain/digest.py` and the index scope filter.
  - Open question: a repository that moved (new path, same remote) looks like a collision; decide how a person rebinds it.

- [ ] **B11 Pseudo-terminal spoofing of the TTY check** (Req 9c-1; deferred): a process on a pty passes the check for `--source user` and `--project`; it is a heuristic, not a boundary. Decide whether to require a confirmation the agent cannot type.
- [ ] **B12 `_global/` notes written before the gate are trusted** (Req 9c-1; deferred): a note already in `_global/` from an earlier build is indexed without proof of who wrote it; offer a one-time review or a migration listing.
- [ ] **B13 Session-type crowding** (Req 6; deferred): many session notes can fill the recall limit and push out decisions and patterns; cap sessions per recall (the `max_sessions` knob exists) and test it at scale.
- [ ] **B14 Note file modes** (Req 9; deferred): note files in the vault are written 0644; decide whether the brain folder should be owner-only.
- [ ] **B15 Absolute form of the `Read(<brain>/**)` allow entry** (Req 10f; needs a check): confirm against the Claude Code permissions documentation whether `Read(/abs/path/**)` means an absolute path or a path relative to the project root (the documented form for an absolute path may be `//abs/path`), and fix the entry if it does not.
