# Capture

Collect the inputs below, then run the capture script. It gathers the change deterministically: diff, commits, history and spec sources, with no shell and no daemon.

User-supplied text never goes on a command line.

- Literal ticket or spec text: write each one to its own file with the Write tool, under a fresh directory made with `mktemp -d "${TMPDIR:-/tmp}/review.XXXXXX"`, and pass `--spec-file '<that file>'` (repeat per text).
- The change description (the plan): write it to a file there too and pass `--plan-file '<that file>'`. The plan decides the quality of the run: give one line per commit saying what it was meant to do, explicit acceptance criteria, and the repository's known traps.
- Only GitHub references go to `--spec '<ref>'` (repeatable): `#12`, `owner/repo#12` or a GitHub URL. The base ref goes to `--base '<ref>'`. Single-quote each, and only when it matches `^[A-Za-z0-9._/#:~^@+-]+$`. If a value does not match, stop and ask the user for a different one.
- `--spec-file` and `--plan-file` must sit inside the repository or the temp directory.

```
node '<skill dir>/scripts/capture.mjs' [--base '<ref>'] [--spec '<ref>']... [--spec-file '<file>']... [--plan-file '<file>'] [--standards '<file>']... [--target '<name>'] [--no-commands] [--allow-run]
```

`--standards` (repeatable) names a file of the repository under review that documents how its code is written (`references/standards-spec.md`); `--target` is the short name for the run (default: the branch or short head); `--no-commands` and `--allow-run` set the engine's `noCommands` and `allowRun` args (`--allow-run` only when SKILL.md allows it). They only shape the printed `args`: the capture itself runs no command.

The capture reads committed work only: the diff is `<base>...HEAD`. Uncommitted and untracked changes are not in it. Run `git status --porcelain` first, and when it prints anything, say in the answer that those changes were not reviewed.

With no `--base`, the baseline is the merge-base with `origin/HEAD`, else `HEAD~1`.

It prints one line of JSON; its `args` object is what the engine is started with, ready to pass as it is (`references/engine.md`). If it has `"ok":false`, report `reason` to the user and stop. Otherwise keep `runDir`, `engineScript` (the copy of the engine that capture made at `<runDir>/engine/review.js`: the path the Workflow is started from), `root` (the repository under review; also the first line of `material.md` and of every part file), `hasSpecs`, `parts` and `partNotes` (a change over 3,000 changed source lines or over 60 source files is also written as `material.part-<n>.md`, one per part of at most about 1,500 changed source lines and never more than 8; source means not a test, doc, changelog, lockfile or config file, and tests, docs and config never count toward the threshold or the part size; each test file is in the part of the source it tests, and the hunks of docs and config are in part 1; `parts` is `[{n, files, lines, context}]`, where `lines` counts source lines and `context` lists the doc and config paths of the whole change, empty below the threshold); `surface` (also written to `surface.json`) is the profile of the repository and of this change for the security step, and `securitySkill` the directory of the security-audit skill when it is installed beside this one; `withheld` lists paths excluded by credential policy and `truncated` flags capped artefacts. Mention either in the final answer when non-empty.

If you passed any `--spec` or `--spec-file` and `hasSpecs` is false, no spec source resolved: tell the user the delivery and spec dimensions were not run for that reason.

The run directory is `<repo>/.claude/tmp/review/<run-id>/`. `.claude/tmp/review/` holds its own `.gitignore` containing `*` (`.claude/` and `.claude/tmp/` get none). Capture creates only the missing folders on that path and never changes an existing file, so a repository that tracks `.claude/` works. It refuses when `.claude`, `.claude/tmp`, `.claude/tmp/review` or the `.gitignore` in it is a symlink or not what it should be, or when git tracks anything under `.claude/tmp/review`.
