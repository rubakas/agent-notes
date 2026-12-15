// The first report.md of a live run (fixtures/live-run: the todo-app review that found the SQL injection,
// with its merged findings) showed format defects. Each one is a test here, on that run's own data:
// one number and one sentence for the verdict, one vocabulary, evidence and repro said once, code defects
// before the test finding that would have caught them, the Run and Evidence rows, and an honest count of
// where the raised claims went.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, describe, it } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const scripts = join(here, "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts");
const REPORT = join(scripts, "report.mjs");
const CHECK = join(scripts, "check.mjs");
const FIXTURE = join(here, "fixtures", "live-run");
const { blockText, usageText, REPRO_LINES, main: reportMain } = await import(pathToFileURL(REPORT).href);
const { main: checkMain } = await import(pathToFileURL(CHECK).href);
import { runMain } from "./inProcess.mjs";
const { SEVERITY_OF, VERDICT_WORDS } = await import(pathToFileURL(join(scripts, "vocabulary.mjs")).href);

const roots = [];
after(() => {
  for (const root of roots) rmSync(root, { recursive: true, force: true });
});

const readFixture = (name) => JSON.parse(readFileSync(join(FIXTURE, name), "utf8"));

/** A run directory made from the fixture; `mutate` may change the parsed files before they are written. */
function liveRun(mutate) {
  const dir = mkdtempSync(join(tmpdir(), "review-live-"));
  roots.push(dir);
  mkdirSync(join(dir, "out"));
  const files = { verify: readFixture("verify.json"), merged: readFixture("report.json"), coverage: readFixture("coverage.json") };
  if (mutate) mutate(files);
  writeFileSync(join(dir, "out", "verify.json"), JSON.stringify(files.verify));
  writeFileSync(join(dir, "out", "report.json"), JSON.stringify(files.merged));
  writeFileSync(join(dir, "out", "coverage.json"), JSON.stringify(files.coverage));
  // The files the findings cite exist under the repository the run was made in.
  const repo = join(dir, "repo");
  const cited = files.verify.codeReviewFindings.flatMap((entry) => [entry.file, ...entry.sites.map((site) => site.file)]);
  for (const file of new Set(cited)) {
    mkdirSync(dirname(join(repo, file)), { recursive: true });
    writeFileSync(join(repo, file), "pass\n");
  }
  writeFileSync(join(dir, "meta.json"), JSON.stringify({ ...readFixture("meta.json"), root: repo }));
  writeFileSync(join(dir, "commits.txt"), "a119e9f add: search a user's todos\n");
  writeFileSync(join(dir, "changed-files.txt"), "tests/test_search.py\ntodoapp/app.py\ntodoapp/search.py\n");
  writeFileSync(join(dir, "diff.patch"), "+a\n".repeat(48) + "-b\n");
  return dir;
}

function verdictLine(dir) {
  const result = runMain(checkMain, ["verdict", dir]);
  assert.equal(result.status, 0, result.stdout + result.stderr);
  assert.equal(readFileSync(join(dir, "out", "verdict.txt"), "utf8"), result.stdout);
  return result.stdout.trimEnd();
}

function render(dir, args = []) {
  const result = runMain(reportMain, [dir, "--subject", "main: add search to the todo list", ...args]);
  assert.equal(result.status, 0, result.stderr);
  return readFileSync(join(dir, "report.md"), "utf8");
}

const row = (text, label) => new RegExp(`^\\| \\*\\*${label}\\*\\* \\| (.*) \\|$`, "m").exec(text)?.[1];
const findings = (text) => text.split("\n").filter((line) => /^### \S+ F-\d+ /.test(line));
/** The Verdict row without its dot and bold: `DO NOT MERGE · reason`, the form the verdict line has. */
const verdictRow = (text) => row(text, "Verdict").replace(/^\S+ \*\*(.+?)\*\* · /u, "$1 · ");

describe("one number, one sentence, one vocabulary", () => {
  it("prints the same verdict sentence in verdict.txt and in the report's Verdict row", () => {
    const dir = liveRun();
    const line = verdictLine(dir);
    const text = render(dir);
    assert.equal(verdictRow(text), line);
    assert.equal(line, "DO NOT MERGE · 2 new critical findings must be fixed first");
  });

  it("counts merged findings everywhere: 2 critical in the verdict, the Findings row and the headings", () => {
    const dir = liveRun();
    const text = render(dir);
    assert.equal(row(text, "Findings"), "new: 🔴 2 critical · 🟠 0 major · 🟡 1 minor · ⚪ 0 nit");
    assert.equal(findings(text).filter((line) => /· critical ·/.test(line)).length, 2);
    // The verifier raised three entries at its top severity; they are two findings, and the user is told two.
    assert.equal(readFixture("verify.json").codeReviewFindings.filter((entry) => entry.severity === "blocking").length, 3);
    assert.doesNotMatch(verdictLine(dir), /3/);
  });

  it("the verdict follows the merged findings: two majors read as two, the same in verdict.txt and the report", () => {
    const dir = liveRun(({ verify, merged }) => {
      for (const i of [0, 2, 3]) verify.codeReviewFindings[i].severity = "major";
      merged.findings[0].severity = "major";
      merged.findings[1].severity = "major";
    });
    const line = verdictLine(dir);
    assert.equal(line, "FIX THEN MERGE · 2 new major findings to settle first");
    assert.equal(verdictRow(render(dir)), line);
  });

  it("uses the report's words in the verdict, the header, the headings and the engine's log line, and never `blocking`", () => {
    const dir = liveRun();
    const text = render(dir);
    const all = `${verdictLine(dir)}\n${text}`;
    assert.doesNotMatch(all, /\bblocking\b|Not ready to merge|Ready to merge|Readiness not established/);
    assert.ok(VERDICT_WORDS.some((word) => verdictLine(dir).startsWith(`${word} · `)));
    assert.equal(SEVERITY_OF.blocking, "critical");
    const engine = readFileSync(join(scripts, "..", "engine", "review.js"), "utf8");
    assert.match(engine, /'finished, ' \+ tally\('critical'\) \+ ' critical, '/);
    assert.doesNotMatch(engine, /' blocking, '/);
  });
});

describe("evidence and repro are said once", () => {
  it("reproduced findings say so in one line and show the command and its output in a fenced block", () => {
    const text = render(liveRun());
    const sql = text.slice(text.indexOf("### 🔴 F-01"), text.indexOf("### 🔴 F-02"));
    assert.equal(sql.match(/\*\*Evidence:\*\*/g).length, 1);
    assert.match(sql, /\*\*Evidence:\*\* reproduced by running · run\n\n```text\n\$ perl -e 'alarm 300; exec @ARGV' python3 -I repro\.py <tmpdir>\n'milk' \['alice milk'\]\n/);
    assert.doesNotMatch(text, /\*\*Repro:\*\*/);
    assert.match(sql, /\n"it's" OperationalError near "s": syntax error\n```\n/);
    // The lines of the output stay lines.
    const block = /```text\n([\s\S]*?)\n```/.exec(sql)[1];
    assert.equal(block.split("\n").length, 5);
  });

  it("never prints the same command text twice in a report", () => {
    const text = render(liveRun());
    for (const needle of ["perl -e 'alarm 300; exec @ARGV' python3 -I repro.py", "sed -i '' 's/ AND done = 0//' todoapp/search.py"]) {
      assert.equal(text.split(needle).length - 1, 1, needle);
    }
  });

  it("a run finding with a traced path adds it after `run`; a traced finding keeps `read file:line` and its hop list", () => {
    const text = render(liveRun(({ merged }) => { merged.findings[0].trace = "read todoapp/search.py:21"; }));
    assert.match(text, /\*\*Evidence:\*\* reproduced by running · run · read `todoapp\/search\.py:21`\n/);
    const traced = text.slice(text.indexOf("### 🟡 F-03"));
    assert.match(traced, /\*\*Evidence:\*\* read `todoapp\/app\.py:7` · traced · path: GET \/todos\/search, through dispatch at http\.py:38\./);
  });

  it("keeps at most 40 lines of a reproduction, says how many were cut, and keeps <tmpdir>", () => {
    const long = ["$ python3 repro.py <tmpdir>", ...Array.from({ length: 120 }, (_, i) => `line ${i + 1}`)].join("\n");
    const text = render(liveRun(({ merged }) => { merged.findings[0].repro = long; }));
    const block = /### 🔴 F-01[\s\S]*?```text\n([\s\S]*?)\n```/.exec(text)[1].split("\n");
    assert.equal(block.length, REPRO_LINES);
    assert.equal(block[0], "$ python3 repro.py <tmpdir>");
    assert.equal(block.at(-1), "… 82 more lines");
    assert.equal(blockText("a\n\n  b  \n").split("\n").length, 3);
  });

  it("a fence the output itself contains cannot be closed from inside", () => {
    const text = render(liveRun(({ merged }) => { merged.findings[0].repro = "$ echo\n```\nsurprise\n```"; }));
    assert.match(text, /\n````text\n\$ echo\n```\nsurprise\n```\n````\n/);
  });
});

describe("order", () => {
  it("lists the code defect before the test finding that would have caught it, within a severity", () => {
    const text = render(liveRun());
    const heads = findings(text);
    assert.match(heads[0], /F-01 · critical · new · verified · SQL injection through the search term/);
    assert.match(heads[1], /F-02 · critical · new · verified · Search tests miss injection, count and routing/);
    assert.match(heads[2], /F-03 · minor/);
  });

  it("holds when the source entries arrive in the other order", () => {
    const text = render(liveRun(({ merged }) => { merged.findings.reverse(); }));
    assert.match(findings(text)[0], /SQL injection/);
  });
});

describe("the header rows", () => {
  it("counts the evidence levels, and adds a Run row only when the skill passes its usage", () => {
    const plain = render(liveRun());
    assert.equal(row(plain, "Evidence"), "2 run · 1 traced · 0 needs validation");
    assert.equal(row(plain, "Run"), undefined);
    const text = render(liveRun(), ["--usage", "14,412000,347"]);
    assert.equal(row(text, "Run"), "14 agents · 412k tokens · 5 min 47 s");
    assert.deepEqual(
      text.split("\n").filter((line) => /^\| \*\*/.test(line)).map((line) => /^\| \*\*(\w+)\*\*/.exec(line)[1]),
      ["Verdict", "Findings", "Evidence", "Decisions", "Reviewed", "Checks", "Run"]
    );
  });

  it("formats the run totals", () => {
    assert.equal(usageText({ agents: 1, tokens: 900, seconds: 9 }), "1 agent · 900 tokens · 9 s");
    assert.equal(usageText({ agents: 20, tokens: 2_400_000, seconds: 3600 }), "20 agents · 2.4M tokens · 60 min 0 s");
  });

  it("refuses a usage that is not three numbers", () => {
    for (const bad of ["", "1,2", "a,b,c", "1,2,3,4", "-1,2,3"]) {
      const result = spawnSync(process.execPath, [REPORT, liveRun(), "--usage", bad], { encoding: "utf8" });
      assert.equal(result.status, 2, bad);
      assert.match(result.stderr, /usage/);
    }
  });

  it("an empty checks list from the skill still reads none run", () => {
    const dir = liveRun();
    writeFileSync(join(dir, "out", "checks.json"), "[]");
    assert.equal(row(render(dir), "Checks"), "none run");
  });

  it("writes `0 nit`, never `nit group`", () => {
    assert.doesNotMatch(render(liveRun()), /nit group/);
  });
});

describe("where the raised claims went", () => {
  it("says raised, merged and declined with the real numbers, and they add up to what the report shows", () => {
    const text = render(liveRun());
    assert.match(text, /## Dropped claims\n\n15 claims raised by the steps · 12 merged as duplicates · 0 declined by verification\n/);
    // 15 raised = 12 merged as duplicates + 0 declined + the 3 findings in the report.
    assert.equal(15, 12 + 0 + findings(text).length);
  });

  it("counts a declined claim as declined, and a claim that could not be verified on its own", () => {
    const text = render(liveRun(({ verify, merged, coverage }) => {
      verify.codeReviewFindings.push({ ...verify.codeReviewFindings[1], verdict: "DECLINED", claim: "Refuted claim" });
      verify.codeReviewFindings.push({ ...verify.codeReviewFindings[1], verdict: "UNVERIFIABLE", evidenceBasis: "none", evidence: "needs-validation", claim: "Open claim" });
      merged.dropped = { raised: 6, refuted: 1, answered: 0 };
      coverage.notes[0] = "17 reported finding(s) merged into 6 entries, verified in 1 call(s)";
    }));
    assert.match(text, /17 claims raised by the steps · 12 merged as duplicates · 1 declined by verification · 1 could not be verified\n/);
  });
});

describe("a pull request's report", () => {
  const HEAD = "a119e9f5514aa2eddc5eb493a473f169b90ed3b1";
  const BASE_SHA = "0123456789abcdef0123456789abcdef01234567";

  /** <root>/tmp/<n>-review/<head8> with pr.json and select.json, and <root>/tmp/pr-review/state.json. */
  function prDir({ plan = {}, state = { prs: {} }, pr = {} } = {}) {
    const root = mkdtempSync(join(tmpdir(), "review-pr-"));
    roots.push(root);
    const dir = join(root, "tmp", "42-review", HEAD.slice(0, 8));
    mkdirSync(dir, { recursive: true });
    mkdirSync(join(root, "tmp", "pr-review"), { recursive: true });
    writeFileSync(join(dir, "pr.json"), JSON.stringify({ number: 42, title: "Add search | to the todo list", url: "https://example.test/o/r/pull/42", headRefOid: HEAD, headRefName: "feat/search", baseRefName: "main", ...pr }));
    writeFileSync(join(dir, "select.json"), JSON.stringify({ number: 42, head: HEAD, base: "main", mode: "full", kind: "new", reviewBase: BASE_SHA, mergeBase: BASE_SHA, previousHead: null, ...plan }));
    writeFileSync(join(root, "tmp", "pr-review", "state.json"), JSON.stringify(state));
    return dir;
  }
  const renderPr = (extra) => render(liveRun(), ["--pr-dir", prDir(extra), "--date", "2026-12-10"]);

  it("titles the report with the PR, the date and the head, and puts the PR rows after the verdict", () => {
    const text = renderPr();
    assert.equal(text.split("\n")[0], "# PR #42 review: 2026-12-10, head a119e9f5");
    assert.deepEqual(
      text.split("\n").filter((line) => /^\| \*\*/.test(line)).map((line) => /^\| \*\*(\w+)\*\*/.exec(line)[1]),
      ["Verdict", "PR", "Head", "Base", "Mode", "Findings", "Evidence", "Decisions", "Reviewed", "Checks"]
    );
    assert.equal(row(text, "PR"), "#42 · Add search \\| to the todo list · https://example.test/o/r/pull/42");
    assert.equal(row(text, "Head"), "`a119e9f5` · feat/search");
    assert.equal(row(text, "Base"), "main · reviewed from `01234567`");
    assert.equal(row(text, "Mode"), "full · first review by this tool of this head");
  });

  it("reads `none configured` when the repository's config names no setup, suite or lint command", () => {
    const none = { setup: 0, suite: false, lint: 0 };
    const run = (checks, configured) => {
      const dir = liveRun();
      writeFileSync(join(dir, "out", "checks.json"), JSON.stringify(checks));
      return row(render(dir, ["--pr-dir", prDir({ plan: { checksConfigured: configured } }), "--date", "2026-12-10"]), "Checks");
    };
    assert.equal(run([], none), "none configured");
    assert.match(run([{ name: "CI", state: "PASS", detail: "1 check" }], none), /^setup, suite and lint: none configured · .*CI PASS/);
    assert.equal(run([], { setup: 0, suite: true, lint: 0 }), "none run", "a configured suite that did not run is not 'none configured'");
    assert.equal(run([], undefined), "none run");
  });

  it("says incremental since the last reviewed head, rewritten, and re-review", () => {
    const previousHead = "fedcba9876543210fedcba9876543210fedcba98";
    assert.equal(row(renderPr({ plan: { mode: "delta", kind: "updated", previousHead, reviewBase: previousHead } }), "Mode"), "incremental · since `fedcba98`");
    assert.equal(row(renderPr({ plan: { mode: "rewritten", kind: "rewritten", previousHead } }), "Mode"), "full · head changed since the last review (`fedcba98`), incremental not possible because the branch was rewritten");
    assert.equal(
      row(renderPr({ plan: { mode: "rewritten", kind: "rewritten", previousHead, note: "previous head fedcba98 is not in the repository; treated as rewritten" } }), "Mode"),
      "full · head changed since the last review (`fedcba98`), incremental not possible because that head is no longer in the repository"
    );
    assert.equal(
      row(renderPr({ plan: { kind: "re-review", previousHead: HEAD } }), "Mode"),
      "full · head unchanged since the last review (`a119e9f5`), so there is no increment to review; reviewed again from the merge base"
    );
  });

  it("never prints `full` without its reason, nor `same head as the last review` beside it", () => {
    for (const plan of [{}, { kind: "re-review", previousHead: HEAD }, { mode: "rewritten", kind: "rewritten", previousHead: HEAD }, { mode: "delta", kind: "updated", previousHead: HEAD }]) {
      const mode = row(renderPr({ plan }), "Mode");
      assert.doesNotMatch(mode, /^full$/);
      assert.doesNotMatch(mode, /same head as the last review/);
      assert.match(mode, /^(full|incremental) · /);
    }
  });

  it("names the PR a stacked one sits on, from where it was reviewed, and says to merge after it", () => {
    const text = renderPr({ pr: { baseRefName: "feat/base" }, plan: { base: "feat/base", stackedOn: "41", retargetTo: "develop" } });
    assert.equal(row(text, "Base"), "feat/base · stacked on PR #41, reviewed from `01234567` · merge after #41");
    // Not a new verdict class: the verdict is still one of the four words.
    assert.ok(VERDICT_WORDS.some((word) => verdictRow(text).startsWith(`${word} · `)));
  });

  it("lists each check with its state, and names a log only for a check that did not pass", () => {
    const dir = liveRun();
    writeFileSync(
      join(dir, "out", "checks.json"),
      JSON.stringify([
        { name: "Suite", state: "PASS", detail: "Summary: 214 examples, 0 failures", log: "tmp/42-review/a119e9f5/checks/suite.log" },
        { name: "Lint", state: "FAIL", detail: "2 offenses", log: "tmp/42-review/a119e9f5/checks/lint-01.log" },
        { name: "CI", state: "NOT RUN" },
      ])
    );
    const text = render(dir);
    assert.equal(
      row(text, "Checks"),
      "✅ Suite PASS (Summary: 214 examples, 0 failures) · ❌ Lint FAIL (2 offenses; log tmp/42-review/a119e9f5/checks/lint-01.log) · ⬜ CI NOT RUN"
    );
  });

  it("a failed setup command heads the Checks row: `setup failed: <name>`", () => {
    const text = renderPr({ plan: { setupFailed: [{ name: "bundle install", exit: 7 }], checksConfigured: { setup: 1, suite: true, lint: 0 } } });
    assert.match(row(text, "Checks"), /^❌ setup failed: bundle install \(exit 7\)/);
  });

  it("a command killed at the time limit is its own state, with its log named", () => {
    const dir = liveRun();
    writeFileSync(join(dir, "out", "checks.json"), JSON.stringify([{ name: "Suite", state: "TIMED OUT", detail: "checks timed out after 3600 s", log: "tmp/42-review/a119e9f5/checks/suite.log" }]));
    assert.equal(row(render(dir), "Checks"), "⏱ Suite TIMED OUT (checks timed out after 3600 s; log tmp/42-review/a119e9f5/checks/suite.log)");
  });

  it("prints a log path relative to the repository root, never the absolute one", () => {
    const dir = liveRun();
    const pr = prDir();
    const root = join(pr, "..", "..", "..");
    writeFileSync(
      join(dir, "out", "checks.json"),
      JSON.stringify([
        { name: "Suite", state: "FAIL", detail: `3 failures (see ${join(pr, "checks", "suite.log")})`, log: join(pr, "checks", "suite.log") },
        { name: "Lint", state: "PASS", detail: "clean", log: join(pr, "checks", "lint-01.log") },
      ])
    );
    const checks = row(render(dir, ["--pr-dir", pr, "--date", "2026-12-10"]), "Checks");
    assert.doesNotMatch(checks, new RegExp(root.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
    assert.match(checks, /^❌ Suite FAIL \(3 failures \(see tmp\/42-review\/a119e9f5\/checks\/suite\.log\); log tmp\/42-review\/a119e9f5\/checks\/suite\.log\) · ✅ Lint PASS \(clean\)/);
  });

  describe("CI is read from ci.txt", () => {
    const ci = (text) => {
      const pr = prDir();
      writeFileSync(join(pr, "ci.txt"), text);
      const dir = liveRun();
      writeFileSync(join(dir, "out", "checks.json"), JSON.stringify([{ name: "Suite", state: "PASS", detail: "ok" }, { name: "CI", state: "NOT RUN" }]));
      const text2 = render(dir, ["--pr-dir", pr, "--date", "2026-12-10"]);
      return { checks: row(text2, "Checks"), verdict: verdictRow(text2) };
    };

    it("a PR GitHub has no checks for reads `no checks configured`, which is neither a failure nor pending, and leaves the verdict alone", () => {
      const none = ci("no checks reported on the 'feat/search' branch\nEXIT=1\n");
      assert.match(none.checks, /➖ CI: no checks configured for this PR on GitHub$/);
      assert.doesNotMatch(none.checks, /CI NOT RUN|CI FAIL/);
      const empty = ci("EXIT=0\n");
      assert.match(empty.checks, /➖ CI: no checks configured for this PR on GitHub$/);
      assert.equal(none.verdict, ci("build\tpass\t1m\thttps://example.test/1\nEXIT=0\n").verdict, "the verdict does not depend on CI");
    });

    it("keeps pending and failed distinct: pending is NOT RUN with its count, failed is FAIL with the names", () => {
      assert.match(ci("build\tpass\t1m\nlint\tpending\t0\nEXIT=8\n").checks, /⬜ CI NOT RUN \(1 of 2 checks still pending on GitHub\)$/);
      assert.match(ci("build\tfail\t1m\nlint\tpass\t1m\nEXIT=1\n").checks, /❌ CI FAIL \(1 of 2 checks failed: build\)$/);
      assert.match(ci("build\tpass\t1m\nlint\tpass\t1m\nEXIT=0\n").checks, /✅ CI PASS \(2 checks\)$/);
    });
  });

  it("prints no `Decisions needed` section when the header says none", () => {
    const text = render(liveRun(({ verify, merged }) => { merged.questions = []; }), []);
    assert.equal(row(text, "Decisions"), "none");
    assert.doesNotMatch(text, /## Decisions needed/);
  });

  it("the procedure says where each mode writes, passes the run's totals, and prints the path on its own line", () => {
    const skill = join(scripts, "..");
    const doc = (name) => readFileSync(join(skill, name), "utf8");
    const skillDoc = doc("SKILL.md");
    const output = doc("references/output.md");
    const prMode = doc("references/pr-mode.md");
    assert.match(skillDoc, /--usage '<agents>,<tokens>,<seconds>'/);
    assert.match(skillDoc, /absolute path of `report\.md` on a line of its own/);
    assert.match(skillDoc, /<repo>\/tmp\/<n>-review\/report-<date>-<head8>\.md/);
    assert.match(output, /Branch and range mode: `<runDir>\/report\.md`/);
    assert.match(output, /PR mode: `<root>\/tmp\/<n>-review\/report-<YYYY-MM-DD>-<head8>\.md`/);
    assert.match(output, /\| `blocking` \| `critical` \|/);
    assert.match(prMode, /--pr-dir '<review dir>'/);
    assert.match(prMode, /### Where PR mode writes/);
    assert.match(prMode, /absolute report path on a line of its own/);
  });

  it("a branch report has none of the PR rows or title", () => {
    const text = render(liveRun());
    assert.match(text.split("\n")[0], /^# Review: /);
    for (const label of ["PR", "Head", "Base", "Mode"]) assert.equal(row(text, label), undefined);
  });
});

describe("a report that exists is never overwritten", () => {
  const write = (dir, out) => {
    const result = runMain(reportMain, [dir, "--subject", "s", "--out", out]);
    assert.equal(result.status, 0, result.stderr);
    return result.stdout.trim();
  };

  it("--out that is taken gets -2, then -3, and the earlier reports and sidecars stay as they were", () => {
    const dir = liveRun();
    const target = join(dir, "reports", "report-2026-03-04-a119e9f5.md");
    assert.equal(write(dir, target), target);
    const before = [readFileSync(target, "utf8"), readFileSync(target.replace(/\.md$/, ".ids.json"), "utf8")];
    assert.equal(write(dir, target), target.replace(/\.md$/, "-2.md"));
    assert.equal(write(dir, target), target.replace(/\.md$/, "-3.md"));
    assert.deepEqual([readFileSync(target, "utf8"), readFileSync(target.replace(/\.md$/, ".ids.json"), "utf8")], before);
    assert.ok(readFileSync(target.replace(/\.md$/, "-2.ids.json"), "utf8").includes("F-01"), "each report has its own sidecar");
  });

  it("a name whose sidecar exists is taken too, and an earlier report is never moved", () => {
    const dir = liveRun();
    const target = join(dir, "r.md");
    mkdirSync(dirname(target), { recursive: true });
    writeFileSync(target.replace(/\.md$/, ".ids.json"), "{}");
    assert.equal(write(dir, target), join(dir, "r-2.md"));
    assert.equal(readFileSync(target.replace(/\.md$/, ".ids.json"), "utf8"), "{}");
  });

  it("the default <runDir>/report.md is rewritten when the same run is rendered again", () => {
    const dir = liveRun();
    render(dir);
    render(dir);
    assert.ok(readFileSync(join(dir, "report.md"), "utf8").startsWith("# Review"));
  });
});
