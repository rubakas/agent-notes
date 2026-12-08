---
name: review
description: "Reviews a branch, a PR or the changes since a ref, with independently verified findings and a computed verdict. Use when asked to review code or to watch open PRs. Review only: never edits code, never posts to GitHub."
argument-hint: "[<PR number or URL> | since <ref> | loop [stop|status]]"
group: process
disable-model-invocation: true
stability: wip
---

# Review

Review the current branch against its base. You orchestrate; the reviewers read. You never fix code and you never edit any file outside `.af-review/`.

`<skill dir>` is the directory that contains this SKILL.md (Claude Code reports it as the skill's base directory). Every command runs from the repository root.

1. Capture the change: [capture.md](references/capture.md).
2. Run the engine, then check its output: [engine.md](references/engine.md).
3. Write the output file and answer: [output.md](references/output.md).
