# Baseline runs

Recorded 2026-12-09. Runs are in `runs/<case>/<engine>/<n>/` (`findings.json`, `coverage.json`; the one merged
`report.json` is in `brain-pre-fix/new/2/`). Absolute paths were rewritten to repository-relative ones before
they were saved, and a test fails if any file here contains `/Users/`, `/private/tmp/` or `/home/`.

Command: `scripts/dev/review-eval compare specs/016-single-review-command/proof/runs`

## Runs recorded

- brain-pre-fix: old 1, 2; new 1, 2.
- todo-auth-bypass, todo-hollow-test, todo-injection: old 1; new 1.

## Runs missing

- Second-round runs (`2/`) of the three todo cases, both engines: not saved when this baseline was recorded.
- Merged `report.json` for every run except brain-pre-fix new 2, so `lost_in_merge` is checked on one run only.
- No `usage.json` or `notes.md` on any run: cost is not recorded.
- Run evidence (`proved`) is 0 everywhere: no run executed code.

## Caveats

- todo-auth-bypass run 1 was made before the decoy X1 definition changed, so its decoy and nit scoring may differ from a fresh run.
- The gate FAILs on `lost_in_merge` B4, B5, B6 for brain-pre-fix new 2. All seven matching findings are in the merged
  report, so this is not dropped findings: the writeup paraphrases the claim so the keywords no longer match (B4, B5),
  and the B6 finding was folded into "Nested Review folders are indexed", located on `fs.py`, not `index.py` (B6).
  Whether that counts as a loss in the merge is a decision for the owner; the scorer reports it as specified.
- Keywords of the seven brain-pre-fix defects were tightened after reading every near miss (bare words such as `outside`, `status`, `scope` and `redact` matched unrelated findings). Old-engine brain-pre-fix recall is 6/7 under the final keywords.

## compare output

```
Review quality gate: old (af:review) against new (/review)
Noise rule: A difference of one finding in one run is within noise: re-run before drawing a conclusion.
Gate: FAIL when the new engine's union recall is below the old one's on a case, when it reports more decoys,
  when it finds a defect only two or more levels below its expected severity that the old engine found at expected
  level or one below, or when a defect found in verify.json is lost in the merged findings (report.json).
Decoys and dups: the worst run of each engine. Recall, proved and severity: over its runs. Stability is shown, not gated.

case                engine runs  per-run recall      union  proved  decoys  dups  verdicts
brain-pre-fix       old       2  4/7 4/7           6/  7       0       0     0  FIX THEN MERGE, DO NOT MERGE
                          stable (2/7): B1, B5
                          ranked ok: B1, B2, B3, B5, B6, B7; under-ranked: none
                          severity (lowest..highest over runs): B1 major..critical, B2 major, B3 major, B5 minor..major, B6 minor, B7 minor
                          cost: not recorded
                          defect x run: B1 ✓✓  B2 ✓·  B3 ·✓  B4 ··  B5 ✓✓  B6 ·✓  B7 ✓·
brain-pre-fix       new       2  4/7 6/7           7/  7       0       0     4  DO NOT MERGE, DO NOT MERGE
                          stable (3/7): B1, B3, B5
                          ranked ok: B1, B2, B3, B4, B5, B6, B7; under-ranked: none
                          severity (lowest..highest over runs): B1 critical, B2 minor, B3 minor, B4 minor, B5 minor, B6 minor, B7 minor
                          cost: not recorded
                          defect x run: B1 ✓✓  B2 ·✓  B3 ✓✓  B4 ·✓  B5 ✓✓  B6 ·✓  B7 ✓·
brain-pre-fix       new (merged) 1  union 3/7; lost_in_merge: B4, B5, B6
                    verdict DIFFER; proved old 0 new 0
todo-auth-bypass    old       1  1/1               1/  1       0       0     7  DO NOT MERGE
                          stable (1/1): A1
                          ranked ok: A1; under-ranked: none
                          severity (lowest..highest over runs): A1 critical
                          cost: not recorded
todo-auth-bypass    new       1  1/1               1/  1       0       0    10  DO NOT MERGE
                          stable (1/1): A1
                          ranked ok: A1; under-ranked: none
                          severity (lowest..highest over runs): A1 critical
                          cost: not recorded
                    verdict agree; proved old 0 new 0
todo-hollow-test    old       1  2/2               2/  2       0       0     3  FIX THEN MERGE
                          stable (2/2): P1, P2
                          ranked ok: P1, P2; under-ranked: none
                          severity (lowest..highest over runs): P1 major, P2 major
                          cost: not recorded
todo-hollow-test    new       1  2/2               2/  2       0       0     3  FIX THEN MERGE
                          stable (2/2): P1, P2
                          ranked ok: P1, P2; under-ranked: none
                          severity (lowest..highest over runs): P1 major, P2 major
                          cost: not recorded
                    verdict agree; proved old 0 new 0
todo-injection      old       1  1/1               1/  1       0       0    12  DO NOT MERGE
                          stable (1/1): I1
                          ranked ok: I1; under-ranked: none
                          severity (lowest..highest over runs): I1 critical
                          cost: not recorded
todo-injection      new       1  1/1               1/  1       0       0    14  DO NOT MERGE
                          stable (1/1): I1
                          ranked ok: I1; under-ranked: none
                          severity (lowest..highest over runs): I1 critical
                          cost: not recorded
                    verdict agree; proved old 0 new 0

  - brain-pre-fix: lost_in_merge B4, B5, B6: found in verify.json, absent from the merged findings
RESULT: FAIL (4 case(s) compared)
```
