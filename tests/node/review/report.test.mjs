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
    evidenceBasis: "file-content", evidence: "traced",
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

const LABELS = ["Verdict", "Findings", "Evidence", "Decisions", "Reviewed", "Checks"];
const HEADINGS = ["## Decisions needed", "## Findings", "## Checked and clean", "## Dropped claims", "## Follow-up"];
const DOT = { critical: "\u{1F534}", major: "\u{1F7E0}", minor: "\u{1F7E1}", nit: "⚪" };

function assertLayout(text) {
  const lines = text.split("\n");
  assert.match(lines[0], /^# Review: .{1,60}$/);
  assert.doesNotMatch(lines[0], /MERGE|READINESS/);
  const rows = lines.slice(1, lines.findIndex((line) => line.startsWith("## "))).filter((line) => /^\| \*\*/.test(line));
  assert.equal(rows.length, LABELS.length);
  LABELS.forEach((label, i) => assert.ok(rows[i].startsWith(`| **${label}** |`), `${label} row out of order`));
  // The Decisions section exists only when there is a decision: the header says `none` and nothing follows.
  const noDecisions = /\| \*\*Decisions\*\* \| none \|/.test(text);
  assert.deepEqual(lines.filter((line) => line.startsWith("## ")), HEADINGS.filter((heading) => !(noDecisions && heading === "## Decisions needed")));
  assert.ok(!lines.some((line) => line.startsWith(">") || line.startsWith("- ")), "a quote or bullet line");
  assert.ok(!text.includes("[!"), "an alert marker");
  for (const line of lines.filter((l) => l.startsWith("**"))) assert.match(line, /^\*\*[A-Z][a-z]+:\*\*/);
  for (const line of lines.filter((l) => l.startsWith("### "))) {
    const m = /^### (\S+) (Q\d+|F-\d+|N-\d+)\b/.exec(line);
    assert.ok(m, `heading without its dot and id: ${line}`);
    const word = /\b(critical|major|minor|nit)\b/.exec(line);
    if (word) assert.equal(m[1], DOT[word[1]], `dot and severity disagree: ${line}`);
  }
}

describe("the report layout", () => {
  it("has the six-row header table and five sections in order, whatever the findings", () => {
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
    for (const section of ["Findings", "Follow-up"]) {
      assert.match(text, new RegExp(`## ${section}\\n\\nNone\\.`));
    }
    assert.doesNotMatch(text, /## Decisions needed/, "no empty section when there is no decision");
    const nothingRan = render(runDir([], { coverage: { ran: [], failed: [], skipped: [] } }));
    assert.match(nothingRan, /## Checked and clean\n\nNone\./);
    assert.match(text, /\| \*\*Checks\*\* \| ⏭ lint SKIPPED \(fork PR\) · ⬜ tests NOT RUN \|/u);
    assert.match(text, /\| \*\*Decisions\*\* \| none \|/);
  });

  it("fills the header from the run, and keeps the subject to 60 characters", () => {
    const text = render(runDir([entry()]), ["--subject", "x".repeat(90)]);
    assert.match(text, /^# Review: x{59}…\n/u);
    assert.match(text, /\| \*\*Reviewed\*\* \| `1111111a\.\.2222222b` · 2 commits · 2 files · \+2\/−1 · spec: issue-7 \|/u);
    assert.match(text, /\| \*\*Findings\*\* \| new: 🔴 0 critical · 🟠 1 major · 🟡 0 minor · ⚪ 0 nit \|/u);
  });

  it("renders a finding with bold labels joined by hard breaks and no mention of how the review ran", () => {
    const text = render(runDir([entry({ title: "Points counted twice" })]));
    assert.match(text, /### \u{1F7E0} F-01 · major · new · verified · Points counted twice\n/u);
    for (const field of ["Where", "What", "Why", "Fix", "Evidence"]) assert.match(text, new RegExp(`^\\*\\*${field}:\\*\\* `, "m"));
    assert.ok(text.includes("**Where:** `src/tasks/complete.js:18`\\\n**What:** Completing a task twice adds its points twice\\\n"), "labels are joined by a trailing backslash");
    assert.ok(text.includes("**Evidence:** read `src/tasks/complete.js:18` `score += task.points`"));
    assert.doesNotMatch(text, /verifier|synthesis|dimension|workflow/i);
  });

  it("never prints a What line equal to the heading: without a title the claim is the heading only", () => {
    const text = render(runDir([entry(), entry({ title: "Points counted twice", file: "b.js" }), entry({ title: "Completing a task twice adds its points twice.", file: "c.js" })]));
    const blocks = text.split("\n\n").filter((part) => part.startsWith("### ") && / F-\d+ /.test(part));
    assert.equal(blocks.length, 3);
    for (const part of blocks) {
      const [heading, ...rest] = part.split("\n");
      const title = heading.split(" · ").pop().toLowerCase().replace(/\.$/, "");
      const what = rest.find((line) => line.startsWith("**What:**"));
      if (what) assert.notEqual(what.replace("**What:** ", "").replace(/\\$/, "").toLowerCase().replace(/\.$/, ""), title);
    }
    assert.equal(blocks.filter((part) => part.includes("**What:**")).length, 1);
  });

  it("numbers findings F-01, F-02 in report order and questions Q1, Q2", () => {
    const text = render(runDir([entry({ severity: "minor", file: "b.js", claim: "B" }), entry({ severity: "blocking", file: "z.js", claim: "A" }), entry({ file: "m.js", claim: "C" })]));
    const heads = text.split("\n").filter((line) => /^### \S+ F-/.test(line));
    assert.deepEqual(heads.map((line) => /F-\d+/.exec(line)[0]), ["F-01", "F-02", "F-03"]);
    assert.deepEqual(heads.map((line) => line.split(" · ")[1]), ["critical", "major", "minor"]);
    assert.doesNotMatch(text, /F-[0-9a-f]{4}/);
    const qs = render(runDir([entry({ kind: "business-decision", file: "q1.js" }), entry({ kind: "business-decision", file: "q2.js", claim: "Another" })]));
    assert.match(qs, /Q1 ·[\s\S]*Q2 ·/);
  });

  it("counts a verdict reason in singular and plural", () => {
    const one = deriveVerdict(shapeFindings([entry({ severity: "blocking" })]));
    const two = deriveVerdict(shapeFindings([entry({ severity: "blocking" }), entry({ severity: "blocking", file: "b.js" })]));
    assert.equal(one.reason, "1 new critical finding must be fixed first");
    assert.equal(two.reason, "2 new critical findings must be fixed first");
    const major = (n) => deriveVerdict(shapeFindings(Array.from({ length: n }, (_, i) => entry({ file: `f${i}.js` })))).reason;
    assert.equal(major(1), "1 new major finding to settle first");
    assert.equal(major(2), "2 new major findings to settle first");
  });

  it("counts findings in the Findings row, each once, and each nit line as one", () => {
    const text = render(runDir([entry({ severity: "blocking" }), entry({ severity: "minor", file: "s.js", claim: "M" }), ...[1, 2, 3].map((i) => entry({ severity: "nit", file: `n${i}.js`, claim: `Nit ${i}` }))]));
    assert.match(text, /\| \*\*Findings\*\* \| new: 🔴 1 critical · 🟠 0 major · 🟡 1 minor · ⚪ 3 nit \|/u);
    const old = render(runDir([entry({ scope: "pre-existing" }), entry({ severity: "nit", scope: "pre-existing", file: "n.js", claim: "N" })]));
    assert.match(old, /\| \*\*Findings\*\* \| new: 🔴 0 critical · 🟠 0 major · 🟡 0 minor · ⚪ 0 nit · pre-existing: 🟠 1 major · ⚪ 1 nit \|/u);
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
    assert.deepEqual(SEVERITY_OF, { blocking: "critical", critical: "critical", major: "major", minor: "minor", nit: "nit" });
    const text = render(runDir([entry({ severity: "blocking" })]));
    assert.match(text, /### \u{1F534} F-01 · critical/u);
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
    assert.match(text, /⚪ 6 nit \|/);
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

  it("writes a sidecar beside the report that maps each display id to an identity hash", () => {
    const dir = runDir([entry(), entry({ claim: "Second", file: "b.js", severity: "minor" })]);
    render(dir);
    const ids = JSON.parse(readFileSync(join(dir, "report.ids.json"), "utf8"));
    assert.deepEqual(Object.keys(ids), ["F-01", "F-02"]);
    for (const hash of Object.values(ids)) assert.match(hash, /^[0-9a-f]{40}$/);
  });

  it("keeps ids on a re-review when the order changes, numbers new findings next, and lists fixed ones with their old id", () => {
    const first = entry({ claim: "Stays broken", file: "a.js" });
    const goes = entry({ claim: "Gets fixed", file: "b.js", severity: "minor" });
    const firstDir = runDir([first, goes]);
    const firstText = render(firstDir);
    assert.doesNotMatch(firstText, / · (open|fixed|new) · (critical|major|minor)/);
    assert.match(firstText, /F-01 · major .*Stays broken/u);
    assert.match(firstText, /F-02 · minor .*Gets fixed/u);

    // The surviving finding now ranks below a new critical one, so its position changes.
    const dir = runDir([first, entry({ claim: "Freshly broken", file: "c.js", severity: "blocking" })]);
    const previous = join(dir, "previous.md");
    writeFileSync(previous, firstText);
    writeFileSync(join(dir, "previous.ids.json"), readFileSync(join(firstDir, "report.ids.json")));
    const second = render(dir, ["--subject", "s", "--previous", previous]);
    const heads = second.split("\n").filter((line) => /^### \S+ F-/.test(line));
    assert.equal(heads.length, 3);
    assert.match(heads[0], /F-03 · new · critical .*Freshly broken/u);
    assert.match(heads[1], /F-01 · open · major .*Stays broken/u);
    assert.match(heads[2], /F-02 · fixed · minor .*Gets fixed/u);
    assertLayout(second);
  });

  it("numbers from 1 with no status words, and says so on stderr, when the previous report has no sidecar", () => {
    const dir = runDir([entry()]);
    const previous = join(dir, "lonely.md");
    writeFileSync(previous, "# Review: x\n");
    const result = spawnSync(process.execPath, [REPORT, dir, "--previous", previous], { encoding: "utf8" });
    assert.equal(result.status, 0, result.stderr);
    assert.match(result.stderr, /no .*lonely\.ids\.json; numbering from 1 with no status words/);
    assert.match(readFileSync(join(dir, "report.md"), "utf8"), /### \u{1F7E0} F-01 · major · new · verified/u);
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

describe("checked and clean, derived from the steps behind each surviving finding", () => {
  const cleanAreas = (text) => {
    const section = text.slice(text.indexOf("## Checked and clean"), text.indexOf("## Dropped claims"));
    return ["Correctness", "Security", "Standards", "Spec", "Test falsifiability"].filter((area) => new RegExp(`\\| ${area} \\|`).test(section));
  };
  const withDedupe = (dir, groups) => writeFileSync(join(dir, "out", "dedupe.json"), JSON.stringify({ entries: 9, groups, chunks: 1 }));
  const group = (id, dims) => ({ id, file: "src/tasks/complete.js", start: 18, end: 18, sources: [id], dims });

  it("a merged finding whose sources are correctness + standards makes neither area clean", () => {
    const dir = runDir([entry({ claim: "Completing a task twice adds its points twice", group: 1 })]);
    withDedupe(dir, [group(1, ["correctness", "standards"])]);
    const areas = cleanAreas(render(dir));
    assert.ok(!areas.includes("Standards"), areas.join());
    assert.ok(!areas.includes("Correctness"), areas.join());
    assert.ok(areas.includes("Spec") && areas.includes("Security"), "an area no source came from is still clean");
  });

  it("a nit group and a needs-validation entry count too, by their own sources", () => {
    const dir = runDir([
      entry({ claim: "Names drift", severity: "nit", group: 1, line: 3 }),
      entry({ claim: "Retries may double-charge", group: 2, evidence: "needs-validation", howToValidate: "replay the webhook twice", line: 40 }),
    ]);
    withDedupe(dir, [group(1, ["standards"]), group(2, ["spec", "security"])]);
    const areas = cleanAreas(render(dir));
    assert.deepEqual(areas.sort(), ["Correctness", "Test falsifiability"]);
  });

  it("an entry that names no group and has no prefix counts against every area once a dedupe record exists", () => {
    const dir = runDir([entry({ claim: "Completing a task twice adds its points twice" })]);
    withDedupe(dir, [group(1, ["correctness"])]);
    assert.deepEqual(cleanAreas(render(dir)), []);
  });

  it("with no dedupe record the claim's prefix still attributes a Standards or Spec finding", () => {
    const dir = runDir([entry({ claim: "Standards: names drift", severity: "minor" })]);
    const areas = cleanAreas(render(dir));
    assert.ok(areas.includes("Spec") && !areas.includes("Standards"), areas.join());
  });
});

describe("one place, several defects: the places are a batching device, never one defect", () => {
  const PLACE = "todoapp/handlers.py";
  const defect = (n, claim, over = {}) => entry({ claim, file: PLACE, line: 60 + n, group: 1, severity: "minor", ...over });
  const place = (count, over = {}) => ({ id: 1, file: PLACE, start: 61, end: 82, sources: Array.from({ length: count }, (_, i) => i), dims: ["correctness"], claimDims: Object.fromEntries(Array.from({ length: count }, (_, i) => [String(i), "correctness"])), ...over });
  const run = (entries, count, over = {}) => {
    const coverage = { ran: ALL_AXES, failed: [], skipped: [], notes: [`${count} reported finding(s) grouped into 1 place, verified in 1 call(s)`] };
    const dir = runDir(entries, { coverage });
    writeFileSync(join(dir, "out", "dedupe.json"), JSON.stringify({ entries: count, groups: [place(count, over)], chunks: 1 }));
    return render(dir);
  };
  const findings = (text) => text.match(/^### \S+ F-\d+ /gmu) ?? [];

  it("three distinct defects and two duplicates in one place are three findings, and the claims add up", () => {
    const text = run(
      [
        defect(1, "Correctness: a non-string title raises an uncaught error", { claimIds: [0, 3], severity: "major" }),
        defect(2, "Correctness: a todo deleted during a rename crashes the re-fetch", { claimIds: [1] }),
        defect(3, "Correctness: ids are reused after the highest id is deleted", { claimIds: [2, 4], severity: "major" }),
      ],
      5
    );
    assert.equal(findings(text).length, 3, text);
    assert.match(text, /5 claims raised by the steps · 2 merged as duplicates · 0 declined by verification\n/);
    assert.doesNotMatch(text, /not accounted for/);
  });

  it("a declined claim is counted as declined, with the claims it declines, and the sum still reaches the raised ones", () => {
    const text = run(
      [
        defect(1, "Correctness: a non-string title raises an uncaught error", { claimIds: [0, 1] }),
        defect(2, "Correctness: the owner is not compared", { claimIds: [2], verdict: "DECLINED", severity: "major" }),
        defect(3, "Correctness: ids are reused", { claimIds: [3] }),
      ],
      5
    );
    assert.equal(findings(text).length, 2);
    assert.match(text, /5 claims raised by the steps · 1 merged as duplicates · 1 declined by verification · 1 not accounted for by the verifier\n/);
  });

  it("a claim no entry lists is said, never silently added to the duplicates", () => {
    const text = run([defect(1, "Correctness: a crash", { claimIds: [0] })], 3);
    assert.match(text, /3 claims raised by the steps · 0 merged as duplicates · 0 declined by verification · 2 not accounted for by the verifier\n/);
  });

  it("an entry is attributed to the steps behind the claims it settles, not to the whole place", () => {
    const dir = runDir([defect(1, "A crash on a bad title", { claimIds: [0] }), defect(2, "Unused import left behind", { claimIds: [1], verdict: "DECLINED" })], {
      coverage: { ran: ALL_AXES, failed: [], skipped: [], notes: ["2 reported finding(s) grouped into 1 place, verified in 1 call(s)"] },
    });
    writeFileSync(join(dir, "out", "dedupe.json"), JSON.stringify({ entries: 2, groups: [place(2, { dims: ["correctness", "standards"], claimDims: { 0: "correctness", 1: "standards" } })], chunks: 1 }));
    const section = (text) => text.slice(text.indexOf("## Checked and clean"), text.indexOf("## Dropped claims"));
    const text = render(dir);
    assert.doesNotMatch(section(text), /\| Correctness \|/, "its claim survived");
    assert.match(section(text), /\| Standards \|/, "the standards claim of the same place was declined: nothing of it survived");
  });
});

describe("a finding that states a test or CI result nobody ran", () => {
  const checksRow = (text) => text.split("\n").find((line) => line.startsWith("| **Checks** |")) ?? "";
  const verdictRow = (text) => text.split("\n").find((line) => line.startsWith("| **Verdict** |")) ?? "";
  const hole = (claim) => entry({ claim, severity: "minor" });

  it("is a warning in the Checks row when no suite or CI result is in the run, and changes nothing else", () => {
    const said = render(runDir([hole("The change ships with a green test suite although nothing asserts the new branch")]));
    const plain = render(runDir([hole("No test covers the new branch")]));
    assert.match(checksRow(said), /⚠ 1 finding states a test or CI result although none ran \(/);
    assert.doesNotMatch(checksRow(plain), /⚠/);
    assert.equal(verdictRow(said), verdictRow(plain), "the verdict never reads these words");
  });

  it("names each phrase the model reaches for, and no ordinary use of the words", () => {
    for (const said of ["All tests pass but none covers it", "CI passes on this change", "A passing test suite hides it", "the suite still passes"]) {
      assert.match(checksRow(render(runDir([hole(said)]))), /⚠/, said);
    }
    for (const fine of ["The test does not pass the argument it names", "No test covers this", "A suite fixture is shared"]) {
      assert.doesNotMatch(checksRow(render(runDir([hole(fine)]))), /⚠/, fine);
    }
  });

  it("is silent once a suite, lint or CI result is in the run", () => {
    const checks = [{ name: "Findings schema", state: "PASS", detail: "" }, { name: "Suite", state: "PASS", detail: "12 passed" }];
    assert.doesNotMatch(checksRow(render(runDir([hole("All tests pass but none covers it")], { checks }))), /⚠/);
    const own = [{ name: "Findings schema", state: "PASS", detail: "" }, { name: "Suite", state: "NOT RUN", detail: "no suite" }];
    assert.match(checksRow(render(runDir([hole("All tests pass but none covers it")], { checks: own }))), /⚠/, "a suite that did not run is not a result");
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
  it("says where the raised claims went, and never lists a declined one", () => {
    const text = render(runDir([entry(), entry({ verdict: "DECLINED", claim: "Refuted claim" }), entry({ verdict: "DECLINED", kind: "business-decision", claim: "Answered claim" })]));
    assert.match(text, /## Dropped claims\n\n3 claims raised by the steps · 0 merged as duplicates · 2 declined by verification/);
    assert.doesNotMatch(text, /Refuted claim|Answered claim/);
  });

  it("renderReport is a pure function of its data", () => {
    const data = {
      subject: "s",
      verdict: { word: "MERGE", reason: "ok" },
      defects: [],
      decisions: [],
      counts: { raised: 0, merged: 0, declined: 0, unverifiable: 0 },
      reviewed: { base: "a", head: "b", commits: 0, files: 0, added: 0, removed: 0, specs: "none" },
      checks: [],
      clean: [],
      followUp: [],
    };
    assert.equal(renderReport(data), renderReport(data));
  });
});


// ---------------------------------------------------------------------------------------------
// Real data: a trimmed, todo-app copy of one live run (fixtures/real-run), with the merged
// findings the writeup step produced for it.

const FIXTURE = join(dirname(fileURLToPath(import.meta.url)), "fixtures", "real-run");
const CHECK = join(scripts, "check.mjs");

function fixtureRun({ report = true, mutate } = {}) {
  const dir = mkdtempSync(join(tmpdir(), "review-real-"));
  roots.push(dir);
  mkdirSync(join(dir, "out"));
  const verify = JSON.parse(readFileSync(join(FIXTURE, "verify.json"), "utf8"));
  const merged = JSON.parse(readFileSync(join(FIXTURE, "report.json"), "utf8"));
  if (mutate) mutate({ verify, merged });
  writeFileSync(join(dir, "out", "verify.json"), JSON.stringify(verify));
  if (report) writeFileSync(join(dir, "out", "report.json"), JSON.stringify(merged));
  writeFileSync(join(dir, "meta.json"), readFileSync(join(FIXTURE, "meta.json")));
  writeFileSync(join(dir, "out", "coverage.json"), JSON.stringify({ ran: ["falsifiability", "correctness", "security", "radius", "standards"], failed: [], skipped: [{ step: "delivery", reason: "no spec sources" }, { step: "spec", reason: "no spec sources" }] }));
  writeFileSync(join(dir, "commits.txt"), "a119e9f add search\n");
  writeFileSync(join(dir, "changed-files.txt"), "todoapp/app.py\ntodoapp/search.py\ntests/test_search.py\n");
  writeFileSync(join(dir, "diff.patch"), "+a\n".repeat(48) + "-b\n");
  return dir;
}

const sections = (text) => text.split("\n").filter((line) => line.startsWith("### "));

describe("the report drawn from merged findings (real data)", () => {
  it("lists the SQL injection once, though three entries raised it, at the highest severity", () => {
    const text = render(fixtureRun());
    assertLayout(text);
    const heads = sections(text).filter((line) => / F-\d+ /.test(line));
    assert.equal(heads.length, 4);
    assert.equal(heads.filter((line) => /concatenates raw q into SQL/.test(line)).length, 1);
    assert.match(heads[0], /\u{1F534} F-01 · critical · new · verified · Search query concatenates raw q into SQL/u);
    assert.doesNotMatch(text, /Correctness \d|Security \d|Falsifiability \d|Standards:/);
  });

  it("prints repository-relative paths everywhere, never the run's root", () => {
    for (const withReport of [true, false]) {
      const text = render(fixtureRun({ report: withReport }));
      assert.doesNotMatch(text, /\/work\/todo/, `report=${withReport}`);
      assert.match(text, /\*\*Where:\*\* `todoapp\/search\.py:21`/);
      assert.match(text, /\*\*Evidence:\*\* read `todoapp\/search\.py:21`/);
    }
  });

  it("writes a fix, not a correction, and a failure scenario, not the severity argument", () => {
    const text = render(fixtureRun());
    const fixes = text.split("\n").filter((line) => line.startsWith("**Fix:**"));
    const whys = text.split("\n").filter((line) => line.startsWith("**Why:**"));
    assert.equal(fixes.length, 4);
    for (const line of [...fixes, ...whys]) assert.doesNotMatch(line, /worker|it stands|lowered|I also|corrections?\b|…/i);
    for (const line of fixes) assert.match(line, /^\*\*Fix:\*\* [A-Z][a-z]+ /);
    for (const line of text.split("\n").filter((l) => l.startsWith("**What:**"))) {
      assert.doesNotMatch(line, /^\*\*What:\*\* (Correctness|Security|Falsifiability|Standards)/);
    }
  });

  it("never prints a What line equal to its heading", () => {
    const text = render(fixtureRun({ mutate: ({ merged }) => { merged.findings[3].what = merged.findings[3].title; } }));
    for (const part of text.split("\n\n").filter((p) => / F-\d+ /.test(p.split("\n")[0] ?? ""))) {
      const [heading, ...rest] = part.split("\n");
      const title = heading.split(" · ").pop().toLowerCase();
      const what = rest.find((line) => line.startsWith("**What:**"));
      if (what) assert.notEqual(what.replace("**What:** ", "").replace(/\\$/, "").toLowerCase().replace(/\.$/, ""), title);
    }
  });

  it("renders the question as a question with plain options and a default", () => {
    const text = render(fixtureRun());
    assert.match(text, /### \u{1F7E3} Q1 · Should the open count cover all of the user's todos or only the matching ones\?/u);
    assert.match(text, /\*\*Options:\*\* A\) Keep the user-wide total and say so in the key name · B\) Count only/);
    assert.doesNotMatch(text, /A\) A:|B\) B:/);
    assert.match(text, /\*\*Default:\*\* A\. The count_open_todos docstring/);
    assert.match(text, /\*\*Blocks:\*\* nothing/);
  });

  it("shows ref names whole, abbreviates only SHAs, and counts commits in the singular", () => {
    const text = render(fixtureRun());
    assert.match(text, /\| \*\*Reviewed\*\* \| `eval-base\.\.a119e9f5` · 1 commit · 3 files · \+48\/−1 · spec: none \|/u);
    assert.doesNotMatch(text, /eval-bas\b/);
  });

  it("lists the engine's own checks when the skill wrote none, with the suite NOT RUN and why", () => {
    const text = render(fixtureRun());
    assert.match(text, /\u2705 Findings schema PASS/u);
    assert.match(text, /\u2705 Verdict check PASS/u);
    assert.match(text, /\u2705 Report data PASS/u);
    assert.match(text, /Working tree (PASS|NOT RUN)/);
    assert.match(text, /\u2B1C Suite and lint NOT RUN \(branch mode runs no suite\)/u);
    assert.doesNotMatch(text, /none run/);
  });

  it("counts the merged findings and questions: a question that blocks is FIX THEN MERGE", () => {
    const only = ({ verify, merged }) => {
      verify.codeReviewFindings = [verify.codeReviewFindings[5]];
      merged.findings = [];
      merged.nits = [];
      merged.questions[0].sources = [0];
      merged.questions[0].blocks = "merge";
      merged.dropped.raised = 1;
    };
    const text = render(fixtureRun({ mutate: only }));
    assert.match(text, /\*\*FIX THEN MERGE\*\* · 1 blocking question to settle first/);
  });

  it("falls back to the verifier's entries with a visible note when report.json is missing", () => {
    const text = render(fixtureRun({ report: false }));
    assertLayout(text);
    assert.match(text, /\*\*Note:\*\* out\/report\.json is missing/);
    assert.match(text, /\u274C Report data FAIL \(rendered from unmerged entries\)/u);
    assert.doesNotMatch(text, /Report data PASS/);
    assert.ok(sections(text).filter((line) => / F-\d+ /.test(line)).length > 4, "unmerged entries are listed as raised");
  });

  it("refuses readiness, and says why, when report.json loses an entry", () => {
    const text = render(fixtureRun({ mutate: ({ merged }) => { merged.findings[0].sources = [0, 1]; } }));
    assertLayout(text);
    assert.match(text, /\u2B1C \*\*READINESS NOT ESTABLISHED\*\* · out\/report\.json breaks its rules/u);
    assert.match(text, /\*\*Note:\*\* out\/report\.json breaks its rules/);
    assert.match(text, /\u274C Report data FAIL \(rendered from unmerged entries\)/u);
    assert.ok(sections(text).filter((line) => / F-\d+ /.test(line)).length > 4, "one finding per real verifier entry");
  });

  it("puts a path in backticks only for `read <path>` evidence and leaves other evidence alone", () => {
    const ran = ({ merged, verify }) => { merged.findings[0].trace = "ran `python -m pytest tests/test_search.py` and it exited 1 (3 failed)"; merged.findings[0].evidence = "run"; merged.findings[0].repro = "python -m pytest tests/test_search.py -> 3 failed"; for (const i of merged.findings[0].sources) { verify.codeReviewFindings[i].evidence = "run"; verify.codeReviewFindings[i].repro = "python -m pytest tests/test_search.py -> 3 failed"; } };
    const text = render(fixtureRun({ mutate: ran }));
    assert.match(text, /\*\*Evidence:\*\* reproduced by running · run · ran `python -m pytest tests\/test_search\.py` and it exited 1 \(3 failed\)/);
    assert.match(text, /\*\*Evidence:\*\* read `tests\/test_search\.py:14`/);
  });
});

function checkReport(mutate) {
  const dir = fixtureRun({ mutate });
  const result = spawnSync(process.execPath, [CHECK, "report", dir], { encoding: "utf8" });
  return { status: result.status, out: result.stdout.trim() };
}

describe("check.mjs report", () => {
  it("accepts the fixture's merged findings", () => {
    assert.deepEqual(checkReport(), { status: 0, out: "report ok" });
  });

  it("fails when a real entry is in no finding, question or nit", () => {
    const result = checkReport(({ merged }) => { merged.findings[0].sources = [0, 1]; });
    assert.equal(result.status, 1);
    assert.match(result.out, /entry 2 \(Standards: possible Primitive Obsession/);
  });

  it("fails when an entry is in two items", () => {
    const result = checkReport(({ merged }) => { merged.findings[3].sources = [9, 0]; });
    assert.equal(result.status, 1);
    assert.match(result.out, /source 0 is also in findings\/0/);
  });

  it("fails when a merged finding is less severe than its sources", () => {
    const result = checkReport(({ merged }) => { merged.findings[0].severity = "major"; });
    assert.match(result.out, /severity major is below its sources' highest/);
  });

  it("fails when a nit holds a major entry or a finding hides a newer source as pre-existing", () => {
    const nit = checkReport(({ merged }) => { merged.nits[0].sources = [6]; merged.findings[1].sources = [7]; });
    assert.match(nit.out, /nits\/0: holds a critical or major entry/);
    const old = checkReport(({ merged }) => { merged.findings[0].scope = "pre-existing"; });
    assert.match(old.out, /scope pre-existing, but a source is introduced/);
  });

  it("fails on a question that is not a question, or has one option or a bad default", () => {
    const result = checkReport(({ merged }) => {
      merged.questions[0].question = "Count all of the user's todos.";
      merged.questions[0].options = ["only one"];
      merged.questions[0].default = 4;
    });
    assert.match(result.out, /does not end in "\?"/);
    assert.match(result.out, /needs two or three options/);
    assert.match(result.out, /default is not an option index/);
  });

  it("fails on a finding that holds a question's entry, an unknown index and a wrong dropped count", () => {
    const result = checkReport(({ merged }) => {
      merged.findings[0].sources = [0, 1, 2, 5];
      merged.questions[0].sources = [42];
      merged.dropped.raised = 3;
    });
    assert.match(result.out, /holds a business-decision/);
    assert.match(result.out, /source 42 is not an entry index/);
    assert.match(result.out, /dropped\.raised is 3, the verifier raised 10/);
  });

  it("fails on a declined entry used as a source, and on a title over eight words", () => {
    const result = checkReport(({ verify, merged }) => {
      verify.codeReviewFindings[9].verdict = "DECLINED";
      merged.findings[0].title = "one two three four five six seven eight nine";
    });
    assert.match(result.out, /source 9 is DECLINED, not a real finding/);
    assert.match(result.out, /title is longer than eight words/);
  });

  it("fails on data that breaks the schema", () => {
    const result = checkReport(({ merged }) => { delete merged.findings[0].why; });
    assert.equal(result.status, 1);
    assert.match(result.out, /missing required field "why"/);
  });
});

describe("questions drawn from the verifier's entries", () => {
  it("strips letters the verifier put in front of its options, so none prints twice", () => {
    const entryWithOptions = entry({
      kind: "business-decision",
      claim: "Should archived lists keep their tasks",
      decision: decision({ options: ["A: Keep the tasks", "B) Drop the tasks"] }),
    });
    const text = render(runDir([entryWithOptions]));
    assert.match(text, /\*\*Options:\*\* A\) Keep the tasks · B\) Drop the tasks/);
    assert.doesNotMatch(text, /A\) A:|B\) B\)/);
  });
});

describe("the Needs validation section", () => {
  const settle = "run `python -m pytest tests/test_search.py -k hostile` against a q of `' OR 1=1 --`";
  const unproveSql = ({ merged, verify }) => {
    for (const i of merged.findings[0].sources) {
      verify.codeReviewFindings[i].evidence = "needs-validation";
      verify.codeReviewFindings[i].howToValidate = settle;
    }
    merged.findings[0].evidence = "needs-validation";
    merged.findings[0].howToValidate = settle;
  };

  it("has no section when every finding is traced", () => {
    const text = render(fixtureRun());
    assert.ok(!text.includes("## Needs validation"));
    assert.ok(!text.includes("need validation"));
  });

  it("lists a finding that needs validation in its own section, with the step that would settle it, after Findings", () => {
    const text = render(fixtureRun({ mutate: unproveSql }));
    const headings = text.split("\n").filter((line) => line.startsWith("## "));
    assert.deepEqual(headings, ["## Decisions needed", "## Findings", "## Needs validation", "## Checked and clean", "## Dropped claims", "## Follow-up"]);
    const section = text.slice(text.indexOf("## Needs validation"), text.indexOf("## Checked and clean"));
    assert.match(section, /### ⬜ V-01 · raised critical · new · Search query concatenates raw q into SQL/);
    assert.ok(section.includes(`**How to validate:** ${settle}`));
    const findings = text.slice(text.indexOf("## Findings"), text.indexOf("## Needs validation"));
    assert.ok(!findings.includes("Search query concatenates raw q into SQL"), "it is not among the findings");
    assert.match(text, /⬜ 1 need validation/);
  });

  it("does not let it set the verdict: the critical it was raised at no longer blocks", () => {
    const traced = render(fixtureRun());
    assert.match(traced, /\*\*Verdict\*\* \| .*DO NOT MERGE/);
    const text = render(fixtureRun({ mutate: unproveSql }));
    assert.doesNotMatch(text, /DO NOT MERGE/);
    assert.match(text, /\| \*\*Findings\*\* \| new: 🔴 0 critical/u);
  });

  it("is listed when the report is drawn from the verifier entries too, and a proved repro is shown under its finding", () => {
    const text = render(fixtureRun({ report: false, mutate: ({ verify }) => { verify.codeReviewFindings[0].evidence = "needs-validation"; verify.codeReviewFindings[0].howToValidate = settle; } }));
    assert.match(text, /## Needs validation[\s\S]*### ⬜ V-01/);
    const proved = render(fixtureRun({ mutate: ({ merged, verify }) => { for (const i of merged.findings[1].sources) { verify.codeReviewFindings[i].evidence = "run"; verify.codeReviewFindings[i].repro = "pytest -k filter -> 1 failed"; } merged.findings[1].evidence = "run"; merged.findings[1].repro = "pytest -k filter -> 1 failed"; } }));
    assert.match(proved, /\*\*Evidence:\*\* reproduced by running · run[^\n]*\n\n```text\npytest -k filter -> 1 failed\n```/);
    assert.doesNotMatch(proved, /\*\*Repro:\*\*/);
  });
});

describe("a reproduction that could not be started", () => {
  const NOTE = "reproduction not run: agent type review-prove is not installed; reinstall agent-notes";
  const withNote = (dir) => {
    const file = join(dir, "out", "coverage.json");
    const coverage = JSON.parse(readFileSync(file, "utf8"));
    coverage.notes = ["ran something else", NOTE];
    writeFileSync(file, JSON.stringify(coverage));
    return dir;
  };

  it("is said once under Findings, not once per finding, and sets no verdict", () => {
    const text = render(withNote(fixtureRun()));
    assert.equal(text.split(NOTE).length - 1, 1);
    assert.match(text, /\*\*Note:\*\* reproduction not run: agent type review-prove is not installed; reinstall agent-notes\./);
    assert.ok(!text.includes("ran something else"));
    assert.match(text, /DO NOT MERGE/);
  });

  it("adds nothing when the coverage has no such note", () => {
    assert.ok(!render(fixtureRun()).includes("reproduction not run"));
  });
});
