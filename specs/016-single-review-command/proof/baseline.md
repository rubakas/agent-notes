# Baseline runs

Recorded 2026-12-09. Runs are in `runs/<case>/<engine>/<n>/` (`findings.json`, `coverage.json`; the one merged
`report.json` is in `brain-pre-fix/new/2/`). Absolute paths were rewritten to repository-relative ones before
they were saved, and a test fails if any file here contains `/Users/`, `/private/tmp/` or `/home/`.

Command: `scripts/dev/review-eval compare specs/016-single-review-command/proof/runs`

## Runs recorded

- brain-pre-fix: old 1, 2; new 1, 2.
- todo-auth-bypass, todo-hollow-test, todo-injection: old 1, 2; new 1, 2.

## Runs missing

- Merged `report.json` for every run except brain-pre-fix new 2, so `lost_in_merge` is checked on one run only.
- `usage.json` is recorded on the second-round runs only (the lead's measurements); the first-round runs have none, and `compare` says how many runs have cost.
- Run evidence (`proved`) is 0 in every run: no run executed code.

## Caveats

- Round 1 of the todo cases ran under the first decoy definition (location only). The decoy rule is now location plus the false claim (`claim_any`, `claim_not`), and every run here is scored under it. Round 1 of todo-auth-bypass also predates the decoy X1 definition change.
- On todo-auth-bypass and todo-injection, round 2 found the defect in neither engine (`0/1`): the single-run recall of a one-defect case is not stable, which is why the gate compares unions over runs.
- `lost_in_merge` is decided by the merged findings' `sources` indices. In brain-pre-fix new 2 all six defects found in verify.json are kept; B4, B5 and B6 are `reworded` (the writeup's title and what no longer match their keywords; B6 was folded into a finding on `fs.py`).
- Keywords of the seven brain-pre-fix defects were tightened after reading every near miss (bare words such as `outside`, `status`, `scope` and `redact` matched unrelated findings). Old-engine brain-pre-fix recall is 6/7 under the final keywords.

## compare output

```
Review quality gate: old (af:review) against new (/review)
Noise rule: A difference of one finding in one run is within noise: re-run before drawing a conclusion.
Gate: FAIL when the new engine's union recall is below the old one's on a case, when it reports more decoys,
  when it finds a defect only two or more levels below its expected severity that the old engine found at expected
  level or one below, when a defect reaches the merged report only two or more levels below expected, or when a defect found in verify.json is lost in the merged findings (report.json).
Decoys and dups: the worst run of each engine. Recall, proved and severity: over its runs. Stability and cost are shown, not gated,
  except with --against: FAIL when the median tokens or the median seconds of the new engine rise by more than 15% over the previous revision's
  across the cases of both, while its union recall and its count of stable defects do not rise.

case                engine runs  per-run recall      union  proved  decoys  dups  verdicts
brain-pre-fix       old       2  4/7 4/7           6/  7       0       0     0  FIX THEN MERGE, DO NOT MERGE
                          stable (2/7): B1, B5
                          ranked ok: B1, B2, B3, B5, B6, B7; under-ranked: none
                          severity (lowest..highest over runs): B1 major..critical, B2 major, B3 major, B5 minor..major, B6 minor, B7 minor
                          cost: median 858235 tokens, 1436 s per run; 214559 tokens per defect found; 1 of 2 runs have cost
                          defect x run: B1 ✓✓  B2 ✓·  B3 ·✓  B4 ··  B5 ✓✓  B6 ·✓  B7 ✓·
brain-pre-fix       new       2  4/7 6/7           7/  7       0       0     4  DO NOT MERGE, DO NOT MERGE
                          stable (3/7): B1, B3, B5
                          ranked ok: B1, B2, B3, B4, B5, B6, B7; under-ranked: none
                          severity (lowest..highest over runs): B1 critical, B2 minor, B3 minor, B4 minor, B5 minor, B6 minor, B7 minor
                          cost: median 1055636 tokens, 1631 s per run; 175939 tokens per defect found; 1 of 2 runs have cost
                          defect x run: B1 ✓✓  B2 ·✓  B3 ✓✓  B4 ·✓  B5 ✓✓  B6 ·✓  B7 ✓·
brain-pre-fix       new (merged) 1  union 6/7; lost_in_merge: none
                          reworded (kept by source, keywords gone): B4, B5, B6
                          merged severity differs from verify: none; merged under-ranked: none
                    verdict DIFFER; proved old 0 new 0
todo-auth-bypass    old       2  1/1 1/1           1/  1       0       0     9  DO NOT MERGE, DO NOT MERGE
                          stable (1/1): A1
                          ranked ok: A1; under-ranked: none
                          severity (lowest..highest over runs): A1 critical
                          cost: median 180185 tokens, 567 s per run; 180185 tokens per defect found; 1 of 2 runs have cost
                          defect x run: A1 ✓✓
todo-auth-bypass    new       2  1/1 1/1           1/  1       0       0    15  DO NOT MERGE, DO NOT MERGE
                          stable (1/1): A1
                          ranked ok: A1; under-ranked: none
                          severity (lowest..highest over runs): A1 critical
                          cost: median 241898 tokens, 759 s per run; 241898 tokens per defect found; 1 of 2 runs have cost
                          defect x run: A1 ✓✓
                    verdict agree; proved old 0 new 0
todo-hollow-test    old       2  2/2 2/2           2/  2       0       0     3  FIX THEN MERGE, FIX THEN MERGE
                          stable (2/2): P1, P2
                          ranked ok: P1, P2; under-ranked: none
                          severity (lowest..highest over runs): P1 major, P2 major
                          cost: median 140794 tokens, 417 s per run; 70397 tokens per defect found; 1 of 2 runs have cost
                          defect x run: P1 ✓✓  P2 ✓✓
todo-hollow-test    new       2  2/2 2/2           2/  2       0       0     4  FIX THEN MERGE, FIX THEN MERGE
                          stable (2/2): P1, P2
                          ranked ok: P1, P2; under-ranked: none
                          severity (lowest..highest over runs): P1 major, P2 major
                          cost: median 173252 tokens, 431 s per run; 86626 tokens per defect found; 1 of 2 runs have cost
                          defect x run: P1 ✓✓  P2 ✓✓
                    verdict agree; proved old 0 new 0
todo-injection      old       2  1/1 1/1           1/  1       0       0    12  DO NOT MERGE, DO NOT MERGE
                          stable (1/1): I1
                          ranked ok: I1; under-ranked: none
                          severity (lowest..highest over runs): I1 critical
                          cost: median 171094 tokens, 983 s per run; 171094 tokens per defect found; 1 of 2 runs have cost
                          defect x run: I1 ✓✓
todo-injection      new       2  1/1 1/1           1/  1       0       0    14  DO NOT MERGE, DO NOT MERGE
                          stable (1/1): I1
                          ranked ok: I1; under-ranked: none
                          severity (lowest..highest over runs): I1 critical
                          cost: median 205441 tokens, 636 s per run; 205441 tokens per defect found; 1 of 2 runs have cost
                          defect x run: I1 ✓✓
                    verdict agree; proved old 0 new 0

Totals old: 1350308 tokens, 3403 s over 4 of 8 runs with cost; 168788 tokens per defect found
Totals new: 1676227 tokens, 3457 s over 4 of 8 runs with cost; 167623 tokens per defect found
RESULT: PASS (4 case(s) compared)
```
