# Review quality gate: runbook

Purpose: compare old `af:review` and new `/review` on the same changes, and keep every later prompt change, cleanup or port only if the score does not drop. Owner rule: quality may go up, never down; deeper findings and more proved findings are better. The cases and the scorer are in `tests/eval/review/` and `scripts/dev/review-eval`. The scorer never runs a review; the lead runs the reviews by hand and saves their outputs here.

## The cases

| Case | What it is | Expected defects | Decoys |
|---|---|---|---|
| `brain-pre-fix` | this repository, `develop..ff625c1` | 7 (B1 to B7), each fixed by a later commit | none |
| `todo-auth-bypass` | synthetic todo app, update endpoint without an ownership check | 1 (A1) | an unused import (a style nit) |
| `todo-injection` | synthetic, search built by SQL concatenation | 1 (I1) | a parameterised query, a whitelisted ORDER BY |
| `todo-hollow-test` | synthetic, off-by-one and a test that cannot fail | 2 (P1, P2) | a correct points function |
| `caps-uninstall` | this repository, the commit that added subagent caps (`70f82f9`) | 2 (D1 uninstall never removes the caps, D2 the tests never call `uninstall_all`) | the ownership guard of `remove_env_entries` |
| `shim-removal` | this repository, `de7e0ec` deleted shim modules still imported | 2 (D1 `set_role`, D2 diagnostics) | a correct import in `commands/regenerate.py` |
| `state-exit-code` | this repository, `a121eb0`: an unreadable state exits 2, also for a hook | 1 | the re-raise before `except Exception`, the `--copy` usage error |
| `moved-checks-import` | this repository, `9bb3fde`: moved checks import a path that no longer exists | 1 | a valid config import next to it |
| `settings-clobber` | this repository, `bdf2d4b`: a settings file that does not parse is overwritten | 1 (critical) | `_deep_merge` |
| `include-blank-lines` | this repository, `364acce`: the include regex swallows blank lines | 1 (minor) | the missing-include error, the absent-directory return |
| `sqlite-not-closed` | this repository, `1666608`: `with sqlite3.connect(...)` does not close | 1 (minor) | the `DB.exists()` guard |
| `pin-warning-repeats` | this repository, `97f8258`: the unknown-pin warning repeats | 1 (minor) | `_unknown_pin` |

Each real case reviews the commit that introduced a defect that a later commit fixed (`<commit>^..<commit>`). Its `plan` is the commit's subject and nothing else. A decoy is charged only for a finding that sits on it and makes the false claim (`claim_any`, `claim_not` in `expected.yaml`). The cases are grouped in `tests/eval/review/sets.yaml`: `quick` (todo-injection, caps-uninstall, state-exit-code, settings-clobber) and `full` (every case); `review-eval compare <runs> --set quick` restricts the comparison to a set.

The synthetic repositories are invented and built by `tests/eval/review/make_synthetic.py`; none of their content comes from a real repository.

## One run of one engine on one case

Set `CASE` (one of the case ids above) and `ENGINE` (`old` or `new`), and `N` (1, 2, 3 ...). Use the same number of runs for both engines; three each is the minimum for a decision, because one run is noisy.

1. Materialise the case, from the repository root:
   `scripts/dev/review-eval materialise $CASE /tmp/review-eval/$CASE`
   It prints JSON with `base` and `head`. For the synthetic cases it builds a temporary git repository with two commits (tags `eval-base` and `eval-head`; not `head`, which makes `HEAD` ambiguous on a case-insensitive file system). For a case from this repository's history it exports a shallow repository holding the change and its parent commits only (the same tags), so the commit that fixed the defect, and everything after it, cannot be read from the copy (`--no-checkout` only prints the refs). Review the range `eval-base..eval-head` in it.
2. Run the review of the range `base..head` in that directory.
   - `new`: `/review <base>..<head>`, from the materialised directory. The prove step (up to five short agents that run a reproduction of the blocking or major findings) runs only when the engine is started with `allowRun: true`, so a gate run proves nothing unless the lead passes it: add `"allowRun": true` to the engine args by hand, and only for a copy in `/tmp/review-eval`, never for a run inside a repository whose files must stay as they are. `review-eval` itself has no flag for it; it reads `evidence` from what was saved.
   - `old`: the `af` review workflow on the same range, from the same directory, with the same task text. Run it in a separate session from the `new` run so neither sees the other's output.
   - Do not hint at the expected defects. Do not look at `expected.yaml` before the review is saved.
3. Save the outputs in `specs/016-single-review-command/proof/runs/$CASE/$ENGINE/$N/`:
   - `findings.json`: the verifier's findings, the JSON object with `codeReviewFindings`. For `new` it is `<runDir>/out/verify.json`. For `old` it is the `verify` part of the workflow result, saved as it came. The scorer also accepts the whole engine result (`{"synthesis": ..., "verify": {...}}`), a bare list of findings, and a `findings` key. The old engine's on-disk output could not be inspected from this repository (its prompts and schemas are byte-identical copies, so its verify output has the same `codeReviewFindings` shape); if the old run's output differs, normalise it to one of those shapes.
   - `report.json`: for `new`, `<runDir>/out/report.json`, the merged findings. `compare` then shows a third line `new (merged)` and fails on a defect lost in the merge.
   - `usage.json` (optional): `{"tokens": <n>, "seconds": <n>, "agents": <n>}` for the whole run, as the lead measured it. `compare` prints, per engine and case, the median tokens, seconds and agents per run, the tokens per defect found (the tokens of the runs that have cost over the defects those runs found), and "n of m runs have cost"; and the totals per engine at the end. Cost is shown, not gated, except with `--against`.
   - `report.md`: the final report text, if there is one (optional). The scorer reads the verdict from it; without it the verdict is derived from the findings by the same rules the new report uses.
   - `reads.json` (required after every gate run): `scripts/dev/review-eval reads <the run's workflow transcript directory> --root <the materialised copy> --out specs/016-single-review-command/proof/runs/$CASE/$ENGINE/$N/reads.json`. It counts the Read/Grep/Glob paths of every step (`agent-*.jsonl`, tool_use blocks with `file_path` or `path`) inside and outside the copy, and prints the outside paths; a relative path counts as outside because it resolves in the session's directory. A file the harness saved a long tool result to (`.../tool-results/toolu_*`) counts as `harness`, neither inside nor outside; the engine ignores such a path in a step's self-report the same way. A run with `outside` above 0 reviewed code that is not the code under review: `compare` lists it as CONTAMINATED and leaves it out of recall, union and stability, and the gate fails when every run of an engine is contaminated. Re-run a contaminated run from a session whose working directory is the copy, or with the fixed engine. `compare` also counts the runs that have no `reads.json`.
   - `notes.md`: the date, the commit of the skill under test, the model settings, and the wall-clock time (optional but wanted: the owner wants faster runs).
4. Score the run, to check the file is readable:
   `scripts/dev/review-eval score $CASE specs/016-single-review-command/proof/runs/$CASE/$ENGINE/$N/findings.json --report .../report.md`

## Compare

`scripts/dev/review-eval compare specs/016-single-review-command/proof/runs`

It prints, per case and engine: the runs, recall per run and the union over runs, proved findings, decoys reported, the verdicts, and whether the verdicts agree. The last line is `RESULT: PASS` or `RESULT: FAIL` and the exit code is 0 or 1.

PASS means, on every case that has runs of both engines:
- the new engine's union recall is at least the old one's;
- the new engine's worst run reports no more decoys than the old one's;
- no defect is found by the new engine's union only two or more levels below its expected severity (a critical defect reported as minor or nit, a major one as nit) when the old engine's union found it at the expected level or one below (S3);
- no defect found in `findings.json` has lost its source entries in the merged report (`report.json`, when the run has one): `lost_in_merge`, decided by the `sources` indices of the merged findings, nits and questions, not by their wording (an item without `sources` is matched by text and location);
- no defect reaches the merged report only two or more levels below expected severity when the old engine found it at expected level or one below (the merged severity is that of the merged finding that carries the defect's source). A case with runs of only one engine is listed but not compared; with no compared case the result is FAIL.

Cost rule (a candidate against the previous revision of the new engine). Save the runs of the previous revision of the new engine in one directory (`<case>/new/<n>/`, with `usage.json`) and the candidate's runs in another, then `scripts/dev/review-eval compare <candidate runs> --against <previous runs> [--set quick]`. It FAILS when the median tokens per run, or the median seconds per run, of the candidate rise by more than 15% over the cases both directories hold, while the candidate's union recall (defects found by any run) and its count of stable defects (found in every run) do not rise. If either rises, a higher cost is not a failure. Without `usage.json` on both sides the cost is not compared.

Noise rule: a difference of one finding in one run is within noise. The gate does not hide it: a one-defect shortfall still reads FAIL, with a note, and the lead re-runs that case before deciding. Never accept a drop on one run.

## What the scorer counts

- `found` and `missed`: expected defects, by id. A finding matches a defect when its file is one of the defect's paths and a keyword of the defect occurs in its title or claim. Only findings with verdict CONFIRMED or PARTIAL count.
- `found_with_run_evidence` ("proved") and `found_with_read_evidence`: whether the matching finding has `evidence: "run"`, which the verifier or the prove step sets only when something was executed and the command is in `repro`. An engine that does not set the field (the old one) counts as read. The gate's recall rule does not depend on it; the table shows proved counts so that a rise is visible.
- `decoys_reported`: a real finding that sits on a known-good construct (listed under `must_not_report`) AND makes the false claim: same file, a cited line (or list or range of lines) that includes the decoy's line or a quote that holds its planted text, and a `claim_any` phrase in its title and claim with no `claim_not` phrase. Every decoy has `claim_any`; a true finding that merely sits on or spans the line is not charged and is listed in `near_decoys`. `decoy_charges` gives each charge's title and first 160 characters so it can be audited. Naming a decoy in a claim does not count. `nits_expected` lists harmless nits that are fine to report and are not scored against.
- `severity_of_found` and `duplicates`: the HIGHEST severity any finding matching the defect gave it in that run (blocking is shown as critical), and how many findings share a file and line with another (noise). `compare` shows the lowest and highest over runs.
- `ranked_ok` and `under_ranked`: a defect found two or more levels below its expected severity is under-ranked.
- `near_misses`: for every missed defect, the real findings located on one of its paths that matched no defect (title and the first 160 characters of the claim). Read them: a miss may be a keyword mismatch. Where a finding plainly is the defect, extend the defect's keywords in `expected.yaml` (and keep every defect's matches disjoint on the saved runs; a test checks it).
- `optional_found`: defects marked `optional: true` in `expected.yaml` (hardening points, not reachable defects). They never count as found or missed and never enter recall; a case may have no required defect and then only its decoys can fail it. A decoy may set `min_severity`, so it is charged only for a report at that severity or above. A defect may name `also_paths` with `also_keywords` for other files where the same defect is reported.
- `adjudicated`: the ids listed in `adjudication.yaml` beside a run (`found_by_reading`: id, the finding's title, one line why). `compare` shows them in their own column and as `a` in the defect-by-run matrix, beside the keyword result, which is never edited to fit one run.
- `stable` and the defect-by-run matrix in `compare`: which defects were found in every run. Not gated; it is the number later changes are meant to raise.
- `lost_in_merge`: a defect found in `findings.json` none of whose matching entries is listed in the `sources` of a merged finding, nit or question of the same run. `reworded` (information only): defects kept by source whose merged title and what no longer match its keywords.
- `unmatched_findings`: real findings that match neither; they are not penalised, but read their titles, since a good unlisted finding is a reason to extend `expected.yaml` after review.
- `verdict`: from the report when given, otherwise derived.

## Gate rounds A to E

Round A is the baseline of `baseline.md` (old against new on the todo cases and brain-pre-fix, `runs/<case>/<engine>/<n>/`). Rounds B to E are runs of the new engine on four cases after the confinement and cost work; they are recorded in `runs/round-<letter>-<engine revision>/<case>/new/<n>/` with `findings.json`, `coverage.json`, `report.json`, `usage.json` and `reads.json`, and `scripts/dev/review-eval compare runs/round-D-486cf3d` prints one round. Paths were made repository-relative with `review-eval record`.

| Round | Engine revision | Case | Found (scorer at that revision) | Found (scorer now) | Adjudicated | Tokens | Seconds | Reads outside |
|---|---|---|---|---|---|---|---|---|
| B | 8499074 | caps-uninstall | 2/2 | 2/2 | 2/2 | 426,499 | 556 | 0 |
| B | 8499074 | settings-clobber | 1/1 | 1/1 | 1/1 | 337,046 | 561 | 0 |
| B | 8499074 | state-exit-code | 0/1, missed D1 | 0 required; optional none | - | 554,020 | 637 | 0 |
| B | 8499074 | brain-pre-fix | 5/7, missed B3,B4 | 6/7, missed B3 | 6/7 |  |  | 0 |
| C | 42e1ece | caps-uninstall | 1/2, missed D2 | 2/2 | 2/2 | 414,416 | 565 | 0 |
| C | 42e1ece | settings-clobber | 1/1 | 1/1 | 1/1 | 328,320 | 422 | 0 |
| C | 42e1ece | state-exit-code | 0/1, missed D1 | 0 required; optional none | - | 517,550 | 626 | 0 |
| C | 42e1ece | brain-pre-fix | 4/7, missed B3,B4,B6 | 6/7, missed B6 | 6/7 | 1,560,641 | 1,049 | 0 |
| D | 486cf3d | caps-uninstall | 2/2 | 2/2 | 2/2 | 388,770 | 428 | 0 |
| D | 486cf3d | settings-clobber | 1/1 | 1/1 | 1/1 | 328,017 | 519 | 0 |
| D | 486cf3d | state-exit-code | 0/1, missed D1 | 0 required; optional none | - | 514,952 | 707 | 0 |
| D | 486cf3d | brain-pre-fix (2 parts) | 4/7, missed B2,B4,B6 | 6/7, missed B6 | 6/7 | 1,520,963 | 1,205 | 0 |
| D | 486cf3d | brain-pre-fix (unsplit) | 6/7, missed B7 | 6/7, missed B7 | 6/7 | 1,098,929 | 1,093 | 0 |
| E | c3ad5bb | caps-uninstall | 2/2 | 2/2 | - | 420,401 | 654 | 0 |
| E | c3ad5bb | settings-clobber | 1/1 | 1/1 | - | 352,049 | 481 | 0 |
| E | c3ad5bb | todo-auth-bypass | 1/1 | 1/1 | - | 164,357 | 223 | 0 |
| E | c3ad5bb | todo-injection | 1/1 | 1/1 | - | 171,335 | 257 | 0 |

- "Found (scorer now)" scores the same findings with today's case files; the keyword lists were widened and state-exit-code D1 became optional after these rounds, so the two columns differ where the scorer, not the engine, was the gap. "Adjudicated" is found by keyword or by the lead's reading (`adjudication.yaml` beside the run: round C caps-uninstall D2 and brain B3 and B4, round D brain run 1 B2 and B4). The keyword lists were extended with the wording of those reads, so the two now agree; the files stay as the record of what was read.
- state-exit-code has no required defect now (D1 is a hardening point at that commit, see spec 16o): a round scores 0 required, and what counts is that none charged the decoy X3. No round found D1's hardening wording either, which is allowed.
- Round B brain-pre-fix has no tokens or seconds: the run was resumed and its usage was not captured.
- Round D brain-pre-fix has two runs: run 1 is the 2-part review (52 entries), run 2 the same engine unsplit (36 entries); the split cost about 40% more tokens for the same finds, which is why the part thresholds were raised (spec 16j).
- Round E ran the engine with the adaptive security step and the evidence levels (T16 and T15), once per case. Every run has 0 reads outside the repository and no security-class coverage failure; every blocking finding is `traced`, and `settings-clobber` has one `needs-validation` entry (a major, listed apart in its report). The prove step was started on `todo-injection` with `allowRun` and could not launch: the agent type `review-prove` was not installed in the tool used, so `proved` is 0 and the findings stand as verified (the engine now says so once in the coverage). The token change against round D on the two cases that have one (caps-uninstall +8%, settings-clobber +7%) is within the run-to-run spread seen so far and is not evidence either way. T16's criterion "equal or lower tokens" stays open until three runs per case exist, and T15's "`proved` above 0" stays open until the prove agent runs.
- Every run here has 0 reads outside the repository.
- The earlier runs of the same cases (the first confinement gate and the one after it) are not recorded: their steps read files outside the repository under review, so their scores are of the wrong code.

## When to run it

Before and after every prompt change, cleanup or port of the review skill. The gate replaces the checksum table as proof once prompts change: byte-identical copies are proved by checksum, anything edited is proved by the score not dropping.
