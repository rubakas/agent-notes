# 016 — Single Review Command

**Feature Branch**: `feat/single-review-command`, cut from `develop`
**Created**: 2026-12-08
**Status**: Approved 2026-12-09
**Input**: The owner, 2026-12-08:
- "I don't remember have we finished the code-review workflow, because now I see a few / commands similar to each other, and I don't like it. there should be 1 commands for codereview/prreview/branchreview"
- "i guess af is dead since we migrated all to agent notes"

## Owner decisions

Proposed 2026-12-08, approved by the owner 2026-12-09.

1. **One command.** `/review` replaces all ten review entries: `code-review`, `standards-review`, `branch-review`, `dual-review`, `pr-review`, `pr-review-loop`, the `/review` command, `af:review`, `af:dual-review` and `af:review-engine`.
2. **The argument selects the mode.** No argument: the current branch against its base. A PR number or link: that PR. `since <ref>`: a range from a fixed point. `loop`: the hourly watcher over open PRs, with `loop stop` and `loop status`.
3. **One pipeline, not "dual".** The ported engine's dimensions (correctness, security, blast radius, test falsifiability, delivery) with independent verification and a computed verdict, plus Standards and Spec as two further dimensions. No side-by-side comparison of two reviews.
4. **The engine moves into agent-notes.** It moves from `/Users/en3e/code/claude/` into `agent_notes/data/skills/review/`, so it is versioned, tested and released. Per-repository config files move to a user-level folder outside the repo and are never committed.
5. **Removed after the move.** The agent-notes `code-review` skill and old `/review` command; the hand-made symlinks into `~/.claude`; the duplicate agents (`standards-reviewer`, `spec-analyst`, and `review-step` as a separate install). The `af` plugin is uninstalled by the owner, not by an agent.
6. **Review only.** The command never edits code and never posts to GitHub.
7. **Fork PRs (added 2026-12-09).** In PR mode, `suite` and `lint` do not run when the PR's head repository differs from its base repository, unless the repository's config sets `runChecksOnForks: true`. The report says checks were skipped and why (Requirement 8c).
8. **Effort (added 2026-12-09).** The Standards and Spec steps run at `high`, as the hand copies do (Requirement 7c).

Items marked **(proposed)** in the requirements take the owner-approved default as written. Items marked TBD (verify) are not yet checked.

## Resolved questions

The owner approved each recommended default on 2026-12-09. Each entry below is a decision.

- **Q1. Name collision.** Claude Code may resolve `/review` to a built-in command or to a plugin command before a user skill. Local files show an official `code-review` plugin command (`/code-review`) in the plugin cache, and no `review` command in the cache or marketplace (Investigation, "Name collisions"). Precedence is TBD (verify) in a live session.
  - Decision: keep `review`. T10 runs a live precedence test. If another `/review` wins, the skill is renamed to `agent-review` in one change: directory, `name:`, eval prompts and docs.
- **Q2. Agent for the workflow steps.** The engine starts each step with `agentType: 'review-step'` (`review.js:538`).
  - Decision: ship one read-only agent `review-step` from agent-notes (one install).
- **Q3. Spec and delivery overlap.** Both read the spec sources. The af `delivery` dimension classifies each requirement (`references/prompts/delivery.md`). The agent-notes Spec axis checks that "the code faithfully implements the originating issue" (`standards-review/SKILL.md:11`).
  - Decision: run both, as the owner's decision 3 names two dimensions. The writeup step merges duplicate findings. The report labels which dimension produced each finding.
- **Q4. Output of PR mode in the reviewed repo.** Today PR mode writes `tmp/`, `.worktrees/` and `refs/pr-review/*` into the reviewed repository (Investigation, "Output and state").
  - Decision: keep the current paths. This spec does not change PR output locations.
- **Q5. Config missing in PR mode.** Today the run stops and names the expected file (`state.mjs:183`).
  - Decision: keep the stop. Suite and lint commands are arbitrary shell lines, so there is no safe default.
- **Q6. Model invocation.** The skill runs a full pipeline and, in loop mode, creates a session cron job (`pr-review-loop/SKILL.md:15`).
  - Decision: `disable-model-invocation: true`, so only `/review` starts it. This makes `review` a user-only skill, as `security-audit` is (`tests/skill_evals/README.md:34`).
- **Q7. Other CLIs.** The Workflow tool is a Claude Code feature (Requirement 5).
  - Decision: Claude Code only. On OpenCode, which installs skills (`opencode.yaml:12`), the skill stops with a message. Codex and Copilot receive no skill.
  - Note (T02 fix): the install mirrors shipped skills into `~/.agents/skills`, which Codex reads. The build now skips a `stability: wip` skill, so `review` is kept out of that mirror until the release commit. After that the skill reaches every CLI that reads the mirror, and its pre-flight stop (no Workflow tool) is the only guard.
- **Q8. Provenance record.** The skill contains the agent-flows engine (owner's project) and the `code-review` smell baseline and procedure (third-party, `THIRD_PARTY_SKILLS.yaml:232-243`).
  - Decision: one third-party entry named `review`, with `upstream_path: skills/engineering/code-review` and the agent-flows origin in `local_modifications`.
- **Q9. Staged release.** `stability: wip` hides a component from the build and listings unless `AGENT_NOTES_ENABLE_WIP` names it (`services/stability.py:4-6`).
  - Decision: `stability: wip` during development, removed in the release commit after T10 passes.
  - Note (T02): `stability` was not an allowed SKILL.md frontmatter key in `skill_validation.py`, so `agent-notes validate` rejected it. The key was added to the allowed list. The registry already read it. `copy_skills` in the build did not honour it, so a wip skill reached `dist/` and the install; it now skips a wip skill unless `AGENT_NOTES_ENABLE_WIP` names it. While `review` is wip, build with `AGENT_NOTES_ENABLE_WIP=review` to test the install.
- **Q10. CI Node version.** The Node tests need Node on the runner, and `validate.yml` has no Node step.
  - Decision: `actions/setup-node` with Node 24, the version the README names for the test run (`~/code/claude/README.md:76`). T09 checks that the runner image accepts it (TBD (verify)).

## Investigation

Checked 2026-12-08 against the files named. Hand-maintained paths are under `/Users/en3e/code/claude/` (abbreviated `~/code/claude/`). Repository paths are relative to the agent-notes root. Line numbers are as read on that date.

### Today's review entries

| Entry | Source | How it reaches the session | Calls |
|---|---|---|---|
| `/review` command | `agent_notes/data/commands/review.md` | agent-notes install (`cli/claude.yaml:9`, `build.py:96-111`) | the `code-review` skill |
| `code-review` skill | `agent_notes/data/skills/code-review/` | agent-notes install | agents `reviewer` and `analyst` |
| `standards-review` | `~/code/claude/skills/standards-review/` | hand symlink (`README.md:93`) | agents `standards-reviewer` and `spec-analyst` |
| `branch-review` | `~/code/claude/skills/branch-review/` | hand symlink (`README.md:91`) | Workflow `workflows/review.js`, agent `review-step` |
| `dual-review` | `~/code/claude/skills/dual-review/` | hand symlink (`README.md:92`) | `/branch-review` and `standards-review`; optional `security-auditor`, `database-specialist` (`dual-review/SKILL.md:71-74`) |
| `pr-review` | `~/code/claude/skills/pr-review/` | hand symlink (`README.md:112`) | `dual-review` steps per PR |
| `pr-review-loop` | `~/code/claude/skills/pr-review-loop/` | hand symlink (`README.md:113`) | `CronCreate` with `7 * * * *` (`pr-review-loop/SKILL.md:15`) |
| `af:review`, `af:dual-review`, `af:reviewer`, `af:review-engine` | `~/.claude/plugins/cache/agent-flows/af/0.2.3/` | plugin | the same engine as `branch-review` |

Decision 1 counts ten entries: seven rows for skills and the command, and three `af` entries (`af:review`, `af:dual-review`, `af:review-engine`). The `af:reviewer` agent is removed with the plugin (Requirement 15, step 7).

Outside this repo, the official `code-review` plugin 1.0.1 is in the plugin cache (`~/.claude/plugins/cache/claude-plugins-official/code-review/1.0.1/commands/code-review.md`). Its command is `/code-review`, and its `allowed-tools` include `gh pr comment` (line 2). It is not part of this change.

### Name collisions

Verified from files:
- `agent_notes/data/skills/review` and `agent_notes/data/commands/review.md` do not exist before this change (Glob).
- The official plugin's command is `code-review` (cache path above).
- `agent-notes validate` checks duplicate names across agents and skills only (`validate.py:81`, `validate.py:164`). A command and a skill with the same name are not flagged.

TBD (verify): whether Claude Code resolves `/review` to a built-in or plugin command ahead of a user skill. The installed files do not show the precedence rule. Test in a live session during T10.

### Findings in the current code

1. `~/code/claude/skills/branch-review/scripts/check.mjs:8` says the Codex procedure is at `references/codex.md`. That file is not in the folder, and `~/code/claude/README.md:49` says Codex support was dropped. The reference is dangling.
2. `scripts/lib/*.mjs` headers say "GENERATED FILE - DO NOT EDIT" and name a generator that was dropped (`~/code/claude/README.md:54-55`).
3. `~/code/claude/skills/pr-review/SKILL.md:105` hard-codes a schema-drift check from one repository's CI workflow. A generic skill carries one repository's check. It moves to per-repository config.
4. `~/code/claude/skills/pr-review/scripts/run-checks.sh:34` runs the config's `suite` and `lint` lines with `zsh -c` inside the PR worktree. The commands are the PR's own code, executed on the owner's machine. The "Never" list in `pr-review/SKILL.md:16-22` does not mention this.
5. `state.mjs:181` looks up per-repository config at `<skill dir>/repos/`. Under a symlink install that is the source folder. Under a copy install it is inside `~/.claude`.
6. `~/code/claude/README.md:116` requires `/add-dir` for the engine path. The rule is TBD (verify).
7. `~/code/claude/workflows/review.js:5-7` names the engine `review` and says "Engine behind the af review skill ... run /branch-review". The text is generated from `engine/review-engine.template.js:2-5`.
8. `~/code/claude/skills/branch-review/engine/build.mjs:11` writes `workflows/review.js` two directories above the skill. A copy install does not copy that sibling folder (`build.py:90` copies the skill directory only).

### Ported copies compared with the originals

- `SMELLS.md`: `~/code/claude/skills/standards-review/SMELLS.md` and `agent_notes/data/skills/code-review/SMELLS.md` are 17 lines each and read identically. `cmp` confirmed them byte-identical in T01.
- `standards-review/SKILL.md` and `code-review/SKILL.md`: the procedure is the same. Differences are the agent names (`standards-reviewer` and `spec-analyst` for `reviewer` and `analyst`), the description ("use the `standards-reviewer` agent"), and the phrase "`spec-analyst` has no Bash" in step 1.
- `standards-reviewer.md` against agent-notes `reviewer` (`agents.yaml:33-41`): same description and tools. Model is pinned to `claude-sonnet-5-5` (role-based in agent-notes). Effort is `high` (`standards-reviewer.md:8`) against `medium` (`agents.yaml:38`).
- `spec-analyst.md` against agent-notes `analyst` (`agents.yaml:248-256`): same description and tools. Model is pinned to `claude-haiku-5-5` (role `scout` in agent-notes). Effort is `high` (`spec-analyst.md:9`) against `low` (`agents.yaml:253`).
- Agent bodies read the same as the rendered agent-notes templates. A byte comparison was not run. TBD (verify) in T04.

Decision consequence: reusing agent-notes `reviewer` and `analyst` lowers the effort of the Standards and Spec axes (Risks).

### Engine as it stands

- Entry: `review.js:489-493` requires `args = {runDir, plan?, hasSpecs}`.
- Models: `review.js:27-36` (`brief` haiku; `radius`, `falsifiability`, `delivery`, `correctness`, `security` sonnet; `verify`, `synthesis` opus).
- Order: Brief (`:575`). Then `radius` runs first and is required; `correctness` and `security` start after it. `falsifiability` runs in parallel with that group. `delivery` runs only when `hasSpecs` (`:580-596`). Then `verify` (required) and `synthesis` (`:598-618`).
- Failure: an optional step that fails leaves a marker and the run continues (`:547-560`). `radius` and `verify` end the run (`:567-573`).
- Result (the af engine; this skill's engine has no synthesis step and returns `{verify, delivery, coverage, report}`, see 16h): `{synthesis, verify, coverage, delivery?}` (`:621-638`). `coverage` lists `ran`, `failed` and `skipped` over five axes (`:626-632`).
- Verdict: `check.mjs computeVerdict` (`check.mjs:255-298`) counts confirmed or partial defects with `kind: defect` and scope not pre-existing. It reads `AXES` (`check.mjs:189`), which lists the five axes.
- Capture: `capture.mjs` writes `.af-review/<run-id>/` (`capture.mjs:66`, `:497-512`). The directory gets a `.gitignore` containing `*` (`:442-444`). A `.af-review` tracked by git is refused (`:422-431`).
- Input files: `--spec-file` and `--plan-file` must sit inside the repo or the temp directory (`:371-392`). `--spec` takes a GitHub reference only (`:307-309`).
- Baseline: with no `--base`, the merge-base with `origin/HEAD` is used, else `HEAD~1` (`reviewCapture.mjs:639-653`).
- Size cap: 65,536 characters per artefact (`reviewCapture.mjs:53`).
- `gh` runs only for `--spec` references (`reviewCapture.mjs:216`, `:333-336`). Timeouts come from `AF_REVIEW_GH_TIMEOUT_MS` (`:169`) and `AF_REVIEW_GIT_TIMEOUT_MS` (`:482`).

### agent-notes mechanisms this change depends on

- Skill assets: `build.py:88-91` copies each whole skill directory with `shutil.copytree`. Non-Markdown files ship, as `security-audit`'s `.cjs` files already do.
- Skill limits (`services/skill_validation.py`): SKILL.md at most 500 lines (`:21`) and 5000 estimated tokens at 3.5 bytes per token (`:22-23`, `:184-194`). The description is at most 1024 characters (`:24`, `:201-205`), warns above 250 (`:25`, `:208-212`), and warns without a "Use when" clause (`:215-218`). Reference files over 100 lines need a `## Contents` heading within the first 20 lines (`:26-27`, `:243-251`). Relative links must resolve (`:287`).
- Allowed frontmatter keys (`:29-35`): `name`, `description`, `argument-hint`, `disable-model-invocation`, `model`, `effort`, `group`, `requires_memory`, and others. Unknown keys are errors.
- Reserved skill names: `synced` and dot names (`config.py:76-80`).
- Provenance gate: `tests/plugins/test_skills.py:120-130` lists in-house skills. `:147-165` requires every skill directory to be in the manifest or in that list.
- Eval gate: each skill directory needs at least 3 `should_trigger` and 1 `near_miss` entries, and the file needs at least 100 entries (`tests/skill_evals/README.md:20-24`). Schema test runs in the normal suite.
- Commands: `cli/claude.yaml:9` maps `commands` to `commands/`. Install state records commands (`install_state_builder.py:196-203`) and cleanup covers them (`install_cleanup.py:24`). Stale command links after an upgrade rely on spec 007; TBD (verify) on an upgrade.
- Ownership: a symlink is owned only when its target is under `dist/` or a legacy dist path (`install_ownership.py:155-162`). Hand symlinks into `~/code/claude` are therefore never removed by install.
- CLI features: Claude Code has agents, skills and commands (`cli/claude.yaml:14-18`). Codex has agents only (`cli/codex.yaml:12-16`). Copilot has none (`cli/copilot.yaml`). OpenCode has agents and skills, no commands (`cli/opencode.yaml:11-14`).
- Plugin build: `scripts/build-claude-plugin.sh:23-34` removes `.claude-plugin/skills` and copies every name listed in `agent_notes/data/plugin/claude.yaml:4-24`. That list contains `code-review` (line 6). `.claude-plugin/README.md:26` also names it.
- CI: `.github/workflows/validate.yml:9-27`. Runner `ubuntu-latest`, Python 3.11 and 3.13, then `uv run pytest tests/ -v`, `uv run python -m agent_notes build` and `uv run python -m agent_notes validate`. No Node step.
- User-level config convention: `catalog_loader.py:19` uses `~/.config/agent-notes/models.yaml`.
- Counts in the README: 20 subagents (`README.md:3`), 27 skills (`README.md:21`, `:369`). The agent table is at `README.md:236-290`.

### Output and state (today)

- Branch and range mode: `<repo>/.af-review/<run-id>/` holds `material.md`, `diff.patch`, `commits.txt`, `changed-files.txt`, `history.txt`, `specs/`, `plan.md`, `tree-before.json`, `meta.json`, `out/` and `report.md`. The `.gitignore` inside the directory ignores all of it (`capture.mjs:163-168`, `:537-557`; `branch-review/SKILL.md:32-44`).
- PR mode, per PR:
  - state: `<repo>/tmp/pr-review/state.json` (`state.mjs:91-92`, `:14`);
  - index: `<repo>/tmp/pr-review/INDEX.md` (`state.mjs:499`);
  - worktree: `<repo>/.worktrees/<n>` (`state.mjs:281`; `pr-review/SKILL.md:56`);
  - ref: `refs/pr-review/<n>` fetched from `pull/<n>/head` (`pr-review/SKILL.md:55`);
  - review directory: `<repo>/tmp/<n>-review/<head8>/`, with `checks/` logs (`pr-review/SKILL.md:62`, `:102`);
  - capture run directory inside the worktree (`pr-review/SKILL.md:87-90`).
- The statement "nothing is written into the reviewed repo" is not true today. Branch mode writes a self-ignored `.af-review/`. PR mode writes `tmp/`, `.worktrees/` and refs, and runs the repo's suite. Whether `tmp/` is git-ignored in the reviewed repo is TBD (verify); the SKILL assumes it (`pr-review/SKILL.md:62`).
- Per-repository config today: `<skill dir>/repos/`, which holds three files. Their contents are not read by this spec.

### Hits to update (grep of the repo, excluding `specs/` and `.claude/`)

| File | Lines | Action |
|---|---|---|
| `agent_notes/data/skills/code-review/` | all | removed (Requirement 14) |
| `agent_notes/data/commands/review.md` | 3 | removed |
| `agent_notes/data/plugin/claude.yaml` | 6 | `code-review` becomes `review` |
| `THIRD_PARTY_SKILLS.yaml` | 232-243 | entry replaced (Requirement 9) |
| `agent_notes/data/skills/rsi/SKILL.md` | 32, 43 | `code-review/SMELLS.md` becomes `review/SMELLS.md` |
| `agent_notes/data/skills/refactoring-protocol/SKILL.md` | 22 | same |
| `.claude-plugin/README.md` | 26 | hand edit |
| `.claude-plugin/skills/code-review/` | all | regenerated by `scripts/build-claude-plugin.sh` (`:26-27`) |
| `tests/skill_evals/prompts.yaml` | 12, 14, 51-75, 201, 545 | rows re-pointed to `review`; user-only comment updated |
| `tests/skill_evals/README.md` | 34-35 | "Thirteen" becomes "Fourteen" if Q6 is accepted |
| `tests/skill_evals/test_runner_parse.py` | 55, 58, 84, 86 | fixture name changed |
| `README.md` | 3, 21, 236-290, 369 | counts and agent row (Requirement 13) |
| `CHANGELOG.md` | 5 (`## [Unreleased]`) | new entry; historical entries (84, 107, 148, 149, 154, 186) not edited |
| `docs/PLAN-1.2.0.md` | 258-769 | historical; not edited |

The names `dual-review`, `branch-review`, `pr-review`, `standards-review`, `af:review` and `af:dual-review` have no hits in the repo outside `specs/`, `.claude/`, `CHANGELOG.md` and `docs/PLAN-1.2.0.md`.

## Functional Requirements

### Requirement 1 — One entry: a skill named `review` (decisions 1, 6)

- **1a. Form.** The entry is a skill at `agent_notes/data/skills/review/`. No command file is added. The command `agent_notes/data/commands/review.md` is removed. A skill and a command with the same name risk two entries; how Claude Code lists them is TBD (verify) (Requirement 10c).
- **1b. Frontmatter (proposed).**

  ```yaml
  ---
  name: review
  description: "Reviews a branch, a PR or the changes since a ref, with independently verified findings and a computed verdict. Use when asked to review code or to watch open PRs. Review only: never edits code, never posts to GitHub."
  argument-hint: "[<PR number or URL> | since <ref> | loop [stop|status]]"
  group: process
  disable-model-invocation: true
  ---
  ```

  The description is about 220 characters, under the 250 warning and the 1024 limit (`skill_validation.py:24-25`). It contains "Use when" (`:215-218`).
- **1c. Model invocation.** `disable-model-invocation: true` (Q6).
- **1d. Read-only.** The SKILL says the command never edits code and never posts. Enforcement today is prose only. Whether `allowed-tools` can restrict tools is TBD (verify). The af step agent `review-step` has no Write, Edit or Bash tool (`review-step.md:4`). The `reviewer` agent has Bash (`agents.yaml:40`), so its brief repeats the rule.
- **1e. Development stability.** `stability: wip` is set during development (Q9). The release commit removes it.

### Requirement 2 — Argument grammar (decision 2)

| Input | Mode | Resolution |
|---|---|---|
| empty | branch | `capture.mjs` with no `--base`, so the baseline is derived (`reviewCapture.mjs:639-653`) |
| `^[1-9][0-9]*$` | PR | PR number in the session's repository |
| `https://github.com/<o>/<r>/pull/<n>` | PR | `<o>/<r>` must equal the session's repository, or the run stops and names the other repository (`pr-review/SKILL.md:28`) |
| `since <ref>` | range | `<ref>` must match `^[A-Za-z0-9._/#:~^@+-]+$` (`branch-review/SKILL.md:20`); the diff is `<ref>...HEAD` (`standards-review/SKILL.md:23`) |
| `loop` | loop start | Requirement 8 |
| `loop stop`, `loop status` | loop control | Requirement 8 |
| `loop tick` | scheduled tick | internal form written into the cron job prompt (Requirement 8h). A typed `tick` cannot be told apart from the job's own prompt, so the skill runs it as the same read-only tick instead of refusing it (T07) |
| anything else | refused | prints the grammar and stops |

Ambiguity rules:
- A bare word other than `since` or `loop` stops with "did you mean `/review since <word>`?". A bare word is never read as a branch.
- A bare integer is always a PR number, even when a branch of that name exists (`pr-review/SKILL.md:28` accepts only a link or a bare number).
- `#123` is refused. It may be an issue or a PR.
- An issue link (`/issues/`) and a link to another host are refused.
- `since` with no ref, or with more than one ref, is refused.
- A ref starting with `-` is refused (`capture.mjs:298` relies on `rejectBaseline`).
- Arguments split on spaces. Quoted arguments are not supported (proposed).

### Requirement 3 — One pipeline (decision 3)

| Dimension | Step | Agent | Verified |
|---|---|---|---|
| Correctness | `correctness` (af prompt) | `review-step` | yes |
| Security | `security` (af prompt) | `review-step` | yes |
| Blast radius | `radius` (af prompt, required) | `review-step` | yes |
| Test falsifiability | `falsifiability` (af prompt) | `review-step` | yes |
| Delivery | `delivery` (af prompt; only with spec sources) | `review-step` | yes |
| Standards | `standards` (new prompt) | `reviewer` | yes |
| Spec | `spec` (new prompt) | `analyst` | yes |

Brief and verify keep their af roles. The Brief step is `review-step` at haiku. Verify is opus. The af prose synthesis step is dropped: the writeup step replaces it. Every step's model and effort come from one table in the engine (`STEPS`), because an agent with no model inherits the session's model: brief haiku (no effort); radius, standards and writeup sonnet at medium; falsifiability, spec and delivery sonnet at high; correctness, security and verify opus at high. The two steps that find behavioural defects get the strongest tier because the baseline showed a single-run recall of 55-70% on a real change with them on sonnet. There is no args override.

- **3a. Standards and Spec are workflow steps.** Each gets a prompt in `references/prompts/`. Each emits findings in the `findings.json` schema, so verify adjudicates them like the other dimensions. `check.mjs` `AXES` (`:189`) and the `coverage` loop (`review.js:627`) gain `standards` and `spec`.
- **3b. Standards brief.** The SKILL finds the repository's standards files as `standards-review/SKILL.md:36-38` does, and passes the list into the Standards prompt. The prompt pastes `SMELLS.md` in full, as `standards-review/SKILL.md:52` does today.
- **3c. Agents.** The Standards and Spec steps use the agent-notes `reviewer` and `analyst`, with no copies (Requirement 7). Whether the Workflow tool accepts those agent types is TBD (verify).
- **3d. Dropped.** The optional third agents in `dual-review/SKILL.md:71-74` (`security-auditor`, `database-specialist`) are not part of the pipeline. The five af dimensions cover security and data shape. The owner can still invoke those agents by hand (proposed).
- **3e. Verdict.** `check.mjs verdict` keeps its rules. Its coverage now includes `standards` and `spec`. A failed Standards or Spec step makes the verdict "Readiness not established" (`check.mjs:271-278`).
- **3f. No comparison.** The output has no side-by-side table of two reviews (decision 3). The report format is Requirement 16.

### Requirement 4 — Engine location and build (decision 4)

- **4a. Location.** The engine moves under `agent_notes/data/skills/review/` (Requirement 6).
- **4b. Output path.** `engine/build.mjs` writes `engine/review.js` inside the skill directory. The current output path is `workflows/review.js`, two directories above the skill (`build.mjs:11`). The new `scriptPath` is `<skill dir>/engine/review.js`. The engine then no longer needs a sibling `workflows/` folder, which a copy install does not provide (`build.py:90`). The current SKILL climbs two levels from its `realpath` (`branch-review/SKILL.md:32`); the new one does not.
- **4c. Template rename.** `engine/review-engine.template.js` becomes `engine/review.template.js`, and its meta text names the skill `review` (`review-engine.template.js:2-5`). The rename keeps `review-engine` out of the names gate (SC-005).
- **4d. Engine access.** The rule for Workflow access to a skill directory is TBD (verify). The README's `/add-dir` requirement (`README.md:116`) applies to the old path only.
- **4e. Parity test.** `tests/node/review/equivalence.test.mjs` compares the five af steps to the original engine (`README.md:66-68`). Its comparison is scoped to those five steps. The added Standards and Spec prompts are checked by their own tests.
- **4f. Build check.** `node engine/build.mjs --check` exits 1 when `engine/review.js` is stale (`README.md:63`). The check runs in the test wrapper (Requirement 12).

### Requirement 5 — Runtime and CLI support (proposed unless noted)

- **5a. Node.** `check.mjs` requires Node 18 or later (`check.mjs:3`). The tests are run as in `README.md:73-76`. Behaviour when `node` is missing is TBD (verify). Proposed: the SKILL's step 0 runs `command -v node` and stops with a message naming the install step.
- **5b. gh.** `gh` is needed for PR mode (`state.mjs:64`, `:179`, `:286`, `:372`) and for `--spec` references (`reviewCapture.mjs:216`). Branch and range mode with no `--spec` does not call `gh`. Behaviour when `gh` is missing is TBD (verify). Proposed: step 0 checks `command -v gh` only when the mode is PR.
- **5c. Workflow tool.** When the Workflow tool is absent, the SKILL stops and tells the user that workflows must be enabled. It does not review inline (`branch-review/SKILL.md:33`). Kept.
- **5d. Shell.** `run-checks.sh` and `in-worktree.sh` start with `#!/bin/zsh` (`run-checks.sh:1`, `in-worktree.sh:1`). PR mode needs zsh.
- **5e. Other CLIs (Q7).** Claude Code only. On OpenCode the skill stops at step 0 with a message naming the Workflow tool. Codex and Copilot get no skill. The agents `reviewer` and `analyst` are still installed for Codex by agent-notes (`cli/codex.yaml:13`).

### Requirement 6 — File layout and size limits (decision 4)

Target tree (proposed):

```
agent_notes/data/skills/review/
  SKILL.md                       router: grammar, pre-flight, shared rules, answer shape
  SMELLS.md                      moved, unedited
  engine/
    review.template.js           moved from engine/review-engine.template.js (renamed)
    build.mjs                    moved; output path changed (Requirement 4b)
    review.js                    generated and committed
  references/
    capture.md                   branch and range capture arguments and input rules
    engine.md                    starting the Workflow, arguments, out/ files
    output.md                    output file sections, verdict line handling, the answer
    pr-mode.md                   PR mode, steps 1-9
    loop-mode.md                 loop start, stop and status
    standards-spec.md            spec-source search and Standards sources
    prompts/                     8 af prompts, moved; standards.md and spec.md, new
    schemas/                     findings.json and delivery.json, moved
  scripts/
    capture.mjs, check.mjs       moved
    lib/reviewCapture.mjs        moved, byte copy
    lib/credentialPatterns.mjs   moved, byte copy (not read by this spec)
    pr/state.mjs, pr/comments-digest.mjs, pr/run-checks.sh, pr/in-worktree.sh   moved
```

Tests live at `tests/node/review/` in the repo, not in the skill directory, so they are not copied by `build.py:90`. The original engine kept as a fixture moves to `tests/node/review/fixtures/`.

Mapping, file by file:

| Current path (`~/code/claude/…`) | New path (`agent_notes/data/skills/review/…` unless marked) | Status |
|---|---|---|
| `skills/branch-review/SKILL.md` | `SKILL.md` and `references/engine.md`, `references/capture.md` | merged |
| `skills/dual-review/SKILL.md` | `references/output.md` (steps 8 and 9); steps 1-3 and 5 into `capture.md`, `pr-mode.md`; the comparison step dropped | merged, partly dropped |
| `skills/standards-review/SKILL.md` | `references/standards-spec.md` | merged; agent names changed |
| `skills/standards-review/SMELLS.md` | `SMELLS.md` | kept (identical on read) |
| `skills/pr-review/SKILL.md` | `SKILL.md` (grammar, "Never") and `references/pr-mode.md` | merged; the rspec check moves to per-repository config |
| `skills/pr-review-loop/SKILL.md` | `references/loop-mode.md` | merged |
| `skills/branch-review/references/prompts/{brief,correctness,security,radius,falsifiability,delivery,verify}.md` (7; `synthesis.md` is not carried) | `references/prompts/` (same names) | kept; the `/branch-review` wording changed |
| `skills/branch-review/references/schemas/{findings,delivery}.json` | `references/schemas/` | kept |
| (new) | `references/prompts/standards.md`, `references/prompts/spec.md` | new |
| `skills/branch-review/scripts/capture.mjs` | `scripts/capture.mjs` | kept |
| `skills/branch-review/scripts/check.mjs` | `scripts/check.mjs` | kept; `AXES` extended; `codex.md` reference removed |
| `skills/branch-review/scripts/lib/reviewCapture.mjs` | `scripts/lib/reviewCapture.mjs` | kept, byte copy |
| `skills/branch-review/scripts/lib/credentialPatterns.mjs` | `scripts/lib/credentialPatterns.mjs` | kept, byte copy; not read |
| `skills/branch-review/engine/review-engine.template.js` | `engine/review.template.js` | renamed; text changed |
| `skills/branch-review/engine/build.mjs` | `engine/build.mjs` | kept; output path changed |
| `workflows/review.js` (generated) | `engine/review.js` (generated) | regenerated |
| `skills/branch-review/tests/*.test.mjs` (8 files) | `tests/node/review/` (repo level) | moved; paths changed |
| `skills/branch-review/tests/fixtures/agent-flows-review-engine@d746331.js` | `tests/node/review/fixtures/` | moved, unedited |
| `skills/pr-review/scripts/state.mjs` | `scripts/pr/state.mjs` | kept; config path becomes `--config` only |
| `skills/pr-review/scripts/comments-digest.mjs` | `scripts/pr/comments-digest.mjs` | kept |
| `skills/pr-review/scripts/run-checks.sh` | `scripts/pr/run-checks.sh` | kept |
| `skills/pr-review/scripts/in-worktree.sh` | `scripts/pr/in-worktree.sh` | kept |
| `skills/pr-review/tests/state.test.mjs`, `scripts.test.mjs` | `tests/node/review/` | moved |
| `skills/pr-review/repos/` (three per-repository config files) | `~/.config/agent-notes/review/repos/` (outside the repo) | moved by the owner (Requirement 8); not opened by this spec |
| `agents/review-step.md` | `agent_notes/data/agents/review-step.md` plus an `agents.yaml` entry | kept as one agent (Requirement 7) |
| `agents/standards-reviewer.md` | none; agent-notes `reviewer` | dropped |
| `agents/spec-analyst.md` | none; agent-notes `analyst` | dropped |
| `README.md` | content moved into `SKILL.md` and this spec | dropped |
| `workflows/` symlink for `~/.claude` | none | dropped |
| agent-notes `data/skills/code-review/SKILL.md` | none | removed |
| agent-notes `data/skills/code-review/SMELLS.md` | `SMELLS.md` | moved |
| agent-notes `data/commands/review.md` | none | removed |

Size rules:
- **6a.** `SKILL.md` is at most 250 lines (proposed; the hard limit is 500, `skill_validation.py:21`) and well under 5000 estimated tokens (`:22`). The current five hand-made SKILL.md files total 422 lines. T02 measures the merged text.
- **6b.** Each reference file over 100 lines starts with a `## Contents` heading in its first 20 lines (`:26-27`).
- **6c.** Every relative link in `SKILL.md` and the references resolves (`:287`).

### Requirement 7 — Agents (decision 5; Q2)

- **7a. Installed agents after the change.** `reviewer` and `analyst` (existing), and `review-step` (new). `review-step` has the tools of the hand copy: `Read, Grep, Glob`, with `omitClaudeMd: true` (`review-step.md:4-5`). Its prompt is the one line in `review-step.md:8`.
- **7b. No second install.** The hand copies `standards-reviewer.md`, `spec-analyst.md` and `review-step.md` are removed (Requirement 15).
- **7c. Effort (decision 8).** The Standards and Spec steps run at `high`, as the hand copies do (`standards-reviewer.md:8`, `spec-analyst.md:9`). They use agent-notes `reviewer` and `analyst`, whose agent-level effort is `medium` and `low` (`agents.yaml:38`, `:253`). T03 checks whether the Workflow tool accepts a per-step effort (TBD (verify)) and passes `high` if it does. If it does not, T03 records the gap, and the owner decides (Risks).
  - **Result (T03).** The step options the engine passes to `agent()` are `agentType`, `label`, `phase`, `model` and `schema` (`engine/review.template.js`), and no file of the engine or its README names an effort option. Standards and Spec therefore run at the agent-level effort (`medium` and `low`). No agent copy was made, and the owner decides (Risks).
- **7d. Role.** Whether a workflow step's explicit `model` overrides the agent's role model is TBD (verify). `review.js:538` passes `model`.
- **7e. Counts.** Agent count goes from 20 to 21 (`README.md:3`). No test counts agents by number; the full suite passes with 21 (T04). The rendered `review-step` carries the shared rules block, which a test requires of every Claude agent.

### Requirement 8 — Modes, state and output (decisions 2, 4; Q4, Q5)

- **8a. Branch mode.** Capture, then the Workflow, then the checks and report (`branch-review/SKILL.md:12-56`). Output stays in `<repo>/.claude/tmp/review/<run-id>/` (Requirement 18; it was `.af-review/<run-id>/` when this was investigated).
- **8b. Range mode.** Same as branch mode, with `--base <ref>` set to the `since` ref.
- **8c. PR mode.** The steps of `pr-review/SKILL.md:24-126`, with these changes:
  - config is read from `~/.config/agent-notes/review/repos/<owner>__<repo>.json`, and the notes file beside it. The lookup is passed as `--config` (`state.mjs:510-512`);
  - the rspec schema-drift step is a per-repository config key, not text in the skill;
  - the "Never" list adds: `suite` and `lint` commands run the PR's own code, they come only from the owner's config, and they do not run on a fork PR unless the config sets `runChecksOnForks: true`.
  - **Fork rule (decision 7).** A fork PR is one whose head repository differs from its base repository. For such a PR, `setup`, `suite` and `lint` are skipped unless `runChecksOnForks: true` is set in the per-repository config. The decision lives in `run-checks.sh`, which needs an explicit `--fork` or `--same-repo` and exits 2 without it; `state.mjs` prints the full argv. An unknown origin (`isCrossRepository` anything but `false`) is a fork. The report then says that checks were skipped and why. Fork detection uses `isCrossRepository`, a JSON field of both `gh pr list` and `gh pr view` (checked in `gh`'s own field list, T06); `state.mjs` reports it as `fork` on each PR to review, and `run-checks.sh --fork` applies the rule.
  - **Fork rule, Standards and Spec steps (added 2026-12-09).** On a fork PR the Standards and Spec steps run as the read-only `review-step` agent (tools Read, Grep, Glob) instead of `reviewer` and `analyst`, which have Bash. The engine picks the agent from its `noCommands` arg; `state.mjs` prints `fork` for every PR the skill acts on, and the SKILL copies it. The Standards brief says the same in words. On a same-repository change `reviewer` and `analyst` run, and the linter may be run.
- **8d. Config location (proposed).** `~/.config/agent-notes/review/repos/` mirrors `catalog_loader.py:19`. The folder is outside every repo. No copy is written under any repo.
- **8e. Missing config.** The run stops and prints the path it expected (`state.mjs:183`) (Q5).
- **8f. PR output.** Unchanged paths (Q4): `tmp/<n>-review/<head8>/`, `.worktrees/<n>`, `refs/pr-review/<n>`, `tmp/pr-review/state.json`, `tmp/pr-review/INDEX.md`.
- **8g. Loop mode.** `loop` runs the no-argument PR tick on the hourly schedule (`pr-review-loop/SKILL.md:15`) and runs one tick now (`:17`). `loop stop` deletes the job whose prompt is `/review loop tick`, and `loop status` reads `tmp/pr-review/INDEX.md` (`:26`). The job exists only in the session and expires after 30 days (`README.md:105`).
- **8h. Scheduled prompt.** The cron prompt becomes `/review loop tick` (proposed), so the job is distinguishable from user jobs. A `tick` argument is added to the grammar as an internal form, refused for users (proposed).

### Requirement 9 — Provenance (Q8)

- **9a.** Remove the `code-review` entry (`THIRD_PARTY_SKILLS.yaml:232-243`). Add a `review` entry with the fields the other entries use (`upstream_path`, `upstream_applied`, `local_modifications`). `upstream_path` is `skills/engineering/code-review`. `local_modifications` records the agent-flows origin (commit `d746331`, plugin 0.2.3, `~/code/claude/README.md:30-31`) and each change in this spec.
- **9b.** `tests/plugins/test_skills.py:147-165` passes only when `review` is in the manifest and `code-review` is not on disk or in the manifest.
- **9c.** `review` is not added to `IN_HOUSE_SKILLS`. That set is for skills with no upstream (Q8).

### Requirement 10 — Name and collision (Q1)

- **10a.** The name is `review` (decision 1). T10 tests precedence against built-in and plugin commands in a live session (TBD (verify)).
- **10b.** If precedence fails, the fallback `agent-review` applies (approved 2026-12-09). The rename touches the directory, `name:`, the eval prompts, the `claude.yaml` entry and the docs in Requirement 13.
- **10c.** Commands are not in the duplicate-name check (`validate.py:81`, `:164`). The old command is removed in the same release as the skill is added, so the session never lists two `/review` entries after the release is installed.
- **10d.** The engine's workflow name is also `review` (`review.js:5`). Whether the Workflow tool registers workflows by name in the same space as skills is TBD (verify).

### Requirement 11 — Validation and evals

- **11a.** `agent-notes validate` passes for `review`: frontmatter keys (Requirement 1b), size (Requirement 6), description (Requirement 1b).
- **11b. Evals.** `tests/skill_evals/prompts.yaml` gets, for `review`:
  - at least 3 `should_trigger` entries, as slash invocations: `/review`, `/review 123`, `/review since main` (`skill_evals/README.md:38`);
  - at least 1 `near_miss` entry, a natural request routed elsewhere (proposed: "quick quality pass on this file" routes to the `reviewer` agent, as the current code-review near-miss does at `prompts.yaml:71`).
- **11c.** The six current `code-review` rows (`prompts.yaml:51-75`), the `git` near-miss at `:201` and the `security-audit` near-miss at `:545` name `review` or the `reviewer` agent.
- **11d.** The user-only list in `prompts.yaml:12` and `skill_evals/README.md:34` gains `review`.

### Requirement 12 — Node tests in CI (decision; Q10)

- **12a.** A new pytest module `tests/integration/review/test_review_node.py` runs `node --test` over `tests/node/review/*.test.mjs` (quoted glob, `README.md:76`) and `node engine/build.mjs --check`. It fails when `node` is absent; it does not skip.
- **12b.** `.github/workflows/validate.yml` gains an `actions/setup-node` step with Node 24, before the pytest step. The other steps (`validate.yml:15-27`) are unchanged.
- **12c.** pytest collects the new module: `pyproject.toml` sets `testpaths = ["tests"]` (resolved in T09).

### Requirement 13 — Docs and metadata (decision 1)

- **13a. README.** Agent count 20 becomes 21 (`README.md:3`). Skill count stays 27 if one skill is added and one removed (`README.md:21`, `:369`), TBD (verify) with `agent-notes list skills`. The agent table gets a `review-step` row (`README.md:236-290`). The README has no `code-review` hit.
- **13b. CHANGELOG.** A new entry under `## [Unreleased]` (`CHANGELOG.md:5`) names the removed entries, the new command and the migration steps (Requirement 15). Historical entries are not edited.
- **13c. Skill evals README.** "Thirteen" becomes "Fourteen" and the list gains `review` (`tests/skill_evals/README.md:34-35`), if Q6 is accepted.
- **13d. `.claude-plugin/README.md`.** Line 26 changes. `.claude-plugin/skills/code-review/` is removed by the plugin rebuild (`build-claude-plugin.sh:26-27`).
- **13e. Other skills.** `rsi` and `refactoring-protocol` point to `review/SMELLS.md` (Requirement 14).

### Requirement 14 — Removal in the repo (decision 5)

- **14a.** Move `SMELLS.md` first, then delete `agent_notes/data/skills/code-review/`.
- **14b.** Delete `agent_notes/data/commands/review.md`.
- **14c.** `agent_notes/data/plugin/claude.yaml:6`: `code-review` becomes `review`.
- **14d.** `rsi/SKILL.md:32, 43` and `refactoring-protocol/SKILL.md:22` point to `review/SMELLS.md`.
- **14e.** `THIRD_PARTY_SKILLS.yaml` per Requirement 9.

### Requirement 15 — Migration on the owner's machine (decision 5)

The order keeps at most one `/review` entry at every step. Before step 3 the old command is the one entry. Step 3 installs the skill and removes the command in the same run (Requirement 10c). No other step creates a `/review`. The official plugin's command is `/code-review`, and the af entries are `af:`-prefixed.

1. **Copy first (T01).** Before any deletion, the engine files in `~/code/claude/` are copied into the feature branch. `skills/pr-review/repos/` is not copied into the repo.
2. **Install the release.** Run `agent-notes install` on the new release. This places the `review` skill, the `review-step` agent, and removes `~/.claude/commands/review.md` (stale cleanup, spec 007). Check: `~/.claude/commands/review.md` is absent and `~/.claude/skills/review` exists. TBD (verify) that the install renames a foreign symlink at `~/.claude/agents/review-step.md` to `.bak` (spec 007 FR-A09). If it does not, remove that one link before this step.
3. **Verify.** Open a new session, check that one `/review` entry is listed, and run each mode on a fixture (SC-001, SC-002).
4. **Remove the five hand skill links** (exact list):
   - `~/.claude/skills/branch-review`
   - `~/.claude/skills/dual-review`
   - `~/.claude/skills/pr-review`
   - `~/.claude/skills/pr-review-loop`
   - `~/.claude/skills/standards-review`
5. **Remove the hand agent links** (exact list):
   - `~/.claude/agents/spec-analyst.md`
   - `~/.claude/agents/standards-reviewer.md`
   - and `~/.claude/agents/review-step.md`, if step 2 did not back it up.
6. **Remove the workflow link, if present.** `~/.claude/workflows` is the optional link in `README.md:96`. TBD (verify) that it exists.
7. **Uninstall the `af` plugin.** The owner does this. It removes `af:review`, `af:dual-review`, `af:reviewer` and `af:review-engine`. No agent runs it.
8. **Move the per-repository config.** The owner moves the three files from `~/code/claude/skills/pr-review/repos/` to `~/.config/agent-notes/review/repos/`. No agent opens them.
9. **Remove the `/add-dir` setting** for `~/code/claude` if it was set (`README.md:116`). TBD (verify) whether it is set.
10. **Archive, do not delete.** `~/code/claude/` is moved to an archive location after step 3 and T13 pass. The owner decides where. The archive still contains the per-repository files, and it stays outside any repo.

Rollback: reinstall the previous release. The hand links in steps 4-6 are removed only after step 3 passes, so the previous release works until then, except for the steps in step 2 that replace `review-step.md`.

### Requirement 16 — Report format (owner decision, 2026-12-09)

Every mode writes one fixed report, rendered by `scripts/report.mjs` from the verified findings, so the layout and the verdict are code.

- **16a. Layout (owner-approved, replaces the first version).** A title `# Review: <subject, at most 60 characters>` with no verdict in it, then a table of exactly five header rows in this order: `Verdict`, `Findings`, `Decisions`, `Reviewed`, `Checks`. Then five `##` sections in this order: `## Decisions needed`, `## Findings`, `## Checked and clean` (a table), `## Dropped claims` (`<n> claims raised by the steps · <n> merged as duplicates · <n> declined by verification`, as amended by 21d), and a numbered `## Follow-up`. All always appear; an empty section reads `None.`. Dots: verdict green MERGE, orange FIX THEN MERGE, red DO NOT MERGE, grey READINESS NOT ESTABLISHED; severity red critical, orange major, yellow minor, white nit; purple for a question; checks tick, cross, empty box (not run), skip. Entries are blocks of bold labels with the colon inside the bold, joined by trailing backslash hard breaks; no bullets, no quote lines, no alert markers. Nits are one `N-01` entry of at most five lines, then `+<n> more of the same kind`. In a table cell a pipe is written `\|` and a newline becomes a space.
- **16b. Severity.** critical (data loss, a security hole, a core path broken in normal use; blocks), major (wrong behaviour or an unmet requirement in a realistic scenario; blocks), minor (a real defect with limited effect; does not block), nit (style and naming; never blocks). The verifier's `blocking` is shown as critical. The findings schema carries `nit`; the owned prompts and the text the engine appends to the verifier say what a nit is. The mapping from the verifier's words to the report's is one table, `SEVERITY_OF` in `report.mjs`, with a test.
- **16c. Verdict.** Derived: any new critical finding is `DO NOT MERGE`; any new major finding, or any question whose Blocks is `merge`, is `FIX THEN MERGE`; otherwise `MERGE`. Pre-existing findings never change it. A scope of `undetermined` counts as new. `READINESS NOT ESTABLISHED` (a required step failed, coverage is incomplete, or a critical or major claim is unverified) overrides, names why, and comes from `check.mjs verdict`, which stays. The reason is at most 200 characters (21a: the same sentence is printed by `check.mjs verdict`, whose refusals name the failed input).
- **16d. Findings.** Each finding appears once, ordered by severity, then new before pre-existing, then path, with the fields Where, What, Why, Fix and Evidence. An unverified finding is never critical or major. Display ids are sequential in report order: `F-01`, `F-02` (three digits past 99), `Q1`, `Q2`, `N-01`. Identity is a hash of the problem and the file, kept only in a sidecar `<report name>.ids.json` beside the report (display id to hash), so a re-review keeps ids without printing the hash; a missing sidecar means numbering from 1, no status words and a stderr note. The heading is the verifier's optional `title`, else the claim, and `What` (the claim) is omitted rather than repeat the heading. The `Findings` row counts report entries, the nit group once. Findings are drawn from merged data, not raw verifier entries (16h). On a delta review (`--previous <earlier report>`) the id is followed by a status word, `open` (in both), `new` (only now) or `fixed` (only before, shown as a short block); a first review carries none. A question carries Context, Where, Options (two or three), Default with its reason, and Blocks, taken from the verifier's `decision` object; when it has fewer than two options the report reads `**Options:** not provided`. `Checked and clean` lists only an area whose step ran and that has no surviving finding attributable to it (Standards and Spec findings carry their name as a prefix); an area that cannot be attributed is left out.
- **16e. Not in the report.** How the review ran, which reviewer or dimension found what, a restatement of the diff, praise, a second list of the findings. The engine has no prose synthesis and writes no `out/synthesis.md`.
- **16f. Checks and follow-up.** The skill writes `out/checks.json` (every check that could run, with PASS, FAIL, NOT RUN or SKIPPED, and a skipped fork check carries its reason) and `out/follow-up.json` (manual actions, each with its command in backticks).
- **16h. Merged findings.** The engine's last step, `writeup` (the prose synthesis step is dropped), reads the verifier's entries (each with its index) and returns `report` (schema `references/schemas/report.json`): findings merged to one concern each with `title`, `severity`, `scope`, `where`, `what`, `why`, `fix`, `trace`, `evidence` (the level, 16q), `sources` and `dimension`; questions with `question`, `context`, two or three `options`, `default`, `defaultReason`, `blocks`; nits; and `dropped`. It is written to `out/report.json`. Code holds the rules (`check.mjs report`): every CONFIRMED or PARTIAL entry is in exactly one `sources` list, a merged severity is never lower than its sources', a nit never holds a blocking or major entry, a finding is never older than a source. The verdict is computed from `out/verify.json` and never from this data. A report that fails the check reads READINESS NOT ESTABLISHED; a missing or rejected `report.json` falls back to the verifier's entries, one finding per CONFIRMED or PARTIAL entry in the same layout, with a one-line note and the Checks row `Report data FAIL (rendered from unmerged entries)`. The writeup orders findings by severity, then by how cheaply the claim can be disproved (one grep or read, a short trace, a run), and may give each finding an optional `severityReason` (the verifier's settled rationale), which stays in `report.json` and is never printed. `What` equal to the heading is not printed; `Why` is a failure scenario, not the severity argument; `Fix` is one imperative line; paths are repository-relative; refs are shown whole and only commit ids shortened; commit and file counts are singular or plural; with no `checks.json` the report lists the engine's own checks and `Suite and lint NOT RUN (branch mode runs no suite)`. The verifier may set `evidenceKind` (`run` only when it executed a command and names it); the quality gate reads it.
- **16i. Severity floor.** A CONFIRMED defect that is reachable through a path that exists today and has a concrete wrong outcome is at least `major`; the verifier lowers it only by quoting the guard (`file:line` and the line), and "unlikely", "edge case", "the user controls it" and "another finding carries the weight" are not guards. Two entries of one defect keep its severity; a missing or hollow test takes the severity of the defect it would have caught, else `minor`. The rationale names the rule (`floor`, `guard`, `test`, `evidence`) whenever the severity moves. The correctness and security prompts state the same rule for their proposals.
- **16j. Large changes in parts.** `capture.mjs` partitions a change over 3,000 changed source lines or 60 source files (`PARTS_MIN_LINES`, `PARTS_MIN_FILES`) into parts. Files are classified as source, test (a `tests`/`test`/`spec`/`__tests__` path segment, or a name `test_*`, `*_test.*`, `*.test.*`, `*.spec.*`) or other (docs, changelog, lockfiles, and data or config outside a source package; one constant, `OTHER_FILES`). Thresholds and the size target count source lines only. Parts are built from source files: they group by their top two path segments and are packed to about 1,500 changed source lines (`PART_TARGET_LINES`; the load is spread evenly over the fewest parts that fit, largest unit first, so 2,980 source lines are two parts, not a full part, a second and a short tail), a single larger file is a part of its own, and there are never more than 8 parts (`MAX_PARTS`; the smallest are merged). Each test file then joins the part of the source it tests, by the best of the same stem (`test_x` with `x`), the stem prefix (the longest source stem that is a `_`-separated run of the test stem, so `test_brain_cli` goes with `brain` and `test_doctor_brain` with `doctor`), or the mirrored directory (`tests/unit/brain` with `agent_notes/brain`); a test that matches none joins the part with the most files of its mirrored package, else the smallest part, and attached tests do not count toward the target. Other files are listed as `context` in every part, and their hunks are in part 1. There is no part without source, and a change whose source is under the threshold has no parts however large its tests are. It writes `material.part-<n>.md` (that part's hunks) beside `material.md` and prints `parts: [{n, files, lines, context}]` (`lines` counts source lines) and `partNotes`, also in `meta.json`. Below the threshold: no part files, `parts: []`. With parts, the engine runs correctness and security once per part (labels `correctness 2/5`); parts exist for the finder steps only, and the findings of every step and part are verified together as in 16l. Coverage counts a dimension as `ran` only if every part ran; a failed part is `correctness[part 3]` in `failed`. A merge under the cap or a part above the target is logged and recorded in `coverage.notes`. The thresholds are provisional. At the first values (1,500 lines, 25 files) the gate measured the brain-pre-fix case (1,585 source lines) both ways on the same engine: in 2 parts it cost 1.52M tokens and 20 minutes with 52 entries, unsplit 1.10M tokens and 18 minutes with 36 entries, and both found 6 of 7 known defects by reading. A split at that size costs about 40% more tokens, is not faster and finds no more, so the thresholds were raised to 3,000 lines, 60 files and a 1,500-line target. They stay provisional until a case above 3,000 source lines exists to show where a split starts to pay; brain-pre-fix, shim-removal and every other current case are now reviewed whole (a test pins this). The mechanism and its tests are unchanged.
- **16l. One verify per defect (as built).** Every finder (correctness, security, falsifiability, standards, spec) ends its answer with a findings index: `FINDINGS INDEX:` then one line per finding, `FINDING <n> | <file>:<line or range> | <code or test> | <severity> | <one sentence>`, or `none`. A script, not a model (`scripts/dedupe.mjs`, inlined into the engine by `build.mjs`), reads the indexes and groups entries on the same file and kind whose line ranges overlap or come within 3 lines (`DEDUPE_LINE_GAP`), across steps and parts; an entry about a test is never merged with one about code, and an entry with no line is its own group. A group carries the longest claim, the other wordings as short `also reported` lines, the highest proposed severity, and `sources`, the index of every entry it holds (kept in `result.dedupe` and counted in `coverage.notes`). The groups are chunked by file to about 25 entries (`VERIFY_CHUNK_ENTRIES`) and each chunk is one verify call (`verify 2/3`), run in parallel and concatenated in chunk order; the delivery output and the markers of failed steps go in the first chunk. The verifier writes one entry per group, with `probes` and `remedyNote` of one line (the schema refuses more than 240 characters, so a long answer is retried) and prose only in `severityRationale` when its verdict or severity differs from the worker's. When a finder gives no readable index the finders' texts are verified as they are (one call, or one per part and one for the rest) and `coverage.notes` says so on a review in parts. The delivery and spec prompts ask for a short quote and one evidence line per requirement, not a restatement of the spec.
- **16m. Callers outside the change (as built).** The radius step answers a fifth, required section, `External callers`: for every command-line entry point, exit status, error path, output format, file format or public function the change alters, each kind of caller outside the changed code (hooks and other command strings run by a tool's configuration, CI workflows, shell scripts, other tools' configuration, documentation that tells users to script it), with the `file:line` where it is registered and what it does with the changed behaviour; `none found, searched X, Y, Z` is a valid answer, silence is not. The list of each kind comes from the place that registers its callers (the code or configuration that installs the command strings, the workflow files, the scripts directory) and is complete: one line per registered caller with (a) where it is registered, (b) the path to the changed behaviour and (c) the guard that stops it or `no guard`; a group statement or a caller named only in passing is not accepted; the section ends `N registered, N traced`. Correctness treats every `no guard` line as a candidate finding and fewer traced than registered as a coverage-gap finding. The correctness and security steps already receive the whole radius output after it ran (they wait for radius only, never for the other steps), so the section reaches them with no new step and no change in ordering; their prompts say to check each named caller against the changed behaviour. The correctness prompt also carries a seven-line defect-class checklist, each line answered `checked, clean` or a finding. No prompt names an evaluation case, a specific exit status or a tool; a test greps the prompts for that.
- **16n. What each step reads (as built).** Each step is told which sections of `material.md` it needs, in the pointer that replaces its `{{material}}`: correctness, security, standards, spec and radius read everything except `## spec sources` (spec reads those through its own pointer); falsifiability reads `## changed files` and `## baseline` and then only the hunks of the test files and of the code under test, found with Grep for the `diff --git` line; delivery reads `## spec sources` in full, then baseline, commits and changed files, and looks in the diff only for what a requirement points at; the brief reads baseline, commits, changed files and spec sources and lists the diff by file; each verify call reads the Scope evidence (baseline, commits, changed files, history probes), the diff hunks of the files it carries, spec sources only for a `Spec:` or delivery entry, and each cited file at the cited range. The full spec files in `specs/` are opened only for a source whose section was cut. A part reviewer reads its own part file and no longer the whole change's diff or spec sources. The prompt files are unchanged; the pointers are in the engine, and the equivalence test puts the original pointer back before it compares.
- **16o. Optional defects, alternate files and adjudication (as built).** A case defect may be `optional: true`: a hardening point, not a reachable defect. A finding that matches it is listed as `optional_found`, never as found or missed, and does not count toward recall; a case may have no required defect and then serves as a false-positive check through its decoys. state-exit-code is such a case: at its commit every registered hook command and the cost report swallow the error before the new top-level exit 2, so D1 is optional, and the decoy X3 charges a major or blocking report of it as a reachable defect that does not acknowledge the guard (`min_severity`, `claim_not`). A defect may name `also_paths` with `also_keywords` (brain-pre-fix B2: `index.py` and `hooks.py`). A run directory may hold `adjudication.yaml` (`found_by_reading`: id, the finding's title, one line why); `score` lists it as `adjudicated` and `compare` shows it in its own column, beside the unchanged keyword result, so a manual read is recorded without editing keywords to fit one run.
- **16p. The adaptive security step (as built, T16).** A script, not a model, profiles the target: `scripts/profile.mjs` derives from the tracked files and the changed paths a small `surface` (languages, frameworks from the manifests, and twelve signals: `network_listener`, `outbound_http`, `database`, `auth_session`, `shell_exec`, `filesystem_write`, `deserialisation`, `secrets_handling`, `browser_ui`, `llm_prompt_surface`, `hooks_or_plugins`, and the derived `cli_only`), each with `state` (`yes`, `no` or `unknown`; unknown is never `no`: a source file in a language the tables do not cover, an unreadable file or a truncated scan leaves the signals unknown), `touched_by_change` and the evidence path. Tests are excluded; a file that defines detection tables (a top-level `RULES`, `PATH_RULES`, `DEPENDENCIES` or `SECURITY_CLASSES` that names the signals) is not scanned for the signals it describes; `auth_session` needs an auth-specific import, call or name (a login, a password check, a token verify, a session middleware, a sessions controller), never the bare word `session`; credential-shaped names are never read (but count by name as secret handling), symlinks and files over 1 MiB are not read. `capture.mjs` writes it to `surface.json` and prints it with the skill directory of `security-audit` (`securitySkill`). `scripts/security-classes.mjs` holds eleven classes, each tagged with the signals that make it apply and the checklist file of the skill that holds its depth (referenced by name, never pasted). The security prompt gets a `<security-profile>` block only when the engine is given a `surface`: the profile line, the live classes (`applies`: the change touches the signal; `unknown`; `repo`: only the rest of the repository has it) with their one-line brief and checklist, one aggregated `No signal, skip:` line for the others, the instruction to open the answer with `CLASS <id>: applies (<signal>: <path>)` or `CLASS <id>: skipped (<reason>)` and `CLASSES SKIPPED (no signal): <ids>`, and the rule that no network check is suggested without a listener or outbound traffic. A script parses those lines: a class skipped though its signal is true for the change or unknown, a live class with no line, or an answer with no class lines marks the security dimension failed in the coverage (`security classes: ...`), and the findings are kept. Reading a checklist file of the skill is not a read outside the repository (engine, `review-eval reads`). Added to the rendered security prompt (measured by `profile.test.mjs`): offline command-line change +1,779 characters, web change +2,135 (the prompt without a block is 9,380). No extra step and no model call. The standalone `security-auditor` agent states the same rule in prose (profile, applicable classes with a reason, skip the rest, verify against the code, give an evidence level) and points to the skill. Not done: the gate numbers (tokens and recall of the security cases); that run is the lead's.
- **16q. Evidence levels and the prove step (as built, T15).** Every verified entry carries `evidence`: `run`, `traced` or `needs-validation` (required in `findings.json`; `evidenceKind` is gone). In `report.json` the level is `evidence` too and the text that was called `evidence` is now `trace`. The schema holds what each level needs: `needs-validation` needs `howToValidate` (the exact command or experiment), `run` needs `repro`, and a CONFIRMED or PARTIAL entry is `traced` only when its quote and its guard, reachability and callers probes are filled and none begins `unverified`; the verifier prompt says that a full traced path quotes file:line at the entry, the guard and the sink, and that anything less is `needs-validation` with the severity kept, never a lower severity. `check.mjs verdict` leaves a `needs-validation` entry out of the blocking, major and minor counts and says how many need validation; `check.mjs report` requires a merged finding to carry the strongest level of its sources. The report prints the level after the evidence, a `**Repro:**` line when there is one, and a `## Needs validation` section (between Findings and Checked and clean, only when something needs it; `V-01` ... with `raised <severity>`, the hypothesis and `**How to validate:**`), and the Findings row counts them. Regression set: every finding of the recorded round D runs that matches an expected defect keeps `traced` under the structural rule (22 findings; the state-exit-code case found none in that round). The recorded runs were migrated to the new field names. The prove step (`scripts/prove.mjs`, `prompts/prove.md`, the `review-prove` agent with Read, Grep, Glob and Bash) runs only when the engine gets `allowRun: true` (SKILL.md sets it only when the user asks for it in words, and then only for the session's own repository; never in PR mode, never on a fork) after the verifier and before the writeup: at most 5 introduced blocking or major CONFIRMED or PARTIAL defects, blocking first, one sonnet-medium agent each in parallel. Each exports the code with `git archive` into a temporary directory, sets HOME inside it, uses no network, makes one attempt of five minutes and answers `proved`, `not-reproduced` or `could-not-run`. `proved` (command and output present) makes the finding `run` with its repro (40 lines); `not-reproduced` only adds `reproduction attempt failed: ...`; anything else changes nothing. Isolation is by instruction and detection, not by the harness: the agent has Bash, which cannot be confined to paths, so it is told to copy and to work only in the copy, and the skill's own `Working tree` check (`capture.mjs check-tree`) reports any change to the repository after the run. A pre-existing finding is not run (a run would change no verdict). The skill sets `allowRun` only when the user asks for it in words (round E follow-up); when the harness cannot launch `review-prove` the coverage carries the single note `reproduction not run: agent type review-prove is not installed; reinstall agent-notes` and the report prints it once under Findings.
- **16r. The swap (as built, T11 to T13).** `agent_notes/data/skills/code-review/` and `agent_notes/data/commands/review.md` are deleted; `SMELLS.md` stays in `review/`. `rsi` and `refactoring-protocol` point to `review/SMELLS.md`; `data/plugin/claude.yaml` vendors `review` instead of `code-review` and `.claude-plugin/skills/` is regenerated (it now also holds `review`, and `review-step` and `review-prove` join the plugin agents); `THIRD_PARTY_SKILLS.yaml` has no `code-review` entry; the eval prompts of the old skill are gone. The review skill drops `stability: wip` and is built and installed by default, its description carries the triggers ("Use when the user says /review, 'code review', 'review this branch or PR' or 'review since X'"), and it stays `disable-model-invocation: true`, so the model never starts it by itself. No new mechanism was needed for the upgrade: the reinstall cleanup of spec 007 already removes a command or skill link that the previous install placed and the new one drops, and keeps a file the user wrote or edited. `tests/functional/commands/test_upgrade_replaces_old_review.py` installs a previous layout (old skill and command, no `review`), then the new tree, in a temporary HOME, and asserts that `commands/review.md` and `skills/code-review` (and the `~/.agents` mirror entry) are gone, `skills/review/SKILL.md` is present, no link dangles, the manifest lists `review` and not `code-review`, doctor is clean, and a command the user wrote or an edited copy survives. A manual run of the real CLI from one package directory replaced in place (the previous commit, then this tree) gave the same result; doctor's only finding there is the known `Build stale` after any install (spec 017). What the old skill did that the new one does not: the model can no longer start it from free text (the owner's decision, Q on invocation), and `/review` no longer reviews uncommitted changes (`git diff HEAD`): capture reads committed work only and the answer says so.
- **16k. A step never reads outside the repository under review; a violation fails the dimension.** Step agents start in the session's working directory, which may be another checkout (a PR review in a worktree, `--root`, a nested repository, a gate run on a copy), and the relative paths of the material then resolve there: the review reads the wrong code and says nothing. So (a) the capture writes `root` into `meta.json` and the first line of `material.md` and of every `material.part-<n>.md`; (b) the engine takes `root` as an argument (and refuses to start without it) and appends one block, built from one fragment, to every step prompt: every Read, Grep and Glob path must be absolute and under the root or the run directory, a relative path is forbidden, the material's paths are to be prefixed with the root, and the session's directory is a different checkout that must not be read, with the reason; (c) every step reports `readsOutsideRoot` (an array in the delivery, verify and writeup schemas; a last line `READS OUTSIDE ROOT:` in the text steps), and a non-empty report fails that dimension in `coverage.failed` with the paths named, so the verdict refuses it (the radius, the verifier and the brief end the run; a writeup that reports one is dropped); (d) the verifier declines an entry whose file is outside the root, or whose quote it finds only outside, as `DECLINED` with `citationAccurate` false and a `severityRationale` that begins `outside-root:`; (e) `check.mjs findings` rejects an entry whose `file` is absolute and outside the root, or relative and missing under it (an `absence-of-file` entry and a declined entry are exempt), and `check.mjs verdict` refuses on such an entry or a non-empty `readsOutsideRoot` in `verify.json`; (c2) a reported path with a `/tool-results/` segment and a `toolu_` basename is a file the harness saved a long tool result to, which a step may open: it is ignored by path, in the engine and in `review-eval reads` (counted as `harness`); (f) `review-eval reads` counts a run's tool-call paths inside and outside the copy and `compare` excludes a run with outside reads as CONTAMINATED. Tests: `tests/node/review/confinement.test.mjs`, `tests/unit/scripts/test_review_eval.py`.
- **16g. Test.** `tests/node/review/report.test.mjs` renders sample reports from invented todo-list content and asserts the five header rows in order, the five sections in order, `None.` for empty sections, no quote or bullet lines or alert markers, the label pattern, the dot and severity agreement, nit grouping, questions with and without options, status words on a delta review, pipe escaping, and each verdict rule.

### Requirement 17 — Quality gate (owner decision, 2026-12-09)

Owner rule: review quality may go up, never down; deeper findings and more proved findings are better. The gate makes that checkable.

- **17a. Cases.** `tests/eval/review/cases/<case>/` holds `case.yaml` and `expected.yaml` for four cases: `brain-pre-fix` (`develop..ff625c1`, seven known defects, each fixed by a later commit) and three synthetic cases built by `tests/eval/review/make_synthetic.py` from invented todo-app content (`todo-auth-bypass`, `todo-injection`, `todo-hollow-test`), each with decoys under `must_not_report`.
- **17b. Scorer.** `scripts/dev/review-eval` has `materialise`, `score` and `compare`. A finding matches an expected defect when its file is the defect's path and a keyword occurs in its claim or title. A decoy is charged only when a finding is located on it and makes the false claim (`claim_any`, `claim_not` per decoy). `score` reports found, missed, run-evidence and read-evidence counts, decoys reported (with `decoy_charges` and `near_decoys`), unmatched findings, the verdict and totals, from the new engine's `verify.json` or the old engine's output (same schema).
- **17c. PASS rule.** Over the runs of each engine, `compare` prints PASS only when on every case the new engine's recall on expected defects (union over runs) is at least the old engine's, and the new engine reports no more decoys than the old one. A difference of one finding in one run is within noise and is re-run, not accepted. It also fails when the new engine finds a defect only two or more severity levels below its expected severity that the old engine found at the expected level or one below, and when a defect found in the verifier's findings is lost in the merged findings (`lost_in_merge`). Stability (defects found in every run), the highest severity per defect and the cost of a run are shown, not gated.
- **17c-2. Cost and sets.** `usage.json` per run (`tokens`, `seconds`, `agents`) is printed by `compare`: the median per run, the tokens per defect found, "n of m runs have cost", and the totals per engine. `compare --against <previous runs>` FAILS when the median tokens or seconds of the candidate new engine rise by more than 15% over the previous revision's while its union recall and its count of stable defects do not rise. `tests/eval/review/sets.yaml` names `quick` and `full`; `compare --set <name>` restricts the comparison. Eight real cases come from this repository's history: each reviews the commit that introduced a defect that a later commit fixed, materialised as a shallow export that does not contain the fix.
- **17d. Use.** The gate replaces the checksum table as proof once prompts change: byte-identical copies are proved by checksum, any edited prompt, cleanup or port is kept only if the score does not drop. The lead runs the reviews and saves them under `proof/runs/<case>/<engine>/<n>/` (runbook: `proof/README.md`); the harness never runs a review.
- **17e. Test.** `tests/unit/scripts/test_review_eval.py` covers the scorer, the comparison and the materialised cases.

### Requirement 18 — Run directory under `.claude/tmp/review` (owner feedback, 2026-12-10)

After live runs the owner expected the review output under the reviewed worktree's `.claude/tmp/review/<run-id>/` and not in `.af-review/<run-id>/`. As built:

- **18a. One constant.** `scripts/runDir.mjs` spells the path once (`CAPTURE_DIR`, with `LEGACY_CAPTURE_DIR` for the old name and `CAPTURE_COMPONENTS` for each folder on the way). `capture.mjs`, `report.mjs` (the repository-root marker), `profile.mjs` (skipped folders), the tests and `scripts/dev/review-eval` derive from it (the eval script reads it from that file). The engine prompts take the run directory as an argument and spell no path. `tests/node/review/runDir.test.mjs` fails when a script, the engine or a reference other than that file spells either name.
- **18b. Safety survives the deeper path.** `.gitignore` containing `*` sits in `.claude/tmp/review/` only, never in `.claude/` or `.claude/tmp/`. Every component (`.claude`, `.claude/tmp`, `.claude/tmp/review`) is checked with `lstat`: a symlink or anything that is not a directory refuses, as does a tracked path under `.claude/tmp/review` and a `.gitignore` there that is a link or not a regular file. A missing component is created (the review folder with mode 0700); an existing one, and every file in it, is left alone, so a repository that tracks `.claude/` (settings, agents) works and its `git status` stays clean. `check-tree` and the tree snapshot skip the review folder; the captured diff, changed-file list and history never name it. Tests: `capture.test.mjs` ("every component of the run directory", "a repository that tracks .claude/").
- **18c. Old runs.** `.af-review/` folders from earlier versions are neither moved nor deleted; the skill ignores them and `profile.mjs` still skips the name. The README upgrade note says the user can delete them.
- **18d. PR mode.** The engine's run directory is already `<worktree>/.claude/tmp/review/<run-id>/`, because capture runs inside the PR worktree. The other places PR mode writes are not temporary files of one run and were left as they are (list in `tasks.md`, "Run directory, progress and legacy names, as built").
- **18e. Permission prompts under `.claude/`: removed.** Claude Code may ask for permission before a write under a project's `.claude/`. Scripts write the whole run directory: capture (everything at the top level, `specs/`, the engine copy and the checklists), and `finish.mjs` (`out/verify.json`, `out/coverage.json`, `out/delivery.json`, `out/report.json`, `out/verdict.txt`, `out/checks.json`, `out/follow-up.json`, the report and its sidecar). No model writes into the run directory: the lead passes the path of the Workflow tool's result file to `finish.mjs`, so the six earlier tool writes (and the `mkdir` of `out/`) are gone and with them the prompts. The two files the lead still writes in PR mode (`checks.json`, `follow-up.json`) live in the review directory under `<root>/tmp/`, outside `.claude/`.

### Requirement 19 — Progress that says which run and which step (owner feedback, 2026-12-10)

Two parallel reviews both read `review 5/6` in the task view and the agents of `/workflows` were labelled `security`, `verify`, `writeup`. `meta.name` has to be a literal, so the engine puts the run into labels and log lines:

- The engine arg `target` (set by the skill: `#<n>` in PR mode, else the `target` of the capture output, which is the branch, else the short head sha) is cut to `[A-Za-z0-9._/#-]` and 40 characters and left out when absent.
- Every agent label reads `<target> · <step> · <k>/<n>`, for example `#5 · verify · 9/12`. `k` is the ordinal of the call, `n` the number of calls planned: known from the capture for everything but the verify chunks and the proofs, so the plan starts with one verify call and no proof and is corrected before the calls that depend on it. A part-wise step keeps its part (`correctness 2/3`).
- `log()` writes a line at each phase start and end, all prefixed `<target>: ` (for example `review started, 7 dimensions`, `14 findings merged into 9, verifying in 1 call`, `verification done: 7 confirmed or partial, 2 declined, 0 unverifiable`, `done, 2 blocking, 0 major, 1 minor, 0 nit`). The last line is only a count: the verdict stays the one `check.mjs` computes. Phase titles stay literal and equal to `meta.phases`.
- Resume: labels are a pure function of the args, the call order and earlier results (the counter is advanced where the call is made, and only calls dispatched together share a moment), so a resumed run computes the same labels as the run it resumes. Whether the harness puts `label` into its cache key could not be read from a reference in this session, and the scripted launcher cannot show it; the labels are built so that it does not matter for an unchanged call.

### Requirement 21 — The first live report, corrected (owner feedback, 2026-12-10)

The first `report.md` of a live run (the todo-injection review at 5ff769f) disagreed with itself and said some things twice. The approved format stays: Markdown, a header table, one dot and heading per finding, bold normal-case field lines, no HTML, bullets, quotes or checkboxes. One construct is added, a fenced block for a reproduction. The regression data is that run's own `verify.json`, `report.json` and `coverage.json`, copied to `tests/node/review/fixtures/live-run/`, tested in `tests/node/review/liveRun.test.mjs`.

- **21a. One unit, one sentence.** Every number the user sees counts merged findings (a nit line is one): the verdict, the `Findings` and `Evidence` rows, the headings, the engine's last log line. `verdictOfRun` in `scripts/check.mjs`, over `scripts/verdict.mjs`, computes the verdict from `out/report.json` when it is sound and from the verifier's entries when there is none. `check.mjs verdict` prints `<WORD> · <reason>` and the report's `Verdict` row is that same sentence (a test compares them on the live run). A `report.json` that breaks its rules, or any unreadable input, is `READINESS NOT ESTABLISHED · <why>`, exit 1 and no `verdict.txt`. The reason may be 200 characters, not 100 (16c is amended). One behaviour changes: a new `business-decision` or `external-confirmation` entry of critical or major severity without a stated `Blocks` is a blocking question, so `check.mjs verdict` now says `FIX THEN MERGE` for it, as the report already did, where it used to say ready.
- **21b. One vocabulary.** `scripts/vocabulary.mjs` holds the mapping (`blocking` shown as `critical`, the four verdict words, the order) and is inlined into the engine by `engine/build.mjs`. The verdict line, the report, the engine's log lines and the `check.mjs report` lines say `critical`, `major`, `minor`, `nit`; the verifier's schema keeps `blocking`. `SKILL.md` says so.
- **21c. Evidence and reproduction.** A finding that was run reads `**Evidence:** reproduced by running · run`, plus ` · read <path:line>` when its trace is a path; its reproduction follows as one fenced block, command lines then output with the line breaks kept, at most 40 lines (a last line says how many were cut), `<tmpdir>` kept, the fence longer than any run of backticks inside. A traced finding keeps `read <path:line> · traced` and adds ` · path: <hops>` from the verifier's reachability probe when it traced one. The same text is never printed in two fields. The research report's one-line, ten-line evidence is superseded by this.
- **21d. Order, rows and counts.** Within a severity and an origin, a finding about code is listed before a finding about a test. The header gains `Evidence` (`<n> run · <n> traced · <n> needs validation`) and, when the skill passes `--usage '<agents>,<tokens>,<seconds>'`, `Run`; `Checks` stays `none run` in branch mode. The nit count reads `0 nit`. `## Dropped claims` reads `<n> claims raised by the steps · <n> merged as duplicates · <n> declined by verification` (and `· <n> could not be verified` when any), from the dedupe note in the coverage and the verified entries; with the findings shown, they add up.
- **21e. PR mode parity.** `report.mjs --pr-dir <review dir> --date <date>` titles the report `PR #<n> review: <date>, head <sha8>` and adds the rows `PR`, `Head`, `Base` (with `stacked on PR #<x>, reviewed from <sha8> · merge after #<x>` when another PR in `state.json` has the base as its head branch) and `Mode` (`full`, `incremental since <sha8>`, rewritten, re-review) from `pr.json`, `select.json` and `state.json`. `checks.json` entries may carry a `log` path, printed in the `Checks` row. "Ready after #<x>" is the `Base` row, not a fifth verdict. Missing, and not added because no step examines it: a `PR text` finding kind (the PR's title and description against the change).
- **21f. Where reports go.** Branch and range mode: `<runDir>/report.md`. PR mode: `<root>/tmp/<n>-review/report-<date>-<head8>.md`, with the records where they were (`references/pr-mode.md`, Where PR mode writes). The skill's answer ends with the absolute report path on a line of its own, in every mode.

### Requirement 20 — No old names (owner feedback, 2026-12-10)

The review feature carries no name of the tool it was ported from, apart from the history in `specs/`, `CHANGELOG.md`, `docs/research/` and `THIRD_PARTY_SKILLS.yaml`, which hold the provenance once. `tests/node/review/legacyNames.test.mjs` fails on `agent-flows`, `af:`/`af-` names, "af review" or "af plugin" anywhere else in the tracked tree. Two exceptions, both stated in the test: the legacy run-directory name, which the skill has to recognise and tell users about, and the header of `scripts/lib/credentialPatterns.mjs`, which is not opened in this work and still names a generator that does not exist here (the owner can reword it). The port's equivalence test and its copy of the original engine were removed: the engine had outgrown it (labels, logs, evidence levels, prove), and the graph, degradation, result and argument checks it held are in `engine.test.mjs`.

### Requirement 22 — The owner's PR run, made deterministic (owner feedback, 2026-12-10 and 2026-12-11)

The owner ran the installed `/review` on four real pull requests of a private repository. Each thing the lead had to do by hand, or got wrong, moved into a script. As built:

- **22a. Usage.** `state.mjs` with no arguments, `--help` or an unknown subcommand prints one usage block listing every subcommand with its arguments (exit 2, 0 for `--help`); `run-checks.sh`, `in-worktree.sh`, `comments-digest.mjs`, `prepare.mjs`, `batch.mjs` print a usage line. `tests/node/review/prModeCommands.test.mjs` takes every `node ...` command out of `references/pr-mode.md` and checks it against the real scripts.
- **22b. The engine starts from the run directory.** The Workflow tool refuses a `scriptPath` it cannot read, and the installed skill is outside the session's working directory. `capture.mjs` copies `engine/review.js` byte for byte to `<runDir>/engine/review.js` and returns it as `engineScript`; engine.md, SKILL.md and pr-mode.md say to use only that path (a test fails if they name the skill directory). The engine imports nothing and reads nothing beside itself, so the copy behaves like the original. `resumeFromRunId` is expected to work: the copy sits in the per-run directory, which is kept as long as the run is, and a resume names the same path. The security checklists are copied to `<runDir>/security-audit` and `securitySkill` names that copy, so a step agent reads them inside the working tree; whether the harness would have let it read the installed folder is not known from here, and the copy makes the question moot.
- **22c. One preparation command.** `scripts/pr/prepare.mjs <n> --repo-root <root>` takes the lock, fetches the ref, creates or moves the worktree (fork handling, dirty worktree refused), gathers `pr.json`, the comments and their digest, `ci.txt`, `conflicts.txt`, the tickets' issue files (GET calls only), writes `select.json`, runs `setup`, and prints one JSON line. A failure after the lock releases it. With `--plan-file` or `--spec-file` it also runs capture inside the worktree and returns its JSON as `capture` (`engineScript` and a ready `args` object); the plan is the lead's part plus sections prepare generates (where to read, the PR body and comments as data, the landmines, the delta instruction). Branch mode: capture prints the same `args` (`--plan-file`, `--standards`, `--target`, `--no-commands`, `--allow-run`).
- **22d. Names never collide.** A report that exists is never overwritten or moved: `report.mjs --out` and `prepare` choose `-2`, `-3`; the per-head directory is reused only when nothing in it would be lost, else `<head8>-2`.
- **22e. Missing config.** `state.mjs init-config` writes the template (plain JSON, `setup`, `suite`, `lint` empty, `defaultBranch` detected) at the default path and prints the three fields to fill; the run then stops once. Empty commands are allowed: the Checks row reads `none configured`. `--config` is optional everywhere (default `~/.config/agent-notes/review/repos/<owner>__<repo>.json`).
- **22f. Several PRs.** Before: SKILL.md accepted exactly one PR number or link, and `/review 1638 1639` fell under "anything else: refused". Now a list of PR numbers or links is PR mode once per PR: `batch.mjs plan` orders them (a PR stacked on another listed PR comes after it) in waves of at most two, `batch.mjs summary` prints the table `PR | Verdict | Report` for this run only.
- **22g. After the engine, one command.** `finish.mjs <runDir> --result <file>` writes `verify.json`, `coverage.json`, `delivery.json`, `report.json` verbatim from the Workflow result (bare, wrapped in `{summary, result}`, or a JSON string), runs the findings, delivery, report, verdict and tree checks, writes `checks.json` and `follow-up.json` from its flags, renders the report and prints one JSON line. A `report.json` that breaks its rules is set aside and the report is drawn from the verifier's entries, with a note at its top (`reportSource: "verifier entries"`). No model writes into the run directory any more (18e).
- **22h. Counts come from code.** The writeup step returns only groupings and prose (`schemas/writeup.json`); `scripts/reportRules.mjs` derives severity, scope, confidence, evidence, dimension, location, repro, severity reason, the order and `dropped` from the entries, and holds the rules `check.mjs report` applies. It is inlined into the engine, which judges its writeup with it: a violation is retried once with each offending title quoted with its word count, a title still over eight words is cut at eight and logged, anything else left broken means no `report` and the report is drawn from the entries. The engine's first log line is `<target>: review started, <n> calls planned` and its last `<target>: finished, <counts>`.
- **22i. Checks never overlap.** `run-checks.sh` takes a lock per config file for suite and lint runs: a second caller prints `waiting for the checks of PR #<x>`, the lock is held while the script is alive (pid and start time) or any process of the running command's group is, and is taken over, one caller at a time under a second directory mutex that re-judges the holder, only when both are gone (a lock directory with no pid file after `RUN_CHECKS_GRACE_SECONDS`, default 10, counts as gone); each command runs in its own process group with a limit of `checksTimeoutSeconds` (default 3600, killed and reported as `TIMED OUT`, exit 5), a TERM to the script kills the group and frees the lock, and after `RUN_CHECKS_WAIT_SECONDS` (default 1800) it exits 4 with `checks not run: another run held the lock`. `"parallel_checks": true` in the config turns the lock off.
- **22j. Report header.** Log paths are relative to the repository root and shown only for a check that did not pass; CI is computed from `ci.txt` and a PR with no GitHub checks reads `CI: no checks configured for this PR on GitHub` (state `NONE`, never a failure, never in the verdict); no empty `## Decisions needed`; the Mode row is `incremental · since <sha8>` or `full · <why>`.
- **22l. One count, one summary.** `tallyOf` (`verdict.mjs`) is the only count: new and pre-existing findings by severity, plus the ones that need validation. The verdict sentence, the report's Findings row (`new: 🔴 n critical · 🟠 n major · 🟡 n minor · ⚪ n nit[ · pre-existing: ...][ · ⬜ n need validation]`), `report.summary.json`, the `counts` of `finish.mjs` and the batch table (`PR | Verdict | Critical | Major | Minor | Nit | Pre-existing | Needs validation`) all read it. `batch.mjs summary` (and `summary.mjs <report.md>...` for one PR or a branch) prints, after the table, groups built from `report.summary.json` only: ready, needs a decision, blocked, stacked, not reviewed.
- **22m. No free text on a command line.** `finish.mjs` has no `--subject`: the branch report's title is the run's `meta.target` when it is plain. `state.mjs done <n> <head> --run-dir <dir>` reads the report path and the verdict from the run directory (`out/report-path.txt`, `out/verdict.txt`); `state.mjs fail <n> <code>` takes a short code (`^[a-z][a-z0-9-]{1,39}$`). `finish.mjs` is idempotent per run directory: a re-run rewrites the report it wrote. Whatever throws in `finish.mjs` ends in one JSON line `{ok:false, reason}` and exit 2.
- **22n. One order.** engine, `finish.mjs <runDir> --stage tree` (records `out/tree.json`), `run-checks.sh` suite and lint, `finish.mjs --result`. The tree check reads the record, so a suite that writes an untracked file does not change it.
- **22o. One definition of stacked-on.** `stackedBase` (`state.mjs`): the base PR is open, in this repository (not a fork), its head branch equals this PR's base, and that base is not the default branch. `prepare.mjs` records `stackedOn` and `retargetTo` in `select.json`; `batch.mjs plan` and the report read the same. `prepare.mjs` reads the earlier review of the PR only after it holds the lock.
- **22p. A failed setup is visible.** `prepare.mjs` returns `setup.failed` (`name`, `exit`, `log`), adds a note and `select.json` `setupFailed`; the report's Checks row starts `setup failed: <name> (exit n)`; the lead stops and records `prepare-failed`.
- **22q. Standards from the base branch.** In PR mode the standards files are read from `origin/<base>` with `git cat-file` into `<runDir>/standards/`, not from the worktree; if the PR adds or changes one, the plan has a `## Standards` line saying so. The landmines file is `<config minus .json>.landmines.md`, or `<config>.landmines.md` when the config does not end in `.json`.
- **22r. Clean means clean.** `Checked and clean` lists an area only when no surviving finding (merged finding, nit or one that needs validation) has that step among its sources: the engine records `groups[].dims` in `out/dedupe.json`, each verified entry names its `group`, and `report.mjs` derives the list. An entry with no group falls back to its `Standards:`/`Spec:` prefix, and with neither counts against every area.
- **22s. Strict-clean schemas.** Every schema in `references/schemas/` states a `type` wherever `pattern`, `required`, `properties`, `items` or a length keyword appears, and no `type` is a list (a line is `anyOf` string or number; `check.mjs` supports `anyOf`). There is no Ajv in the repository, so `schemasStrict.test.mjs` checks the structure.
- **22t. No result nobody ran.** The verify and writeup prompts forbid stating a test, suite, lint or CI result; `report.mjs` adds a warning to the Checks row when a finding does anyway and no such result is in the run. It changes no state, count or verdict.
- **22u. A place is not a defect.** `dedupe.mjs` groups claims by place (same file and kind, overlapping or near lines) only so the verifier reads the same lines once; each group lists every claim with its id and own proposed severity (`[c<k> <severity>]`). The verifier writes one entry per DISTINCT defect in a place (same cause and fix is one defect), each with `group` and `claimIds`, and its own severity; every claim of a place is in exactly one entry's `claimIds`. The Dropped claims line is counted per claim (raised = merged + declined + could not be verified + findings + not accounted for). `reportRules.mjs` flags a finding that absorbs two entries of one group; the writeup is asked again, and if it still merges them the report is drawn from the entries, one finding each. No extra agent call. Cause found in the recorded run `todo-auth-bypass`: 25 claims went into 3 groups and the verifier was told each group was ONE defect and to write exactly one entry per group, so four defects of one function were folded into one entry's prose.
- **22k. Not done.** `engine/review.template.js` and `engine/build.mjs` are build inputs and are still copied into `dist/skills` and the plugin: `copy_skills` in `agent_notes/commands/build.py` is a plain `copytree` with no per-skill ignore list. Excluding them takes an `ignore=` argument there reading a per-skill list (a `.skillignore` file or a frontmatter key) and a test that `dist/skills/review/engine/` holds only `review.js`; the plugin copy follows `dist`. Left as it is.

## Success Criteria

- **SC-001 One entry.** After step 2 of Requirement 15, a new session lists exactly one review entry, `review`. `~/.claude/commands/review.md` and the five hand skill links are absent. A test of this fails if an entry is left behind.
- **SC-002 Four modes.** On a fixture repository, branch, range and loop each produce a report under the documented paths. PR mode produces a report on a PR the owner opens in a private test repository (fixture: TBD (verify)). That PR is same-repository, so the fork rule (SC-012) does not apply to it. Loop mode starts, reports status, and stops.
- **SC-003 Suite.** `uv run pytest tests/ -q` is green, including the Node wrapper (Requirement 12).
- **SC-004 Build and validate.** `uv run python -m agent_notes build` and `uv run python -m agent_notes validate` exit 0.
- **SC-005 Names gate.** `git grep -nE 'code-review|dual-review|branch-review|pr-review|standards-review|af:review|af:dual-review|review-engine'` in the repo returns no hits outside `specs/`, `.claude/`, `CHANGELOG.md` and `docs/PLAN-1.2.0.md`.
- **SC-006 Client-name gate.** No client, organisation or repository name from the owner's list appears in the repo. The list is a file outside the repo (path chosen by the owner); the gate is `git grep -i -f <that file>` returning no hits, and `test ! -d agent_notes/data/skills/review/repos`. The spec does not name the clients.
- **SC-007 Engine current.** `node agent_notes/data/skills/review/engine/build.mjs --check` exits 0.
- **SC-008 Verdict.** A fixture with one confirmed blocking defect prints a "Not ready to merge" line (`check.mjs:264-270`). A fixture where the Standards step fails prints "Readiness not established" (`check.mjs:271-278`). Each fails if the verdict logic regresses.
- **SC-009 Coverage.** A run's `coverage.json` lists `standards` and `spec` in `ran`, `failed` or `skipped`.
- **SC-010 Upgrade.** A sandbox install of the pre-change release, upgraded to the new one, leaves no dangling link under `~/.claude` (`find -L ~/.claude -type l` lists none). The harness is TBD (verify) (spec 007 uses a sandbox harness).
- **SC-011 Size.** `agent-notes validate` reports `review/SKILL.md` at or under 250 lines (Requirement 6a).
- **SC-012 Fork rule.** On a fixture fork PR with no `runChecksOnForks` key, `suite` and `lint` do not run, and the report states that checks were skipped and why. With `runChecksOnForks: true`, they run. A same-repository PR runs them with or without the key. Fails if the rule regresses.

## Risks

- **Name collision (Q1).** `/review` may resolve to another command. Mitigation: T10 tests it in a live session; fallback `agent-review`.
- **Loss of unversioned work.** `~/code/claude/` is not a git repository. Mitigation: T01 copies the engine into the branch before any deletion, and records a file list with hashes.
- **Claude-only tooling.** The Workflow tool and the Agent tool are Claude Code features. Mitigation: Q7 stops with a message elsewhere; no review runs inline.
- **Client names.** `pr-review/repos/` holds per-repository files, and `pr-review/SKILL.md:105` names one repository's CI workflow. Mitigation: copy excludes `repos/` (T01); the per-repository check moves to config (Requirement 8c); SC-006.
- **Skill size.** The five hand SKILL.md files total 422 lines. The merged router must fit 250 lines (proposed) with the rules in references. Mitigation: Requirement 6; SC-011.
- **Upgrade leaves stale links.** Command links rely on spec 007 cleanup (TBD (verify)). Hand links are foreign and are never removed by install (`install_ownership.py:155-162`). Mitigation: Requirement 15 steps 4-6 and SC-010.
- **Effort on Standards and Spec.** Decision: both run at `high` (Requirement 7c). If the Workflow tool takes no per-step effort (T03), the agent-level `medium` and `low` apply. Mitigation: the T03 gap note, and the owner decides.
- **Bash inside the Standards step.** `reviewer` has `Bash` (`agents.yaml:40`) and runs the project linter (`reviewer.md:5`). In PR mode that runs the PR's code. Mitigation: on a fork PR the Standards brief forbids every command (Requirement 8c, added 2026-12-09), so the step reads files only: on a fork PR it runs as `review-step`, which has no Bash. On a same-repository PR the linter still runs.
- **PR suite runs PR code.** `run-checks.sh:34` executes config commands in the PR worktree. Mitigation: commands come from the owner's config only, and the "Never" list says so. Fork PRs skip `suite` and `lint` unless `runChecksOnForks: true` (Requirement 8c, decision 7; SC-012). Same-repository PRs still run them, so the exposure there is unchanged.
- **Spec and delivery overlap (Q3).** The report may show one defect twice. Mitigation: the writeup step merges duplicates and lists both sources.
- **Generated engine drift.** Prompts are embedded in `review.js`. Mitigation: SC-007 and the wrapper (Requirement 12).
- **Stale command after install is invisible to validate.** Mitigation: SC-001 and SC-010.
- **Official `code-review` plugin.** It is still installed; its command posts comments through `gh pr comment` (cache file, line 2). This change does not disable it. The owner decides (Out of scope).
- **Cost.** The verify step runs on opus. Per-run cost is TBD (measure in T10).
- **The prove step runs commands with unrestricted Bash (T15).** The harness cannot confine Bash to paths, so the isolation of the prove agent is an instruction plus a detection, not an enforcement. Mitigation: it is off by default and the skill sets `allowRun` only when the user asks for it in words ("prove", "reproduce", "run the findings"); never in PR mode, never on a fork; at most 5 findings, one attempt each; the agent exports only the paths it needs with `git archive` into a temporary directory, sets HOME inside it and uses no network; the skill's `Working tree` check (`capture.mjs check-tree`) reports any change to tracked or untracked files of the repository after the run. What can still escape: a mistaken or hostile reproduction can write inside the repository, touch the real home directory, or use the network, because nothing stops it; only a change to the repository's files is detected, a write elsewhere is not. The five-minute bound is the prompt's `perl -e 'alarm 300; exec @ARGV'`, which the agent may skip. The prove agent's own reads are not checked against the root. A harness that cannot launch the agent type (`review-prove` not installed) leaves the findings as verified and puts one coverage note, shown once in the report.
- **Permission prompts under `.claude/` (Requirement 18e).** Claude Code may prompt for writes under a project's `.claude/`, and the model used to write six files of the run directory with a tool. Mitigation: solved by `finish.mjs` (18e).
- **Dangling references.** `check.mjs:8` names a file that does not exist (Investigation, finding 1). Mitigation: T02 removes the reference.

## Out of Scope

- Codex, OpenCode and Copilot review paths beyond the stop message in Requirement 5e.
- Editing the eight af prompts beyond the `/branch-review` wording.
- Changing verdict rules in `check.mjs` beyond adding the `standards` and `spec` axes.
- Changing PR output paths (Q4).
- Managing the official `code-review` plugin or the `af` plugin, except the owner's uninstall step.
- Any GitHub write (decision 6).
- Editing `specs/`, `CHANGELOG.md` history, or `docs/PLAN-1.2.0.md`.
- Spec 015, which another writer is creating.
- The work listed as T15 to T19 in `tasks.md` (evidence levels and the prove step, an adaptive security auditor, depth tiers and budgets, repository signals, a case above 3,000 source lines): each is its own ticket after T10, with the result the gate should show.

## Tickets

See `tasks.md`.
