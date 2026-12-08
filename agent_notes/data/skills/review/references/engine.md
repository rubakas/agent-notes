# Engine and checks

## Run the engine

- If a `Workflow` tool is available, start `<skill dir>/engine/review.js` with it: `scriptPath` set to that absolute path, and args `{"runDir": "<runDir>", "plan": "<the change description, omitted when none>", "hasSpecs": <hasSpecs>, "standards": [<absolute paths of the standards files>], "noCommands": <true on a fork PR, otherwise omitted>}`. Wait for it. `standards` and `noCommands` feed the Standards step: `references/standards-spec.md` says how to find the files, and `noCommands` forbids that step every command. It returns `{synthesis, verify, delivery, coverage}`; `delivery` is absent when delivery did not run or failed, and `coverage` says which review dimensions ran, failed or were skipped.
- Create `<runDir>/out/`, then write the `verify` object VERBATIM to `<runDir>/out/verify.json`, the `coverage` object VERBATIM to `<runDir>/out/coverage.json`, the `delivery` object VERBATIM to `<runDir>/out/delivery.json` when it is present, and the `synthesis` text to `<runDir>/out/synthesis.md`.
- If `synthesis` is missing, say so, still write `verify.json` and `coverage.json`, and skip to the checks. If the result has no `coverage`, say so in the report: there is nothing to write to `coverage.json`, so the verdict will refuse.
- Without a `Workflow` tool, stop and tell the user that workflows must be enabled in Claude Code. Do not review inline.

Never start the engine through the agent-flows MCP tools: those run on a daemon that Claude Code cannot see.

## Check

1. `node '<skill dir>/scripts/check.mjs' findings '<runDir>/out/verify.json'`. A non-zero exit means the verify output broke the schema or one of its rules. Report the printed lines prominently; never present an unchecked verify result as clean.
   When you wrote `<runDir>/out/delivery.json`, also run `node '<skill dir>/scripts/check.mjs' delivery '<runDir>/out/delivery.json'`. A non-zero exit means the delivery output broke the schema or its rule (for example `specSourcesProvided: false` with entries). Report the printed lines the same way. If `hasSpecs` was true but the engine returned no `delivery`, the delivery step failed: say in the report that delivery was not checked for that reason.
2. `node '<skill dir>/scripts/check.mjs' verdict '<runDir>'` computes the merge verdict from the verified findings in `out/verify.json` and the coverage in `out/coverage.json`, prints it as one line and writes it to `<runDir>/out/verdict.txt`. It also re-checks `out/delivery.json` when the coverage says delivery ran, and counts delivery as not examined when that file is missing or invalid. Exit 0 means a verdict was established (ready or not ready). A non-zero exit prints `Verdict not established: <why>` and writes no `verdict.txt`: the report and the answer lead with that line, and you offer no verdict of your own.
3. `node '<skill dir>/scripts/capture.mjs' check-tree '<runDir>'` prints `{"changed":[...]}`: working-tree paths that differ from before the review.

Run the repository's own test suite only after these checks: a suite run writes files that would bury a real change in `changed`. Report the real numbers; never assert green without them.
