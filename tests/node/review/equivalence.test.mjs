// The built engine must behave exactly like the agent-flows engine it was ported from
// (the fixture, never edited): same agent calls in the same order, same result or error.
// The only allowed differences are the agentType name, meta.name and meta.description,
// and the "start it through /review" message.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const here = dirname(fileURLToPath(import.meta.url));
const OLD_PATH = join(here, "fixtures", "agent-flows-review-engine@d746331.js");
const NEW_PATH = join(here, "..", "..", "..", "agent_notes", "data", "skills", "review", "engine", "review.js");

const OLD_SRC = readFileSync(OLD_PATH, "utf8");
const NEW_SRC = readFileSync(NEW_PATH, "utf8");

const OLD_AGENT_TYPE = "af:reviewer";
const NEW_AGENT_TYPE = "review-step";

// The tables and meta are plain data above the engine body; evaluate just that part.
function tablesOf(source) {
  const end = source.indexOf("// args may arrive");
  assert.notEqual(end, -1, "engine body anchor not found");
  const head = source.slice(0, end).replace("export const meta", "const meta");
  return vm.runInThisContext(`(function () {\n${head}\nreturn { meta, PROMPTS, MODELS, SCHEMAS }\n})()`);
}

// The body runs as an async function so its top-level await and `return` work.
function compile(source) {
  const body = source.replace("export const meta", "const meta");
  return vm.runInThisContext(
    `(async function (args, agent, parallel, phase, log) {\n${body}\n})`,
    { filename: "engine.js" }
  );
}

const OLD_RUN = compile(OLD_SRC);
const NEW_RUN = compile(NEW_SRC);

const ARGS_SPECS = { runDir: "/tmp/af-review.X1", plan: "Add the lot deadline.", hasSpecs: true };
const ARGS_NO_SPECS = { runDir: "/tmp/af-review.X1", plan: "", hasSpecs: false };

const FINDINGS = { codeReviewFindings: [] };
const DELIVERY = {
  specSourcesProvided: true,
  codeReviewDelivery: [
    { requirement: "Bids close", source: "issue #1", classification: "implemented", evidence: "a.rb:1" },
  ],
};

// What a healthy reviewer answers, by step label.
function healthy(label) {
  if (label === "verify") return FINDINGS;
  if (label === "delivery") return DELIVERY;
  return `${label} output`;
}

async function run(runner, args, answer) {
  const calls = [];
  const phases = [];
  const logs = [];
  const agent = async (prompt, opts) => {
    calls.push({ prompt, opts: structuredClone(opts) });
    return answer(opts.label, healthy(opts.label));
  };
  // Runs the thunks in order, so the recorded sequence is deterministic.
  const parallel = async (thunks) => {
    const out = [];
    for (const thunk of thunks) out.push(await thunk());
    return out;
  };
  let outcome;
  try {
    outcome = { value: await runner(args, agent, parallel, (title) => phases.push(title), (line) => logs.push(line)) };
  } catch (err) {
    outcome = { error: err && err.message ? err.message : String(err) };
  }
  return { calls, phases, logs, outcome };
}

const same = (label, good) => good;
const fails = (target, how) => (label, good) => {
  if (label !== target) return good;
  if (how === "null") return null;
  throw new Error(`${target} blew up`);
};

const SCENARIOS = [
  { name: "hasSpecs true, every agent succeeds", args: ARGS_SPECS, answer: same },
  { name: "hasSpecs false", args: ARGS_NO_SPECS, answer: same },
  { name: "falsifiability throws", args: ARGS_SPECS, answer: fails("falsifiability", "throw") },
  { name: "correctness returns null", args: ARGS_SPECS, answer: fails("correctness", "null") },
  { name: "delivery throws", args: ARGS_SPECS, answer: fails("delivery", "throw") },
  { name: "radius returns null", args: ARGS_SPECS, answer: fails("radius", "null"), errors: true },
  { name: "verify returns null", args: ARGS_SPECS, answer: fails("verify", "null"), errors: true },
  { name: "args passed as a JSON string", args: JSON.stringify(ARGS_SPECS), answer: same },
];

// The one allowed difference between the two recordings.
function renameAgentType(calls, from, to) {
  return calls.map((call) => {
    assert.equal(call.opts.agentType, from, `${call.opts.label}: unexpected agentType`);
    return { ...call, opts: { ...call.opts, agentType: to } };
  });
}

describe("the built engine is equivalent to the agent-flows engine at d746331", () => {
  for (const scenario of SCENARIOS) {
    it(scenario.name, async () => {
      const before = await run(OLD_RUN, scenario.args, scenario.answer);
      const after = await run(NEW_RUN, scenario.args, scenario.answer);

      assert.ok(before.calls.length > 0, "the old engine made no agent calls");
      assert.deepEqual(
        renameAgentType(after.calls, NEW_AGENT_TYPE, OLD_AGENT_TYPE),
        renameAgentType(before.calls, OLD_AGENT_TYPE, OLD_AGENT_TYPE)
      );
      assert.deepEqual(after.phases, before.phases);
      assert.deepEqual(after.logs, before.logs);
      assert.deepEqual(after.outcome, before.outcome);
      if (scenario.errors) assert.ok("error" in before.outcome, "expected the run to throw");
      else assert.ok("value" in before.outcome, `expected a result, got ${before.outcome.error}`);
    });
  }

  it("makes the calls the graph says, in order", async () => {
    const withSpecs = await run(NEW_RUN, ARGS_SPECS, same);
    assert.deepEqual(
      withSpecs.calls.map((call) => call.opts.label),
      ["brief", "radius", "correctness", "security", "falsifiability", "delivery", "verify", "synthesis"]
    );
    const without = await run(NEW_RUN, ARGS_NO_SPECS, same);
    assert.deepEqual(
      without.calls.map((call) => call.opts.label),
      ["brief", "radius", "correctness", "security", "falsifiability", "verify", "synthesis"]
    );
  });

  it("degrades a failed worker to a marker and still ends the run when radius or verify fail", async () => {
    const out = await run(NEW_RUN, ARGS_SPECS, fails("falsifiability", "throw"));
    assert.deepEqual(out.outcome.value.coverage.failed.map((entry) => entry.step), ["falsifiability"]);
    const radius = await run(NEW_RUN, ARGS_SPECS, fails("radius", "null"));
    assert.match(radius.outcome.error, /radius returned no output/);
    const verify = await run(NEW_RUN, ARGS_SPECS, fails("verify", "null"));
    assert.match(verify.outcome.error, /verify returned no output/);
  });

  it("refuses missing args, differing only in the skill name it points at", async () => {
    const before = await run(OLD_RUN, undefined, same);
    const after = await run(NEW_RUN, undefined, same);
    assert.equal(before.calls.length, 0);
    assert.equal(after.calls.length, 0);
    assert.match(before.outcome.error, /start it through \/af:review$/);
    assert.equal(
      after.outcome.error,
      before.outcome.error.replace("/af:review", "/review").replace("review-engine requires", "review requires")
    );
  });

  it("carries PROMPTS, MODELS and SCHEMAS unchanged", () => {
    const before = tablesOf(OLD_SRC);
    const after = tablesOf(NEW_SRC);
    assert.deepEqual(after.PROMPTS, before.PROMPTS);
    assert.deepEqual(after.MODELS, before.MODELS);
    assert.deepEqual(after.SCHEMAS, before.SCHEMAS);
    assert.deepEqual(Object.keys(after.PROMPTS), Object.keys(before.PROMPTS));
    assert.deepEqual(Object.keys(after.SCHEMAS), Object.keys(before.SCHEMAS));
  });

  it("differs in meta only by name and the skill it names", () => {
    const before = tablesOf(OLD_SRC).meta;
    const after = tablesOf(NEW_SRC).meta;
    assert.equal(before.name, "review-engine");
    assert.equal(after.name, "review");
    assert.equal(
      after.description,
      before.description.replace("the af review skill", "the review skill").replace("/af:review", "/review")
    );
    assert.deepEqual(after.phases, before.phases);
  });
});
