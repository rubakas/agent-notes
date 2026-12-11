# 016 — Single Review Command: Tasks

This is the ticket index for `spec.md`. Requirement and Success Criteria numbers refer to `spec.md`.

- Paths are relative to the agent-notes repo root, unless they start with `~/code/claude/` (hand-maintained source; never edited or deleted by this work), `~/.claude/` or `~/.config/`.
- Each ticket ends green: `uv run pytest tests/ -q`, `uv run python -m agent_notes build`, `uv run python -m agent_notes validate`.
- No ticket opens `~/code/claude/skills/pr-review/repos/` or any per-repository file. `skills/branch-review/scripts/lib/credentialPatterns.mjs` is copied byte for byte and not read.
- Owner steps (Requirement 15, steps 2 to 10) are done by the owner. No agent runs them.
- Q1 to Q10 are resolved (owner, 2026-12-09; see `spec.md`, Resolved questions). Fork rule (decision 7) and effort (decision 8) are in T03 and T06.

## Phase A — Preserve and move (T01–T04)

- [x] **T01 Preserve the engine in the branch** (Req 15 step 1; Risks)
  - Files: `agent_notes/data/skills/review/` (new; copy target).
  - Changes: copy every file of the Req 6 mapping from `~/code/claude/`, unedited. Skip `skills/pr-review/repos/` entirely. Record the SHA-256 of each copy in the ticket note.
  - Acceptance: each SHA-256 equals its source (`shasum -a 256`). No copy of `repos/` exists under `agent_notes/`.

- [x] **T02 Skill tree and engine move** (Req 1, 4, 6)
  - Files: `agent_notes/data/skills/review/` with `SKILL.md` (skeleton; body in T05), `references/` (new `capture.md`, `engine.md`, `output.md`, `pr-mode.md`, `loop-mode.md`, `standards-spec.md`; moved `prompts/` (8) and `schemas/` (2)), `scripts/` (`capture.mjs`, `check.mjs`, `lib/reviewCapture.mjs`, `lib/credentialPatterns.mjs`, `pr/*`), `engine/` (`review.template.js`, `build.mjs`, generated `review.js`), `SMELLS.md`; `tests/node/review/` (eight `*.test.mjs` and `fixtures/`).
  - Changes: apply the Req 6 mapping. `/branch-review` becomes `/review`; af wording removed from the meta description (Req 4c). `build.mjs` writes `engine/review.js` (Req 4b). Remove the dangling `references/codex.md` reference at `check.mjs:8`.
  - Acceptance: `node agent_notes/data/skills/review/engine/build.mjs --check` exits 0. `lib/credentialPatterns.mjs` SHA-256 equals the source. The equivalence test passes for the five af steps. `agent-notes build` copies `review/` to `dist/skills/`.

- [x] **T03 Standards and Spec steps** (Req 3; Q3)
  - Files: `references/prompts/standards.md` and `spec.md` (new); `engine/review.template.js` (phases, `MODELS`, `SCHEMAS`, coverage loop); `scripts/check.mjs` (`AXES`, line 189, gains `standards` and `spec`); `tests/node/review/equivalence.test.mjs` (scoped to the five af steps); `tests/node/review/verdict.test.mjs` (new cases).
  - Changes: both prompts emit the `findings.json` shape, so verify adjudicates them. Both run beside the review steps; verify waits for them. Verdict rules unchanged. Effort: Standards and Spec run at `high` (Req 7c). Check whether the Workflow tool accepts a per-step effort (TBD (verify)). If it does, pass `high`. If it does not, record the gap in the ticket note. The owner decides the next step. No agent copies are created.
  - Acceptance: SC-009 (coverage names both axes). SC-008 (blocking fixture and failed-Standards fixture print their verdict lines). The af prompts are byte-identical to their T02 copies. The per-step effort result, pass or gap, is recorded in the ticket note.

- [x] **T04 The `review-step` agent** (Req 7)
  - Files: `agent_notes/data/agents/review-step.md` (new; body from the hand copy, `review-step.md:8`); `agent_notes/data/agents/agents.yaml` (new entry: tools `Read, Grep, Glob`, `omitClaudeMd: true`; role proposed `scout`, TBD (verify) against model resolution).
  - Changes: `reviewer` and `analyst` are unchanged and reused.
  - Acceptance: `agent-notes build` places `review-step` once per Claude install. No file under `agent_notes/` defines `standards-reviewer` or `spec-analyst`. `agent-notes validate` passes.

## Phase B — Modes, state and metadata (T05–T08)

- [x] **T05 Router and argument grammar** (Req 1b, 2, 5, 8a–8b)
  - Files: `SKILL.md` (frontmatter from Req 1b; grammar table; pre-flight; shared rules; answer shape); `references/capture.md`, `engine.md`, `output.md`, `standards-spec.md` (content).
  - Changes: grammar from Req 2, including `loop tick`. Pre-flight: `node` always, `gh` only for PR mode, the Workflow tool; each stop names the missing tool (Req 5a–5c). The read-only rule and the other-CLI stop (Req 5e) are stated in SKILL.md.
  - Acceptance: `agent-notes validate` passes for `review`, SKILL.md at most 250 lines (SC-011). Each grammar row is exercised in T10.

- [x] **T06 PR mode and per-repository config** (Req 8c–8f; Q4, Q5)
  - Files: `references/pr-mode.md`; `scripts/pr/state.mjs` (the `<skill dir>/repos/` lookup at line 181 is replaced by the `--config` value); `tests/node/review/state.test.mjs`.
  - Changes: config is `~/.config/agent-notes/review/repos/<owner>__<repo>.json` (proposed), passed as `--config`. The rspec schema-drift step becomes config key `schemaCheck` (proposed). PR output paths unchanged (Q4). Fork rule (decision 7, Req 8c): detect a fork PR with `isCrossRepository` from `gh pr view --json` (TBD (verify) against the `gh` calls in `state.mjs`). For a fork PR, skip `suite` and `lint` unless the config sets `runChecksOnForks: true`, and write "checks skipped" with the reason into the report.
  - Acceptance: `state.mjs scan` with a missing `--config` exits 2 and prints that path (`state.mjs:183`). No path under the repo is read for config. Fork-PR fixture (a PR whose head repository differs from its base): with no `runChecksOnForks` key, `suite` and `lint` do not run and the report shows the skip and its reason. With the key set to `true`, both run (SC-012). A same-repository fixture PR runs both with or without the key.

- [x] **T07 Loop mode** (Req 8g–8h)
  - Files: `references/loop-mode.md`.
  - Changes: `loop` creates one job with prompt `/review loop tick` at minute 7 of each hour and runs one tick now (`pr-review-loop/SKILL.md:14-17`). `loop stop` deletes only jobs with that prompt. `loop status` reads `tmp/pr-review/INDEX.md`.
  - Acceptance (in a session): `/review loop` creates one job, and a second call reports it. `/review loop stop` removes that job only. `/review loop status` prints the index summary, or "no review has run yet" when the index is absent.

- [x] **T08 Provenance and eval prompts** (Req 9, 11b–11d; Q6, Q8)
  - Files: `THIRD_PARTY_SKILLS.yaml` (lines 232-243 become the `review` entry); `tests/skill_evals/prompts.yaml` (lines 12, 14, 51-75, 201, 545 re-pointed; new `review` rows, at least 3 `should_trigger` and 1 `near_miss`); `tests/skill_evals/README.md` (lines 34-35, "Thirteen" becomes "Fourteen" if Q6 is accepted); `tests/skill_evals/test_runner_parse.py` (lines 55, 58, 84, 86).
  - Changes: provenance per Req 9, after the owner confirms Q8.
  - Acceptance: `uv run pytest tests/skill_evals -q` passes. `test_every_skill_has_a_provenance_decision` passes after T11.

## Phase C — Tests and CI (T09–T10)

- [x] **T09 Node tests in pytest and CI** (Req 12; Q10)
  - Files: `tests/integration/review/test_review_node.py` (new); `.github/workflows/validate.yml` (one `actions/setup-node` step before the pytest step).
  - Changes: the module runs `node --test` over `tests/node/review/*.test.mjs` (quoted glob, `README.md:76`) and `node agent_notes/data/skills/review/engine/build.mjs --check`. It fails when `node` is missing and never skips. Node 24 (decision, Q10). Check that the runner image accepts it (TBD (verify)).
  - Acceptance: `uv run pytest tests/integration/review -q` passes. A template edit without a rebuild fails the module (checked once, then reverted). TBD (verify): pytest collects the module under the current configuration.

- [ ] **T10 Verification before removal** (SC-002, SC-003, SC-004, SC-007, SC-008, SC-009, SC-011; Q1, Q9)
  - Files: `tests/fixtures/review/` (new; synthetic repositories for branch and range, plus a verdict fixture).
  - Changes: run branch, range, PR and loop modes on fixtures. PR mode uses a private test repository and a PR the owner opens (same-repository, so the fork rule does not apply). Live precedence test (Q1, Req 10a): install a development build, type `/review`, record which entry runs. If another `/review` wins, apply the `agent-review` fallback (Req 10b) before T11. Remove `stability: wip` (Q9). Measure the cost of one full run.
  - Acceptance: SC-002, SC-003, SC-004, SC-007, SC-008, SC-009, SC-011 and SC-012 pass. The Q1 result and the run cost are recorded in the ticket note.

- [x] **T14 Review quality gate** (Req 17; owner, 2026-12-09)
  - Files: `tests/eval/review/cases/<case>/{case.yaml,expected.yaml}` (four cases), `tests/eval/review/make_synthetic.py`, `scripts/dev/review-eval`, `specs/016-single-review-command/proof/README.md`, `tests/unit/scripts/test_review_eval.py`.
  - Changes: cases `brain-pre-fix` (`develop..ff625c1`, seven known defects) and three synthetic todo-app cases (`todo-auth-bypass`, `todo-injection`, `todo-hollow-test`) with decoys; a scorer that matches findings from either engine to the expected defects; a comparison with a PASS or FAIL line; a runbook for the lead.
  - Acceptance: the pytest module passes. The lead runs the reviews (three runs of each engine per case) and saves them under `proof/runs/`; `review-eval compare` prints PASS before T11 starts. Nothing in this ticket runs a review.

## Phase D — Removal, docs and migration (T11–T13)

- [x] **T11 Remove the old entries in the repo** (Req 9, 13d, 13e, 14). Built (spec 16r): the old skill and command are deleted, `rsi`, `refactoring-protocol`, the plugin list, the plugin README, the provenance file and the eval prompts are repointed, `.claude-plugin/skills/` is regenerated, and the review skill is stable. `tests/functional/commands/test_upgrade_replaces_old_review.py` proves the upgrade leaves one `/review`.
  - Files: delete `agent_notes/data/skills/code-review/` (after T02 moved `SMELLS.md`) and `agent_notes/data/commands/review.md`. Edit `agent_notes/data/plugin/claude.yaml` (line 6), `agent_notes/data/skills/rsi/SKILL.md` (lines 32, 43), `agent_notes/data/skills/refactoring-protocol/SKILL.md` (line 22), `.claude-plugin/README.md` (line 26, by hand). Regenerate `.claude-plugin/skills/` with `scripts/build-claude-plugin.sh`.
  - Acceptance: SC-005 returns no hits outside the allowed paths. `test_every_skill_has_a_provenance_decision` passes. `.claude-plugin/skills/code-review/` does not exist. `agent-notes build` and `validate` pass.

- [x] **T12 Docs and changelog** (Req 13). Built: README section `/review`, counts from the list commands (27 skills, 22 agents including `review-step` and `review-prove`), the agent table rows, the CHANGELOG entry under Unreleased.
  - Files: `README.md` (line 3, 20 becomes 21 subagents; lines 21 and 369, skill count checked; agent table row for `review-step`, lines 236-290); `CHANGELOG.md` (new entry under `## [Unreleased]`, line 5).
  - Changes: counts come from `agent-notes list skills` and `agent-notes list agents`. The CHANGELOG entry names the removed entries and points to Req 15. Historical entries and `docs/PLAN-1.2.0.md` are not edited.
  - Acceptance: README counts match the list commands.

- [ ] **T13 Owner migration and final verification** (Req 15; SC-001, SC-006, SC-010). Agent part built: the upgrade section in the README and the SC-010 test (a previous layout upgraded in a temporary HOME: one `/review`, no dangling link). Open: the owner part, SC-001 in a new session, and SC-006, which needs the owner's list outside the repo.
  - Files: none in the repo.
  - Agent part: prepare the SC-010 sandbox upgrade test (pre-change release into a temporary HOME, upgrade, list dangling links under `~/.claude`; harness TBD (verify) against spec 007). Run the SC-006 client-name gate against the owner's list, which stays outside the repo.
  - Owner part (Req 15, steps 2 to 10): install the release and check one `/review` entry (SC-001); remove the hand skill and agent links in the exact list; uninstall the `af` plugin; move the per-repository config files; archive `~/code/claude/` (not delete) once steps 2 and 3 pass.
  - Acceptance: SC-001 in a new session. SC-010 in the sandbox. SC-006 passes. The owner confirms the archive location.

## Gate follow-ups, as built

Changes made after the quality gate runs, each in its own commit on the branch; the requirement text is in `spec.md` (16j, 16k, 16l, 16m).

- Path recording: `review-eval record` finds the repository root from the paths and refuses an empty or absolute `file` (`score` refuses a real finding with no file).
- Parts: the partition builds parts from source files, tests follow their source; thresholds 3,000 source lines or 60 source files, target about 1,500 lines, spread evenly; provisional, raised from 1,500 / 25 / 800 after the gate measured a split at 1,585 lines at +40% tokens for no gain (16j).
- Confinement: every step prompt names the repository root; a step reports reads outside it; `check.mjs` and `review-eval reads` enforce it; a harness result file under `tool-results/toolu_*` is not a read (16k).
- Callers outside the change: the radius step answers a required `External callers` section, which correctness and security already receive; a short defect-class checklist in the correctness prompt (16m).
- One verify per defect: findings index, script merge, chunked verify, shorter verifier and spec/delivery output (16l).
- The caller list is complete or it is a finding: the radius step enumerates each kind of caller from the place that registers it, one line per registered caller with its registration, its path to the changed behaviour and its guard or `no guard`, and ends `N registered, N traced`; correctness treats a `no guard` line as a candidate finding and fewer traced than registered as a coverage gap (16m).
- Case bases are pinned commits and `materialise` refuses an empty range; three keyword lists were widened with phrases a real run used; `score` prints the title of a near miss on stderr.
- What each step reads: a pointer per step names the sections of the material it needs (16n).
- Optional defects (hardening points), alternate files for a defect, a decoy severity floor and a per-run `adjudication.yaml` in the scorer; state-exit-code D1 is optional (16o).

## Run directory, progress and legacy names, as built

Owner feedback after live runs (2026-12-10); requirements 18 to 20 in `spec.md`.

- Run directory: `<repo>/.claude/tmp/review/<run-id>/`, one constant in `scripts/runDir.mjs`; every path component checked; tests for symlinked and non-directory components, a tracked `.gitignore`, a tracked `.claude/` and `check-tree`. The recorded proof runs under `proof/runs/` are left as recorded (a few findings quote the old `.af-review` name; the tests over the recorded runs pass unchanged). The transpile-header notes naming a build that is not in this repository were rewritten in the legacy sweep, see below.
- PR mode writes, in full: the per-repository config `~/.config/agent-notes/review/repos/<owner>__<repo>.json` and `.landmines.md` (read, never written by the review); the ref `refs/pr-review/<n>` and the worktree `<root>/.worktrees/<n>` (in the session's repository); `<root>/tmp/pr-review/state.json` and `INDEX.md` (shared by all PRs and ticks); `<root>/tmp/<n>-review/<head8>/` (PR data, `plan.md`, `specs/`, `checks/` logs); `<root>/tmp/<n>-review/report-<date>-<head8>.md`; a `$TMPDIR/review.XXXXXX` copy of the plan and tickets for capture; and `<root>/.worktrees/<n>/.claude/tmp/review/<run-id>/` (the engine run, already under the new root). Not moved: the rest are records that live across ticks or in the session's repository and are not temporary files of a run, and putting them under a worktree would tie them to the worktree's life (`worktree remove` deletes them), need the review folder's `.gitignore` before capture creates it (an untracked file makes the worktree "dirty" for the next tick) and change `state.json`'s report paths. That is a redesign, not a rename.
- Progress: labels and log lines as in Requirement 19; `capture.mjs` returns `target`; SKILL.md and `references/engine.md` pass it (`#<n>` in PR mode).
- Legacy sweep: temp-dir prefixes, comments and headers reworded; the transpile-header notes in `reviewCapture.mjs` replaced by one provenance line; `THIRD_PARTY_SKILLS.yaml` holds the provenance; `docs/CLI_CAPABILITIES.md` `code-reviewer` is an OpenCode example and stays. No file of the skill directory was orphaned: every prompt, schema and reference is reached from `SKILL.md`, the engine build, a script or a test (reference-graph check; there is no `codex.md` and no synthesis prompt left).
- Upgrade: the shared `~/.agents/skills` mirror kept a dead `code-review` link when a second global install (a profile) still listed it. A dead mirror link is now nobody's claim (`install_cleanup.is_claimed`), with a test in `test_upgrade_replaces_old_review.py` and one in `test_install_cleanup_stale.py`. `build` and `regenerate` alone never remove a dropped entry; the README says to reinstall.

## The first live report, corrected, as built

Requirement 21 in `spec.md`.

- One verdict function: `verdictOfRun` (`scripts/check.mjs`) over `scripts/verdict.mjs` and `scripts/vocabulary.mjs`; `check.mjs verdict` and `report.mjs` print the same sentence; the engine inlines the vocabulary (`@@VOCABULARY@@`) and its last log line counts merged findings in the user's words.
- `report.mjs`: fenced reproduction, evidence without duplicates, code before test, `Evidence` and `Run` rows, `0 nit`, the dropped-claims sentence, and `--usage`, `--pr-dir`, `--date`.
- PR parity table (field, status): title, PR, Head, Base with the stack note, Mode, Checks with log paths: added. Computed verdict, Findings, Decisions: already there. Suite result with counts: the check's `detail` (the `Summary:` line) and its `log`. "Gates, owner questions": the `Decisions needed` section and `Follow-up`, in a different shape. `PR text`: missing, no step examines the title or description against the change.
- Tests: `tests/node/review/liveRun.test.mjs` on `tests/node/review/fixtures/live-run/`; the older verdict, evidence, pipeline, confinement, parts, symlink, engine, prove and report tests follow the new words.

## Status after the gate rounds (rounds A to D, `proof/README.md`)

Done: T01 to T09 and T14, and the follow-ups above (confinement, one verify per defect, external callers, parts thresholds, optional defects and adjudication in the scorer, per-step reads). The new engine's runs of rounds B to D have 0 reads outside the repository; the recorded results are in `proof/runs/round-*`.

Not done, in the order the owner works through them:

- [ ] **T10 Verification before removal.** Open ticket above. The gate should show: branch, range, PR and loop modes each print their verdict line on a fixture, and the Q1 precedence result and the run cost are written in the ticket note.
- [ ] **T11 to T13** (removal of the old entries, docs and changelog, owner migration). T11 and T12 are built (spec 16r), T13's agent part is built, its owner part and SC-006 are open. T10 (the live checks: precedence of `/review`, each mode on a fixture, the run cost) is not built.
- [ ] **T15 Evidence levels and the prove step.** Built (spec 16q); round E recorded one run per case, `proved` is still 0 (the prove agent could not be launched), so the criterion stays open. The verifier sets `evidence: run` only when it executed something; no recorded run has any (`proved` is 0 in every round). The gate should show: on the cases with a reproducible defect, `proved` above 0 with the command and its result named, and the union recall not lower.
- [ ] **T16 Adaptive security auditor** (the Cloudflare skill's approach). Built (spec 16p); round E recorded one run per case at expected severity, tokens within spread; the criterion stays open until three runs per case exist. The security step today reads one prompt for every change. The gate should show: a security-relevant case (todo-auth-bypass, todo-injection) found at expected severity at equal or lower tokens than the current step, and no decoy charged on the case with none.
- [ ] **T17 Depth tiers and budgets.** The cost of one review ranges from about 330k tokens (one small defect) to about 1.1M (the brain change, whole). The gate should show: a small change costs less than today's median for its case, a large one does not lose a defect it finds today, and `compare --against` passes the cost rule.
- [ ] **T18 Repository signals** (history, ownership and recent fixes fed to the finders). The gate should show: a case that has a history signal (a file with a later fix) finds its defect in more runs than today (stable defects up) with no new decoy.
- [ ] **T19 A case above 3,000 changed source lines.** The part thresholds (16j) are provisional until one exists. The gate should show: the split and the unsplit review of that case, with tokens, seconds and defects found, and the thresholds kept or moved on that evidence.

- [x] **T20 The owner's PR run, made deterministic** (spec Requirement 22): usage blocks, the engine copy in the run directory, `prepare.mjs`, report-name collisions, `init-config`, several PRs, `finish.mjs`, report counts from code with a retrying and repairing writeup, the check lock, and the report header fixes. Everything is built and tested; 22k (leaving the build inputs out of the shipped skill) is not done. Later rounds, built and tested: one count and the grouped summary (22l), no free text on command lines and a finish that always prints one JSON line (22m), one command order (22n), one stacked-on definition (22o), a visible setup failure (22p), standards from the base branch (22q), and the check lock rewritten with process groups, a mutex takeover and a per-command timeout (22i).

## Dependencies

| Ticket | Depends on |
|---|---|
| T01 | — |
| T02 | T01 |
| T03 | T02 |
| T04 | T02 |
| T05 | T02, T03 |
| T06 | T02 |
| T07 | T06 |
| T08 | T02 |
| T09 | T02, T03 |
| T10 | T03, T05, T06, T07, T08, T09 |
| T11 | T10 |
| T12 | T11 |
| T13 | T12 |
| T14 | T09 (the comparison gates T11 once the lead has run the reviews) |
| T15 | T10 |
| T16 | T10 |
| T17 | T10, T15 |
| T18 | T10 |
| T19 | T10 |

**Order:**
1. Owner answers Q1 and Q2. T01, then T02.
2. T03, T04, T06 and T08 after T02, in any order. T08 waits for the owner's answers on Q6 and Q8.
3. T05 after T03. T07 after T06. T09 after T03.
4. T10 after all of the above. The Q1 result and the Q9 change happen here.
5. T11 after T10. T12 after T11.
6. T13 last. The owner runs the migration steps, then archives `~/code/claude/`.
