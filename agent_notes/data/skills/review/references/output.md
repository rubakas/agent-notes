# Output file and answer

## Write the output file

The report has one fixed format, whatever the mode, and a script writes it from the verified findings: the layout and the verdict are code, not prose.

1. Write `<runDir>/out/checks.json`: a list of `{"name", "state", "detail"}`, one for every check that could run (the repository's tests, lint, CI), with `state` one of `PASS`, `FAIL`, `NOT RUN`, `SKIPPED`. A check skipped by the fork rule is `SKIPPED` with the reason. When `check-tree` reported `changed` paths, add `{"name": "Working tree", "state": "FAIL", "detail": "<n> paths changed during the review"}`. When check.mjs reported errors, add each as a `FAIL`. List only real numbers.
2. Write `<runDir>/out/follow-up.json`: a list of manual actions, each a string with its command in backticks when there is one. Write `[]` when there are none.
3. `node '<skill dir>/scripts/report.mjs' '<runDir>' --subject '<branch name or PR title>' [--out '<file>']`. It writes `<runDir>/report.md`, or `--out`, and prints the path.

The file is Markdown in this shape: a title line `# Review: <subject> · <VERDICT>`, then exactly five header lines in this order, then five sections in this order.

- Header lines: `Verdict`, `Findings`, `Decisions`, `Reviewed`, `Checks`.
- Sections: `## Decisions needed`, `## Findings`, `## Checked and clean`, `## Dropped claims`, `## Follow-up`. A section with nothing to say reads `None.`.

Rules the script applies, and you do not override:

- Severity is critical (data loss, a security hole, a core path broken in normal use; blocks), major (wrong behaviour or an unmet requirement in a realistic scenario; blocks), minor (a real defect with limited effect; does not block) or nit (style and naming; never blocks).
- The verdict is derived: any new critical finding is `DO NOT MERGE`; any new major finding, or any question that blocks the merge, is `FIX THEN MERGE`; otherwise `MERGE`. Pre-existing findings never change it. When a required step failed, the coverage is incomplete or a heavy claim could not be verified, the verdict is `READINESS NOT ESTABLISHED` and names why.
- An unverified finding is never critical or major: it is verified, or it is raised as a question.
- Findings are ordered by severity, then new before pre-existing, then path. Each appears once and keeps its id across re-reviews.
- Not in the report: how the review ran, which reviewer or dimension found what, a restatement of the diff, praise, or a second list of the findings. The engine's `out/synthesis.md` is a working file and is not copied into it.

## Answer

Show the user the report's title and `Verdict` line first, verbatim, then the counts from the `Findings` line, the questions under `Decisions needed` if any, and the absolute path of the report. The computed verdict is authoritative: never offer a verdict of your own, and when it reads `READINESS NOT ESTABLISHED` say which step is missing. Do not fix anything the review found.
