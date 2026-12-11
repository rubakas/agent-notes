// The built engine (engine/review.js), run with scripted agents: the graph of calls, how a failed worker
// degrades, what the run returns, and how its progress reads (agent labels and log lines).

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

import { stepOf } from "./stepLabel.mjs";

const SKILL = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");
const SRC = readFileSync(join(SKILL, "engine", "review.js"), "utf8");

// The body runs as an async function so its top-level await and `return` work.
const ENGINE = vm.runInThisContext(
  `(async function (args, agent, parallel, phase, log, pipeline) {\n${SRC.replace("export const meta", "const meta")}\n})`,
  { filename: "engine.js" }
);

const ARGS_SPECS = { runDir: "/tmp/run.X1", root: "/work/repo", plan: "Add the lot deadline.", hasSpecs: true };
const ARGS_NO_SPECS = { runDir: "/tmp/run.X1", root: "/work/repo", plan: "", hasSpecs: false };
const PARTS = [
  { n: 1, files: ["a.py"], lines: 500 },
  { n: 2, files: ["b.py"], lines: 400 },
];

const DELIVERY = {
  specSourcesProvided: true,
  codeReviewDelivery: [{ requirement: "Bids close", source: "issue #1", classification: "implemented", evidence: "a.rb:1" }],
};
/** A finding the writeup step wrote up: prose and the entries it merges; everything else is derived by code. */
const WRITTEN = (title, ...sources) => ({ title, what: `${title} happens.`, why: "A user is affected.", fix: "Change it.", trace: "read a.py:1", sources });
const index = (lines) => `prose\n\nFINDINGS INDEX:\n${lines.length ? lines.join("\n") : "none"}`;

// What a healthy step answers, by step.
function healthy(step) {
  if (step.startsWith("verify")) return { codeReviewFindings: [] };
  if (step === "delivery") return DELIVERY;
  if (step === "writeup") return { findings: [], questions: [], nits: [] };
  return `${step} output`;
}

async function run(args, answer = (step, good) => good) {
  const calls = [];
  const phases = [];
  const logs = [];
  const agent = async (prompt, opts) => {
    calls.push({ prompt, opts: structuredClone(opts), step: stepOf(opts.label) });
    return answer(stepOf(opts.label), healthy(stepOf(opts.label)));
  };
  // Runs the thunks in order, so the recorded sequence is deterministic.
  const parallel = async (thunks) => {
    const out = [];
    for (const thunk of thunks) out.push(await thunk());
    return out;
  };
  const pipeline = async (items, fn) => {
    const out = [];
    for (const item of items) out.push(await fn(item));
    return out;
  };
  let outcome;
  try {
    outcome = { value: await ENGINE(args, agent, parallel, (title) => phases.push(title), (line) => logs.push(line), pipeline) };
  } catch (err) {
    outcome = { error: err && err.message ? err.message : String(err) };
  }
  return { calls, phases, logs, outcome, labels: calls.map((call) => call.opts.label) };
}

const fails = (target, how) => (step, good) => {
  if (step !== target) return good;
  if (how === "null") return null;
  throw new Error(`${target} blew up`);
};

describe("the engine's graph", () => {
  it("makes the calls the graph says, in order", async () => {
    const withSpecs = await run(ARGS_SPECS);
    assert.deepEqual(withSpecs.calls.map((call) => call.step), [
      "brief", "radius", "correctness", "security", "falsifiability", "delivery", "standards", "spec", "verify", "writeup",
    ]);
    const without = await run(ARGS_NO_SPECS);
    assert.deepEqual(without.calls.map((call) => call.step), [
      "brief", "radius", "correctness", "security", "falsifiability", "standards", "verify", "writeup",
    ]);
    assert.deepEqual(without.phases, ["Brief", "Review", "Verify", "Writeup"]);
  });

  it("accepts args passed as a JSON string", async () => {
    const out = await run(JSON.stringify(ARGS_SPECS));
    assert.ok("value" in out.outcome, out.outcome.error);
  });

  it("degrades a failed worker to a marker and still ends the run when radius or verify fail", async () => {
    const out = await run(ARGS_SPECS, fails("falsifiability", "throw"));
    assert.deepEqual(out.outcome.value.coverage.failed.map((entry) => entry.step), ["falsifiability"]);
    const radius = await run(ARGS_SPECS, fails("radius", "null"));
    assert.match(radius.outcome.error, /radius returned no output/);
    const verify = await run(ARGS_SPECS, fails("verify", "null"));
    assert.match(verify.outcome.error, /verify returned no output/);
  });

  it("returns verify, coverage and the writeup, and a failed writeup leaves it out without ending the run", async () => {
    const healthyRun = await run(ARGS_SPECS);
    assert.deepEqual(healthyRun.outcome.value.report, { findings: [], questions: [], nits: [], dropped: { raised: 0, refuted: 0, answered: 0 } });
    assert.deepEqual(Object.keys(healthyRun.outcome.value).sort(), ["coverage", "delivery", "report", "verify"]);
    const failed = await run(ARGS_SPECS, fails("writeup", "throw"));
    assert.ok(!("report" in failed.outcome.value), "no report data when the writeup failed");
    assert.ok(failed.outcome.value.verify, "the verifier's entries still come back");
    assert.ok(failed.logs.some((line) => /writeup failed/.test(line)));
    const empty = await run(ARGS_SPECS, fails("writeup", "null"));
    assert.ok(!("report" in empty.outcome.value));
  });

  it("refuses missing args and points at /review", async () => {
    const out = await run(undefined);
    assert.equal(out.calls.length, 0);
    assert.match(out.outcome.error, /start it through \/review$/);
  });

  it("names itself review, tells the reader to run /review, and lists the phases it enters", () => {
    const meta = vm.runInThisContext(`(function () {\n${SRC.slice(0, SRC.indexOf("const PROMPTS")).replace("export const meta", "const meta")}\nreturn meta\n})()`);
    assert.equal(meta.name, "review");
    assert.match(meta.description, /Do not start it directly - run \/review/);
    assert.deepEqual(meta.phases.map((phase) => phase.title), ["Brief", "Review", "Verify", "Writeup"]);
  });
});

describe("progress: agent labels", () => {
  const ORDINAL = /^(\d+)\/(\d+)$/;
  const ordinals = (labels) => labels.map((label) => label.split(" · ").at(-1).match(ORDINAL).slice(1).map(Number));

  const checkShape = (labels) => {
    for (const label of labels) {
      assert.ok(!/undefined|null|NaN/.test(label), label);
      assert.ok(label.length <= 80, `${label} is ${String(label.length)} characters`);
      assert.match(label.split(" · ").at(-1), ORDINAL, label);
    }
    // each call has its own ordinal, in the order the calls were made
    assert.deepEqual(ordinals(labels).map(([k]) => k), labels.map((_, i) => i + 1));
  };

  it("reads <target> · <step> · <k>/<n> on an unsplit run, n being the calls planned", async () => {
    const { labels } = await run({ ...ARGS_SPECS, target: "#5" });
    checkShape(labels);
    assert.deepEqual(labels, [
      "#5 · brief · 1/10", "#5 · radius · 2/10", "#5 · correctness · 3/10", "#5 · security · 4/10", "#5 · falsifiability · 5/10",
      "#5 · delivery · 6/10", "#5 · standards · 7/10", "#5 · spec · 8/10", "#5 · verify · 9/10", "#5 · writeup · 10/10",
    ]);
  });

  it("leaves the target out when there is none, and never prints it as undefined", async () => {
    for (const target of [undefined, null, ""]) {
      const { labels } = await run({ ...ARGS_NO_SPECS, target });
      checkShape(labels);
      assert.equal(labels[0], "brief · 1/8");
      assert.equal(labels.at(-1), "writeup · 8/8");
    }
  });

  it("cuts the target to [A-Za-z0-9._/#-] and 40 characters", async () => {
    const { labels, logs } = await run({ ...ARGS_NO_SPECS, target: "feature/a very long branch name; rm -rf $HOME with more words" });
    checkShape(labels);
    const target = labels[0].split(" · ")[0];
    assert.match(target, /^[A-Za-z0-9._/#-]{1,40}$/);
    assert.ok(logs[0].startsWith(`${target}: `), logs[0]);
  });

  it("counts the calls of a 2-part run: correctness and security once per part, verify per part and once for the rest", async () => {
    const { labels } = await run({ ...ARGS_NO_SPECS, parts: PARTS, target: "main" });
    checkShape(labels);
    assert.deepEqual(labels.map((label) => stepOf(label)), [
      "brief", "radius", "correctness 1/2", "security 1/2", "correctness 2/2", "security 2/2", "falsifiability", "standards", "verify 1/2", "verify 2/2", "verify", "writeup",
    ]);
    assert.ok(ordinals(labels).every(([, n]) => n === 12), "the plan was right from the start");
    assert.equal(labels[4], "main · correctness 2/2 · 5/12");
  });

  it("corrects n once the verify chunks are known (2 chunks), for the calls made after that", async () => {
    // 30 findings over 6 files: two verify calls of at most 25 entries.
    const many = (step, good) => {
      if (step === "correctness") return index(Array.from({ length: 30 }, (_, i) => `FINDING ${i + 1} | f${String(i % 6)}.py:${(Math.floor(i / 6) + 1) * 20} | code | minor | defect number ${i}`));
      if (["security", "falsifiability", "standards"].includes(step)) return index([]);
      return good;
    };
    const { labels, calls, logs } = await run({ ...ARGS_NO_SPECS, target: "#12" }, many);
    checkShape(labels);
    const verifies = calls.filter((call) => call.step.startsWith("verify"));
    assert.equal(verifies.length, 2);
    // planned 8 (one verify call) until the chunks were counted: the two verify calls and the writeup say 9
    assert.deepEqual(ordinals(labels.slice(0, 6)).map(([, n]) => n), [8, 8, 8, 8, 8, 8]);
    assert.deepEqual(ordinals(labels.slice(6)).map(([, n]) => n), [9, 9, 9]);
    assert.ok(logs.some((line) => /^#12: 30 findings grouped into \d+ places?, verifying in 2 calls$/.test(line)), logs.join("\n"));
  });

  it("counts the proofs once they are chosen", async () => {
    const finding = (claim, severity) => ({ claim, file: "a.py", line: 1, quote: "q", verdict: "CONFIRMED", severity, scope: "introduced", kind: "defect", evidenceBasis: "file-content" });
    const answer = (step, good) => {
      if (step === "verify") return { codeReviewFindings: [finding("one", "blocking"), finding("two", "major")] };
      if (step.startsWith("prove")) return { result: "could-not-run", command: "", output: "", note: "no ruby" };
      if (step === "writeup") return { findings: [WRITTEN("one", 0), WRITTEN("two", 1)], questions: [], nits: [] };
      return good;
    };
    const { labels, calls } = await run({ ...ARGS_NO_SPECS, target: "#3", allowRun: true }, answer);
    checkShape(labels);
    assert.equal(calls.filter((call) => call.step.startsWith("prove")).length, 2);
    // 8 calls planned without a proof; the two proofs make it 10, for them and for the writeup
    assert.deepEqual(labels.filter((label) => /prove/.test(label)), ["#3 · prove 1/2 · 8/10", "#3 · prove 2/2 · 9/10"]);
    assert.equal(labels.at(-1), "#3 · writeup · 10/10");
  });
});

describe("progress: log lines", () => {
  it("opens and closes every phase with a line that names the target", async () => {
    const answer = (step, good) =>
      step === "verify"
        ? { codeReviewFindings: [
            { claim: "c1", file: "a.py", line: 1, quote: "q", verdict: "CONFIRMED", severity: "blocking", kind: "defect" },
            { claim: "c2", file: "a.py", line: 2, quote: "q", verdict: "DECLINED", severity: "major", kind: "defect" },
            { claim: "c3", file: "a.py", line: 3, quote: "q", verdict: "PARTIAL", severity: "minor", kind: "defect" },
          ] }
        : step === "writeup"
          // Two verified entries became two merged findings: the log line counts these, in the user's words, with the
          // severities the code derived from the entries.
          ? { findings: [WRITTEN("c1", 0), WRITTEN("c3", 2)], questions: [], nits: [] }
          : good;
    const { logs } = await run({ ...ARGS_SPECS, target: "#5" }, answer);
    assert.deepEqual(logs, [
      "#5: review started, 10 calls planned",
      "#5: brief done",
      "#5: reviewing 7 dimensions",
      "#5: dimension reviews done",
      "#5: the findings could not be indexed, verifying them as written in 1 call",
      "#5: verification done: 2 confirmed or partial, 1 declined, 0 unverifiable",
      "#5: writing the report data from 3 verified entries",
      "#5: finished, 1 critical, 0 major, 1 minor, 0 nit (the verdict comes from the checks)",
    ]);
  });

  it("says how many findings were merged and how many verify calls follow", async () => {
    const answer = (step, good) =>
      step === "correctness"
        ? index(["FINDING 1 | a.py:10-14 | code | major | The handler drops the guard", "FINDING 2 | a.py:11-13 | code | major | The handler drops the guard again"])
        : ["security", "falsifiability", "standards"].includes(step) ? index([]) : good;
    const { logs } = await run({ ...ARGS_NO_SPECS, target: "feat/x" }, answer);
    assert.ok(logs.some((line) => /^feat\/x: 2 findings grouped into \d+ places?, verifying in 1 call$/.test(line)), logs.join("\n"));
  });

  it("counts the verified defects in the user's words when there is no writeup", async () => {
    const entry = (claim, severity, kind = "defect") => ({ claim, file: "a.py", line: 1, quote: "q", verdict: "CONFIRMED", severity, kind });
    const answer = (step, good) => {
      if (step === "verify") return { codeReviewFindings: [entry("c1", "blocking"), entry("c2", "major"), entry("c3", "major", "business-decision")] };
      if (step === "writeup") return null;
      return good;
    };
    const { logs } = await run({ ...ARGS_SPECS, target: "#6" }, answer);
    assert.equal(logs.at(-1), "#6: finished, 1 critical, 1 major, 0 minor, 0 nit (the verdict comes from the checks)");
    assert.ok(logs.every((line) => !/blocking/.test(line)), logs.join("\n"));
  });

  it("starts without a prefix when there is no target, and never prints undefined", async () => {
    const { logs } = await run(ARGS_NO_SPECS);
    assert.equal(logs[0], "review started, 8 calls planned");
    assert.ok(logs.every((line) => !/undefined|null|NaN/.test(line)), logs.join("\n"));
  });
});
