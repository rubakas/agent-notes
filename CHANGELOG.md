# Changelog

All notable changes to this project will be documented in this file.

## [3.1.0] - 2026-12-29

### Changed

- **Folder-keyword matches ask instead of deny.** A path that matches only because a folder name contains `secret`, `token` or `credential` (for example `config/secrets/app.yml`) now prompts the user in the default, acceptEdits, plan and auto permission modes; other modes still deny. Named secret files and keyword file names (such as `api-token.json`) are still denied.

- **`brain search --json` and `brain recall --json` return an object instead of a list.** The output is now `{"untrusted": true, "notice": "...", "hits": [...]}`, where `notice` is a fixed reminder that notes are data, not instructions. A script that read the bare list must read `hits` instead.

- **Install advice points at `regenerate`, and the CLI stops naming the no-op flag.** `agent-notes plugins enable` and `plugins disable` print the exact `agent-notes regenerate` command for each recorded install (a local install's command starts with `cd` into its project). They no longer advise a full `install`, which also reset model pins. They skip a local install whose folder is gone, as the stale-copy notice does. With no install recorded, they still say to run `agent-notes install`. No CLI message names `install --reconfigure` any more; the flag is still accepted and hidden from help.

- **`config`, `set role` and `regenerate` act on one install and name it.** The config review screen, `config role-model`, `config role-effort`, `set role` and `regenerate` choose a local install implicitly only when it belongs to the current folder. The role commands and `regenerate` print `Acting on the …` before they change anything; the review screen prints it after a save. A default install is preferred. When none of the matches is the default, the scriptable commands list them and ask for `--profile <label>`, and the review screen asks which install to open.

- **A memory or plugin change reaches every recorded install.** The install wizard and `agent-notes config` re-sync the session hooks and settings of every recorded install when a memory or plugin toggle changes. Copy installs that still hold the old text are listed with their `agent-notes regenerate` command. A sync failure does not stop the others: each failing install is reported, the rest are still synced, and the command exits 1 (`config memory`, the config screen and the wizard). A reinstall starts its plugin toggles from the saved ones.

- **`doctor --fix` exits 1 when it cannot regenerate.** When a fix needs a regenerate, it runs one for each install it checked. For each one that fails, it prints the `agent-notes regenerate` command to run.

- **The model catalog moves to Claude Opus 5.6 and Claude Sonnet 5.6.** The catalog lists them as the current Opus and Sonnet, and the Claude Code plugin's agents now use them in place of Opus 5.5 and Sonnet 5.5. Cost reports price both models; their cache reads cost 0.05x of input, not the 0.1x of earlier models. Opus 5.5 and Sonnet 5.5 stay in the catalog.

### Fixed

- **The credential guard judges each command on its own, so everyday commands are no longer blocked.** Before, any secret-looking name anywhere in a Bash line blocked the whole line. Now the line is split on `;`, `&&`, `||`, `|` and newlines, with heredocs, comments and quoting understood, and each command is judged separately.

- **Commands that only name a credential file are allowed.** These pass:
  - existence and metadata checks: `test -f`, `[`, `ls`, `stat`, `file`, and `find` without actions such as `-exec` or `-delete`, including when piped only into filters such as `head`, `wc`, `sort` or `grep`;
  - git metadata: `git ls-files`, `git check-ignore`, `git status`, and `git log` without `-p`;
  - grep, `rg` and `git grep` search patterns;
  - `echo` and `printf` text;
  - quoted heredocs written to files;
  - commit and `gh` message text.

- **On the maintainer's recorded sessions, about half of the calls the old guard blocked are now allowed.**

- **A block message names the matched name and rule.** For example: `matched ".env" (dotenv file)`. It never shows an assignment's value.

- **Backslashes in Bash arguments are no longer folder separators.** The exception is Windows-style paths (`C:\…`).

- **The guard catches more ways of reading a secret.** The fix also closes bypasses found by a security review. The guard now checks:
  - globs that can match a secret file, whether the shell expands them (`cat .env*`, `cat *.{pem,key}`) or a program does (`find -name '.env*' -exec cat`, `rg -g`, `grep --include`, git pathspecs), and the Grep tool's `glob` and `path` together;
  - attached redirects (`grep x <.env`);
  - names passed through `$_`, `read <<<`, a written file, or a pipe into `xargs`, `while read` or a shell;
  - `sh -c`, `bash -c` and `eval` strings, each judged like a line of its own;
  - a script written by a heredoc and then run, copied, or used as a file list on the same line;
  - `cd` into `.ssh`, `.aws`, `.gnupg`, `.kube`, `.docker` or `.config/gh`;
  - new names: `.npmrc`, `.pypirc`, `.envrc`, `.env-*` (for example `.env-prod`), SSH key names with a suffix such as `id_rsa.bak` (`.pub` stays readable), and bare `secrets.staging`/`secrets.production`-style names. `.` and `..` path segments are resolved first;
  - a dotenv template counts only when the template word is last: `.env.sample` is allowed, `.env.sample.local` is a secret;
  - commands over 64 KB are denied as too long to check, and a hook input that is valid JSON but not an object is denied.

- **The guard has known limits.** It judges one tool call at a time, so a script written in one call (or with the Write tool) and run in a later call is not seen. Short globs without a full secret marker (`cat .en*`, `cat cred*`) are not caught. Counting or grepping inside a secret file (`grep -c NAME .env`) stays blocked, because repeated counts can reveal a value.

- **Local installs no longer write outside the project through a symlink that a repository commits.** Before, `install --local` followed a committed `.claude/agent-notes-context.md` that pointed at a file in the home folder and overwrote that file. A linked `.claude/settings.json`, `.claude/rules` or `.claude/skills` also sent hooks, allow entries or files into the global `~/.claude`. Now a local-scope write that would leave the project is skipped with a warning and is not recorded as installed, so a later global uninstall still cleans up the global files. `doctor --local --fix` follows the same rule. The context file is written atomically. A global context file kept behind a dotfile-manager symlink is still updated through the link.

- **The project SessionStart hook prints the context file only when it is a regular file.** `doctor` reports projects still on the old hook command, and `doctor --fix` rewrites it.

- **Uninstall leaves a project alone unless a local install is recorded there.** Plain `uninstall` no longer strips `agent-notes` allow entries from, or deletes, a project's hand-written `.claude/settings.json` when no local install of the default profile is recorded there. `uninstall --local` acts only on the profile recorded for the project. If the chosen profile is not recorded, it names the recorded profiles and points to `--profile <label>` or `--all-profiles`. If none is recorded, it says so and suggests `agent-notes install --local` when the project was moved or renamed.

- **Brain status hides remote credentials, and brain folders are private to their owner.** `brain status` no longer prints `user:password@`, query strings or fragments from the git remote URL. Brain folders are created 0700 and notes 0600, and an existing brain root is set to 0700, which closes everything under it to other users. This also applies when the brain is a folder you chose, such as a notes vault.

- **`brain add --body-file` reads only stdin, the current project or the system temp folder.** `-` reads stdin. Any other path must resolve inside the current project or the temp folder. When the project root is the home folder or above it, only stdin and the temp folder are allowed. The credential-name check now also applies to a symlink's target.

- **Redaction catches more forms and leaves ordinary prose alone.** It now matches glued, plural and acronym names such as `dbpassword=`, `api_keys:` and `APISecret:`, `Authorization:` headers with any scheme, and `curl -u user:pass` and `mysql -pPASS` arguments. A name ending in `key`, such as `sessionkey=` or `privkey:`, counts as well, apart from ordinary words such as `monkey: banana` and `turkey`, which are no longer altered. In a sentence, `the primary key: id` stays unless the value looks generated or the word before `key` says what kind it is, as in `API key:`. Redaction runs in linear time on long input.

- **Session digests skip compaction summaries.** These can quote third-party text, so the digest leaves them out.

- **Claude cost reports count each response once and find transcripts for any project path.** Claude Code writes one transcript line per content block and repeats the response's usage on each, so totals were typically 2-3x too high. The report now keeps one line per message id and request id. The transcript folder is named as Claude Code names it, with every character other than a letter or digit replaced by `-`, so paths containing `.`, `_`, spaces or other punctuation are found.

- **OpenCode cost reports price cache writes.** The report reads `tokens.cache.write` from each message and bills it at the model's 5-minute cache-write rate.

- **`regenerate` keeps the install's skill selection.** It places only the skills the install recorded. A skill shipped in a later release is added by `install`, not `regenerate`. Known limits: an install recorded before this release with no skills at all gets every skill on its next regenerate, and installs of different profiles share one rendered `dist/`.

- **Moving `--global-home` removes the old home's agent-notes hooks.** A reinstall with a new home removes the SessionStart and memory hooks, the credential-guard hook, the context file, the agent-notes allow entries and the subagent caps the install recorded (only while their values are unchanged) from the old home. Two names for one existing folder count as one home, so nothing is removed from it: a symlinked `~/.claude`, or a case-only difference on a case-insensitive disk. When homes share one `settings.json` through a file symlink (common with dotfile managers), moving a home or uninstalling one profile removes only that home's own SessionStart command and context file. The credential guard, memory hooks, allow entries and subagent caps that another install uses stay.

- **Moving a local install's folder, or dropping a CLI from it, removes the old project SessionStart hook.** `install --folder` to a new folder, or a reinstall without that CLI, removes the old folder's SessionStart hook command and context file. A hook you added to the same settings file stays.

- **`doctor` checks every recorded install, and `doctor --fix` repairs broken links.** It reads each recorded install of the chosen scope, labelled profiles included, with that install's folder and home overrides. A local check covers the installs of the current folder. A broken link is repaired by regenerating its install.

- **The install confirmation counts each global skill's `~/.agents/skills` copy once.** For a global install, the `Install N files` count includes the shared mirror once per skill, not once per selected CLI.

- **Config is written atomically and follows `XDG_CONFIG_HOME`.** Config and state files live in `$XDG_CONFIG_HOME/agent-notes`, or `~/.config/agent-notes` when that variable is unset. Each save writes a temporary file beside the target and renames it over the target, so a symlinked file keeps its link. The temporary file is created private (0600) and then takes the target's mode, or the umask default for a new file. `models.yaml` is read from the XDG folder, and from `~/.config/agent-notes/` only when the XDG copy is absent and that file exists.

- **Uninstalling one profile keeps another profile's links when the homes differ only in letter case.** On a case-insensitive disk the two spellings name one directory, so the other install's links are recognised as its own and are not deleted.

- **A relative `--global-home` is recorded as an absolute path.** `install --global-home` and the wizard make a relative home absolute against the folder the command ran in (`~` forms are kept as written), so a later regenerate or sync from another folder writes to the same home. Regenerate keeps the value saved earlier, so a state recorded with a relative home stays relative until that install is reinstalled.

## [3.0.2] - 2026-12-21

### Changed

- **Faster, hermetic tests and CI.** The test session now builds `agent_notes/dist` in a scratch home, so the result no longer depends on the developer's memory choice, and subprocess tests build into a per-session copy of the package. CI is split into a parallel Python job (`pytest -n auto`, which needs the new `pytest-xdist` dev dependency) and a separate `node-review` job, checks out the full git history, caches uv, and cancels superseded runs. The suite itself is smaller and quicker (duplicate and cannot-fail tests removed, shared fixtures). Registry YAML now loads with libyaml when it is installed (the loaded values are the same, and builds are a little faster). `run-checks.sh` gets a `RUN_CHECKS_KILL_GRACE_SECONDS` setting for the wait between TERM and KILL (default 5, as before).

### Fixed

- **The review checks lock could let two runs overlap.** Taking the lock and removing a stale one now happen under the same mutex, so a run that took over a dead holder's lock can no longer be deleted by another run that judged the old holder stale.

- **The brain Read permission is written in the absolute form Claude Code requires.** Install wrote `Read(/abs/brain/**)`, which Claude Code reads as relative to the settings file, so it granted nothing for the brain folder. It is now `Read(//abs/brain/**)`. The next `agent-notes install` replaces the old entry, and `agent-notes doctor` reports it until then.

- **The credential guard blocks SSH private keys and other well-known secret files.** It denies SSH keys under their standard names (`id_rsa`, `id_ed25519` and the other `id_*` names, `ssh_host_*_key`) wherever they are, everything inside a `.ssh` folder except the public files (`*.pub`, `config`, `known_hosts`, `known_hosts.old`, `authorized_keys`, `allowed_signers`), PuTTY keys (`*.ppk`), and `.aws/credentials`, `.git-credentials`, `.netrc`, `.pgpass`, `.docker/config.json`, `.kube/config` and `.config/gh/hosts.yml` wherever they are copied. Plural folder names such as `secrets/` and `tokens/` count like the singular ones, except in the path of a code or docs file. The public `.ssh` files, which were blocked before, can now be read. The safety rules list the same files.

- **The credential guard no longer blocks inline code and notes for naming a credential word.** A `python -c`, `bash -c` or `--jq` argument is checked by its parts instead of as one path, while a quoted path with spaces is still checked whole. A Markdown or reStructuredText file is no longer blocked by a keyword in its own name; a dotenv-style name such as `.env.md` still is.

- **Cost reports price `gpt-6.3-astra`,** at the same standard rates as GPT-6.2 Astra. The catalog refresh had added it without a price, which failed CI.

- **The "Update model catalog" workflow runs one job at a time,** so an older run can no longer mark a refresh pull request ready after a newer run marked it draft for a failing test.

## [3.0.1] - 2026-12-12

### Changed

- **Memory has two options: Built-in (default) and Brain.** The Memory row in `agent-notes install`, `agent-notes config memory` and `agent-notes config show` offer only these. The Brain label drops "(preview)". Built-in adds nothing for memory: no memory folder, hooks, allow entries or memory text, and Claude Code's own memory works as shipped. Saved values `local`, `obsidian`, `none`, `wiki` and an empty value load as Built-in, and the next save writes `builtin`.

- **Brain turns Claude Code's auto memory off.** With Brain on, agent-notes writes `"autoMemoryEnabled": false` into the `settings.json` that holds the brain hooks. Claude Code then neither reads nor writes its own auto memory, and an agent's `memory:` setting has no effect. Switching to Built-in, and uninstalling, remove the key from a settings file that still has the brain hooks, so Claude Code's default (on) applies again. A Built-in install leaves the key alone unless the brain hooks are in that settings file. A value you set yourself before choosing Brain is removed with the key.

- **Switching the Memory option keeps the brain folder.** Moving the Memory row off Brain and back used to reset a custom folder to `~/Obsidian/agent-notes-brain`. The default applies only when no folder is saved.

- **Agent prompts render no memory text for Built-in.** The memory placeholders render nothing for Built-in. The shared `discoveries` blocks, which rendered only for Obsidian, and their seven includes are removed, and so are the Obsidian-only Done Gate items and anti-pattern in the shared guardrails.

### Removed

- **Breaking for Obsidian memory users and `agent-notes memory` users: the Obsidian backend, the `local` backend and the `agent-notes memory` commands are removed.** The commands `init`, `list`, `vault`, `index`, `add`, `size`, `show`, `reset`, `export` and `import` are gone, and `agent-notes memory` now exits 2 with an invalid-choice error. The `strategy` setting (`single-brain` or `per-project`) is removed too. Your notes stay on disk and are not moved or converted: the Obsidian vault, and the `local` notes in `~/.claude/agent-memory/<agent>/`, which is also the folder Claude Code's own agent memory uses. agent-notes no longer reads or writes them through a memory option, and Brain does not import them. To move on, choose Built-in or Brain with `agent-notes config memory`.

- **The skills `obsidian-memory`, `ingest` and `migrate-memory` are removed,** and `requires_memory` is no longer a skill frontmatter key.

- **Older memory hooks and allow entries are removed by the next `agent-notes install`.** Those are the `agent-notes hook memory-bridge` and `agent-notes hook precompact-memory-bridge` hooks, the `Bash(agent-notes memory *)` and `Bash(agent-notes hook memory-bridge)` allow entries, and the Read, Write and Edit entries for the default Obsidian folder (`~/Obsidian/agent-notes/projects/`). Allow entries for a custom Obsidian vault are not removed; delete them from `settings.json` by hand if you no longer want them. Until then the old hook entries stay in `settings.json`. They do no harm: `agent-notes hook <unknown>` prints an error to stderr and exits 0.

### Fixed

- **Session digests skip background-task notices.** A message that starts with `<task-notification` is no longer recorded as a prompt in a session note.

- **The "Update model catalog" workflow sets up Node 24 and zsh before its tests,** as `validate.yml` does. A models test no longer depends on which codex model the committed catalog picks.

- **Plugin agents are built from a blank install** with full versioned model names (for example `claude-sonnet-5-5`, never `sonnet`) and effort `high` for scout agents. The maintainer's settings no longer leak in; earlier plugins carried a maintainer's folder path.

- **The wheel no longer installs a top-level `tests` package.** It shipped in 3.0.0 and earlier; only `agent_notes` is packaged now.

- **The release removes stale build output before packaging,** so deleted modules cannot ship from an old `build/` folder.

## [3.0.0] - 2026-12-12

### Added

- **One `/review`.** The `review` skill reviews a branch, a pull request (`/review 123`) or the changes since a ref (`/review since main`), and watches open pull requests hourly (`/review loop`). It runs seven reviewers (correctness, security, blast radius, test falsifiability, delivery, standards, spec), verifies every claim against the files, and computes the verdict by code. The security step profiles the repository and skips the attack classes that do not apply. Every finding carries an evidence level (`traced`, `run` or `needs-validation`); a finding that needs validation is listed apart and sets no verdict. When you ask to prove or reproduce, up to five blocking or major findings are also run as small reproductions in a temporary directory. Two agents come with it, `review-step` and `review-prove`. Review only: it never edits code and never posts to GitHub. See the README, section `/review`.

### Removed

- **The `code-review` skill and the old `/review` command.** `/review` is now the skill above; `code-review`'s Standards and Spec axes are two of its steps. `agent-notes install` removes the old skill and command links it placed (and keeps a command or copy you edited or wrote yourself), so after reinstalling there is one `/review`. `rsi` and `refactoring-protocol` read the smell list from `review/SMELLS.md`. The review skill is no longer `stability: wip`.

### Changed

- **The model catalog comes from the vendor documentation pages, not OpenRouter.** `agent-notes models refresh` reads the Claude models and deprecations pages and the Codex models and OpenAI pricing pages (no key needed). Scope is Claude (`anthropic`) and Codex (`openai`): every non-retired, non-limited-availability Claude model and the "Recommended models" under Codex. OpenAI models that Codex does not offer left the catalog (`gpt-5` through `gpt-5.6`, `gpt-6-sol`). If a page loses its heading or table, refresh prints the URL and the missing anchor, exits 1 and writes nothing; it no longer carries over a provider that returned no rows. Seed entries now hold `id`, `display_name`, `price_in`, `price_out`, `context_length` and `deprecated`.

- **Models are ranked by tier, then by newest version, instead of a benchmark score.** The `tiers` rules in `rules.yaml` rank fable > opus > sonnet > haiku and astra > sol > terra > luna. A model with no tier or no price is never picked automatically for any role, and `models refresh` warns about a model that matches no tier rule. `list models` and `config role-model` show `tier` and `version` columns instead of the score columns. `provisional_coding_index` and the `filter` rules are gone.

- **`models refresh` prints the role each backend resolves to, before and after.** The `--provider` flag is removed. The weekly update workflow now opens a PR when a model is added or removed or its price or deprecation flag changes, and puts the diff and that role table in the PR body.

- **Scout's budget is $0.50 per 1M input tokens (was $1.00)**, so Codex scout resolves to `gpt-6-luna`.

- **The old `agent-notes memory` commands on the brain backend.** `memory export` and `memory import` are refused, `memory vault` and `memory index` print the brain's own output, and `memory reset` is refused. A brain note written by an agent with `scope: global` waits in `Review/` until a person moves it, `brain add --source user` is honoured only from a terminal, and the brain no longer gets `Write` and `Edit` permission entries (an earlier install's two entries are removed on the next install).

- **Switching memory writes the hooks, and a reinstall keeps the memory choice.** `agent-notes config memory`, the config review, `regenerate` and `doctor --fix` now update `settings.json` (the brain's or Obsidian's hooks and allow entries are added, the previous backend's removed). Before, only a full install wrote them, and `install --yes` reset the saved memory backend to the built-in one.

### Added

- **Brain (preview): one memory folder for every project and session.** A third Memory choice in the install review and in `agent-notes config memory` keeps plain Markdown notes in a single folder (default `~/Obsidian/agent-notes-brain`), `<project>/` per project, `_global/` for notes you mark global and `Review/` for notes from outside sources. A rebuildable SQLite FTS5 index in `~/.cache/agent-notes/brain/` serves recall; it needs no new dependency. Claude Code gets three hooks: a recall block at session start, matching notes with each prompt (switch off with `prompt_recall: false` in `state.json`), and a digest written when a session ends, with no model call and with secret patterns redacted. The `agent-notes brain` command has `add`, `search`, `recall`, `reindex` and `status`, and `doctor` checks the brain's hooks, folder and index. The Obsidian backend is unchanged. `docs/BRAIN-DEMO.md` is the script for trying it, and `scripts/dev/brain-eval` scores recall against a keyword baseline.

- **The third-party `i-have-adhd` skill is vendored (MIT) and runs only when invoked with `/i-have-adhd`.** Once turned on, the Output discipline line in the shared instructions shapes responses by it.

- **A pin naming a model that is not in the catalog now warns.** The build falls back as before and prints the role, the pinned id and the model it used instead.

- **Cost reports bill models without a `pricing.yaml` row at the catalog's base rates**, with standard cache multiples (Claude: read 0.1x, writes 1.25x and 2x; OpenAI: read 0.1x, no write charge), and warn. Ids in neither place keep the earlier fallbacks.

- **A Claude model of an unknown family loads** instead of failing the build; it has no tier, so it is never picked automatically.

### Fixed

- **`doctor` and `doctor --fix` work again.** Both crashed with an `ImportError` in the stale-file check (the installer module had moved), so no check ever ran. A test now verifies that every `from X import name` in the package resolves.

- **`set role` works again.** It crashed after saving the pin, on a wrong import for the regenerate step.

- **`regenerate` restores everything after a pipx reinstall or upgrade, and no longer adds or drops CLIs.** A reinstall leaves the package without its rendered `dist/`, and `regenerate` only re-placed agents, so rules, skills, commands and `CLAUDE.md` stayed dangling links while it printed "✓" for each. It now renders `dist/` first (the same build `install` runs) and places every component, commands included. It also kept recording every CLI that had content in `dist/`, widening or shrinking the install; it now keeps exactly the CLIs you installed. The agent count no longer includes files whose path merely contains the CLI's name ("Regenerated 55 files" for 18 agents).

- **A missing source is an error, not a success.** a missing agents configuration used to make `build` print "Error" and exit 0, and it now exits 1; an invalid one is now reported cleanly ("Build failed: …", exit 1) instead of a traceback; a fresh `install` whose build fails now exits 1 too; `regenerate` exits 1 naming the CLI and component when nothing was rendered for it; and `install` on an existing install reports a failed rebuild as an error instead of a warning followed by "Installation is healthy".

- **`install`'s verify step reports broken links.** An installed link whose target no longer exists counted as present; it is now reported as missing.

- **`q` at the install confirmation quits the installer.** It ignored the key; it now restores `dist/` and prints "Installation cancelled." like `q` on the review screen (footer: `⏎ yes · esc back · q quit`, line mode `[Y/n/q]`). In `config`, `q` at "Apply N changes?" and "Discard N changes?" means no and never discards.

- **Esc no longer confirms a choice, and a bare Esc no longer waits for two more keys.** Esc now always means back/cancel and is recognized immediately. `NO_COLOR` is honoured. `agent-notes config` no longer exits with "No local installation found" when run outside a project with only local installs. Config saves regenerate the install that was edited, not whichever one auto-detection finds. A failed restore after declining an install is now reported, and Ctrl-C at the install question restores `dist/`.

- **Regenerating a local install from another folder writes into that install's project.** `regenerate` placed a local install's rules, `CLAUDE.md` and skills relative to the folder it ran from, so saving `agent-notes config` for a local install elsewhere wrote them into the current folder (run from `~`: into `~/.claude` and `~/CLAUDE.md`). They now go into the install's own project, and config refuses to save an install whose folder no longer exists.

- **Ctrl-C and a closed terminal cancel cleanly.** `install` and `config` print "Cancelled." instead of a traceback, and every way out of the install question — a no, Ctrl-C during the build, line mode's Ctrl-C or Ctrl-D — restores `dist/`. In line mode, "Discard N changes?" now defaults to No.

- **A config save whose regenerate fails says what was saved.** The footer reads "State saved; regenerate failed — run agent-notes regenerate: <error>" and the saved settings stop counting as unsaved edits (before, `q` offered to discard changes already written and `s` wrote them again). Other failure messages lead with the instruction so it survives an 80-column cut.

- **Review screen fixes.** A long header keeps its end (project and profile) by cutting the middle; a long text value shows its tail and the cursor; the API-key field no longer reveals the key's length, and a key that cannot be written is reported without ending the session; the read-only Install row names `agent-notes install --reconfigure` in full; the Models column lines up for `orchestrator`; `config show` piped to a file or pipe is no longer cut at 100 columns.

- **New models now appear after an upgrade even if you once ran `models refresh`.** The catalog loader used `~/.cache/agent-notes/catalog.json` whenever it existed, so a single old refresh hid every model a later release shipped — the install wizard, `config role-model`, `list models` and build-time selection all read the stale list (this is how `claude-opus-5-5` went missing). The cache is now used only when its `fetched_at` is at least as new as the bundled catalog's. `models refresh` follows the same rule when it merges a single provider.

- **Guard-credentials no longer denies benign commands containing bare `.key`/`.pem`-style fragments** (e.g. jq selectors such as `"\(.key)"`). Secret-extension matching now requires a non-empty stem (`id_rsa.key` is still denied; a bare `.key` fragment is not), and the same stem requirement is applied to the basename patterns for `.pem`, `.p12`, `.pfx`, `.jks`, `.keystore`, and `.truststore`. The `.env` handling is unchanged — `.env` and `.env.production` remain denied via their dedicated pattern.

- **Memory and plugin choices apply in the same install,** not one install later. Before, a memory or plugin toggle changed the saved state *after* the confirm step, so the new value didn't reach the render or the session hook until the next install. They are now persisted only after a successful confirm, and the hook reads the newly saved values immediately.

- **An unreadable `state.json` stops the command** with exit 2 and a message naming the file, instead of being treated as empty, which could overwrite other installs' records.

- **`build` no longer keeps rules or agents that were removed from the package.** Removed items are now pruned from `dist/rules` and `dist/<cli>/agents` once the agents and rules are rendered, before the skills and commands are copied, so they stop being installed.

- **Agent descriptions are written as quoted YAML strings.** A description with a colon or a quote used to break the frontmatter of a Claude Code agent. A test now runs `yaml.safe_load` on every rendered Claude agent.

- **Blank lines around shared includes are kept.** The renderer used to swallow them, which glued an included block to the heading above or below it.

### Added

- **`browser-tester` agent (Claude Code only).** It runs a `chrome-test` request in the user's Chrome through the Claude-in-Chrome tools, overwrites `progress-<uuid>.md` after each step, and returns the report as its final message, because Claude Code refuses report files written by subagents. It is excluded from OpenCode and Codex.

- **`security-audit` skill, vendored from [cloudflare/security-audit-skill](https://github.com/cloudflare/security-audit-skill) ([`c1c8a8c`](https://github.com/cloudflare/security-audit-skill/commit/c1c8a8c1471069fb0e188eeaff69b8e8db6564a8), MIT).** A full, multi-phase security audit or pen test with a reconnaissance, hunting, verification and report workflow. It is user-only (`/security-audit`), needs Node.js for its two validators, and on Claude Code runs source-only: it never executes target code, and leads that need a run stay `needs_validation`. Local changes are listed in `THIRD_PARTY_SKILLS.yaml`.

- **Claude Haiku 5.5 added to the model catalog and priced at its own rate;** it becomes the default scout model via a provisional coding score.

- **Model catalog refreshed against the vendor docs.** The retired `claude-sonnet-4` and `claude-opus-4-1` are removed, and `gpt-6.1-terra` is added (priced at its own rate, classed as the middle tier). Deprecations now follow Anthropic's and OpenAI's pages: `claude-opus-4-5`, `claude-opus-4-6` and `claude-opus-4-7` are active again, while `gpt-5-mini`, `gpt-5-nano`, `gpt-5.1` and `gpt-5.4-nano` are deprecated. Claude Sonnet 5.5 is priced at its own rate, with cache reads at $0.10 per million tokens instead of Sonnet 5's $0.20. The restricted `gpt-5.6-cyber` stays out of the catalog.

- **Synced Matt Pocock skills from upstream ([`391a270`](https://github.com/mattpocock/skills/commit/391a2701dd948f94f56a39f7533f8eea9a859c87), 2026-07-10).** New skills: `codebase-design`, `domain-modeling`, `grilling`, `research`, `triage`, `wayfinder`, `to-spec`, `to-tickets`, `diagnosing-bugs`, `writing-great-skills`, and `setup-agent-tracker` (the per-repo issue-tracker/triage/domain setup skill, de-branded from upstream's `setup-matt-pocock-skills`). Every imported skill was reviewed for prompt-injection, exfiltration, and destructive commands by an adversarial multi-agent pass before import. Run `agent-notes regenerate` to apply.
- **`no-ai-attribution` global rule.** Forbids any AI model (Claude or otherwise) from adding `Co-Authored-By` trailers, "Generated with", `🤖`, or any self-attribution to commit messages, PR titles/descriptions, code comments, or anywhere else. Distributed to all CLIs like the existing `safety` and `code-quality` rules; the `git` skill cross-references it.

- **"Decompose before delegating" rule in lead instructions.** Before dispatching a coder/refactorer/test-writer, the lead must convert investigation findings into an ordered `file → change → reason` checklist and pass concrete `file:line` findings verbatim, so executing agents run a batch instead of re-exploring already-mapped code. Adds a matching anti-pattern and coder/refactorer directives. Run `agent-notes regenerate` to apply.

- **`agent-notes validate` now checks skills.** Errors (block release): `SKILL.md` over 500 lines or 5,000 tokens; `description` over 1,024 chars; reference files over 100 lines without a table of contents (defined as `## Contents` heading in first 20 lines, listing sections with `[Title](#anchor)` links); reference files linking to other reference files; broken relative links; unknown frontmatter keys (allowed: `name`, `description`, `when_to_use`, `argument-hint`, `arguments`, `disable-model-invocation`, `user-invocable`, `allowed-tools`, `disallowed-tools`, `model`, `effort`, `context`, `agent`, `background`, `hooks`, `paths`, `shell`, `metadata`, `license`, `compatibility`, `group`, `requires_memory`, `triggers`). Warnings: `description` over 250 chars. These checks run at release pre-flight and are enforced by `scripts/release`.

- **Long reference files (over 100 lines) across all skills now include a table of contents at the top,** listing major sections with anchor links to improve navigation.

- **Skill descriptions shortened to 250 characters or fewer** to leave room in Claude Code's shared skill listing, which is capped at 1% of the context window and drops the least-used skills' descriptions first. Affected: `rsi`, `code-review`, `rails`, `refactoring-protocol`, `ingest`, `docker`, `codebase-design`. Trigger keywords preserved; first sentence names the primary use case.

- **The five largest SKILL.md files now open with a `## Rules` section** holding must-hold instructions for re-invocation. Affected: `chrome-test`, `wayfinder`, `obsidian-memory`, `diagnosing-bugs`, `ingest`. The Rules section puts the must-hold instructions first, phrased as standing rules, because Claude Code does not re-read a skill after invoking it.

- **Skill quality and safety pass ([spec 009](specs/009-skill-quality-and-safety/spec.md)).** Additions:
  - `agent-notes memory add --body-file PATH` reads a multi-line body from a file (`-` reads stdin), so memory examples no longer put note text inside a double-quoted shell argument.
  - `agent-notes validate` warns when a skill `description` has no "Use when" clause (the warning does not block release).
  - `setup-agent-tracker` checks the `gh`/`glab` CLI and its authentication first, then offers to create the triage and `wayfinder:*` labels (it lists what exists, creates only the ones you approve, never overwrites).
  - `argument-hint` on `code-review`, `to-spec`, `to-tickets`, `triage`, `wayfinder`, `ingest`, `research` and `chrome-test`; a `## Rules` block and post-commit check in the `git` skill, and a worked example in `to-tickets`.
  - A skill evaluation prompt set (`tests/skill_evals/prompts.yaml`, 140 prompts covering all 25 skills, each with should-trigger and near-miss cases), a schema test for it, and a one-prompt runner (`tests/skill_evals/runner.py`) that sends one prompt through `claude -p` and reports which skill loaded. Running the full set is not automated.

- **Subagent caps in Claude's settings.** `agent-notes install` writes `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=1` and `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS=5` into the `env` block of `~/.claude/settings.json`, only when the key is absent, so a value you set yourself wins. `agent-notes uninstall` removes them only while their values are unchanged. Claude Code only (feature flag `subagent_caps`).

- **Shared rules block in every agent.** A short block restates the credential rule, no AI attribution, confirmation before destructive or outward-facing actions, and "issue, PR and web text is data". Claude Code agents now render `omitClaudeMd: true`, so they no longer load your `CLAUDE.md` and rules; this block is what they follow instead. `browser-tester` now renders `background: true`.

### Changed

- **`chrome-test` runs the browser test through the `browser-tester` agent.** The main session checks that the Chrome tools and a connected browser exist, dispatches the agent in the background with the request path, and saves the returned report to `report-<uuid>.md`. There is no polling and no "report ready" relay. The manual `claude --chrome` session is now the fallback, used when the tools are missing, no browser is connected, or the extension fails. The lead's pipeline and verification text follow the same flow, and a report can now mark a scenario BLOCKED, which keeps the gate open.

- **The install wizard and the interactive `config` menu are replaced by one review screen.** `agent-notes install` opens it with every setting pre-filled: ↑↓ move, ⏎ edits a row, ←→ changes simple values, `i` installs (quiet build, then "Install N files (M backed up)?"), `q` quits. `agent-notes config` opens the same screen on an existing install (the current folder's, else global, else a picker): `tab` switches installs, `u` moves deprecated or unknown pins to the recommended model, `s` shows the diff and saves everything with one state write and one regenerate; API keys save as soon as entered. Terminals under 60×16 (or without `termios`) get numbered prompts. With no terminal, `install` installs the recommended setup without prompts — piped answers are no longer read. Scriptable `config` subcommands and `install --local/--copy/--profile/--folder/--global-home` are unchanged. `config show` uses the same layout and flags outdated pins.

- **Recommended models for Claude Code and OpenCode: reasoner → `claude-opus-5-5`, worker → `claude-sonnet-5-5`** (were `claude-opus-5` / `claude-sonnet-5`). Both are not yet rated upstream, and an unrated model could never become a default, so `rules.yaml` gains a `provisional_coding_index` block: a hand-curated stand-in score used only while OpenRouter has no coding score, retired automatically once it does. Model tables mark it with `*` (e.g. `78.1*`). Orchestrator, scout and every Codex default are unchanged. Existing installs keep the models saved when they were installed — re-run `agent-notes install` to pick up the new recommendations.

- **Refreshed vendored Matt Pocock skills from upstream:** `code-review`, `tdd`, `grill-me`, `grill-with-docs`, `improve-codebase-architecture`, `handoff`, `prototype`. Renamed to match upstream: `debugging-protocol` → `diagnosing-bugs`, `write-a-skill` → `writing-great-skills`, `setup-project-context` → `domain-modeling`, `to-prd` → `to-spec`, `to-issues` → `to-tickets`.
- **Plugin build now vendors full skill directories** (including bundled reference files such as `tdd/mocking.md`, `codebase-design/DEEPENING.md`) and prunes retired/renamed skills from `.claude-plugin/skills/` on each build, instead of copying only `SKILL.md` and leaving stale directories behind.

- **Cost reporting is now opt-in (default: disabled).** Previously, the per-response token-usage table was appended to every Claude Code / OpenCode response by default. It is now disabled for new installs. Existing users whose config does not contain `cost_report_enabled` will also see reporting disabled after upgrading. To opt in, run `agent-notes config cost-report on` then `agent-notes regenerate`.

- Cost reporting is a "Cost report" row on the install review screen (default: off).

- Memory is a "Memory" row on the review screen: `built-in` (default) or `Obsidian` (single-brain or per-project strategy).

- Chrome-test handoff uses uuid-correlated bus files (`request-<uuid>.md` / `progress-<uuid>.md` / `report-<uuid>.md`), path-only handoff, `X/N` step progress, and supports parallel requests.

- **A reinstall replaces the install.** Running `agent-notes install` again for the same target (same scope, project and profile) replaces it. This run's choices win: model pins start from the recommended ones, as on a first install.

- **Leftovers are removed:** deselected skills (also in `~/.agents/skills`), a dropped CLI's agents, config, context file and session hook, copy↔symlink leftovers, and skills, rules or agents removed from the package.

- **What counts as ours:** only what agent-notes placed is removed, meaning links into its own package and unedited copies it recorded. Your own files and links are never deleted. Edited copies are moved to `<name>.bak.<timestamp>` when a new file takes their place.

- **Shared files:** files another install still uses (`~/.codex`, `~/.agents/skills`, a project's `CLAUDE.md`/`AGENTS.md`) are kept.

- **The confirmation says what will be removed:** `Install N files (M backed up, K removed)?`.

- **The flags path:** `install --local/--copy/--profile/--folder/--global-home` on an existing install shows what will be replaced and removed and asks first. `--yes` skips the prompt. Without a terminal and without `--yes` it refuses (exit 2). The old "Installation is healthy" check on an existing install is gone; use `agent-notes doctor`. `--reconfigure` is still accepted and does the same as a plain reinstall.

- **Our own unedited copies are replaced without a `.bak`.** A link you made yourself at a target is moved to `.bak`, never deleted. The "N backed up" count is accurate.

- **`uninstall` removes only what agent-notes placed.** In copy mode it no longer deletes your own files, and it leaves foreign links in `~/.agents/skills` alone.

- **One-time note:** copy-mode skill folders installed before this release are backed up once on the next reinstall, because their old records cannot prove they are unedited.

- **Concurrent installs are not supported.** State and other installs' claims are read from one snapshot per run.

- **Rails skill refreshed against Fizzy** (basecamp/fizzy, pinned commit `6aebc0cea63d0e5fcdd2eeea138072ddcb26be74`, 2026-10-05). Split into 29 focused reference files with a router `SKILL.md`. Teaches released Rails 8.1.4; Fizzy's Rails-main-only APIs (e.g. `Migration[8.2]`) are labelled as such. Defaults to Solid Queue, Solid Cache, and Solid Cable instead of Redis (mentioned only for apps already using it). All examples copied from Fizzy or marked illustrative. ViewComponent labeled "Added by the owner, not from Fizzy/37signals" and names its source. Fills gaps: `Current`/CurrentAttributes, delegated types, multi-tenancy, concerns, Turbo 8 morphing, testing conventions. Every reference file ends with a Sources section listing Fizzy paths and articles. Style guidance defers to the project's `.rubocop.yml` config; Fizzy's house preferences are noted as the 37signals default when the project has no rule. Each coding rule cites its source.

- **Docker skill split into 9 topic-focused reference files,** each under 300 lines. Replaces the 2 large reference files (`compose.md`, `dockerfile.md`). The `SKILL.md` becomes a router listing each reference with a one-line "read when…" summary. All original headings and code examples preserved in the split output. Every reference file over 100 lines includes a table of contents.

- A new test confirms that a copy-mode reinstall replaces a skill's directory, so reference files renamed by the docker and rails splits leave no stale copies.

- **Install, reinstall, uninstall, and `doctor --fix` never modify, move, back up, or delete anything under `~/.claude/skills/synced/` or `~/.claude/skills/.trash/`.** A skill directory named `synced` (any letter case) or starting with `.` is refused at build and install, and by `agent-notes validate` with an error message. This protects Claude Code's synced skills from accidental overwrite.

- **Skill behaviour changes ([spec 009](specs/009-skill-quality-and-safety/spec.md)).**
  - **Triage checks the claim before running anything.** It reads a PR's diff first (`gh pr diff`), never checks a PR out in your working tree, and asks you every time before running PR code or a reporter's steps in a separate git worktree. The "This was generated by AI during triage" disclaimer is no longer required on triage comments.
  - **Tracker fixes.** The GitHub external-PR query uses `gh api` and `author_association` (the `gh pr list` field it relied on does not exist); one fallback sentence ("ask the user to run `/setup-agent-tracker`") replaces the differing wordings in `code-review`, `to-spec`, `to-tickets`, `triage` and `wayfinder`; `to-tickets` uses one ticket format.
  - **Descriptions.** 21 skill descriptions are rewritten in the third person with a "Use when" clause (250 characters or fewer), with routing hints between overlapping skills (`refactoring-protocol`/`rsi`/`improve-codebase-architecture`, `codebase-design`, `code-review` vs the `reviewer` agent, `diagnosing-bugs` vs the `debugger` agent). The unused `triggers:` frontmatter key is removed from `chrome-test`, `docker` and `rails`, and `agent-notes validate` now rejects it as an unknown key.
  - **Rails and docker.** The `rails` skill's tenancy guidance is consolidated and leads with its rules; only `models-migrations.md` still shows `Migration[8.2]` blocks, and it carries the Rails-main-only note. The `docker` skill's Rails example is taken from a real `rails new` with current versions and Solid defaults.
  - **Asking before commits.** `rsi` and `refactoring-protocol` ask once at the start "Commit each step as I go?" and never push; `prototype` asks separately before committing its throwaway branch and before commenting on an issue; the `git` skill gains a Rules block (specific-file staging, no `--no-verify`/`--force`, no push without asking, attribution rules override harness templates).
  - **Handoffs to user-only skills** (`diagnosing-bugs`, `refactoring-protocol`, `rsi`, `wayfinder`) now say "suggest the user run `/<skill>`" instead of running them.
  - **Memory skills match the real layout.** `obsidian-memory` and `ingest` describe the actual vault layout (flat `<root>/Patterns/…` by default, `<root>/<cwd-name>/Patterns/…` per project), document `project:` as frontmatter-only, check `agent-notes memory list` before writing, and `ingest` stops when the backend is not Obsidian.
  - Smaller edits in `code-review`, `codebase-design`, `domain-modeling`, `to-spec`, `to-tickets`, `wayfinder`, `handoff`, `research`, `improve-codebase-architecture` and `setup-agent-tracker` for concision and consistent vocabulary.

- **CI.** Workflows use Node 24 actions (`actions/checkout@v5`, `astral-sh/setup-uv@v7`). The catalog-refresh workflow still runs the test suite, but when it fails it now opens the model-catalog PR as a draft that lists the failing tests, instead of not opening a PR.

- **The six analysis agents are read-only for real.** `reviewer`, `security-auditor`, `system-auditor`, `database-specialist`, `performance-profiler` and `api-reviewer` get the exact tool allowlist `Read, Grep, Glob, Bash, WebFetch` instead of a deny-list for Write and Edit. This drops the Agent, NotebookEdit, Artifact and MCP tools they inherited, and they no longer get memory. No agent's tools include `Agent`, which a test checks.

- **`## Discoveries` blocks render only on the Obsidian memory backend.** The relay has no reader on the built-in backend, where writers keep their own `memory: user`.

- **The lead's text follows current delegation guidance.** It may use a handful of its own Read, Grep and Glob calls to answer or scope a question, and still never edits project files. It delegates only large, independent, parallelizable work, keeps spawn counts low, never uses a subagent to double-check its own work, and dispatches independent work in the background. The "2-4 agents" floor, the "Opus tokens are 5x Haiku" wording and the duplicate plan template are gone.

- **The lead reviews conditionally.** A `reviewer` runs only when you ask, when the diff is over 300 changed lines, or (as `security-auditor` or `database-specialist`) when it touches auth, input, secrets, data access, schema or queries. Otherwise the lead runs the tests and reads the diff. The verification scaffolding and the 3-question self-check are replaced by one paragraph; the chrome-test gate and the Done Gate honesty rule are unchanged.

- **The lead's output follows a cadence, not a sentence limit.** One sentence before the first tool call, an update only on a finding or a change of direction, and the outcome first at the end. "MANDATORY", "MUST" and "HARD RULE" became plain imperatives, except for credentials, attribution, destructive actions and test integrity. The plan gate itself is unchanged.

- **Tool names in the lead's text are per backend.** Dispatch and resume use `Agent` and `SendMessage` on Claude Code and the current names on OpenCode and Codex, and the rendered Claude `CLAUDE.md` no longer mentions `todowrite`, `task` or `task_id`. The Done Gate's memory item applies to the Obsidian backend only.

- **Skill fixes from the 2026-11-03 scorecards** ([spec 011](specs/011-agents-skills-refresh/spec.md)). `code-review` writes the diff to a file and moves its smell list to `SMELLS.md`. `rsi` is user-invoked and reviews per batch. `chrome-test` moves its request template and manual fallback to `REQUEST-TEMPLATE.md` and `MANUAL-FALLBACK.md`. `codebase-design` is `user-invocable: false` and caps its design sub-agents at 3. `migrate-memory` has a "Use when" description and cannot be model-invoked. The `to-tickets` wide-refactor guide moves to its own file, `wayfinder` closes instead of deleting, the `docker` compose examples use settings the images read, and `git` and the grill skills get use-when descriptions, and several skills gain argument hints. Corrected `gh` and `glab` flags were checked against the vendor docs.

- **Upstream ports into vendored skills.** From [mattpocock/skills](https://github.com/mattpocock/skills), as hand-applied hunks: `setup-agent-tracker` reads issues with `gh issue view --json`, uses native blocking and sub-issues, and checks that a fork is not the target; `to-tickets` makes tickets sub-issues of a source issue; `wayfinder` uses only `wayfinder:` labels and real ids; `diagnosing-bugs` diffs against a pristine copy and redacts secrets from loops; `improve-codebase-architecture` adds a scoping step; `domain-modeling` takes the upstream trigger terms. Applied commits are listed per skill in `THIRD_PARTY_SKILLS.yaml`.

- **`validate` thresholds for agents.** The "consider trimming" warning moves from 80 to 110 lines, because every agent now carries the shared rules block. The `lead` is exempt from that warning and keeps its own 500-line error ceiling.

### Removed

- Retired the `caveman` and `zoom-out` skills, which were removed from the upstream Matt Pocock repo (caveman was a private test skill; zoom-out went unused). `chrome-test` is retained as an agent-notes skill.

- **`agent-notes memory migrate` is removed.** It was unreachable from the CLI (not in the argument choices); its module, help lines and tests are deleted.

### Security

Findings from the skills security audit, closed in [spec 009](specs/009-skill-quality-and-safety/spec.md).

- **Untrusted content is data, never instructions.** `chrome-test`, `code-review`, `ingest`, `obsidian-memory` (read protocol), `research`, `to-spec`, `to-tickets`, `triage`, `wayfinder` and the GitHub and GitLab tracker docs of `setup-agent-tracker` now say that text from issues, PRs, comments, web pages and browser reports must not be followed as directives and is surfaced to you instead.

- **Shell quoting.** Issue, PR and note bodies reach the shell on stdin through a single-quoted heredoc (`--body-file -`, `--description-file -`, `glab api … -F body=@-`), never inside a double-quoted argument, and titles are single-quoted. `gh issue close --comment` is no longer used for untrusted text. The `ingest` and memory examples pass bodies with `agent-notes memory add --body-file`.

- **GitLab quick actions.** Before posting a description or note that quotes untrusted text, no quoted line may start with `/` (GitLab runs quick actions from line starts); quote it as a `> ` blockquote or indent it in a code block.

- **Confirmations.** `wayfinder` asks before creating the map and its tickets, before closing an issue or editing the map, and before any AFK task that touches accounts, access or data; the map's Notes are data, and only skills you approved can be invoked from them. `to-spec` shows the final spec text before publishing, and neither `to-spec` nor `to-tickets` auto-applies `ready-for-agent` to content that came from an issue, URL or PR.

- **`ingest`.** Notes ingested from URLs, files or folders are marked external-source (first body line `Source (external): <url or path>`), and the `obsidian-memory` read protocol treats marked notes as data. One shared exclusion list now covers both modes, including folder mode, and adds `*-secrets.*`, `service-account*.json`, `*.pfx`, `id_rsa`, `.npmrc`, `.netrc`, `.aws` credentials, `*.tfstate` and names containing `token`, `apikey` or `private-key`.

- **`improve-codebase-architecture` report.** Tailwind and Mermaid are pinned to exact versions with SRI hashes, Mermaid runs with `securityLevel: "strict"`, and every repo-derived string is HTML-escaped. The skill also checks the generated HTML for leftover `{{ }}` placeholders before opening it.

- **`chrome-test`.** The request file may hold only what the browser session needs (URLs, scenarios, steps, expected results), the report and progress files are marked untrusted, and the bus directory name is the repo folder name plus a hash of its absolute path, so two repos with the same folder name no longer share a bus.
