// The approved report layout: a five-row header table, then the five sections in order, with the
// verdict derived by the rules. All content is invented (a todo-list app).

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, describe, it } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const scripts = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts");
const REPORT = join(scripts, "report.mjs");
const { deriveVerdict, shapeFindings, renderReport, blocksMerge, SEVERITY_OF } = await import(pathToFileURL(REPORT).href);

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

function decision(overrides = {}) {
  return {
    context: "Archived lists could keep or drop their tasks; the spec does not say.",
    options: ["Keep the tasks", "Drop the tasks"],
    default: "A",
    defaultReason: "Dropping is not reversible.",
    blocks: "merge",
    ...overrides,
  };
}

function render(dir, args = ["--subject", "Add points to the todo list"]) {
  const result = spawnSync(process.execPath, [REPORT, dir, ...args], { encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return readFileSync(join(dir, "report.md"), "utf8");
}

const LABELS = ["Verdict", "Findings", "Decisions", "Reviewed", "Checks"];
const HEADINGS = ["## Decisions needed", "## Findings", "## Checked and clean", "## Dropped claims", "## Follow-up"];
const DOT = { critical: "\u{1F534}", major: "\u{1F7E0}", minor: "\u{1F7E1}", nit: "⚪" };

function assertLayout(text) {
  const lines = text.split("\n");
  assert.match(lines[0], /^# Review: .{1,60}$/);
  assert.doesNotMatch(lines[0], /MERGE|READINESS/);
  const rows = lines.slice(1, lines.indexOf("## Decisions needed")).filter((line) => /^\| \*\*/.test(line));
  assert.equal(rows.length, 5);
  LABELS.forEach((label, i) => assert.ok(rows[i].startsWith(`| **${label}** |`), `${label} row out of order`));
  assert.deepEqual(lines.filter((line) => line.startsWith("## ")), HEADINGS);
  assert.ok(!lines.some((line) => line.startsWith(">") || line.startsWith("- ")), "a quote or bullet line");
  assert.ok(!text.includes("[!"), "an alert marker");
  for (const line of lines.filter((l) => l.startsWith("**"))) assert.match(line, /^\*\*[A-Z][a-z]+:\*\*/);
  for (const line of lines.filter((l) => l.startsWith("### "))) {
    const m = /^### (\S+) (Q\d+|F-[0-9a-f]+|N-\d+)\b/.exec(line);
    assert.ok(m, `heading without its dot and id: ${line}`);
    const word = /\b(critical|major|minor|nit)\b/.exec(line);
    if (word) assert.equal(m[1], DOT[word[1]], `dot and severity disagree: ${line}`);
  }
}

describe("the report layout", () => {
  it("has the five-row header table and five sections in order, whatever the findings", () => {
    const withEverything = runDir(
      [entry(), entry({ claim: "Does an archived list keep its tasks", kind: "business-decision", file: "src/lists/archive.js", decision: decision() }), entry({ severity: "nit", claim: "Name differs", file: "n.js" })],
      { checks: [{ name: "tests", state: "PASS", detail: "42 passed" }], followUp: ["Run `npm test` in the worktree"] }
    );
    for (const dir of [withEverything, runDir([])]) assertLayout(render(dir));
  });

  it("puts no verdict in the title and the verdict in the first table row", () => {
    const text = render(runDir([entry()]));
    assert.match(text.split("\n")[0], /^# Review: Add points to the todo list$/);
    assert.match(text, /\| \*\*Verdict\*\* \| \u{1F7E0} \*\*FIX THEN MERGE\*\* · /u);
    assert.match(render(runDir([])), /\| \*\*Verdict\*\* \| \u{1F7E2} \*\*MERGE\*\* · /u);
    assert.match(render(runDir([entry({ severity: "blocking" })])), /\u{1F534} \*\*DO NOT MERGE\*\*/u);
  });

  it("reads None. for an empty section and lists every check with its state", () => {
    const text = render(runDir([], { checks: [{ name: "lint", state: "SKIPPED", detail: "fork PR" }, { name: "tests", state: "NOT RUN" }] }));
    for (const section of ["Decisions needed", "Findings", "Follow-up"]) {
      assert.match(text, new RegExp(`## ${section}\\n\\nNone\\.`));
    }
    const nothingRan = render(runDir([], { coverage: { ran: [], failed: [], skipped: [] } }));
    assert.match(nothingRan, /## Checked and clean\n\nNone\./);
    assert.match(text, /\| \*\*Checks\*\* \| ⏭ lint SKIPPED \(fork PR\) · ⬜ tests NOT RUN \|/u);
    assert.match(text, /\| \*\*Decisions\*\* \| none \|/);
  });

  it("fills the header from the run, and keeps the subject to 60 characters", () => {
    const text = render(runDir([entry()]), ["--subject", "x".repeat(90)]);
    assert.match(text, /^# Review: x{59}…\n/u);
    assert.match(text, /\| \*\*Reviewed\*\* \| `1111111a\.\.2222222b` · 2 commits · 2 files · \+2\/−1 · spec: issue-7 \|/u);
    assert.match(text, /0 critical · .* 1 major · .* 0 minor · .* 0 nit group \(new 1 · pre-existing 0\)/u);
  });

  it("renders a finding with bold labels joined by hard breaks and no mention of how the review ran", () => {
    const text = render(runDir([entry()]));
    assert.match(text, /### \u{1F7E0} F-[0-9a-f]{4,} · major · new · verified · Completing a task twice adds its points twice/u);
    for (const field of ["Where", "What", "Why", "Fix", "Evidence"]) assert.match(text, new RegExp(`^\\*\\*${field}:\\*\\* `, "m"));
    assert.ok(text.includes("**Where:** `src/tasks/complete.js:18`\\\n**What:**"), "labels are joined by a trailing backslash");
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
    const heads = (text) => text.split("\n").filter((line) => line.startsWith("### ") && line.includes(" F-"));
    assert.deepEqual(heads(first), heads(second));
    assert.deepEqual(heads(first).map((line) => line.split(" · ").slice(1, 3).join(" ")), ["critical new", "major new", "major pre-existing", "minor new"]);
  });

  it("maps the verifier's blocking to critical in one place", () => {
    assert.deepEqual(SEVERITY_OF, { blocking: "critical", major: "major", minor: "minor", nit: "nit" });
    const text = render(runDir([entry({ severity: "blocking" })]));
    assert.match(text, /### \u{1F534} F-[0-9a-f]+ · critical/u);
    assert.doesNotMatch(text, /blocking/);
  });

  it("groups nits into one entry of at most five lines and counts the rest", () => {
    const nits = Array.from({ length: 6 }, (_, i) => entry({ severity: "nit", file: `src/n${i}.js`, claim: `Name ${i} differs from its siblings` }));
    const text = render(runDir(nits));
    const section = text.slice(text.indexOf("### ⚪ N-01"), text.indexOf("## Checked and clean"));
    assert.match(section, /^### ⚪ N-01 · nit · new · /u);
    const body = section.split("\n").slice(1).filter((line) => line.trim() !== "");
    assert.equal(body.length, 6);
    assert.equal(body.filter((line) => line.startsWith("`")).length, 5);
    assert.match(body[5], /^\+1 more of the same kind$/);
    assert.match(text, /1 nit group/);
  });

  it("renders a question with context, options, a default with its reason, and what it blocks", () => {
    const text = render(runDir([entry({ kind: "business-decision", claim: "Does an archived list keep its tasks", decision: decision() })]));
    assert.match(text, /### \u{1F7E3} Q1 · Does an archived list keep its tasks\?/u);
    assert.match(text, /\*\*Options:\*\* A\) Keep the tasks · B\) Drop the tasks/);
    assert.match(text, /\*\*Default:\*\* A\. Dropping is not reversible\./);
    assert.match(text, /\*\*Blocks:\*\* merge/);
    assert.match(text, /\| \*\*Decisions\*\* \| \u{1F7E3} 1 needed \(Q1 blocks the merge\) \|/u);
  });

  it("renders a question without options as not provided, and says so in the header", () => {
    const text = render(runDir([entry({ kind: "external-confirmation", severity: "minor", claim: "Is the points table owned by billing" })]));
    assert.match(text, /\*\*Options:\*\* not provided/);
    assert.match(text, /\*\*Default:\*\* not provided/);
    assert.match(text, /1 needed \(none block the merge; 1 without options\)/);
  });

  it("marks findings open, new or fixed on a delta review and carries no status on a first review", () => {
    const stays = entry({ claim: "Stays broken", file: "a.js" });
    const goes = entry({ claim: "Gets fixed", file: "b.js", severity: "minor" });
    const first = render(runDir([stays, goes]));
    assert.doesNotMatch(first, / · (open|fixed|new) · (critical|major|minor)/);
    const dir = runDir([stays, entry({ claim: "Freshly broken", file: "c.js" })]);
    const previous = join(dir, "previous.md");
    writeFileSync(previous, first);
    const second = render(dir, ["--subject", "s", "--previous", previous]);
    const heads = second.split("\n").filter((line) => /^### \S+ F-/.test(line));
    assert.equal(heads.filter((line) => /· open · major/.test(line)).length, 1);
    assert.equal(heads.filter((line) => /· new · major/.test(line)).length, 1);
    assert.equal(heads.filter((line) => /· fixed · minor/.test(line)).length, 1);
    assertLayout(second);
  });

  it("escapes pipes and flattens newlines inside a table cell", () => {
    const text = render(runDir([], { checks: [{ name: "tests", state: "FAIL", detail: "a|b\nc" }] }));
    assert.ok(text.includes("tests FAIL (a\\|b c)"));
  });

  it("lists a clean area only when its step ran and nothing survived", () => {
    const coverage = { ran: ["standards", "spec"], failed: [], skipped: ["security"] };
    const text = render(runDir([entry({ claim: "standards: names drift", file: "x.js", severity: "minor" })], { coverage }));
    const section = text.slice(text.indexOf("## Checked and clean"), text.indexOf("## Dropped claims"));
    assert.match(section, /\| Spec \|/);
    assert.doesNotMatch(section, /\| Standards \|/);
    assert.doesNotMatch(section, /Security/);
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
    assert.match(render(runDir([entry({ severity: "blocking" })])), /\*\*DO NOT MERGE\*\* · /);
    assert.match(render(runDir([entry()])), /\*\*FIX THEN MERGE\*\* · /);
    assert.match(render(runDir([entry({ scope: "pre-existing" })])), /\*\*MERGE\*\* · /);
  });

  it("a failed required step overrides the rules and names the step", () => {
    const coverage = { ran: ALL_AXES.filter((axis) => axis !== "standards"), failed: [{ step: "standards", reason: "the step returned no output" }], skipped: [] };
    const text = render(runDir([], { coverage }));
    assertLayout(text);
    assert.match(text, /\| \*\*Verdict\*\* \| \u2B1C \*\*READINESS NOT ESTABLISHED\*\* · .*standards did not run/u);
  });

  it("an unverifiable blocking claim also overrides the rules", () => {
    const text = render(runDir([entry({ verdict: "UNVERIFIABLE", evidenceBasis: "none", severity: "blocking" })]));
    assert.match(text, /READINESS NOT ESTABLISHED/);
    assert.doesNotMatch(text, /### \S+ F-/);
  });
});

describe("the renderer", () => {
  it("counts dropped claims and never lists a refuted one", () => {
    const text = render(runDir([entry(), entry({ verdict: "DECLINED", claim: "Refuted claim" }), entry({ verdict: "DECLINED", kind: "business-decision", claim: "Answered claim" })]));
    assert.match(text, /## Dropped claims\n\n3 raised · 1 refuted · 1 answered by the repository/);
    assert.doesNotMatch(text, /Refuted claim|Answered claim/);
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
