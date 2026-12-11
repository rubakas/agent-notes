// The report data is made by code wherever code can make it: the writeup step writes prose and groupings, a script fills in
// the rest, the engine judges the result with the rules check.mjs uses, asks once more on a violation and repairs a long
// title itself, so a review never ends in "report check failed".
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import vm from "node:vm";

const SKILL = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");
const { completeReport, reportRuleErrors, droppedCounts, cutTitles, violationLines, titleWordCount } = await import(pathToFileURL(join(SKILL, "scripts", "reportRules.mjs")).href);
const { checkReport } = await import(pathToFileURL(join(SKILL, "scripts", "check.mjs")).href);
const WRITEUP_SCHEMA = JSON.parse(readFileSync(join(SKILL, "references", "schemas", "writeup.json"), "utf8"));
const REPORT_SCHEMA = JSON.parse(readFileSync(join(SKILL, "references", "schemas", "report.json"), "utf8"));
const ENGINE = vm.runInThisContext(
  `(async function (args, agent, parallel, phase, log) {\n${readFileSync(join(SKILL, "engine", "review.js"), "utf8").replace("export const meta", "const meta")}\n})`,
  { filename: "engine.js" }
);

/** A verified entry; neutral content. */
function entry(overrides = {}) {
  return {
    claim: "Correctness: the handler drops the guard",
    file: "app/handler.py",
    line: 10,
    quote: "q",
    verdict: "CONFIRMED",
    citationAccurate: true,
    evidenceBasis: "file-content",
    remedyScope: "local",
    sites: [],
    scope: "introduced",
    kind: "defect",
    severity: "major",
    severityRationale: "a user sees wrong data",
    probes: { remedy: "restore the guard" },
    correctedWording: "",
    evidence: "traced",
    ...overrides,
  };
}
const written = (title, ...sources) => ({ title, what: "It happens.", why: "A user is affected.", fix: "Change it.", trace: "read app/handler.py:10", sources });
const words = (n) => Array.from({ length: n }, (_, i) => `word${i + 1}`).join(" ");

describe("what code derives, whatever the writeup says", () => {
  const entries = [
    entry({ severity: "major", evidence: "traced", scope: "introduced" }),
    entry({ claim: "Security: the same guard", severity: "blocking", evidence: "run", repro: "$ python repro.py\nboom", scope: "pre-existing", verdict: "PARTIAL", file: "app/other.py", line: 4 }),
    entry({ claim: "Standards: naming", severity: "nit", file: "app/names.py", line: 2 }),
    entry({ claim: "Spec: which way?", kind: "business-decision", severity: "major", file: "docs/spec.md", line: 3 }),
    entry({ verdict: "DECLINED", claim: "x" }),
    entry({ verdict: "DECLINED", kind: "business-decision", claim: "y" }),
    entry({ verdict: "UNVERIFIABLE", claim: "z" }),
  ];
  const draft = {
    findings: [{ ...written("A guard is dropped", 0, 1), severity: "minor", scope: "pre-existing", confidence: "low", evidence: "traced", dimension: ["Made up"] }],
    questions: [{ question: "Which way?", context: "c", options: ["a", "b"], default: 0, defaultReason: "r", blocks: "nothing", sources: [3] }],
    nits: [{ problem: "Name it better.", fix: "Rename it.", sources: [2] }],
    dropped: { raised: 99, refuted: 99, answered: 99 },
  };
  const report = completeReport(entries, draft);

  it("severity, scope, confidence, evidence, dimension, location, repro and the reason come from the entries", () => {
    const [finding] = report.findings;
    assert.equal(finding.severity, "critical", "the highest of its sources, in the shown word");
    assert.equal(finding.scope, "introduced", "pre-existing only when every source says so");
    assert.equal(finding.confidence, "medium", "the best verdict is PARTIAL");
    assert.equal(finding.evidence, "run");
    assert.equal(finding.repro, "$ python repro.py\nboom");
    assert.deepEqual(finding.dimension, ["Correctness", "Security"]);
    assert.deepEqual(finding.where, { file: "app/other.py", line: 4 }, "the most severe source");
    assert.equal(finding.severityReason, "a user sees wrong data");
    assert.equal("howToValidate" in finding, false);
  });

  it("questions and nits take their location from their entries", () => {
    assert.deepEqual(report.questions[0].where, { file: "docs/spec.md", line: 3 });
    assert.deepEqual(report.nits[0].where, { file: "app/names.py", line: 2 });
  });

  it("every count in dropped is computed from the entries, so a wrong count is impossible", () => {
    assert.deepEqual(report.dropped, { raised: 7, refuted: 1, answered: 1 });
    assert.deepEqual(droppedCounts(entries), report.dropped);
    assert.equal("dropped" in WRITEUP_SCHEMA.properties, false, "the writeup is not asked for it");
    assert.ok(REPORT_SCHEMA.properties.dropped, "the report still carries it, and check.mjs still checks it");
    assert.deepEqual(reportRuleErrors(entries, report), []);
    assert.deepEqual(checkReport({ codeReviewFindings: entries }, report), [], "and it passes the real check, schema included");
  });

  it("the writeup's schema holds only what a model must write", () => {
    assert.deepEqual(Object.keys(WRITEUP_SCHEMA.properties.findings.items.properties).sort(), ["fix", "sources", "title", "trace", "what", "why"]);
    assert.deepEqual(Object.keys(WRITEUP_SCHEMA.properties.nits.items.properties).sort(), ["fix", "problem", "sources"]);
    assert.deepEqual(Object.keys(WRITEUP_SCHEMA.properties.questions.items.properties).sort(), ["blocks", "context", "default", "defaultReason", "options", "question", "sources"]);
  });

  it("needs-validation takes its howToValidate from a source, or says where to look", () => {
    const withHow = completeReport([entry({ evidence: "needs-validation", howToValidate: "Run the migration twice." })], { findings: [written("Migration repeats", 0)], questions: [], nits: [] });
    assert.equal(withHow.findings[0].howToValidate, "Run the migration twice.");
    const without = completeReport([entry({ evidence: "needs-validation" })], { findings: [written("Migration repeats", 0)], questions: [], nits: [] });
    assert.equal(without.findings[0].howToValidate, "Open app/handler.py:10 and check the claim.");
  });
});

describe("the title rule", () => {
  it("counts words by spaces, in one place, and cuts at eight", () => {
    assert.equal(titleWordCount(words(8)), 8);
    assert.equal(titleWordCount(words(11)), 11);
    const report = { findings: [{ title: words(11) }] };
    const cut = cutTitles(report);
    assert.equal(report.findings[0].title, words(8));
    assert.match(cut[0], /^title of finding 1 cut to eight words: /);
  });

  it("names a violation the way the retry prints it: finding 3, not findings/2", () => {
    assert.equal(violationLines(["findings/2: title is longer than eight words (11: x)", "nits/0: sources is empty"]), "- finding 3: title is longer than eight words (11: x)\n- nit 1: sources is empty");
  });
});

/** The engine with scripted agents; `writeup` is called with the attempt number (1, 2, ...) and the prompt. */
async function runEngine(entries, writeup) {
  const calls = [];
  const logs = [];
  let attempts = 0;
  const agent = async (prompt, opts) => {
    calls.push({ label: opts.label, prompt });
    if (/verify/.test(opts.label)) return { codeReviewFindings: structuredClone(entries) };
    if (/writeup/.test(opts.label)) {
      attempts += 1;
      return writeup(attempts, prompt);
    }
    return `${opts.label} output`;
  };
  const parallel = async (thunks) => Promise.all(thunks.map((thunk) => thunk()));
  const value = await ENGINE({ runDir: "/work/repo/.claude/tmp/review/r1", root: "/work/repo", hasSpecs: false }, agent, parallel, () => {}, (line) => logs.push(line));
  return { value, logs, calls, attempts: () => attempts };
}

describe("the engine judges its writeup with the check's own rules", () => {
  const one = [entry()];

  it("an 11-word title is asked again with the violation listed verbatim, and the fixed answer is used", async () => {
    const { value, logs, calls, attempts } = await runEngine(one, (n) => ({ findings: [written(n === 1 ? words(11) : "A guard is dropped", 0)], questions: [], nits: [] }));
    assert.equal(attempts(), 2);
    assert.equal(value.report.findings[0].title, "A guard is dropped");
    const retry = calls.filter((call) => call.label.includes("writeup"))[1].prompt;
    assert.match(retry, /<violations>[\s\S]*- finding 1: title is longer than eight words \(11: word1 word2/);
    assert.ok(logs.some((line) => /writeup broke 1 rule/.test(line)), logs.join("\n"));
    assert.deepEqual(checkReport({ codeReviewFindings: one }, value.report), []);
  });

  it("an 11-word title twice is cut at eight, and the cut is logged", async () => {
    const { value, logs, attempts } = await runEngine(one, () => ({ findings: [written(words(11), 0)], questions: [], nits: [] }));
    assert.equal(attempts(), 2);
    assert.equal(value.report.findings[0].title, words(8));
    assert.ok(logs.some((line) => /^writeup repaired: title of finding 1 cut to eight words/.test(line)), logs.join("\n"));
    assert.deepEqual(checkReport({ codeReviewFindings: one }, value.report), []);
  });

  it("when the retry returns nothing, the first answer is repaired (a long title cut) instead of dropping the report", async () => {
    const { value, logs, attempts } = await runEngine(one, (n) => (n === 1 ? { findings: [written(words(11), 0)], questions: [], nits: [] } : null));
    assert.equal(attempts(), 2);
    assert.equal(value.report.findings[0].title, words(8));
    assert.ok(logs.some((line) => /writeup retry returned no output - repairing the first answer instead/.test(line)), logs.join("\n"));
    assert.ok(logs.some((line) => /^writeup repaired: title of finding 1 cut to eight words/.test(line)));
    assert.deepEqual(checkReport({ codeReviewFindings: one }, value.report), []);
  });

  it("when the retry returns nothing and the first answer broke a rule with no safe repair, there is still no report", async () => {
    const { value, logs } = await runEngine([entry(), entry({ claim: "Security: another" })], (n) => (n === 1 ? { findings: [written("A guard is dropped", 0)], questions: [], nits: [] } : null));
    assert.equal("report" in value, false);
    assert.ok(logs.some((line) => /writeup still breaks 1 rule/.test(line)), logs.join("\n"));
  });

  it("a rule with no safe repair, broken twice, leaves no report: the report is drawn from the verifier's entries", async () => {
    const { value, logs, attempts } = await runEngine([entry(), entry({ claim: "Security: another" })], () => ({ findings: [written("A guard is dropped", 0)], questions: [], nits: [] }));
    assert.equal(attempts(), 2);
    assert.equal("report" in value, false);
    assert.ok(value.verify.codeReviewFindings.length === 2);
    assert.ok(logs.some((line) => /writeup still breaks 1 rule \(entry 1 .* is in no finding, question or nit\) - the report will be drawn from the verifier entries/.test(line)), logs.join("\n"));
  });

  it("the verify and writeup prompts say that no test, suite or CI result is known, and what to write instead", async () => {
    const { calls } = await runEngine(one, () => ({ findings: [written("A guard is dropped", 0)], questions: [], nits: [] }));
    for (const label of ["verify", "writeup"]) {
      const prompt = calls.find((call) => call.label.startsWith(label)).prompt;
      assert.match(prompt, /Say nothing about the result of a test, a suite, a linter or CI/, label);
      assert.match(prompt, /"no test covers this"/, label);
    }
  });

  describe("two entries of one place are two defects", () => {
    const place = [
      entry({ group: 1, claim: "Correctness: a non-string title raises an uncaught error", line: 67 }),
      entry({ group: 1, claim: "Correctness: ids are reused after the highest id is deleted", line: 11, file: "app/db.py" }),
    ];

    it("a writeup that merges them is asked again with the violation named, and then no merged report is kept", async () => {
      const { value, logs, calls, attempts } = await runEngine(place, () => ({ findings: [written("Rename mishandles its input", 0, 1)], questions: [], nits: [] }));
      assert.equal(attempts(), 2);
      const retry = calls.filter((call) => call.label.includes("writeup"))[1].prompt;
      assert.match(retry, /- finding 1: entries 0 and 1 are different defects in the same place \(group 1\); write one finding per entry/);
      assert.equal("report" in value, false, "the report is drawn from the entries, one finding each");
      assert.ok(logs.some((line) => /writeup still breaks 1 rule \(findings\/0: entries 0 and 1 are different defects in the same place/.test(line)), logs.join("\n"));
    });

    it("a writeup that keeps them apart at the retry is used as written", async () => {
      const { value, attempts } = await runEngine(place, (n) => ({ findings: n === 1 ? [written("Rename mishandles its input", 0, 1)] : [written("Non-string title crashes", 0), written("Ids are reused after deletes", 1)], questions: [], nits: [] }));
      assert.equal(attempts(), 2);
      assert.deepEqual(value.report.findings.map((finding) => finding.sources), [[0], [1]]);
      assert.deepEqual(checkReport({ codeReviewFindings: place }, value.report), []);
    });

    it("entries of different places, or with no place, may still be one finding", () => {
      const entries = [entry({ group: 1 }), entry({ group: 2, claim: "Correctness: the same defect seen from a test", file: "tests/t.py" }), entry({ claim: "no place" })];
      assert.deepEqual(reportRuleErrors(entries, completeReport(entries, { findings: [written("One defect", 0, 1, 2)], questions: [], nits: [] })), []);
    });
  });

  it("a clean writeup is asked once and not logged as a problem", async () => {
    const { value, logs, attempts } = await runEngine(one, () => ({ findings: [written("A guard is dropped", 0)], questions: [], nits: [] }));
    assert.equal(attempts(), 1);
    assert.ok(value.report);
    assert.ok(!logs.some((line) => /writeup (broke|repaired|still)/.test(line)));
  });

  it("the PR run: 17 verified entries out of 21 raised claims, with a model that states the wrong count", async () => {
    // 17 entries: 12 real defects (two pairs the writeup merges), 2 nits, 1 question, 2 declined.
    const entries = [
      ...Array.from({ length: 12 }, (_, i) => entry({ claim: `Correctness: problem ${i + 1}`, file: `app/m${i + 1}.py`, line: i + 1, severity: i < 2 ? "major" : "minor" })),
      entry({ claim: "Standards: naming one", severity: "nit", file: "app/n1.py", line: 1 }),
      entry({ claim: "Standards: naming two", severity: "nit", file: "app/n1.py", line: 2 }),
      entry({ claim: "Spec: which way?", kind: "business-decision", file: "docs/spec.md", line: 3 }),
      entry({ verdict: "DECLINED", claim: "Security: not a problem" }),
      entry({ verdict: "DECLINED", kind: "business-decision", claim: "Spec: answered" }),
    ];
    assert.equal(entries.length, 17);
    const draft = {
      findings: [written("Problems one and two", 0, 1), ...Array.from({ length: 10 }, (_, i) => written(`Problem number ${i + 3}`, i + 2))],
      questions: [{ question: "Which way?", context: "c", options: ["a", "b"], default: 0, defaultReason: "r", blocks: "nothing", sources: [14] }],
      nits: [{ problem: "Names.", fix: "Rename.", sources: [12, 13] }],
      dropped: { raised: 21, refuted: 3, answered: 1 },
    };
    const { value, attempts } = await runEngine(entries, () => structuredClone(draft));
    assert.equal(attempts(), 1, "the count the model got wrong is not asked of it, so nothing is retried");
    assert.deepEqual(value.report.dropped, { raised: 17, refuted: 1, answered: 1 });
    assert.deepEqual(checkReport({ codeReviewFindings: entries }, value.report), []);
  });
});
