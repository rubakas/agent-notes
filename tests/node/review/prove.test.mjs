// The prove step (spec 016 T15): which verified findings are run, what a run changes in a finding, and the
// conditions under which the engine runs anything at all.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import { CAPTURE_DIR } from "../../../agent_notes/data/skills/review/scripts/runDir.mjs";

import { MAX_PROVE, applyProof, capLines, pickToProve } from "../../../agent_notes/data/skills/review/scripts/prove.mjs";
import { withStep } from "./stepLabel.mjs";

const SKILL = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");
const ENGINE_SRC = readFileSync(join(SKILL, "engine", "review.js"), "utf8");

function entry(overrides = {}) {
  return {
    claim: "a bid after the close is accepted",
    file: "app/models/lot.rb",
    line: 11,
    quote: "lot.open?(now)",
    verdict: "CONFIRMED",
    citationAccurate: true,
    evidenceBasis: "file-content",
    evidence: "traced",
    remedyScope: "single-site",
    sites: [],
    scope: "introduced",
    kind: "defect",
    severity: "major",
    severityRationale: "reachable",
    probes: { guard: "none", reachability: "routes.rb:3", remedy: "check", callers: "one", scope: "diff" },
    correctedWording: "",
    ...overrides,
  };
}

describe("pickToProve", () => {
  it("takes introduced blocking and major defects, blocking first, each group in the verifier's order", () => {
    const list = [
      entry({ severity: "minor" }),
      entry({ severity: "major", claim: "m1" }),
      entry({ severity: "blocking", claim: "b1" }),
      entry({ severity: "major", claim: "m2" }),
      entry({ severity: "blocking", claim: "b2" }),
    ];
    assert.deepEqual(pickToProve(list).map(({ entry: e, index }) => [e.claim, index]), [["b1", 2], ["b2", 4], ["m1", 1], ["m2", 3]]);
  });

  it("is at most five, in severity order", () => {
    const list = [...Array.from({ length: 4 }, (_, i) => entry({ claim: `m${i}` })), ...Array.from({ length: 4 }, (_, i) => entry({ claim: `b${i}`, severity: "blocking" }))];
    const picked = pickToProve(list);
    assert.equal(MAX_PROVE, 5);
    assert.deepEqual(picked.map(({ entry: e }) => e.claim), ["b0", "b1", "b2", "b3", "m0"]);
  });

  it("leaves out what a run cannot change: pre-existing, not real, not a defect, already run, minor and nit", () => {
    const list = [
      entry({ scope: "pre-existing" }),
      entry({ verdict: "DECLINED" }),
      entry({ verdict: "UNVERIFIABLE" }),
      entry({ kind: "business-decision" }),
      entry({ evidence: "run", repro: "x" }),
      entry({ severity: "minor" }),
      entry({ severity: "nit" }),
    ];
    assert.deepEqual(pickToProve(list), []);
  });

  it("includes a PARTIAL defect and one that needs validation, which a run could settle", () => {
    const list = [entry({ verdict: "PARTIAL" }), entry({ evidence: "needs-validation", howToValidate: "run it" })];
    assert.equal(pickToProve(list).length, 2);
  });

  it("copes with no entries", () => {
    assert.deepEqual(pickToProve(undefined), []);
    assert.deepEqual(pickToProve([]), []);
  });
});

describe("applyProof", () => {
  it("proved: the evidence becomes run, with the command and what it printed", () => {
    const e = entry({ evidence: "needs-validation", howToValidate: "run it" });
    assert.equal(applyProof(e, { result: "proved", command: "ruby repro.rb", output: "NoMethodError", note: "raises" }), "proved");
    assert.equal(e.evidence, "run");
    assert.equal(e.repro, "$ ruby repro.rb\nNoMethodError");
  });

  it("proved: keeps 40 lines of output and says how many it cut", () => {
    const e = entry();
    const output = Array.from({ length: 60 }, (_, i) => `line ${i + 1}`).join("\n");
    applyProof(e, { result: "proved", command: "run", output, note: "" });
    const lines = e.repro.split("\n");
    assert.equal(lines.length, 1 + 40 + 1);
    assert.equal(lines.at(-1), "... (20 more lines)");
    assert.equal(capLines("a\nb", 40), "a\nb");
  });

  it("not reproduced: the evidence and the severity stay, and one line says the attempt failed", () => {
    const e = entry();
    assert.equal(applyProof(e, { result: "not-reproduced", command: "pytest -k bid", output: "1 passed", note: "the bid was refused" }), "not-reproduced");
    assert.equal(e.evidence, "traced");
    assert.equal(e.severity, "major");
    assert.equal(e.verdict, "CONFIRMED");
    assert.equal(e.repro, "reproduction attempt failed: the bid was refused (ran: pytest -k bid)");
  });

  it("could not run: nothing changes", () => {
    const e = entry();
    const before = JSON.stringify(e);
    assert.equal(applyProof(e, { result: "could-not-run", command: "", output: "", note: "no bundler" }), "could-not-run");
    assert.equal(JSON.stringify(e), before);
  });

  it("a proof with no command or no output is not a proof, and so are an unknown result and no answer", () => {
    for (const proof of [{ result: "proved", command: "", output: "x", note: "" }, { result: "proved", command: "x", output: "  ", note: "" }, { result: "maybe", command: "x", output: "x", note: "" }, null, "proved"]) {
      const e = entry();
      const before = JSON.stringify(e);
      assert.equal(applyProof(e, proof), "invalid");
      assert.equal(JSON.stringify(e), before);
    }
  });

  it("keeps the repro within the schema's limit", () => {
    const e = entry();
    applyProof(e, { result: "proved", command: "c".repeat(600), output: "x".repeat(4000), note: "" });
    assert.ok(e.repro.length <= 4000);
  });
});

// The engine, run with scripted agents.
const ENGINE = vm.runInThisContext(`(async function (args, agent, parallel, phase, log) {\n${ENGINE_SRC.replace("export const meta", "const meta")}\n})`, { filename: "engine.js" });
const ROOT = "/work/repo";
const RUN = `${ROOT}/${CAPTURE_DIR}/r1`;

async function run(args, { findings = [entry({ severity: "blocking", claim: "b" }), entry({ claim: "m" }), entry({ severity: "minor", claim: "n" })], prove = () => ({ result: "could-not-run", command: "", output: "", note: "no ruby" }) } = {}) {
  const calls = [];
  const logs = [];
  const phases = [];
  const agent = async (prompt, rawOpts) => {
    const opts = withStep(rawOpts);
    calls.push({ prompt, opts });
    if (opts.label === "verify") return { codeReviewFindings: structuredClone(findings) };
    if (opts.label === "delivery") return { specSourcesProvided: true, codeReviewDelivery: [] };
    if (opts.label.startsWith("prove")) return prove(opts.label, prompt);
    if (opts.label === "writeup") {
      const own = (e, i) => (e.severity === "nit" ? [] : [{ title: `finding ${i}`, what: "w", why: "y", fix: "f", trace: "t", sources: [i] }]);
      return { findings: findings.flatMap(own), questions: [], nits: [] };
    }
    return `${opts.label} output`;
  };
  const parallel = async (thunks) => Promise.all(thunks.map((thunk) => thunk()));
  const value = await ENGINE({ runDir: RUN, root: ROOT, hasSpecs: false, ...args }, agent, parallel, (title) => phases.push(title), (line) => logs.push(line));
  return { calls, logs, phases, value };
}

const proves = (calls) => calls.filter((call) => call.opts.label.startsWith("prove"));

describe("the prove step in the engine", () => {
  it("runs nothing by default, and nothing on a fork change or when allowRun is not exactly true", async () => {
    assert.deepEqual(proves((await run({})).calls), []);
    assert.deepEqual(proves((await run({ allowRun: "yes" })).calls), []);
    assert.deepEqual(proves((await run({ allowRun: true, noCommands: true })).calls), []);
    assert.ok(!("prove" in (await run({})).value));
  });

  it("with allowRun, runs one review-prove agent per critical or major finding, sonnet at medium, in the Prove phase before the writeup", async () => {
    const { calls, phases, value } = await run({ allowRun: true });
    const ran = proves(calls);
    assert.deepEqual(ran.map((call) => call.opts.label), ["prove 1/2", "prove 2/2"]);
    for (const call of ran) {
      assert.equal(call.opts.agentType, "review-prove");
      assert.equal(call.opts.model, "sonnet");
      assert.equal(call.opts.effort, "medium");
      assert.equal(call.opts.phase, "Prove");
      assert.ok(call.opts.schema && call.opts.schema.properties.result);
    }
    assert.ok(phases.indexOf("Prove") > phases.indexOf("Verify") && phases.indexOf("Prove") < phases.indexOf("Writeup"));
    assert.deepEqual(value.prove, { attempted: 2, proved: 0, notReproduced: 0, couldNotRun: 2, invalid: 0 });
    assert.ok(value.coverage.notes.some((line) => /ran a reproduction of 2 critical or major finding\(s\): 0 proved, 0 not reproduced, 2 could not run/.test(line)));
  });

  it("tells the agent the rules: a temp dir outside the repo, no writes in the root, no home, no network, one attempt", async () => {
    const { calls } = await run({ allowRun: true });
    const prompt = proves(calls)[0].prompt;
    assert.match(prompt, /fresh temporary directory outside the repository/);
    assert.match(prompt, /Never write, delete or create anything inside `\/work\/repo`/);
    assert.match(prompt, /Never touch your real home directory or the network/);
    assert.match(prompt, /One attempt, five minutes/);
    assert.match(prompt, /"claim":"b"/);
    assert.ok(prompt.includes("The one other place you may read and write is the temporary directory"));
    assert.ok(!prompt.includes("READS OUTSIDE ROOT"), "its reads are not reported: the temp dir is outside the root by design");
  });

  it("a proved finding becomes run evidence with its repro and reaches the writeup that way; a failed attempt leaves the evidence and adds its line", async () => {
    const answers = {
      "prove 1/2": { result: "proved", command: "ruby repro.rb", output: "NoMethodError", note: "raises" },
      "prove 2/2": { result: "not-reproduced", command: "pytest -k m", output: "1 passed", note: "the guard held" },
    };
    const { calls, value } = await run({ allowRun: true }, { prove: (label) => answers[label] });
    assert.deepEqual(value.prove, { attempted: 2, proved: 1, notReproduced: 1, couldNotRun: 0, invalid: 0 });
    const [blocking, major, minor] = value.verify.codeReviewFindings;
    assert.equal(blocking.evidence, "run");
    assert.equal(blocking.repro, "$ ruby repro.rb\nNoMethodError");
    assert.equal(major.evidence, "traced");
    assert.equal(major.repro, "reproduction attempt failed: the guard held (ran: pytest -k m)");
    assert.equal(minor.repro, undefined);
    const writeup = calls.find((call) => call.opts.label === "writeup").prompt;
    assert.ok(writeup.includes('"evidence":"run"') && writeup.includes("reproduction attempt failed"));
  });

  it("a prove agent that throws leaves its finding as verified and does not end the review", async () => {
    const { value, logs } = await run({ allowRun: true }, { prove: () => { throw new Error("boom"); } });
    assert.equal(value.prove.invalid, 2);
    assert.ok(logs.some((line) => /prove 1\/2 failed \(boom\)/.test(line)));
    assert.equal(value.verify.codeReviewFindings[0].evidence, "traced");
    assert.ok(value.report);
  });

  it("an agent type that cannot be launched leaves the findings as verified and puts one plain note in the coverage", async () => {
    const missing = () => { throw new Error("agent({agentType}): agent type 'review-prove' not found. Available agents: general-purpose, reviewer"); };
    const { value, logs } = await run({ allowRun: true }, { prove: missing });
    assert.equal(logs.filter((line) => /agent type 'review-prove' not found/.test(line)).length, 2);
    const notes = value.coverage.notes.filter((line) => /reproduction|prove/.test(line));
    assert.deepEqual(notes, ["reproduction not run: agent type review-prove is not installed; reinstall agent-notes"]);
    assert.ok(value.verify.codeReviewFindings.every((e) => e.evidence === "traced" && e.repro === undefined));
    assert.ok(value.report, "the review goes on to its writeup");
    const other = await run({ allowRun: true }, { prove: () => { throw new Error("boom"); } });
    assert.ok(other.value.coverage.notes.some((line) => /ran a reproduction of 2/.test(line)), "another failure keeps the counting note");
  });

  it("does not depend on the timeout command, which macOS lacks, and gives the portable bound", async () => {
    const prompt = proves((await run({ allowRun: true })).calls)[0].prompt;
    assert.ok(prompt.includes("perl -e 'alarm 300; exec @ARGV'"));
    assert.doesNotMatch(prompt, /`timeout 300`/);
  });

  it("is turned on by the skill only when the user asks for it in words", () => {
    const skill = readFileSync(join(SKILL, "SKILL.md"), "utf8");
    assert.match(skill, /Leave `allowRun` out unless the user asked for it in words: "prove", "reproduce", "run the findings"/);
    assert.match(skill, /Never set it on your own, not even for the session's own repository/);
    assert.match(skill, /agent type that agent-notes installs/);
    assert.doesNotMatch(skill, /did not ask for a read-only review/);
  });

  it("runs at most five, whatever the review found", async () => {
    const many = Array.from({ length: 8 }, (_, i) => entry({ claim: `m${i}` }));
    const { calls } = await run({ allowRun: true }, { findings: many });
    assert.equal(proves(calls).length, 5);
  });

  it("runs nothing when no finding is blocking or major", async () => {
    const { calls, phases } = await run({ allowRun: true }, { findings: [entry({ severity: "minor" })] });
    assert.deepEqual(proves(calls), []);
    assert.ok(!phases.includes("Prove"));
  });

  it("the step table and the agent exist for it", () => {
    assert.match(readFileSync(join(SKILL, "..", "..", "agents", "agents.yaml"), "utf8"), /review-prove:[\s\S]*tools: "Read, Grep, Glob, Bash"/);
    assert.ok(JSON.parse(readFileSync(join(SKILL, "references", "schemas", "prove.json"), "utf8")).properties.result.enum.includes("proved"));
  });
});
