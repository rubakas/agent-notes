// finish.mjs: everything after the engine as one command, on a real captured run directory and the live-run fixture.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, describe, it } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const SKILL = join(here, "..", "..", "..", "agent_notes", "data", "skills", "review");
const FINISH = join(SKILL, "scripts", "finish.mjs");
const CAPTURE = join(SKILL, "scripts", "capture.mjs");
const FIXTURE = join(here, "fixtures", "live-run");
const { engineResult } = await import(pathToFileURL(FINISH).href);

const roots = [];
after(() => {
  for (const root of roots) rmSync(root, { recursive: true, force: true });
});
const ENV = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1", GIT_TERMINAL_PROMPT: "0" };
const git = (cwd, ...args) => {
  const r = spawnSync("git", args, { cwd, encoding: "utf8", env: ENV });
  assert.equal(r.status, 0, r.stderr);
  return r.stdout.trim();
};
/** Files that are not part of the reviewed repository (a result file inside it would count as a change). */
const scratch = realpathSync(mkdtempSync(join(tmpdir(), "review-finish-scratch-")));
after(() => rmSync(scratch, { recursive: true, force: true }));
const fixture = (name) => JSON.parse(readFileSync(join(FIXTURE, name), "utf8"));

let repoTemplate;

/** A repository holding the files the fixture's findings cite, on a feature branch: built once, then copied. */
function citedRepo() {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "review-finish-")));
  roots.push(root);
  git(root, "init", "-q", "-b", "main");
  for (const [k, v] of [["user.name", "T"], ["user.email", "t@example.invalid"], ["commit.gpgsign", "false"]]) git(root, "config", k, v);
  writeFileSync(join(root, "README.md"), "base\n");
  git(root, "add", "-A");
  git(root, "commit", "-q", "-m", "base");
  git(root, "checkout", "-q", "-b", "feature");
  const verify = fixture("verify.json");
  const cited = verify.codeReviewFindings.flatMap((entry) => [entry.file, ...entry.sites.map((site) => site.file)]);
  for (const file of new Set(cited)) {
    mkdirSync(dirname(join(root, file)), { recursive: true });
    writeFileSync(join(root, file), "pass\n");
  }
  git(root, "add", "-A");
  git(root, "commit", "-q", "-m", "add search");
  return root;
}

/** The repository copied, then captured: the capture itself runs for every caller. */
function capturedRun() {
  repoTemplate ??= citedRepo();
  const root = realpathSync(mkdtempSync(join(tmpdir(), "review-finish-")));
  roots.push(root);
  cpSync(repoTemplate, root, { recursive: true, preserveTimestamps: true });
  const r = spawnSync(process.execPath, [CAPTURE, "--base", "main"], { cwd: root, encoding: "utf8", env: ENV });
  assert.equal(r.status, 0, r.stdout + r.stderr);
  const meta = JSON.parse(r.stdout);
  return { root, runDir: meta.runDir };
}

/** What the engine returns for the fixture. */
const engineOutput = (mutate) => {
  const value = { verify: fixture("verify.json"), coverage: fixture("coverage.json"), report: fixture("report.json") };
  if (mutate) mutate(value);
  return value;
};

function runFinish(run, value, args = [], shape = (v) => v) {
  const file = join(scratch, `result-${Math.random().toString(36).slice(2)}.json`);
  const body = typeof shape === "function" ? shape(value) : value;
  writeFileSync(file, typeof body === "string" ? body : JSON.stringify(body));
  const r = spawnSync(process.execPath, [FINISH, run.runDir, "--result", file, ...args], { cwd: run.root, encoding: "utf8", env: ENV });
  const lines = r.stdout.split("\n").filter(Boolean);
  assert.equal(lines.length, 1, `one line of JSON: ${r.stdout}${r.stderr}`);
  return { ...r, json: JSON.parse(lines[0]) };
}

const out = (run, name) => join(run.runDir, "out", name);

describe("the result's shapes", () => {
  const value = { verify: { a: 1 }, coverage: { b: 2 } };
  it("accepts the bare engine result, the task-output wrapper, and either as a JSON string", () => {
    const bare = JSON.stringify(value);
    assert.deepEqual(engineResult(bare), value);
    assert.deepEqual(engineResult(JSON.stringify({ summary: "done", result: value, usage: {} })), value);
    assert.deepEqual(engineResult(JSON.stringify({ summary: "done", result: bare })), value);
    assert.deepEqual(engineResult(JSON.stringify(bare)), value);
    assert.deepEqual(engineResult(JSON.stringify(JSON.stringify({ result: value }))), value);
  });
  it("refuses what is not an object", () => {
    assert.throws(() => engineResult("[1]"), /not an object/);
    assert.throws(() => engineResult("not json"));
  });
});

describe("finish.mjs on the live-run fixture", () => {
  it("writes the four files verbatim, runs every check, renders, and prints one JSON line", () => {
    const run = capturedRun();
    const value = engineOutput();
    const r = runFinish(run, value);
    assert.equal(r.status, 0, r.stdout + r.stderr);
    assert.deepEqual(JSON.parse(readFileSync(out(run, "verify.json"), "utf8")), value.verify);
    assert.deepEqual(JSON.parse(readFileSync(out(run, "coverage.json"), "utf8")), value.coverage);
    assert.deepEqual(JSON.parse(readFileSync(out(run, "report.json"), "utf8")), value.report);
    assert.equal(existsSync(out(run, "delivery.json")), false, "no delivery in this result");
    const j = r.json;
    assert.equal(j.ok, true, JSON.stringify(j));
    assert.equal(j.verdict, "DO NOT MERGE · 2 new critical findings must be fixed first");
    assert.equal(readFileSync(out(run, "verdict.txt"), "utf8").trim(), j.verdict);
    assert.equal(j.verdictEstablished, true);
    assert.deepEqual(j.checks, { findings: "ok", delivery: "none", report: "ok", tree: "ok" });
    assert.deepEqual(j.changed, []);
    assert.equal(j.reportPath, join(run.runDir, "report.md"));
    assert.equal(j.reportSource, "report.json");
    assert.deepEqual(j.errors, []);
    assert.match(readFileSync(j.reportPath, "utf8"), /^# Review: feature/);
  });

  it("takes the task-output wrapper and a result given as a JSON string", () => {
    for (const shape of [(v) => ({ summary: "ok", result: v }), (v) => JSON.stringify({ summary: "ok", result: JSON.stringify(v) }), (v) => JSON.stringify(JSON.stringify(v))]) {
      const run = capturedRun();
      const r = runFinish(run, engineOutput(), [], shape);
      assert.equal(r.status, 0, r.stdout + r.stderr);
      assert.equal(r.json.ok, true);
    }
  });

  it("writes delivery.json and checks it when the result has one; a broken delivery fails the run", () => {
    const run = capturedRun();
    const delivery = { specSourcesProvided: false, entries: [{ nonsense: true }] };
    const r = runFinish(run, engineOutput((v) => { v.delivery = delivery; }));
    assert.equal(r.status, 1);
    assert.equal(r.json.ok, false);
    assert.equal(r.json.checks.delivery, "fail");
    assert.ok(r.json.errors.some((e) => e.startsWith("delivery: ")), JSON.stringify(r.json.errors));
    assert.deepEqual(JSON.parse(readFileSync(out(run, "delivery.json"), "utf8")), delivery);
  });

  it("a broken report.json: the report is drawn from the verifier entries, says so in a note, and the verdict stands", () => {
    const run = capturedRun();
    const r = runFinish(run, engineOutput((v) => { v.report.dropped.raised = 99; v.report.findings[0].title = "one two three four five six seven eight nine ten eleven"; }));
    assert.equal(r.json.checks.report, "rejected");
    assert.equal(r.json.reportSource, "verifier entries");
    assert.equal(r.json.verdictEstablished, true, JSON.stringify(r.json));
    assert.equal(r.status, 0, r.stdout);
    assert.ok(r.json.warnings.some((w) => /broke its rules/.test(w)));
    assert.equal(existsSync(out(run, "report.json")), false);
    assert.equal(existsSync(out(run, "report.rejected.json")), true, "kept for inspection");
    const text = readFileSync(r.json.reportPath, "utf8");
    assert.match(text, /\*\*Note:\*\* the merged writeup broke its rules \(.*\), so findings are listed as the verifier raised them/);
    assert.match(text, /Report data FAIL/);
    assert.doesNotMatch(r.json.verdict, /^READINESS NOT ESTABLISHED/);
  });

  it("a result with no report object renders from the entries; one with no verify object is READINESS NOT ESTABLISHED", () => {
    const missing = runFinish(capturedRun(), engineOutput((v) => { delete v.report; }));
    assert.equal(missing.json.checks.report, "missing");
    assert.equal(missing.json.ok, true);
    const none = runFinish(capturedRun(), engineOutput((v) => { delete v.verify; }));
    assert.equal(none.status, 1);
    assert.equal(none.json.ok, false);
    assert.equal(none.json.verdictEstablished, false);
    assert.match(none.json.verdict, /^READINESS NOT ESTABLISHED · /);
    assert.equal(none.json.reportPath, null);
  });

  it("a verify object that breaks its schema is not established, and the findings check says why", () => {
    const run = capturedRun();
    const r = runFinish(run, engineOutput((v) => { v.verify.codeReviewFindings[0].severity = "enormous"; }));
    assert.equal(r.status, 1);
    assert.equal(r.json.checks.findings, "fail");
    assert.match(r.json.verdict, /^READINESS NOT ESTABLISHED · /);
    assert.ok(r.json.errors.some((e) => e.startsWith("findings: ")));
  });

  it("a tree that changed during the review is reported, and the run is not ok", () => {
    const run = capturedRun();
    writeFileSync(join(run.root, "stray.txt"), "left behind");
    const r = runFinish(run, engineOutput());
    assert.equal(r.json.checks.tree, "fail");
    assert.deepEqual(r.json.changed, ["stray.txt"]);
    assert.equal(r.json.ok, false);
    assert.equal(r.status, 1);
  });

  it("--stage tree records the comparison before the suite runs: a file the suite writes afterwards is not a change the review made", () => {
    const run = capturedRun();
    const staged = spawnSync(process.execPath, [FINISH, run.runDir, "--stage", "tree"], { cwd: run.root, encoding: "utf8", env: ENV });
    assert.equal(staged.status, 0, staged.stdout + staged.stderr);
    assert.deepEqual(JSON.parse(staged.stdout), { ok: true, stage: "tree", changed: [], errors: [] });
    assert.deepEqual(JSON.parse(readFileSync(out(run, "tree.json"), "utf8")), { changed: [] });
    // The stub suite writes an untracked file into the repository.
    writeFileSync(join(run.root, "suite-artifact.log"), "written by the suite");
    const r = runFinish(run, engineOutput());
    assert.equal(r.status, 0, r.stdout + r.stderr);
    assert.equal(r.json.checks.tree, "ok");
    assert.deepEqual(r.json.changed, []);
    assert.match(readFileSync(r.json.reportPath, "utf8"), /Working tree PASS \(unchanged\)/);
    // Without the staged comparison the same file is a change (the old behaviour, kept for branch mode).
    const plain = capturedRun();
    writeFileSync(join(plain.root, "suite-artifact.log"), "written by the suite");
    assert.equal(runFinish(plain, engineOutput()).json.checks.tree, "fail");
  });

  it("--stage tree on a tree the review did change says so: not ok, exit 1, and the finish that follows fails the tree check", () => {
    const run = capturedRun();
    writeFileSync(join(run.root, "stray.txt"), "left behind");
    const staged = spawnSync(process.execPath, [FINISH, run.runDir, "--stage", "tree"], { cwd: run.root, encoding: "utf8", env: ENV });
    assert.equal(staged.status, 1);
    assert.deepEqual(JSON.parse(staged.stdout).changed, ["stray.txt"]);
    const r = runFinish(run, engineOutput());
    assert.equal(r.json.checks.tree, "fail");
    assert.equal(spawnSync(process.execPath, [FINISH, run.runDir, "--stage", "other"], { encoding: "utf8" }).status, 2);
  });

  it("--checks and --follow-up become the report's Checks row and follow-up section; --no-render writes no report", () => {
    const run = capturedRun();
    const checks = join(scratch, "my-checks.json");
    const followUp = join(scratch, "my-follow-up.json");
    writeFileSync(checks, JSON.stringify([{ name: "Suite", state: "PASS", detail: "12 passed", log: "tmp/suite.log" }]));
    writeFileSync(followUp, JSON.stringify(["run `make smoke`"]));
    const r = runFinish(run, engineOutput(), ["--checks", checks, "--follow-up", followUp]);
    assert.equal(r.status, 0, r.stdout);
    const text = readFileSync(r.json.reportPath, "utf8");
    assert.match(text, /Findings schema PASS .*Suite PASS \(12 passed\)/);
    assert.match(text, /Working tree PASS/);
    assert.match(text, /run `make smoke`/);
    const bare = runFinish(capturedRun(), engineOutput(), ["--no-render"]);
    assert.equal(bare.status, 0);
    assert.equal(bare.json.reportPath, null);
  });

  it("is idempotent per run directory: a re-run rewrites the report it wrote, and records its path", () => {
    const run = capturedRun();
    const target = join(scratch, "reports", "r.md");
    const first = runFinish(run, engineOutput(), ["--out", target]);
    assert.equal(first.json.reportPath, target);
    assert.equal(readFileSync(out(run, "report-path.txt"), "utf8"), `${target}\n`);
    const second = runFinish(run, engineOutput(), ["--out", target]);
    assert.equal(second.json.reportPath, target, "the same file, not r-2.md");
    assert.equal(existsSync(join(scratch, "reports", "r-2.md")), false);
    // Even when the second run names a different --out: the run's own report is the one rewritten.
    const third = runFinish(run, engineOutput(), ["--out", join(scratch, "reports", "other.md")]);
    assert.equal(third.json.reportPath, target);
  });

  it("a report that exists is never overwritten by a different run: the next one is -2", () => {
    const target = join(scratch, "reports", "shared.md");
    const one = runFinish(capturedRun(), engineOutput(), ["--out", target]);
    const two = runFinish(capturedRun(), engineOutput(), ["--out", target]);
    assert.equal(one.json.reportPath, target);
    assert.equal(two.json.reportPath, join(scratch, "reports", "shared-2.md"));
  });

  it("takes no free text: the branch run's title comes from the run's own data", () => {
    const run = capturedRun();
    const r = runFinish(run, engineOutput());
    assert.equal(r.status, 0, r.stdout + r.stderr);
    assert.match(readFileSync(r.json.reportPath, "utf8"), /^# Review: feature\n/);
    const bad = spawnSync(process.execPath, [FINISH, run.runDir, "--result", "x", "--subject", "it's"], { encoding: "utf8" });
    assert.equal(bad.status, 2, "--subject is not an option of finish.mjs");
  });

  it("one count everywhere: 2 pre-existing majors and 0 new read the same in the verdict sentence, the report row, the JSON and the table", async () => {
    const { tableOf, readSummary } = await import(pathToFileURL(join(SKILL, "scripts", "summary.mjs")).href);
    const run = capturedRun();
    const older = (value) => {
      const entries = value.verify.codeReviewFindings;
      for (const [i, entry] of entries.entries()) {
        entry.scope = "pre-existing";
        entry.severity = i === 1 ? "minor" : "major";
      }
      for (const merged of value.report.findings) {
        merged.scope = "pre-existing";
        merged.severity = merged.sources.includes(1) ? "minor" : "major";
      }
    };
    const r = runFinish(run, engineOutput(older));
    assert.equal(r.status, 0, r.stdout + r.stderr);
    const j = r.json;
    // The expectation is written out, not read back from any of the four.
    const expected = { new: { critical: 0, major: 0, minor: 0, nit: 0 }, preExisting: { critical: 0, major: 2, minor: 1, nit: 0 }, needsValidation: 0 };
    assert.deepEqual(j.counts, expected);
    assert.match(j.verdict, /^MERGE · no new critical or major finding.*; 2 pre-existing critical or major findings not introduced by this change/);
    const report = readFileSync(j.reportPath, "utf8");
    assert.match(report, /\| \*\*Findings\*\* \| new: 🔴 0 critical · 🟠 0 major · 🟡 0 minor · ⚪ 0 nit · pre-existing: 🟠 2 major · 🟡 1 minor \|/u);
    const summary = readSummary(j.reportPath);
    assert.deepEqual(summary.counts, expected);
    assert.equal(summary.verdict, j.verdict);
    const row = tableOf([{ label: "#7", verdict: j.verdict, summary }]).split("\n")[2];
    assert.ok(row.endsWith("| 0 | 0 | 0 | 0 | 2 major, 1 minor | 0 |"), row);
    // The same groups for a single review: the verdict line, what is already in the code, and the report path.
    const alone = spawnSync(process.execPath, [join(SKILL, "scripts", "summary.mjs"), j.reportPath], { encoding: "utf8" });
    assert.equal(alone.status, 0, alone.stderr);
    assert.ok(alone.stdout.startsWith(`${j.verdict}\n`), alone.stdout);
    assert.match(alone.stdout, /\*\*Already in the code\*\*\n- F-0\d: .* \(`.*:[\d-]+`\)\n- F-0\d: /);
    assert.doesNotMatch(alone.stdout, /Fix before merging/);
    assert.ok(alone.stdout.trimEnd().endsWith(`**Reports**\n- ${j.reportPath}`), alone.stdout);
  });

  it("anything that throws still prints one JSON line {ok:false, reason} and exits 2", () => {
    const run = capturedRun();
    writeFileSync(join(run.runDir, "meta.json"), "{ not json");
    const file = join(scratch, "result-throws.json");
    writeFileSync(file, JSON.stringify(engineOutput()));
    for (const args of [["--result", file], ["--stage", "tree"]]) {
      const r = spawnSync(process.execPath, [FINISH, run.runDir, ...args], { cwd: run.root, encoding: "utf8", env: ENV });
      assert.equal(r.status, 2, r.stdout + r.stderr);
      const lines = r.stdout.split("\n").filter(Boolean);
      assert.equal(lines.length, 1, r.stdout);
      const json = JSON.parse(lines[0]);
      assert.equal(json.ok, false);
      assert.equal(typeof json.reason === "string" || Array.isArray(json.errors), true);
      assert.doesNotMatch(r.stderr, /at .*finish\.mjs/, "no stack trace");
    }
  });

  it("usage errors and an unreadable result exit 2 without touching the run", () => {
    const run = capturedRun();
    assert.equal(spawnSync(process.execPath, [FINISH], { encoding: "utf8" }).status, 2);
    assert.equal(spawnSync(process.execPath, [FINISH, run.runDir], { encoding: "utf8" }).status, 2);
    const r = spawnSync(process.execPath, [FINISH, run.runDir, "--result", join(scratch, "missing.json")], { encoding: "utf8" });
    assert.equal(r.status, 2);
    assert.equal(JSON.parse(r.stdout).ok, false);
    assert.equal(existsSync(out(run, "verify.json")), false);
  });
});
