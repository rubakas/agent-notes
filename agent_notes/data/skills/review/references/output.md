# Output file and answer

## Write the output file

Write `<runDir>/report.md`:

1. If the verdict was not established, the printed `Verdict not established: <why>` line, as the very first line of the file, before everything below.
2. If `changed` is non-empty, a prominent warning: these paths changed during the review, by a reviewer or by you, followed by the paths.
3. If check.mjs reported errors, a prominent warning with them.
4. The computed verdict line from `<runDir>/out/verdict.txt`, verbatim, labelled as computed from the verified findings (omitted when the verdict was not established).
5. The synthesis, exactly as produced. When the verdict was not established, put one line directly above it: the synthesis's own closing verdict line is unverified and is not a readiness claim.
6. A final line pointing at `<runDir>/out/verify.json` for the verified findings JSON (do not copy the JSON into the file).

A "ready to merge" line summarises the dimensions that ran, nothing more. The file says which dimension produced each finding. It never shows two reviews side by side.

## Answer

Show the user the computed verdict line verbatim first, or, when the verdict was not established, the `Verdict not established: <why>` line, saying the synthesis's closing verdict line is unverified and not a readiness claim. Then the synthesis and the absolute path of `report.md`. The computed line is authoritative: if the synthesis ends in a verdict line that disagrees with it, say so. Do not fix anything the review found.
