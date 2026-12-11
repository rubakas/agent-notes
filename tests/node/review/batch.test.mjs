// batch.mjs: several PRs in one command. gh is a stub on PATH that answers `pr view` from files; the fixtures are invented.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BATCH = path.join(HERE, "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts", "pr", "batch.mjs");
const { waves, MAX_PARALLEL } = await import(pathToFileURL(BATCH).href);

const GH = `#!/bin/sh
printf '%s\\n' "$*" >> "$STUB_DIR/calls"
[ "$1 $2" = "pr view" ] && [ -f "$STUB_DIR/pr-$3.json" ] && exec cat "$STUB_DIR/pr-$3.json"
echo "gh stub: unexpected: $*" >&2
exit 1
`;

function makeEnv(t) {
  const base = realpathSync(mkdtempSync(path.join(tmpdir(), "pr-batch-test-")));
  t.after(() => rmSync(base, { recursive: true, force: true }));
  const bin = path.join(base, "bin");
  const stub = path.join(base, "stub");
  const root = path.join(base, "root");
  for (const dir of [bin, stub, root, path.join(root, "tmp", "pr-review")]) mkdirSync(dir, { recursive: true });
  writeFileSync(path.join(bin, "gh"), GH);
  chmodSync(path.join(bin, "gh"), 0o755);
  const env = {
    root,
    stub,
    pr(number, headRef, baseRef = "develop", extra = {}) {
      const sha = String(number).padStart(40, "a");
      writeFileSync(
        path.join(stub, `pr-${number}.json`),
        JSON.stringify({ number, headRefOid: sha, baseRefName: baseRef, headRefName: headRef, isDraft: false, isCrossRepository: false, title: `Change ${number}`, author: { login: "alice" }, updatedAt: "2026-03-04T10:00:00Z", ...extra })
      );
    },
    state(prs) {
      writeFileSync(path.join(root, "tmp", "pr-review", "state.json"), JSON.stringify({ version: 1, prs }));
    },
    run(args) {
      const r = spawnSync(process.execPath, [BATCH, ...args, "--repo-root", root], { encoding: "utf8", env: { ...process.env, PATH: `${bin}:${process.env.PATH}`, STUB_DIR: stub } });
      return { ...r, json: r.stdout.trim().startsWith("{") ? JSON.parse(r.stdout) : null };
    },
  };
  return env;
}

test("waves hold at most two PRs, and a stacked PR comes after the PR it is stacked on", () => {
  assert.equal(MAX_PARALLEL, 2);
  assert.deepEqual(waves(["1", "2", "3", "4", "5"], {}), [["1", "2"], ["3", "4"], ["5"]]);
  assert.deepEqual(waves(["2", "1"], { 2: "1" }), [["1"], ["2"]]);
  assert.deepEqual(waves(["1", "2", "3"], { 2: "1", 3: "2" }), [["1"], ["2"], ["3"]]);
  assert.deepEqual(waves(["3", "1", "2"], { 3: "1" }), [["1", "2"], ["3"]]);
});

test("plan: `1639 1638` where 1639's base branch is 1638's head branch reviews 1638 first", (t) => {
  const env = makeEnv(t);
  env.pr(1638, "feature/base-work");
  env.pr(1639, "feature/on-top", "feature/base-work");
  const r = env.run(["plan", "1639", "1638"]);
  assert.equal(r.status, 0, r.stderr + r.stdout);
  assert.deepEqual(r.json.order, ["1638", "1639"]);
  assert.deepEqual(r.json.waves, [["1638"], ["1639"]]);
  assert.deepEqual(r.json.stacked, { 1639: "1638" });
  assert.match(r.json.startedAt, /^\d{4}-\d\d-\d\dT/);
  assert.equal(r.stdout.trim().split("\n").length, 1, "one line of JSON");
});

test("plan: independent PRs run two at a time, repeats are dropped, and only GET calls are made", (t) => {
  const env = makeEnv(t);
  for (const n of [11, 12, 13]) env.pr(n, `feature/${n}`);
  const r = env.run(["plan", "11", "12", "13", "11"]);
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(r.json.waves, [["11", "12"], ["13"]]);
  assert.deepEqual(r.json.stacked, {});
  assert.match(r.json.notes.join(" "), /repeated numbers were dropped/);
  const calls = readCalls(env);
  assert.equal(calls.length, 3, "one gh pr view per distinct PR");
  for (const call of calls) assert.match(call, /^pr view \d+ --json /);
});

const readCalls = (env) => spawnSync("cat", [path.join(env.stub, "calls")], { encoding: "utf8" }).stdout.split("\n").filter(Boolean);

test("plan: stacked means an open PR of this repository, never a fork's or a merged PR's branch with the same name, nor the default branch", (t) => {
  const env = makeEnv(t);
  env.pr(11, "feature/x", "develop", { isCrossRepository: true });
  env.pr(12, "feature/on-x", "feature/x");
  env.pr(13, "feature/y", "develop", { state: "MERGED" });
  env.pr(14, "feature/on-y", "feature/y");
  env.pr(15, "main", "develop");
  env.pr(16, "feature/on-main", "main");
  env.pr(17, "feature/z", "develop");
  env.pr(18, "feature/on-z", "feature/z");
  const r = env.run(["plan", "12", "11", "14", "13", "16", "15", "18", "17"]);
  assert.equal(r.status, 0, r.stderr + r.stdout);
  assert.deepEqual(r.json.stacked, { 18: "17" }, "only the open same-repository PR counts");
  const order = r.json.waves.flat();
  assert.ok(order.indexOf("17") < order.indexOf("18"));
});

test("plan: PRs that are each other's base are refused, and bad numbers never reach gh", (t) => {
  const env = makeEnv(t);
  env.pr(1, "a", "b");
  env.pr(2, "b", "a");
  const cycle = env.run(["plan", "1", "2"]);
  assert.equal(cycle.status, 1);
  assert.match(cycle.json.reason, /each other's base/);
  for (const bad of [["plan"], ["plan", "x"], ["plan", "0"], ["plan", "1;ls"]]) {
    const r = env.run(bad);
    assert.equal(r.status, 1, bad.join(" "));
    assert.equal(r.json.ok, false);
  }
});

test("plan: a PR gh cannot read stops the whole plan with exit 2", (t) => {
  const env = makeEnv(t);
  const r = env.run(["plan", "99"]);
  assert.equal(r.status, 2);
  assert.equal(r.json.ok, false);
});

test("summary: one row per PR in the table, with the verdict line and the report path of this run only", (t) => {
  const env = makeEnv(t);
  const since = "2026-03-04T12:00:00.000Z";
  env.state({
    1: { status: "reviewed", reviewedAt: "2026-03-04T12:05:00.000Z", verdict: "MERGE · no findings | clean", report: "/r/tmp/1-review/report-2026-03-04-aaaaaaaa.md" },
    2: { status: "reviewed", reviewedAt: "2026-03-03T09:00:00.000Z", verdict: "DO NOT MERGE · an old one", report: "/r/tmp/2-review/old.md" },
    3: { status: "failed", error: "worktree has local changes" },
    4: { status: "in-progress" },
  });
  const r = env.run(["summary", "1", "2", "3", "4", "5", "--since", since]);
  assert.equal(r.status, 0, r.stderr + r.stdout);
  assert.deepEqual(r.json.rows[0], { pr: "1", verdict: "MERGE · no findings | clean", report: "/r/tmp/1-review/report-2026-03-04-aaaaaaaa.md", counts: null });
  assert.equal(r.json.rows[1].verdict, "not reviewed in this run", "an earlier review's verdict is not this run's");
  assert.equal(r.json.rows[2].verdict, "failed: worktree has local changes");
  assert.equal(r.json.rows[3].verdict, "still in progress");
  assert.equal(r.json.rows[4].verdict, "not reviewed in this run");
  const lines = r.json.table.split("\n");
  assert.equal(lines[0], "| PR | Verdict | Critical | Major | Minor | Nit | Pre-existing | Needs validation |");
  assert.equal(lines.length, 2 + 5);
  // A report with no summary beside it (rendered before summaries existed) shows dashes, not zeros.
  assert.equal(lines[2], "| #1 | MERGE · no findings \\| clean | – | – | – | – | – | – |");
  assert.match(r.json.text, /Severity columns count findings this change introduced/);
});

const counts = (n, older = {}, needsValidation = 0) => ({
  new: { critical: 0, major: 0, minor: 0, nit: 0, ...n },
  preExisting: { critical: 0, major: 0, minor: 0, nit: 0, ...older },
  needsValidation,
});

/** A four-PR run: invented titles and paths. Writes a state.json and the summary beside each report. */
function fourPrRun(env) {
  const since = "2026-03-04T12:00:00.000Z";
  const reviewedAt = "2026-03-04T12:05:00.000Z";
  const finding = (id, sev, origin, title, file, line) => ({ id, sev, origin, title, file, line, level: "traced" });
  const summaries = {
    21: { word: "MERGE", verdict: "MERGE · no new critical or major finding, and no question blocks the merge", counts: counts({ minor: 1 }), findings: [finding("F-01", "minor", "new", "Label differs from the spec", "src/label.js", 4)], questions: [], followUp: [], ci: { state: "PASS", detail: "3 checks" }, pr: { number: 21, stackedOn: null, retargetTo: null } },
    22: {
      word: "MERGE",
      verdict: "MERGE · no new critical or major finding, and no question blocks the merge; 2 pre-existing critical or major findings not introduced by this change",
      counts: counts({}, { major: 2 }),
      findings: [finding("F-01", "major", "pre-existing", "Cache is never invalidated", "src/cache.js", 30), finding("F-02", "major", "pre-existing", "Retry loop has no limit", "src/retry.js", 12)],
      questions: [],
      followUp: [],
      ci: { state: "NONE", detail: "no checks configured for this PR on GitHub" },
      pr: { number: 22, stackedOn: null, retargetTo: null },
    },
    23: {
      word: "FIX THEN MERGE",
      verdict: "FIX THEN MERGE · 1 new major finding to settle first",
      counts: counts({ major: 1 }),
      findings: [finding("F-01", "major", "new", "Total ignores the discount", "src/total.js", 8)],
      questions: [],
      followUp: ["Run the migration before deploying"],
      ci: { state: "FAIL", detail: "1 of 3 checks failed: lint" },
      pr: { number: 23, stackedOn: 21, retargetTo: "develop" },
    },
    24: {
      word: "MERGE",
      verdict: "MERGE · no new critical or major finding, and no question blocks the merge",
      counts: counts({}, {}, 0),
      findings: [],
      questions: [{ id: "Q1", question: "Should an archived list keep its tasks?", default: "A. Dropping is not reversible", blocks: "nothing", blocksMerge: false }],
      followUp: [],
      ci: { state: "PASS", detail: "2 checks" },
      pr: { number: 24, stackedOn: null, retargetTo: null },
    },
  };
  const prs = {};
  for (const [n, s] of Object.entries(summaries)) {
    const dir = path.join(env.root, "tmp", `${n}-review`);
    mkdirSync(dir, { recursive: true });
    const report = path.join(dir, `report-2026-03-04-${n}aaaaaa.md`);
    writeFileSync(report.replace(/\.md$/, ".summary.json"), JSON.stringify({ version: 1, evidence: { run: 0, traced: s.findings.length, needsValidation: 0 }, ...s }));
    prs[n] = { status: "reviewed", reviewedAt, verdict: s.verdict, report };
  }
  env.state(prs);
  return since;
}

test("summary: the table counts new findings only, pre-existing ones have their own column", (t) => {
  const env = makeEnv(t);
  const since = fourPrRun(env);
  const r = env.run(["summary", "21", "22", "23", "24", "--since", since]);
  assert.equal(r.status, 0, r.stderr + r.stdout);
  const lines = r.json.table.split("\n");
  const cells = (line) => line.split(" | ").slice(2).map((c) => c.replace(/ \|$/, ""));
  assert.deepEqual(cells(lines[2]), ["0", "0", "1", "0", "none", "0"]);
  // PR 22 shows no major in the severity columns: its verdict says MERGE because its two majors were already there.
  assert.deepEqual(cells(lines[3]), ["0", "0", "0", "0", "2 major", "0"]);
  assert.deepEqual(cells(lines[4]), ["0", "1", "0", "0", "none", "0"]);
  assert.ok(r.json.text.split("\n").indexOf("Severity columns count findings this change introduced; pre-existing ones are in their own column.") > lines.length - 1);
});

test("summary: the groups, built from the summaries only, and empty groups are left out", (t) => {
  const env = makeEnv(t);
  const since = fourPrRun(env);
  const r = env.run(["summary", "21", "22", "23", "24", "--since", since]);
  const text = r.json.text;
  assert.match(text, /^The findings come from reading the code; none was reproduced by running it\.$/m);
  const group = (title) => {
    const at = text.indexOf(`**${title}**`);
    assert.ok(at >= 0, `${title} is missing`);
    const end = text.indexOf("\n**", at + 3);
    return text.slice(at, end === -1 ? undefined : end);
  };
  // Only the PR that is not MERGE is listed to fix, with the id, the title and the place.
  assert.equal(group("Fix before merging"), "**Fix before merging**\n- #23\n  - F-01: Total ignores the discount (`src/total.js:8`)\n");
  assert.equal(group("Already in the code"), "**Already in the code**\n- #22\n  - F-01: Cache is never invalidated (`src/cache.js:30`)\n  - F-02: Retry loop has no limit (`src/retry.js:12`)\n");
  const before = group("Before you merge or deploy");
  assert.match(before, /- #22\n {2}- CI: no checks configured for this PR on GitHub\n/);
  assert.match(before, /- #23\n {2}- merge after #21; retarget onto develop afterwards\n {2}- CI FAIL: 1 of 3 checks failed: lint\n {2}- Follow-up: Run the migration before deploying\n/);
  assert.ok(!/- #21\n {2}- CI/.test(before), "a passing CI is not listed");
  assert.equal(group("Questions for you"), "**Questions for you**\n- #24\n  - Q1: Should an archived list keep its tasks? Default: A. Dropping is not reversible. Blocks: nothing.\nNone of these blocks a merge.\n");
  const reports = group("Reports");
  for (const n of [21, 22, 23, 24]) assert.ok(reports.includes(`- #${n}: ${path.join(env.root, "tmp", `${n}-review`, `report-2026-03-04-${n}aaaaaa.md`)}`), reports);
  // Nothing was left from groups without content.
  const only = makeEnv(t);
  const quiet = only.root;
  mkdirSync(path.join(quiet, "tmp", "31-review"), { recursive: true });
  const report = path.join(quiet, "tmp", "31-review", "report-2026-03-04-31aaaaaa.md");
  writeFileSync(report.replace(/\.md$/, ".summary.json"), JSON.stringify({ version: 1, word: "MERGE", verdict: "MERGE · clean", counts: counts({}), evidence: { run: 0, traced: 0, needsValidation: 0 }, findings: [], questions: [], followUp: [], ci: { state: "PASS", detail: "1 check" }, pr: { number: 31, stackedOn: null, retargetTo: null } }));
  only.state({ 31: { status: "reviewed", reviewedAt: "2026-03-04T12:05:00.000Z", verdict: "MERGE · clean", report } });
  const clean = only.run(["summary", "31", "--since", "2026-03-04T12:00:00.000Z"]).json.text;
  for (const title of ["Fix before merging", "Already in the code", "Before you merge or deploy", "Questions for you"]) assert.doesNotMatch(clean, new RegExp(title));
  assert.match(clean, /\*\*Reports\*\*\n- \/.*report-2026-03-04-31aaaaaa\.md/);
});

test("summary: a reproduced finding changes the evidence line, and a blocking question is named", (t) => {
  const env = makeEnv(t);
  const dir = path.join(env.root, "tmp", "41-review");
  mkdirSync(dir, { recursive: true });
  const report = path.join(dir, "report-2026-03-04-41aaaaaa.md");
  writeFileSync(
    report.replace(/\.md$/, ".summary.json"),
    JSON.stringify({
      version: 1,
      word: "FIX THEN MERGE",
      verdict: "FIX THEN MERGE · 1 blocking question to settle first",
      counts: counts({ minor: 1 }),
      evidence: { run: 1, traced: 0, needsValidation: 0 },
      findings: [{ id: "F-01", sev: "minor", origin: "new", title: "Off by one", file: "src/a.js", line: 3, level: "run" }],
      questions: [{ id: "Q1", question: "Keep or drop?", default: "A. Keep", blocks: "merge", blocksMerge: true }],
      followUp: [],
      ci: null,
      pr: { number: 41, stackedOn: null, retargetTo: null },
    })
  );
  env.state({ 41: { status: "reviewed", reviewedAt: "2026-03-04T12:05:00.000Z", verdict: "FIX THEN MERGE · 1 blocking question to settle first", report } });
  const text = env.run(["summary", "41", "--since", "2026-03-04T12:00:00.000Z"]).json.text;
  assert.match(text, /^1 of 1 findings reproduced by running; the rest come from reading the code\.$/m);
  assert.match(text, /\*\*Fix before merging\*\*\n- FIX THEN MERGE · 1 blocking question to settle first\n/, "no new critical or major: the verdict line says why");
  assert.match(text, /Q1: Keep or drop\? Default: A\. Keep\. Blocks: merge\.\nQ1 blocks the merge\./);
});

test("summary needs --since, and --help prints the usage", (t) => {
  const env = makeEnv(t);
  env.state({});
  assert.equal(env.run(["summary", "1"]).status, 1);
  assert.equal(env.run(["summary", "1", "--since", "yesterday"]).status, 1);
  const help = spawnSync(process.execPath, [BATCH, "--help"], { encoding: "utf8" });
  assert.equal(help.status, 0);
  assert.match(help.stdout, /^usage: batch\.mjs plan/);
  assert.equal(spawnSync(process.execPath, [BATCH], { encoding: "utf8" }).status, 2);
});

test("the skill accepts a list of PRs and says how: plan, waves of two, base first, summary table", async () => {
  const { readFileSync } = await import("node:fs");
  const skill = path.join(HERE, "..", "..", "..", "agent_notes", "data", "skills", "review");
  const read = (f) => readFileSync(path.join(skill, f), "utf8");
  assert.match(read("SKILL.md"), /two or more of the two rows above, separated by spaces/);
  assert.match(read("SKILL.md"), /a list that mixes in `since`, `loop` or anything else is refused/);
  const prMode = read("references/pr-mode.md");
  assert.match(prMode, /## Several PRs/);
  assert.match(prMode, /batch\.mjs' plan <n> <m> \.\.\. --repo-root '<root>'/);
  assert.match(prMode, /batch\.mjs' summary <n> <m> \.\.\. --since '<startedAt>' --repo-root '<root>'/);
  assert.match(prMode, /at most 2 at a time/);
  assert.match(prMode, /`\| PR \| Verdict \| Critical \| Major \| Minor \| Nit \| Pre-existing \| Needs validation \|`/);
  assert.match(read("references/loop-mode.md"), /Several PRs/);
});
