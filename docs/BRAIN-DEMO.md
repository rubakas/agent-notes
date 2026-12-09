# Single-brain memory: demo script and results

Phase 1 of spec 015 is a demo for the owner to test before Phase 2 is built. It covers Claude Code only. This file is the script to run, the checks only the owner can make, the measured numbers, and the place to record every result.

## What to run

Run the steps in order. Record each result as pass or fail, with a short note, in the Results table.

1. Switch the brain on, with the folder as an absolute path (spaces are fine). Either run `agent-notes config`, open Memory, choose **Brain (preview)** and confirm; or, non-interactively, `printf '3\n/abs/path/to/Cortex\ny\n' | agent-notes config memory`. Expect `Memory → Brain (preview) → <path>`, the folder created with `_global/` and `Review/` inside, and the three brain hooks and `Bash(agent-notes brain *)` written to `~/.claude/settings.json`. Restart Claude Code. A later `agent-notes install --yes`, `agent-notes regenerate` or `agent-notes doctor --fix` keeps the brain on and puts the hooks back if they were removed.
2. Run `agent-notes brain status`. Expect exit 0 and `note files: 0`.
3. In repository A (it has a git remote), start Claude Code, make a small change that involves a decision, and end the session. Expect `<brain>/<slug-A>/session-<id>.md`, with a `## Files edited` section when files changed.
4. In repository A, run `agent-notes brain add "<title>" --type decision --body-file -` with the body on stdin. Expect the file in `<brain>/<slug-A>/`.
5. In repository B (a different remote), start a session. Expect the recall block at session start to contain no note from repository A.
6. In repository A, start a new session and ask about the decision from step 4. Expect a `brain-recall` block containing that note. Also note whether the same fact appears twice, once from Claude Code auto memory and once from the brain.
7. Run `agent-notes brain search "<term>" --all-projects`. Expect the repository A note.
8. Run `agent-notes brain add "<title>" --source external --body-file -` with a body. Expect the file in `<brain>/Review/` and no match in `agent-notes brain search`. To make such a note recallable, move it to a project or `_global` folder, change `source: external` to `source: user` (or `agent`) in its frontmatter, and run `agent-notes brain reindex`. Moving it alone is not enough: a note whose `source` is still `external` is never recalled, wherever it sits.
9. Open `<brain>` in Obsidian. Expect project folders and the Properties of the note schema on each note.
10. Delete the index file (`agent-notes brain status` prints its path) and run `agent-notes brain search "<term>"`. Expect `brain index missing; run: agent-notes brain reindex` and exit 1. Run `agent-notes brain reindex` and expect the search to work again.
11. Read the first ten notes and report any secret-like text left after redaction.

Then fill in the recall evaluation: write at least 20 questions in `tests/eval/brain/questions.yaml` (at least 10 answered by a session digest, at least 10 by a `brain add` note) and run `uv run scripts/dev/brain-eval`. It prints hit@5 for the brain and for a keyword-grep baseline, and lists the brain's misses.

### Index rebuilds

A rebuild (`brain reindex`, or the first write after the index is missing or built for another brain folder) takes a lock file next to the index and waits for it up to 2 seconds; writes wait for a running rebuild too, then land in the new index. If another rebuild holds the lock longer than that, the command reports the index as busy. One narrow race remains: a note written in the instant a rebuild swaps the index in can miss its index row. The file is safe; `agent-notes brain reindex` repairs the row, and `brain status` shows the difference.

### Known limitation

A repository's project name comes from its own git remote, so a repository that copies another project's remote is treated as that project and sees its notes; do not open untrusted repositories with the brain on.

### Settings you may want

- Turn off the per-prompt recall block: set `"prompt_recall": false` under `memory` in `~/.config/agent-notes/state.json`. Session-start recall and the session digest stay on.
- Switching the brain off: `printf '1\ny\n' | agent-notes config memory` (1 is the built-in backend). The three brain hooks and the `Bash(agent-notes brain *)` entry are removed from `~/.claude/settings.json`; the brain folder and its notes stay. Do this before downgrading agent-notes.
- Going back to another memory backend: run `agent-notes config memory` first. An older agent-notes that reads `backend: brain` fails with `Unknown memory backend`.

## Owner-only checks

These need the owner's machine or a real session. None of them could be done while building the demo.

| Check | How | Result |
|---|---|---|
| Transcript content-block shape. The digest parser skips lines and blocks it does not recognise, and was built against hand-written fixtures in the shape `agent_notes/cost/_claude_backend.py` reads (`message.role`, `message.content` as a string or as `text` and `tool_use` blocks). If the real shape differs, digests come out empty, or have no prompts or no files. | End your first real session in step 3 and open the digest. It should list your prompt, the final answers, the edited files and the shell commands. | |
| `/clear` and `session_id`. Session notes are keyed by `session_id`; whether `/clear` keeps it is not documented. | In one session run `/clear`, work a little, then `/resume`. Count the `session-*.md` files in the project folder: one means the id stays, more means each segment gets its own note (accepted for Phase 1). Record the count. | |
| Obsidian Properties parse the quoted ISO timestamps (`created`, `updated`). | Open a note in Obsidian and look at the Properties panel. | |
| SQLite FTS5 on your Python. | `agent-notes brain status` prints `fts5: ok`. Also run it with the Python that runs agent-notes for you (`pipx`/`uv tool`), not only the development one. | |
| `os.link` on your brain's filesystem. Creation uses a hard link, and falls back to an existence check with a stderr warning. | Run step 4 and watch stderr for `hard links unavailable`. | |

## Measured on the build machine

Measured 2026-12-09 on an Apple-silicon Mac (macOS 27.2.1, Python 3.15.2, SQLite 3.54.1), with fixture notes of 150 words each, half of them in the current project, through a real `agent-notes hook` process each time (60 runs). The wall time includes Python start-up and the two git calls.

| Measure | Result | Budget |
|---|---|---|
| `brain-prompt`, 1,000 notes | median 85 ms, p95 91 ms | p95 at most 200 ms |
| `brain-prompt`, 2,000 notes | median 87 ms, p95 90 ms | p95 at most 200 ms |
| `brain-session-start`, 1,000 notes | median 86 ms, p95 89 ms | p95 at most 500 ms |
| `brain-session-start`, 2,000 notes | median 90 ms, p95 95 ms | p95 at most 500 ms |
| Session digest of a 50 MB transcript (only the last 8 MB is read) | 0.05 s | at most 5 s |
| `brain reindex`, 1,000 notes / 2,000 notes | 0.13 s / 0.43 s | none |

The measurement script is not part of the repository; the digest timing is asserted by `tests/unit/brain/test_digest.py`.

## Results

Fill in during the demo.

| Step | Result | Notes |
|---|---|---|
| 1 Configure Brain (preview) | | |
| 2 `brain status` on an empty brain | | |
| 3 Session digest written | | |
| 4 `brain add` | | |
| 5 No leak into repository B | | |
| 6 Recall in a new session, and duplicates with auto memory | | |
| 7 `search --all-projects` | | |
| 8 External note goes to `Review/` | | |
| 9 Obsidian shows folders and Properties | | |
| 10 Missing index, then reindex | | |
| 11 Secret-like text in the first ten notes | | |

### Recall evaluation

| Measure | Value |
|---|---|
| Questions | |
| Brain hit@5 | |
| Baseline hit@5 | |
| Misses | |

### Gate (spec requirement 12)

Build Phase 2 when all hold: brain hit@5 is at least 0.70 on at least 20 questions; it exceeds the baseline by at least 0.10; the leak test and the poisoning test pass (`tests/functional/brain/`); `brain-prompt` p95 is at most 200 ms on at least 1,000 notes (measured above); and you mark at least 2 of 3 injected blocks from real sessions as useful.

Change direction when any hold: brain hit@5 is below 0.50; the baseline is at least as good; any leak is found; a secret-like string remains in the first ten notes; or you judge fewer than half of the session notes useful. Otherwise iterate once more on the index, the digest and the write gate.

| Outcome | |
|---|---|
| Injected blocks marked useful (of 3) | |
| Session notes judged useful | |
| Decision (build Phase 2, change direction, or iterate) | |
