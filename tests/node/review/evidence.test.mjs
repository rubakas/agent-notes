// The evidence level of a verified finding (spec 016 T15): run, traced or needs-validation. The schema
// holds what each level requires, the verdict ignores a finding that needs validation, and a merged
// finding keeps the strongest level of its sources.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, describe, it } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const checkScript = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts", "check.mjs");
const { checkReport, loadSchema, validate } = await import(pathToFileURL(checkScript).href);

function entry(overrides = {}) {
  return {
    claim: "the guard is skipped when the lot is nil",
    file: "app/models/lot.rb",
    line: 12,
    quote: "return unless lot",
    verdict: "CONFIRMED",
    citationAccurate: true,
    evidenceBasis: "file-content",
    evidence: "traced",
    remedyScope: "single-site",
    sites: [],
    scope: "introduced",
    kind: "defect",
    severity: "major",
    severityRationale: "reachable from the public endpoint",
    probes: { guard: "none found", reachability: "routes.rb:10 -> lots#show", remedy: "add the guard", callers: "two callers", scope: "diff adds the line" },
    correctedWording: "",
    ...overrides,
  };
}

const problems = (...entries) => validate(loadSchema("findings"), { codeReviewFindings: entries });
const unproven = (overrides = {}) => entry({ evidence: "needs-validation", howToValidate: "run the suite with LOT=nil and read the failure", ...overrides });

describe("the evidence field of a verified entry", () => {
  it("accepts a traced entry, a run entry with its repro, and a needs-validation entry with its experiment", () => {
    assert.deepEqual(problems(entry()), []);
    assert.deepEqual(problems(entry({ evidence: "run", repro: "ruby -e 'Lot.new.bid(1)' -> NoMethodError" })), []);
    assert.deepEqual(problems(unproven()), []);
  });

  it("is required, and the old evidenceKind is gone", () => {
    const { evidence, ...without } = entry();
    assert.match(problems(without).join("\n"), /missing required field "evidence"/);
    assert.match(problems(entry({ evidenceKind: "read" })).join("\n"), /unexpected field "evidenceKind"/);
    assert.match(problems(entry({ evidence: "read" })).join("\n"), /evidence: must be one of/);
  });

  it("needs-validation carries howToValidate, and a blank one does not count", () => {
    assert.match(problems(entry({ evidence: "needs-validation" })).join("\n"), /howToValidate/);
    assert.match(problems(unproven({ howToValidate: "  " })).join("\n"), /howToValidate/);
  });

  it("run carries the repro that was run", () => {
    assert.match(problems(entry({ evidence: "run" })).join("\n"), /repro/);
    assert.match(problems(entry({ evidence: "run", repro: "" })).join("\n"), /repro/);
  });

  it("traced needs the quote and the three probes filled, none marked unverified; anything less is needs-validation", () => {
    for (const probe of ["guard", "reachability", "callers"]) {
      const unverified = problems(entry({ probes: { ...entry().probes, [probe]: "unverified: the search for callers was empty" } }));
      assert.match(unverified.join("\n"), /traced only when/, probe);
      const blank = problems(entry({ probes: { ...entry().probes, [probe]: "" } }));
      assert.match(blank.join("\n"), /traced only when/, probe);
      assert.deepEqual(problems(entry({ evidence: "needs-validation", howToValidate: "grep for the callers", probes: { ...entry().probes, [probe]: "unverified: empty search" } })), [], probe);
    }
    assert.match(problems(entry({ quote: "" })).join("\n"), /traced only when/);
  });

  it("holds a refutation to nothing: a DECLINED entry may rest on an unverified probe", () => {
    const declined = entry({ verdict: "DECLINED", probes: { ...entry().probes, callers: "unverified" } });
    assert.deepEqual(problems(declined), []);
  });
});

describe("the verdict ignores a finding that needs validation", () => {
  const root = mkdtempSync(join(tmpdir(), "review-evidence-"));
  after(() => rmSync(root, { recursive: true, force: true }));
  let counter = 0;
  const coverage = { ran: ["falsifiability", "correctness", "security", "radius", "standards", "spec", "delivery"], failed: [], skipped: [] };

  function verdictOf(...entries) {
    const dir = join(root, `run${String(counter++)}`);
    mkdirSync(join(dir, "out"), { recursive: true });
    writeFileSync(join(dir, "out", "verify.json"), JSON.stringify({ codeReviewFindings: entries }));
    writeFileSync(join(dir, "out", "coverage.json"), JSON.stringify(coverage));
    writeFileSync(join(dir, "out", "delivery.json"), JSON.stringify({ specSourcesProvided: true, codeReviewDelivery: [] }));
    const result = spawnSync(process.execPath, [checkScript, "verdict", dir], { encoding: "utf8" });
    assert.equal(result.status, 0, result.stdout + result.stderr);
    return result.stdout.trim();
  }

  it("a traced major blocks the merge", () => {
    assert.match(verdictOf(entry()), /^Not ready to merge: 0 blocking and 1 major/);
  });

  it("a blocking and a major that need validation block nothing, and are counted on their own", () => {
    const line = verdictOf(unproven({ severity: "blocking" }), unproven());
    assert.match(line, /^Ready to merge: no blocking or major defect introduced/);
    assert.match(line, /2 finding\(s\) need validation\./);
    assert.doesNotMatch(line, /minor finding/);
  });

  it("a traced major still blocks beside one that needs validation", () => {
    assert.match(verdictOf(unproven(), entry()), /^Not ready to merge: 0 blocking and 1 major/);
  });

  it("a run-proved finding blocks like a traced one", () => {
    assert.match(verdictOf(entry({ evidence: "run", repro: "ruby repro.rb -> NoMethodError" })), /^Not ready to merge: 0 blocking and 1 major/);
  });

  it("an unverifiable heavy claim still leaves readiness open", () => {
    const line = verdictOf(entry({ verdict: "UNVERIFIABLE", evidenceBasis: "none", evidence: "needs-validation", howToValidate: "read the tool's log" }));
    assert.match(line, /^Readiness not established: 1 blocking or major claim\(s\) could not be verified/);
  });
});

describe("a merged finding keeps the strongest level of its sources", () => {
  const verify = (...entries) => ({ codeReviewFindings: entries });
  const finding = (overrides = {}) => ({
    title: "Guard skipped for a nil lot",
    severity: "major",
    scope: "introduced",
    confidence: "high",
    where: { file: "app/models/lot.rb", line: 12 },
    what: "The guard is skipped.",
    why: "A bid on a nil lot raises.",
    fix: "Return early on a nil lot.",
    trace: "read app/models/lot.rb:12",
    evidence: "traced",
    sources: [0],
    dimension: ["correctness"],
    ...overrides,
  });
  const report = (...findings) => ({ findings, questions: [], nits: [], dropped: { raised: 1, refuted: 0, answered: 0 } });

  it("accepts the level its source has", () => {
    assert.deepEqual(checkReport(verify(entry()), report(finding())), []);
    assert.deepEqual(checkReport(verify(unproven()), report(finding({ evidence: "needs-validation", howToValidate: "run the suite with LOT=nil" }))), []);
  });

  it("refuses a level a source did not reach, and a level below it", () => {
    assert.match(checkReport(verify(unproven()), report(finding({ evidence: "traced" }))).join("\n"), /evidence traced is not the strongest of its sources \(needs-validation\)/);
    assert.match(checkReport(verify(entry()), report(finding({ evidence: "needs-validation", howToValidate: "x" }))).join("\n"), /is not the strongest of its sources \(traced\)/);
  });

  it("a merge of a traced and a needs-validation entry is traced", () => {
    const two = verify(entry(), unproven({ line: 20 }));
    const merged = { ...report(finding({ sources: [0, 1] })), dropped: { raised: 2, refuted: 0, answered: 0 } };
    assert.deepEqual(checkReport(two, merged), []);
  });

  it("needs-validation in the report carries howToValidate, and run carries repro", () => {
    const bare = checkReport(verify(unproven()), report(finding({ evidence: "needs-validation" })));
    assert.match(bare.join("\n"), /howToValidate/);
    const ran = checkReport(verify(entry({ evidence: "run", repro: "x" })), report(finding({ evidence: "run" })));
    assert.match(ran.join("\n"), /repro/);
  });
});
