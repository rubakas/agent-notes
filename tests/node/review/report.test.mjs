// The fixed report format: five header lines, then the sections in order, with the verdict
// derived by the rules. All content is invented (a todo-list app).

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, describe, it } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const scripts = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts");
const REPORT = join(scripts, "report.mjs");
const { deriveVerdict, shapeFindings, renderReport, blocksMerge } = await import(pathToFileURL(REPORT).href);

const ALL_AXES = ["falsifiability", "correctness", "security", "radius", "delivery", "standards", "spec"];
const roots = [];
after(() => {
  for (const root of roots) rmSync(root, { recursive: true, force: true });
});

function entry(overrides = {}) {
  return {
    claim: "Completing a task twice adds its points twice",
    file: "src/tasks/complete.js",
    line: 18,
    quote: "score += task.points",
    verdict: "CONFIRMED",
    citationAccurate: true,
    evidenceBasis: "file-content",
    remedyScope: "single-site",
    sites: [],
    scope: "introduced",
    kind: "defect",
    severity: "major",
    severityRationale: "The worker proposed major; the handler is reachable from the public list view, so it stands.",
    probes: { guard: "none", reachability: "list view", remedy: "return early when the task is already done", callers: "one", scope: "diff adds it" },
    correctedWording: "",
    ...overrides,
  };
}

function runDir(findings, { coverage, checks, followUp } = {}) {
  const dir = mkdtempSync(join(tmpdir(), "review-report-"));
  roots.push(dir);
  mkdirSync(join(dir, "out"), { recursive: true });
  mkdirSync(join(dir, "specs"));
  writeFileSync(join(dir, "specs", "issue-7.md"), "Completing a task awards its points once.\n");
  writeFileSync(join(dir, "out", "verify.json"), JSON.stringify({ codeReviewFindings: findings }));
  writeFileSync(join(dir, "out", "delivery.json"), JSON.stringify({ specSourcesProvided: true, codeReviewDelivery: [] }));
  writeFileSync(join(dir, "out", "coverage.json"), JSON.stringify(coverage ?? { ran: ALL_AXES, failed: [], skipped: [] }));
  writeFileSync(join(dir, "meta.json"), JSON.stringify({ baseline: "1111111aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", head: "2222222bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb" }));
  writeFileSync(join(dir, "commits.txt"), "2222222 add points\n3333333 fix typo\n");
  writeFileSync(join(dir, "changed-files.txt"), "src/tasks/complete.js\nsrc/tasks/list.js\n");
  writeFileSync(join(dir, "diff.patch"), "--- a/x\n+++ b/x\n+one\n+two\n-three\n context\n");
  if (checks) writeFileSync(join(dir, "out", "checks.json"), JSON.stringify(checks));
  if (followUp) writeFileSync(join(dir, "out", "follow-up.json"), JSON.stringify(followUp));
  return dir;
}

function render(dir, args = ["--subject", "Add points to the todo list"]) {
  const result = spawnSync(process.execPath, [REPORT, dir, ...args], { encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return readFileSync(join(dir, "report.md"), "utf8");
}

const HEADER = ["- **Verdict:**", "- **Findings:**", "- **Decisions:**", "- **Reviewed:**", "- **Checks:**"];
const HEADINGS = ["## Decisions needed", "## Findings", "## Checked and clean", "## Dropped claims", "## Follow-up"];

function assertLayout(text) {
  const lines = text.split("\n");
  assert.match(lines[0], /^# Review: .{1,60} · [A-Z ]+$/);
  const headerLines = lines.slice(1, lines.indexOf("## Decisions needed")).filter((line) => line.startsWith("- "));
  assert.equal(headerLines.length, 5);
  HEADER.forEach((prefix, i) => assert.ok(headerLines[i].startsWith(prefix), `${prefix} out of order`));
  const headings = lines.filter((line) => line.startsWith("## "));
  assert.deepEqual(headings, HEADINGS);
}

describe("the report layout", () => {
  it("has five header lines in order, then the five sections in order, whatever the findings", () => {
    const withEverything = runDir(
      [entry(), entry({ claim: "Does an archived list keep its tasks", kind: "business-decision", file: "src/lists/archive.js" })],
      { checks: [{ name: "tests", state: "PASS", detail: "42 passed" }], followUp: ["Run `npm test` in the worktree"] }
    );
    const empty = runDir([]);
    for (const dir of [withEverything, empty]) assertLayout(render(dir));
  });

  it("reads None. for an empty section and lists every check with its state", () => {
    const text = render(runDir([], { checks: [{ name: "lint", state: "SKIPPED", detail: "fork PR" }, { name: "tests", state: "NOT RUN" }] }));
    assert.match(text, /## Decisions needed\nNone\./);
    assert.match(text, /## Findings\nNone\./);
    assert.match(text, /## Follow-up\nNone\./);
    assert.match(text, /- \*\*Checks:\*\* lint SKIPPED \(fork PR\) · tests NOT RUN/);
    assert.match(text, /- \*\*Decisions:\*\* none/);
  });

  it("fills the header from the run, and keeps the subject to 60 characters", () => {
    const text = render(runDir([entry()]), ["--subject", "x".repeat(90)]);
    assert.match(text, /^# Review: x{59}… · FIX THEN MERGE\n/);
    assert.match(text, /- \*\*Reviewed:\*\* `1111111a\.\.2222222b` · 2 commits · 2 files · \+2\/−1 · spec: issue-7/);
    assert.match(text, /- \*\*Findings:\*\* 0 critical · 1 major · 0 minor · 0 nit group \(new 1 · pre-existing 0\)/);
  });

  it("renders a finding with the fixed fields and no mention of how the review ran", () => {
    const text = render(runDir([entry()]));
    assert.match(text, /### F-[0-9a-f]{4,} · major · new · verified · Completing a task twice adds its points twice/);
    for (const field of ["Where", "What", "Why", "Fix", "Evidence"]) assert.match(text, new RegExp(`- \\*\\*${field}:\\*\\* `));
    assert.match(text, /\*\*Evidence:\*\* read src\/tasks\/complete\.js:18/);
    assert.doesNotMatch(text, /verifier|synthesis|dimension|workflow/i);
  });

  it("keeps ids stable between two renders of the same finding, and orders by severity, newness, path", () => {
    const findings = [
      entry({ severity: "minor", file: "b.js", claim: "Minor one" }),
      entry({ severity: "major", scope: "pre-existing", file: "a.js", claim: "Old major" }),
      entry({ severity: "blocking", file: "z.js", claim: "Fresh critical" }),
      entry({ severity: "major", file: "m.js", claim: "Fresh major" }),
    ];
    const first = render(runDir(findings));
    const second = render(runDir([...findings].reverse()));
    const heads = (text) => text.split("\n").filter((line) => line.startsWith("### F-"));
    assert.deepEqual(heads(first), heads(second));
    assert.deepEqual(heads(first).map((line) => line.split(" · ").slice(1, 3).join(" ")), [
      "critical new",
      "major new",
      "major pre-existing",
      "minor new",
    ]);
  });
});

describe("the verdict rules", () => {
  const shaped = (...entries) => shapeFindings(entries);

  it("any new critical finding is DO NOT MERGE", () => {
    assert.equal(deriveVerdict(shaped(entry({ severity: "blocking" }))).word, "DO NOT MERGE");
  });

  it("any new major finding is FIX THEN MERGE", () => {
    assert.equal(deriveVerdict(shaped(entry())).word, "FIX THEN MERGE");
  });

  it("a question that blocks the merge is FIX THEN MERGE, and one that does not is MERGE", () => {
    const blocking = entry({ kind: "business-decision", severity: "major" });
    const open = entry({ kind: "business-decision", severity: "minor" });
    assert.equal(blocksMerge(shaped(blocking).decisions[0]), true);
    assert.equal(deriveVerdict(shaped(blocking)).word, "FIX THEN MERGE");
    assert.equal(deriveVerdict(shaped(open)).word, "MERGE");
  });

  it("pre-existing findings never change the verdict", () => {
    const old = [entry({ severity: "blocking", scope: "pre-existing" }), entry({ scope: "pre-existing" }), entry({ kind: "business-decision", scope: "pre-existing" })];
    assert.equal(deriveVerdict(shaped(...old)).word, "MERGE");
  });

  it("minor findings, declined claims and unverifiable claims leave MERGE alone", () => {
    const quiet = [entry({ severity: "minor" }), entry({ verdict: "DECLINED", severity: "blocking" }), entry({ verdict: "UNVERIFIABLE", evidenceBasis: "none", severity: "minor" })];
    assert.equal(deriveVerdict(shaped(...quiet)).word, "MERGE");
  });

  it("an undetermined scope counts as new, so it fails closed", () => {
    assert.equal(deriveVerdict(shaped(entry({ scope: "undetermined", severity: "blocking" }))).word, "DO NOT MERGE");
  });

  it("critical beats major, and the reason fits in 100 characters", () => {
    const verdict = deriveVerdict(shaped(entry({ severity: "blocking" }), entry()));
    assert.equal(verdict.word, "DO NOT MERGE");
    assert.ok(verdict.reason.length <= 100);
  });

  it("the report's verdict word matches the rules for a whole run", () => {
    assert.match(render(runDir([entry({ severity: "blocking" })])), /- \*\*Verdict:\*\* DO NOT MERGE\./);
    assert.match(render(runDir([entry()])), /- \*\*Verdict:\*\* FIX THEN MERGE\./);
    assert.match(render(runDir([entry({ scope: "pre-existing" })])), /- \*\*Verdict:\*\* MERGE\./);
  });

  it("a failed required step overrides the rules and names the step", () => {
    const coverage = { ran: ALL_AXES.filter((axis) => axis !== "standards"), failed: [{ step: "standards", reason: "the step returned no output" }], skipped: [] };
    const text = render(runDir([], { coverage }));
    assertLayout(text);
    assert.match(text, /^# Review: .* · READINESS NOT ESTABLISHED\n/);
    assert.match(text, /- \*\*Verdict:\*\* READINESS NOT ESTABLISHED\. .*standards did not run/);
  });

  it("an unverifiable blocking claim also overrides the rules", () => {
    const text = render(runDir([entry({ verdict: "UNVERIFIABLE", evidenceBasis: "none", severity: "blocking" })]));
    assert.match(text, /READINESS NOT ESTABLISHED/);
    assert.doesNotMatch(text, /### F-/);
  });
});

describe("the renderer", () => {
  it("counts dropped claims and never lists a refuted one", () => {
    const text = render(runDir([entry(), entry({ verdict: "DECLINED", claim: "Refuted claim" }), entry({ kind: "business-decision", claim: "Which order should done tasks sort in" })]));
    assert.match(text, /## Dropped claims\n3 raised · 1 refuted · 1 answered/);
    assert.doesNotMatch(text, /Refuted claim/);
    assert.match(text, /### Q1 · Which order should done tasks sort in\?/);
  });

  it("renderReport is a pure function of its data", () => {
    const data = {
      subject: "s",
      verdict: { word: "MERGE", reason: "ok" },
      defects: [],
      decisions: [],
      counts: { raised: 0, refuted: 0, answered: 0 },
      reviewed: { base: "a", head: "b", commits: 0, files: 0, added: 0, removed: 0, specs: "none" },
      checks: [],
      clean: [],
      followUp: [],
    };
    assert.equal(renderReport(data), renderReport(data));
  });
});
