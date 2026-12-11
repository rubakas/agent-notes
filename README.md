# agent-notes

AI agent configuration manager for Claude Code and OpenCode — orchestrates a team of 20 specialized subagents across three model tiers (browser-tester is Claude Code only; OpenCode and Codex use the manual `claude --chrome` fallback).

## Quick Start

```bash
pipx install agent-notes
agent-notes install    # one review screen, every setting pre-filled
agent-notes doctor
```

`agent-notes install` opens one review screen with every setting pre-filled. `i` installs, `⏎` edits a row, `←→` changes simple values, `q` quits. Small terminals (under 60×16) get numbered prompts instead; with no terminal, the recommended setup installs without prompts.

`agent-notes config` opens the same screen on an existing install: `u` moves deprecated pins to ★, `tab` switches installs, `s` shows the changes and saves everything at once, and `q` asks before discarding staged edits. The scriptable `config` subcommands are unchanged.

> No `pipx`? Use `uv tool install agent-notes` instead, or see **Troubleshooting: externally-managed-environment** below.

**What's Included**
- 22 subagents: 20 specialized ones (Opus reasons, Sonnet executes, Haiku explores) and the two internal steps of `/review`, `review-step` and `review-prove`; browser-tester is Claude Code only, OpenCode and Codex use the manual fallback
- 27 on-demand skills (Rails, Docker, Git, Kamal, Process)
- Global rules and guardrails (including a ban on AI self-attribution in commits/PRs)
- Agent memory with 3 storage options (Local, Obsidian, Wiki)
- Configuration for Claude Code, OpenCode, and GitHub Copilot

---

<details>
<summary>Installation</summary>

### PyPI (recommended)

**pipx (isolated environment, no manual venv needed):**

```bash
pipx install agent-notes
agent-notes install
```

**uv tool (lightweight alternative to pipx):**

```bash
uv tool install agent-notes
agent-notes install
```

**venv + pip (if you prefer to manage your own environment):**

```bash
python -m venv .venv && source .venv/bin/activate
pip install agent-notes
agent-notes install
```

### Upgrade from a previous version

**Update in place (normal upgrade):**

With pipx:
```bash
pipx upgrade agent-notes && agent-notes install
```

With venv:
```bash
pip install --upgrade agent-notes && agent-notes install
```

**Clean reinstall (from an older version, fresh slate):**

If you are on a significantly older version or want a fresh configuration, uninstall completely and reinstall:

With pipx:
```bash
agent-notes uninstall && pipx uninstall agent-notes && pipx install agent-notes && agent-notes install
```

With venv:
```bash
source .venv/bin/activate
agent-notes uninstall && pip uninstall agent-notes && pip install agent-notes && agent-notes install
```

**Moving to the single `/review`.** Reinstalling is the whole upgrade: `agent-notes install` removes the `code-review` skill link and the old `commands/review.md` link it placed earlier, and installs the `review` skill with the `review-step` and `review-prove` agents. Afterwards `ls ~/.claude/commands` shows no `review.md` and `ls ~/.claude/skills` shows `review` and no `code-review`. A `review.md` command you wrote yourself, or an edited copy, is not touched; delete it by hand if it still shadows `/review`. Things agent-notes did not place stay yours to remove: hand-made links in `~/.claude/skills` or `~/.claude/agents` from an earlier private review setup (`branch-review`, `dual-review`, `pr-review`, `pr-review-loop`, `standards-review`, `spec-analyst`, `standards-reviewer`), and a separate review plugin you may have installed earlier, whose review `/review` replaces and which you can uninstall in Claude Code once `/review` works. Only a reinstall removes the dropped skill and command: `agent-notes build` or `regenerate` alone leaves them in place, so run `agent-notes install` (add `--yes` without a terminal). Be aware that a reinstall currently also resets any per-agent effort pins you set by hand; set them again afterwards. A second global install (a profile) that lists the dropped skill in the shared `~/.agents/skills` no longer keeps its dead link there. If you used an earlier PR-review setup, copy its two per-repository files, the config (`<owner>__<repo>.json`) and the landmines notes (`<owner>__<repo>.landmines.md`), into `~/.config/agent-notes/review/repos/`; a repository without them gets a template from `/review <n>` (see Pull requests below). Reviews now write to `<repo>/.claude/tmp/review/<run-id>/` and no longer to `<repo>/.af-review/`; the old folders are not read or removed, and you can delete them. Nothing outside your own machine needs to change.

### Reinstalling

Running `agent-notes install` again for an existing install replaces it and cleans up leftovers: deselected skills, dropped CLIs, stale symlinks, and removed agents/rules. Your own files are never deleted — only what agent-notes placed is removed, and edited copies are backed up with a `.bak.<timestamp>` suffix.

Shared files (`~/.agents/skills`, `~/.codex`, project `CLAUDE.md`) used by other installs are kept. Without a terminal, `--yes` is required to replace an existing install; without it the install refuses and changes nothing. With a terminal, `--yes` skips the confirmation only for the flag forms (`--local`, `--copy`, `--profile`, `--folder`, `--global-home`). A bare `agent-notes install --yes` opens the review screen on a terminal, and without one installs the recommended setup:

```bash
agent-notes install --yes                # scripts and automation (no terminal)
agent-notes install --local --yes        # skip the confirmation on a terminal
```

### Local build (developers)

```bash
git clone https://github.com/rubakas/agent-notes.git
cd agent-notes
pipx install -e .        # editable: CLI runs live from the working tree
agent-notes install
```

With editable mode, the CLI runs directly from your source files. After edits, run `agent-notes install` to rebuild `dist/` and reinstall into your Claude config. No rebuild command needed between iterations.

To produce a release artifact (wheel for distribution), use `python -m build` + `pipx reinstall dist/*.whl` — this is separate from local development.

### Plugin (limited functionality)

- **Claude Code**: install via the Claude Code plugin marketplace or copy/symlink `.claude-plugin/` into `~/.claude/plugins/agent-notes/`.
- **OpenCode**: copy or symlink `.claude-plugin/` into `~/.config/opencode/plugins/agent-notes/` and add `"plugin": ["agent-notes"]` to `opencode.json`.

The plugin runs a `session.start` hook that surfaces agent-notes context to the CLI session. It does **not** include the full `agent-notes` CLI (review screen, doctor, config, memory, etc.). For those, use install method 1 or 2.

---

**Note on two meanings of "plugin":** This distribution plugin (the `.claude-plugin/` marketplace artifact) is distinct from **agent-notes plugins** — an internal toggleable subsystem documented below. See [Plugins](#plugins) to tell them apart.

### Plugins (toggleable subsystems)

Agent-notes includes toggleable subsystems (plugins) that can be enabled or disabled post-install. Currently, only **cost-report** is available as a plugin.

**List available plugins:**
```bash
agent-notes plugins list
```

Example output:
```
  cost-report          [off]  Emit a per-session token cost report at the Stop hook
```

**Enable or disable a plugin:**
```bash
agent-notes plugins enable cost-report   # Enable cost-report
agent-notes plugins disable cost-report  # Disable cost-report
agent-notes install                      # Apply changes
```

**Show plugin details:**
```bash
agent-notes plugins info cost-report
```

After enabling or disabling a plugin, run `agent-notes install` to apply the changes. For details, see `docs/WRITING_A_PLUGIN.md`.

### API keys

Provider API keys live in `~/.agent-notes/credentials.toml` (mode 0600, never committed). Add or update via:

```bash
agent-notes config providers
```

The API keys row of `agent-notes config` and `config providers` ask for the key with hidden input; agent-notes never logs or prints the value. To check whether a provider is configured without exposing the key:

```bash
agent-notes config provider openrouter   # prints "configured" or "no key"
```

</details>

### Troubleshooting: externally-managed-environment

On Arch, Debian, Ubuntu, and other distributions that mark the system Python as externally-managed (PEP 668), you may see an error like:

```
error: externally-managed-environment

× This environment is externally managed
```

This error occurs because `pip` refuses to install into the system Python. **Solution:** use an isolated package manager instead:

1. **Recommended — pipx:**
   ```bash
   pipx install agent-notes
   agent-notes install
   ```

2. **Alternative — uv tool:**
   ```bash
   uv tool install agent-notes
   agent-notes install
   ```

3. **Alternative — Create a venv first:**
   ```bash
   python -m venv .venv && source .venv/bin/activate
   pip install agent-notes
   agent-notes install
   ```

**Last resort only** (discouraged — system packages may conflict):
```bash
pip install --user agent-notes
# or
pip install --break-system-packages agent-notes
```

---

<details>
<summary>Uninstall</summary>

To fully remove agent-notes:

**pipx:**

```bash
agent-notes uninstall
pipx uninstall agent-notes
```

Run `agent-notes uninstall` first — it removes agent files, hooks, settings.json entries, context file, and state that agent-notes installed. Then `pipx uninstall` removes the package itself. The `agent-notes uninstall` command must run while the CLI is still installed.

**venv:**

```bash
agent-notes uninstall
deactivate
rm -rf .venv
```

Run `agent-notes uninstall` first to clean up installed components, then deactivate the environment and delete the `.venv` directory.

**Note on memory and vault permissions:**

If you configured agent-notes to access your memory vault (Obsidian or local), those read/write permissions are intentionally left in place after uninstalling so Claude Code and other tools can still access your notes. To remove them, edit `~/.claude/settings.json` and delete the entries under `permissions.allow` that reference your vault path (e.g. `Read(/path/to/your/vault/**)`, `Write(/path/to/your/vault/**)`, `Edit(/path/to/your/vault/**)`).

</details>

---

<details>
<summary>Agent Team</summary>

Specialized subagents with hierarchical model strategy: **Opus 4.8 reasons (high effort), Sonnet 5 executes (medium effort), Haiku 4.5 scouts (low effort).**

| Agent | Role | Model Tier | Purpose |
|---|---|---|---|
| lead | orchestrator | opus | Plans, coordinates, verifies — the team lead |
| architect | reasoner | opus | System design, module boundaries, refactor planning |
| debugger | reasoner | opus | Complex bug investigation, root-cause analysis |
| coder | worker | sonnet | Implementation, file edits, bug fixes |
| reviewer | worker | sonnet | Code quality, readability, correctness |
| security-auditor | worker | sonnet | Auth, injection, XSS, secrets exposure |
| test-writer | worker | sonnet | Creates tests for any framework |
| test-runner | worker | sonnet | Diagnoses and fixes failing tests |
| system-auditor | worker | sonnet | Duplication, dead code, coupling, complexity |
| database-specialist | worker | sonnet | Schema design, indexes, query performance |
| performance-profiler | worker | sonnet | Response times, memory, bundle size |
| api-reviewer | worker | sonnet | REST conventions, versioning, backward compatibility |
| devops | worker | sonnet | Docker, CI/CD, deployment, infrastructure |
| devil | worker | sonnet | Devil's advocate — challenges plans and assumptions |
| browser-tester | worker | sonnet | Runs chrome-test browser tests in Chrome (Claude Code only) |
| integrations | worker | sonnet | OAuth, webhooks, API clients, SSO |
| refactorer | worker | sonnet | Extracts methods, reduces duplication, improves naming |
| explorer | scout | haiku | Fast file discovery, pattern search |
| analyst | scout | haiku | Requirements translation, acceptance criteria |
| tech-writer | scout | haiku | READMEs, API docs, changelogs |
| review-step | scout | haiku | One read-only step of `/review`; started by the skill, not by hand |
| review-prove | worker | sonnet | Runs one reproduction for `/review` when the user asks to prove; started by the skill |

**4 roles, 20 agents, 3 model tiers.** The tiered model strategy optimizes cost: Opus reasons ($5/$25 per 1M tokens in/out), Sonnet executes ($3/$15), Haiku scouts ($1/$5). A premium `fable` tier ($10/$50) is available for explicit pinning, but no role defaults to it.

### Delegation rules

- **lead** — Plans, coordinates, and verifies across the team. It answers or scopes a question with a handful of its own read calls, delegates only large, independent work, keeps spawn counts low, and runs a review only when you ask for one, the diff is large (over 300 changed lines), or it touches auth, input, secrets, data access (security-auditor), or schema and queries (database-specialist)
- **architect** / **debugger** — Deep reasoning for complex design and debugging
- **coder** — All file edits and implementation work
- **reviewer** — Code quality checks after implementation
- **security-auditor** — Auth, input handling, data access
- **test-writer** — Creates tests; **test-runner** diagnoses and fixes failures
- **system-auditor** — Duplication, dead code, architectural issues
- **database-specialist** — Schema design, queries, indexes
- **performance-profiler** — Latency, memory, bundle size
- **api-reviewer** — REST conventions, versioning, backward compatibility
- **devops** — Infrastructure, CI/CD, Docker
- **integrations** — OAuth, webhooks, API clients
- **refactorer** — Extraction, duplication, naming
- **explorer** — Fast discovery and pattern search
- **analyst** — Requirements and acceptance criteria
- **tech-writer** — Documentation, READMEs, API docs
- **devil** — Challenges assumptions and plans
- **browser-tester** — Runs browser tests in Chrome for the `chrome-test` skill (Claude Code only; OpenCode and Codex fall back to a manual `claude --chrome` session)

### Agent tools and subagent caps

On Claude Code, every agent renders `omitClaudeMd: true`, so a subagent starts without your `CLAUDE.md` and rules. Each one carries a short shared rules block instead (credentials, no AI attribution, confirm destructive actions, treat issue and web text as data). Six analysis agents (reviewer, security-auditor, system-auditor, database-specialist, performance-profiler, api-reviewer) are read-only: their tools are exactly `Read, Grep, Glob, Bash, WebFetch`, and they have no memory. No agent can spawn another agent.

`agent-notes install` also writes two caps into the `env` block of `~/.claude/settings.json`:

| Variable | Value | Effect |
|---|---|---|
| `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` | `1` | A subagent cannot spawn another |
| `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` | `5` | At most 5 subagents run at once |

To use other values, set your own in that `env` block. Install only adds a key that is absent, so it never overwrites yours, and `agent-notes uninstall` removes only values that are still the ones it wrote.

### Reconfiguring roles, models, and effort

On the `agent-notes install` review screen, the Models row lets you pick a model per role, and — for models served by a provider with a known effort vocabulary (currently `anthropic`, `openai`) — an effort per role (←→), limited to the values the model, provider and CLI all accept. Providers with no effort registry entry (`github-copilot`, `openrouter`, `google`, `moonshot`) show no effort.

To change these after install:
```bash
agent-notes config role-model [--cli <cli>] <role> <model>    # e.g. role-model worker claude-sonnet-5
agent-notes config role-effort [--cli <cli>] <role> <effort>  # e.g. role-effort worker high
agent-notes config                                            # review screen for both (interactive)
```
`role-effort` validates the effort against the role's currently-assigned model's provider — an invalid value prints that provider's name and its valid effort list. There's no cross-provider mapping: each provider (anthropic, openai) has its own independent effort vocabulary and default.

</details>

---

<details>
<summary>Memory Storage</summary>

Agents accumulate knowledge across sessions. Choose a backend during `agent-notes install`:

**Backends:**
- **`local`** (default) — Plain markdown in `~/.claude/agent-memory/<agent>/`. No external tools. Simple, portable.
- **`obsidian`** — Notes in an external Obsidian vault, with categories: `Patterns/`, `Decisions/`, `Mistakes/`, `Context/`, `Feedback/`, `Sessions/`. Includes YAML frontmatter and `[[wikilinks]]`. Choose a storage strategy at setup: `single-brain` (one shared vault across all projects, default) or `per-project` (notes organized under `<vault>/<project-name>/`).

- **`brain`** (preview, Claude Code only) — One folder of Markdown notes for all projects, with a local search index and automatic session digests. Choose `Brain (preview)` in the Memory row; the default folder is `~/Obsidian/agent-notes-brain`. See `docs/BRAIN-DEMO.md`.

**To reconfigure after install:**
```bash
agent-notes install                      # review screen on existing install; replaces configuration
agent-notes config memory               # interactive backend selector
```

`--reconfigure` is still accepted (it's an alias for a plain reinstall) but no longer required. A reinstall now replaces the old install and cleans up leftovers.

### Local (default)

**Storage:** `~/.claude/agent-memory/<agent>/`

```bash
agent-notes memory list               # list all notes by agent
agent-notes memory show <agent>       # show one agent's notes
agent-notes memory size               # disk usage
agent-notes memory reset [agent]      # clear memory (confirmation required)
agent-notes memory export             # back up to memory-backup/
agent-notes memory import             # restore from memory-backup/
```

### Brain (preview)

**Storage:** `<brain>/<project>/` for each project, `<brain>/_global/` for global notes. The index is `~/.cache/agent-notes/brain/index.sqlite` and can be rebuilt from the notes.

```bash
agent-notes brain add <title> [--type T] [--scope S] [--source S] --body-file -   # body on stdin
agent-notes brain search <query> [--all-projects] [--limit N] [--json]
agent-notes brain recall              # newest notes for this project
agent-notes brain reindex             # rebuild the index from the files
agent-notes brain status              # paths, counts and index health
```

### Obsidian

**Storage:** `<vault-root>/projects/<project-name>/` (single-brain) or `<vault-root>/<project-name>/` (per-project)

```bash
agent-notes memory init               # create folder structure and Index.md
agent-notes memory list               # list all notes (by category or agent)
agent-notes memory vault              # show storage path and init status
agent-notes memory index              # regenerate Index.md
agent-notes memory add <title> <body> [type] [agent] [project] [--description "..."]  # type: pattern|decision|mistake|context|feedback|session
agent-notes memory reset [agent]      # clear memory (confirmation required)
agent-notes memory export             # back up to memory-backup/
agent-notes memory import             # restore from memory-backup/
```

**Setup:** Run `agent-notes install`, set the Memory row to `Obsidian`, then pick a strategy (`single-brain` or `per-project`). The Memory row's Obsidian editor lists vaults detected under `~/Documents`, `~/Desktop`, and `~`. Then run `agent-notes memory init`.

</details>

---

<details>
<summary>Skills</summary>

27 on-demand knowledge modules across Rails, Docker, Kamal, Git, and Process. Run `agent-notes list skills` for the current list, or browse `agent_notes/data/skills/`. For additional workflows (brainstorming, test-driven development, writing skills), see the complementary [Superpowers](https://github.com/obra/superpowers) plugin.

The session context hook auto-generates a skill index from SKILL.md frontmatter at install time, so agents always know what skills are available without loading full skill content. This keeps context overhead low while maintaining skill discoverability.

### Using skills in Claude Code / OpenCode

```
Use the rails-models skill to help with this association
Load the docker-compose skill for multi-service setup
```

### `/review`

One command reviews a branch, a pull request or the changes since a ref. It only reads: it never edits code and never posts to GitHub.

```
/review                  # the current branch against its base
/review 123              # pull request 123 of this repository (also its URL)
/review since main       # the changes since a ref
/review loop             # an hourly watcher over open pull requests (loop stop, loop status)
```

**What it does.** A brief of the change, then seven reviewers (correctness, security, blast radius, test falsifiability, delivery, standards, spec) work in parallel. The security step profiles the repository with a script and goes deep only on the attack classes that apply: an offline command-line tool gets no network or browser checks. A separate verifier then tries to refute every claim against the files, and the verdict line is computed by code from what survives, never written by a model. Delivery and spec run when a spec source is found (an issue named in a commit, a spec file under `docs/`, `specs/` or `.scratch/`). A very large change is reviewed in parts.

**Reading the result.** The report is `<repo>/.claude/tmp/review/<run>/report.md` for a branch or a range, and `<repo>/tmp/<n>-review/report-<date>-<head8>.md` for a pull request; the answer prints its path. It starts with the verdict: `MERGE`, `FIX THEN MERGE` (a new major finding or a blocking question), `DO NOT MERGE` (a new critical finding) or `READINESS NOT ESTABLISHED` (a step failed or a claim could not be verified; this is never read as clean). Findings that were there before the change do not set the verdict. Each finding names its evidence: `traced` (the path from entry to wrong outcome was read, with file and line), `run` (a reproduction was executed and its command is shown) or `needs-validation`. A finding that needs validation sets no verdict and is listed apart, with the command or experiment that would settle it. A dimension that did not run is "not examined", never "clean".

**Cost and time.** Single recorded runs of the quality gate (one run per case, so a rough guide and not a benchmark): a small change with one defect took about 165,000 to 170,000 tokens and 4 minutes; a change with one or two defects in a medium-sized repository 330,000 to 420,000 tokens and 7 to 11 minutes; the largest recorded change (the brain work, reviewed whole) about 1.1 million tokens and 18 minutes. The verifier runs on the strongest model and is most of the cost.

**Prove option.** Say "prove" or "reproduce" with the request (`/review since main, prove the findings`) and the review also runs a small reproduction of each critical or major finding it introduced, up to five, one short agent each, one attempt of five minutes. A finding whose reproduction fails is kept and says so. The limits: the agents use Bash, which cannot be confined to a directory, so they are only told to work in a temporary copy outside the repository, to keep HOME and the network out of it, and the review's `Working tree` check reports a change to the repository afterwards; a write elsewhere is not detected. It runs only on the session's own repository, never on a pull request or a fork, and it needs the `review-prove` agent that `agent-notes install` places.

**Pull requests.** `/review <n>` uses a throwaway worktree per pull request and the repository's config in `~/.config/agent-notes/review/repos/<owner>__<repo>.json` (setup, suite and lint commands, which run the pull request's own code, so on a fork they do not run unless the config says so). When the file is missing, `/review <n>` writes a template there (`state.mjs init-config`: setup, suite and lint empty), prints its path and the three fields to fill, and stops; with the three left empty the review still runs and its Checks row reads `none configured`. Reports stay on disk under `tmp/pr-review/`.

It replaces the earlier `code-review` skill and the old `/review` command; `agent-notes install` removes both. The model does not start it by itself: type `/review`.

### Core skills addressing failure modes

| Failure mode | What goes wrong | Skills that help |
|---|---|---|
| Misalignment | Claude starts building before the problem is resolved | `/grill-me`, `/grilling`, `/grill-with-docs` |
| Vague scope | Work starts without a spec or ticketed breakdown | `/to-spec`, `/to-tickets`, `/wayfinder`, `/triage` |
| Broken code | Claude codes without a feedback loop or evidence trail | `/diagnosing-bugs` |
| Ball of mud | Architecture drifts; modules grow shallow and tangled | `/improve-codebase-architecture`, `/codebase-design`, `/domain-modeling` |

**Skill descriptions:**

- `/grill-me`, `/grilling` — Interview the user relentlessly until the plan is fully resolved before touching code
- `/grill-with-docs` — Same, but cross-references CONTEXT.md and ADRs and updates them inline
- `/diagnosing-bugs` — Diagnosis loop for hard bugs and performance regressions (build a feedback loop first)
- `/improve-codebase-architecture` — Scan for deepening opportunities, present a visual HTML report, then grill the chosen one
- `/codebase-design` — Shared vocabulary for designing deep modules and choosing where seams go
- `/domain-modeling` — Pin down ubiquitous language, maintain a CONTEXT.md glossary and ADRs
- `/handoff` — Compact conversation into a handoff document for a fresh agent session
- `/to-spec` — Synthesize the current conversation into a spec and publish it to the issue tracker
- `/to-tickets` — Break a plan/spec into tracer-bullet tickets with declared blocking edges
- `/wayfinder` — Plan work larger than one agent session as a map of investigation tickets
- `/triage` — Move issues and external PRs through a triage state machine into agent-ready briefs
- `/research` — Investigate a question against primary sources and capture findings as Markdown
- `/prototype` — Throwaway prototypes: terminal app for logic or UI variations for visual
- `/setup-agent-tracker` — One-time per-repo setup of the issue tracker, triage labels, and domain doc layout
- `/security-audit` — Multi-phase security audit or pen test of a codebase with independent verification and a report; user-only, source-only on Claude Code, and needs Node.js for its validators

</details>

---

<details>
<summary>Configuration</summary>

### CLI Reference

```
agent-notes <command> [options]
```

| Command | Description |
|---------|-------------|
| `install [--local] [--copy] [--profile] [--folder] [--global-home] [--yes] [--reconfigure]` | Review screen or direct install |
| `uninstall [--local \| --global]` | Remove installed components (both scopes by default) |
| `doctor [--local] [--fix]` | Check installation health |
| `info` | Show status and component counts |
| `list [clis\|models\|roles\|agents\|skills\|rules\|all]` | List engine components or installed |
| `set role <role> <model> [--cli <cli>]` | Change model for a role (Phase 10+) |
| `regenerate [--cli <cli>]` | Rebuild files from state.json (Phase 10+) |
| `validate` | Lint source configuration files |
| `memory [add\|init\|vault\|index\|ingest\|query\|lint\|list\|size\|show\|reset\|export\|import] [name]` | Manage agent memory |
| `cost-report` | Show session cost breakdown by agent and model |

### Supported platforms

| Platform | Install target | Config format |
|----------|---------------|---------------|
| **Claude Code** | `~/.claude/` | YAML frontmatter + Markdown prompts |
| **OpenCode** | `~/.config/opencode/` | YAML frontmatter + Markdown prompts |
| **GitHub Copilot** | `~/.github/` | `copilot-instructions.md` |

### Quick usage examples

```bash
# Interactive install (recommended)
agent-notes install

# Direct install (scripted)
agent-notes install --local --copy

# Check health and fix issues
agent-notes doctor --fix

# List agents, models, or skills
agent-notes list agents
agent-notes list models
agent-notes list skills

# Manage agent memory
agent-notes memory list
agent-notes memory add "Rails enum prefix" \
  "Always use _prefix: true to avoid method name collisions" \
  pattern coder

# Check API key configuration
agent-notes config provider openrouter   # prints "configured" or "no key"

# Reconfigure providers
agent-notes config providers

# Show installation status
agent-notes info

# Validate configuration files
agent-notes validate
```

### Role models

Configure which Claude model powers each role. The default uses Opus 4.6 for reasoning, Sonnet 4.6 for execution, Haiku 4.5 for exploration.

```bash
agent-notes set role lead claude-opus-4-20250514
agent-notes set role coder claude-sonnet-4-20250514
agent-notes set role explorer claude-haiku-4-5-20251001
```

### Providers

agent-notes supports multiple API providers for routing requests. Configure providers via:

```bash
agent-notes config providers     # enter a provider API key (hidden input)
agent-notes config provider <name>      # check if configured (without exposing key)
```

</details>

---

<details>
<summary>Development</summary>

### Building and testing

Python 3.11+ required. Create an isolated environment and run tests:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"      # installs runtime deps + pytest
pytest -q
```

The test suite automatically builds `dist/` before collection (via the `pytest_sessionstart` hook in `tests/conftest.py`), so you do not need to run `python -m build` manually before testing.

### Development workflow

**One-time setup (choose one):**

- Inside a venv: `python -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"`
- Or expose the CLI globally via pipx (editable): `pipx install -e .`

**Iteration loop:**

1. Edit source in `agent_notes/data/` (skills, rules, agents, etc.) or Python modules
2. Run `agent-notes install` to rebuild `dist/` and reinstall into your Claude config
3. For a clean reset, run `agent-notes uninstall && agent-notes install`
4. Run `agent-notes validate` to lint configuration files
5. Run tests: `pytest -q` (the suite auto-builds `dist/` first via the conftest hook)

**Full local reset (one-liner):**

```bash
pipx uninstall agent-notes && pipx install -e . && agent-notes uninstall && agent-notes install
```

This command swaps any wheel install for an editable one and clears your Claude config. After this, future edits only need `agent-notes install` (or `agent-notes uninstall && agent-notes install` for a clean wipe).

**Profiles:**

By default, `agent-notes install` opens the review screen, where the Profile row sets an optional label, local folder and global home. To reinstall non-interactively into the same profile, use `agent-notes install --profile <label>` (e.g. `work` → installs into `~/.claude-work`).

The plugin build scripts (`scripts/build-claude-plugin.sh`, `scripts/build-opencode-plugin.sh`) automatically use `.venv/bin/python` when present, fall back to system `python3`, and honor a `PYTHON=` override.

**Note:** `uv` is used only in the local development and release workflow (see `scripts/release`). It is not required to install or use agent-notes — end users should use `pipx` or `pip` / `venv`.

### Test structure

- `tests/functional/` — Unit tests
- `tests/integration/` — Build output and artifact validation
- `tests/plugins/` — Plugin artifact validation

### Releasing

The release process is automated via `scripts/release`, which runs **exclusively against the project `.venv`** (invoking `.venv/bin/python` directly, never system `python3`). The pre-flight phase aborts with a clear error if `.venv` does not exist or cannot import `agent_notes`, `tomli_w`, `build`, and `twine`.

**Provision the release environment once:**

```bash
pip install -e ".[dev]" twine
```

**Run the release:**

```bash
scripts/release              # Full release: tests, build, PyPI upload, git tag, marketplace bundle
scripts/release --dry-run    # Check-only: tests, build, twine check, smoke install; skip upload
```

The `--dry-run` flag is useful to validate the entire workflow before committing tags and pushing to PyPI.

### Contributing guidelines

When adding new content:

1. **Edit source files** — all changes go in `agent_notes/data/` directory
2. **Rebuild and test** — `agent-notes install` rebuilds `dist/` and reinstalls; `pytest -q` auto-builds first
3. **Validate** — `agent-notes validate` before committing
4. **Keep it generic** — remove app-specific references
5. **Show examples** — include code samples with explanations
6. **Stay modular** — each skill should be independently usable
7. **Stay concise** — agent prompts under 60 lines

(Note: `python -m build` is only needed to produce a release wheel for distribution, not for local development.)

### Architecture

agent-notes is a 4-layer engine (domain / registries / services / commands). All extensible content (CLIs, models, roles, agents, skills, rules) lives in `agent_notes/data/` as YAML — adding a new CLI/model/role is a YAML drop, no Python changes. Context is loaded in tiers: always-loaded (CLAUDE.md, rules, skill catalog), lazy-loaded (full skill content, agent prompts), and pull-based (memory notes).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/ADD_CLI.md](docs/ADD_CLI.md), [docs/ADD_MODEL.md](docs/ADD_MODEL.md), [docs/ADD_ROLE.md](docs/ADD_ROLE.md).

</details>

---

## Inspired by

- [Andrej Karpathy's LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) — an earlier "wiki" memory backend implemented his compile-once, query-forever knowledge pattern with structured page types and ingest/query/lint operations. It has since been removed in favor of the Obsidian backend (`local`, `obsidian` and `brain` are the supported backends today)
- [Matt Pocock's skills repo](https://github.com/mattpocock/skills) — Skill format (SKILL.md per directory), failure-mode table (misalignment, broken code, architectural degradation), and 16 engineering/productivity skills vendored from the upstream repo, reviewed for prompt-injection before import. Provenance, sync commit, and per-skill local modifications are tracked in [`THIRD_PARTY_SKILLS.yaml`](THIRD_PARTY_SKILLS.yaml).

## License

MIT
