# Output file and answer

## Write the output file

The report has one fixed format, whatever the mode, and a script writes it from the verified findings: the layout and the verdict are code, not prose.

1. Write `<runDir>/out/checks.json`: a list of `{"name", "state", "detail"}`, one for every check that could run (the repository's tests, lint, CI), with `state` one of `PASS`, `FAIL`, `NOT RUN`, `SKIPPED`. A check skipped by the fork rule is `SKIPPED` with the reason. When `check-tree` reported `changed` paths, add `{"name": "Working tree", "state": "FAIL", "detail": "<n> paths changed during the review"}`. When check.mjs reported errors, add each as a `FAIL`. List only real numbers.
2. Write `<runDir>/out/follow-up.json`: a list of manual actions, each a string with its command in backticks when there is one. Write `[]` when there are none.
3. `node '<skill dir>/scripts/report.mjs' '<runDir>' --subject '<branch name or PR title>' [--out '<file>'] [--previous '<earlier report.md>']`. It writes `<runDir>/report.md`, or `--out`, and prints the path. Pass `--previous` on a delta review (a re-review of the same PR or branch) so each finding carries `open`, `fixed` or `new` after its id; a first review carries no status. Every report is written with a sidecar, `<report name>.ids.json` (`report.ids.json` for `report.md`), mapping each display id to an identity hash. `--previous` reads the sidecar beside the earlier report: a finding with the same identity keeps its id, a new one takes the next number after the highest earlier one, and a fixed one is listed with its old id. With no sidecar the report numbers from 1, carries no status words, and a line on stderr says so.

The file is Markdown in this shape: a title line `# Review: <subject, at most 60 characters>` with no verdict in it, a table of exactly five header rows in this order, then five `##` sections in this order.

- Header rows: `Verdict`, `Findings`, `Decisions`, `Reviewed`, `Checks`. The verdict row leads with a colour dot (green `MERGE`, orange `FIX THEN MERGE`, red `DO NOT MERGE`, grey `READINESS NOT ESTABLISHED`).
- Sections: `## Decisions needed`, `## Findings`, `## Checked and clean` (a table of area and result), `## Dropped claims` (`<n> raised · <n> refuted · <n> answered by the repository`), and a numbered `## Follow-up`. A section with nothing to say reads `None.`.
- Every entry heading starts with its dot and id: critical red, major orange, minor yellow, nit white, a question purple (`Q1`), a finding `F-01`, `F-02` in report order (`F-001` past 99), a nit group `N-01`. Entries are blocks of bold labels (`**Where:**`, `**What:**`) joined by trailing backslash line breaks, never bullets, quotes or alert markers. Nits are one `N-01` entry of at most five lines, then `+<n> more of the same kind`.
- A finding's fields come from the verifier entry. The heading text is `title` when the verifier gave one, otherwise `claim`. `What` is `claim` and appears only when there is a `title` (a `What` equal to the heading is never printed). `Where` is `file:line`. `Why` is `severityRationale`. `Fix` is `correctedWording`, else `probes.remedy`. `Evidence` is `read` with the path and line in backticks, then `quote`. The `Findings` row counts entries: each finding once and the nit group once (new if any nit in it is new).
- A question carries `Context`, `Where`, `Options` (two or three), `Default` with its reason, and `Blocks`. The verifier fills these in its `decision` object; when it gave fewer than two options the report reads `**Options:** not provided`.
- `Checked and clean` lists only an area whose step ran (`coverage.ran`) with no surviving finding that could belong to it. Standards and Spec findings carry their name as a prefix, so they are attributed; the other five areas are listed only when the review has no finding at all, and are otherwise left out.

Rules the script applies, and you do not override:

- Severity is critical (data loss, a security hole, a core path broken in normal use; blocks), major (wrong behaviour or an unmet requirement in a realistic scenario; blocks), minor (a real defect with limited effect; does not block) or nit (style and naming; never blocks).
- The verdict is derived: any new critical finding is `DO NOT MERGE`; any new major finding, or any question that blocks the merge, is `FIX THEN MERGE`; otherwise `MERGE`. Pre-existing findings never change it. When a required step failed, the coverage is incomplete or a heavy claim could not be verified, the verdict is `READINESS NOT ESTABLISHED` and names why.
- An unverified finding is never critical or major: it is verified, or it is raised as a question.
- Findings are ordered by severity, then new before pre-existing, then path. Each appears once and keeps its id across re-reviews.
- Not in the report: how the review ran, which reviewer or dimension found what, a restatement of the diff, praise, or a second list of the findings. The engine's `out/synthesis.md` is a working file and is not copied into it.

## Answer

Show the user the report's title and the `Verdict` row first, verbatim, then the counts from the `Findings` row, the questions under `Decisions needed` if any, and the absolute path of the report. The computed verdict is authoritative: never offer a verdict of your own, and when it reads `READINESS NOT ESTABLISHED` say which step is missing. Do not fix anything the review found.
