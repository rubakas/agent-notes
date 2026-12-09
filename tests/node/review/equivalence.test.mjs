// The built engine must behave exactly like the agent-flows engine it was ported from
// (the fixture, never edited): same agent calls in the same order, same result or error.
// The only allowed differences are the agentType name, meta.name and meta.description,
// the "start it through /review" message, and the two added dimensions (standards and spec),
// which the comparison leaves out: their calls, their coverage entries and the extra input
// the verify prompt carries for them. The original's prose synthesis step is gone on purpose: its
// call, its phase and its result key are left out of the comparison.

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
const ADDED_STEPS = ["standards", "spec", "prove", "writeup"];
const REMOVED_STEPS = ["synthesis"];
const APPENDED_PROMPTS = ["verify"];
// Prompts that gained a severity rule: every line of the original is still there, in order.
const EXTENDED_PROMPTS = ["verify", "correctness", "security", "radius"];
// Prompts whose output instructions were shortened (one evidence line, a short quote instead of the whole
// requirement): at most this many lines of the original differ, every other line is carried in order.
const SHORTENED_PROMPTS = ["delivery"];
const MAX_SHORTENED_LINES = 4;

function changedLines(text, original) {
  const lines = new Set(text.split("\n"));
  return original.split("\n").filter((line) => !lines.has(line)).length;
}

function carriesEveryLine(text, original) {
  const lines = text.split("\n");
  let at = 0;
  for (const line of original.split("\n")) {
    const found = lines.indexOf(line, at);
    if (found === -1) return false;
    at = found + 1;
  }
  return true;
}

// The tables and meta are plain data above the engine body; evaluate just that part.
function tablesOf(source) {
  const end = source.indexOf("// args may arrive");
  assert.notEqual(end, -1, "engine body anchor not found");
  const head = source.slice(0, end).replace("export const meta", "const meta");
  return vm.runInThisContext(`(function () {\n${head}\nreturn { meta, PROMPTS, MODELS: typeof MODELS === 'undefined' ? undefined : MODELS, STEPS: typeof STEPS === 'undefined' ? undefined : STEPS, SCHEMAS }\n})()`);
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

const ARGS_SPECS = { runDir: "/tmp/af-review.X1", root: "/work/repo", plan: "Add the lot deadline.", hasSpecs: true };
const ARGS_NO_SPECS = { runDir: "/tmp/af-review.X1", root: "/work/repo", plan: "", hasSpecs: false };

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

// Every call the original engine made, bar the removed ones; verify is compared on the part the
// original wrote, since the added input is appended after it.
const inheritedCalls = (calls) => calls.filter((call) => !ADDED_STEPS.includes(call.opts.label));
const keptCalls = (calls) => calls.filter((call) => !REMOVED_STEPS.includes(call.opts.label));

function withoutRemovedKeys(outcome) {
  if (!outcome.value) return outcome;
  const { synthesis, ...kept } = outcome.value;
  return { value: kept };
}

function withoutAddedSteps(outcome) {
  if (!outcome.value) return outcome;
  const { coverage, report, ...kept } = outcome.value;
  const keep = (entry) => !ADDED_STEPS.includes(typeof entry === "string" ? entry : entry.step);
  return {
    value: {
      ...kept,
      coverage: {
        ran: coverage.ran.filter(keep),
        failed: coverage.failed.filter(keep),
        skipped: coverage.skipped.filter(keep),
      },
    },
  };
}

// Every output schema gained the self-report of reads outside the repository under review; nothing else.
function withoutReadsField(schema) {
  const copy = structuredClone(schema);
  delete copy.properties.readsOutsideRoot;
  return copy;
}

// The verify schema gained a length limit on the probes and remedy notes, so a long answer is retried.
function withoutLengthLimits(value) {
  if (Array.isArray(value)) return value.map(withoutLengthLimits);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).filter(([key]) => key !== "maxLength").map(([key, item]) => [key, withoutLengthLimits(item)]));
  }
  return value;
}

// The verify schema gained the nit severity and the optional decision object; nothing else.
function withoutAddedVerifyFields(schema) {
  const copy = withoutLengthLimits(withoutReadsField(schema));
  const props = copy.properties.codeReviewFindings.items.properties;
  delete props.decision;
  delete props.title;
  delete props.evidence;
  delete props.howToValidate;
  delete props.repro;
  copy.properties.codeReviewFindings.items.required = copy.properties.codeReviewFindings.items.required.filter((name) => name !== "evidence");
  copy.properties.codeReviewFindings.items.allOf = copy.properties.codeReviewFindings.items.allOf.filter((rule) => !/^Rule: (evidence|a CONFIRMED or PARTIAL entry is traced)/.test(rule.description));
  props.severity.enum = props.severity.enum.filter((value) => value !== "nit");
  return copy;
}

function withoutAddedFields(schemas) {
  const { report, prove, ...rest } = schemas;
  return { ...rest, delivery: withoutReadsField(schemas.delivery), verify: withoutAddedVerifyFields(schemas.verify) };
}

// The models and efforts are set per step in the new engine's table; the original used its own.
const withoutModelChoice = (opts) => {
  const { model, effort, ...rest } = opts;
  return rest;
};

const optsOf = (call) =>
  withoutModelChoice(
    call.opts.label === "verify" && call.opts.schema
      ? { ...call.opts, schema: withoutAddedVerifyFields(call.opts.schema) }
      : call.opts.label === "delivery" && call.opts.schema
        ? { ...call.opts, schema: withoutReadsField(call.opts.schema) }
        : call.opts
  );

// Every prompt ends with the one confinement block; the original prompt (and the verify extra) come before it.
const BLOCK_OPEN = "\n\n<repository-root>\n";
// The finders also end with the findings-index fragment, before the confinement block.
const INDEX_OPEN = "\n\n<findings-index>\n";
function splitBlock(prompt) {
  const at = prompt.lastIndexOf(BLOCK_OPEN);
  assert.notEqual(at, -1, "the prompt has no repository-root block");
  const block = prompt.slice(at);
  assert.ok(block.endsWith("\n</repository-root>"), "the block is last");
  assert.ok(block.includes("/work/repo"), "the block names the root");
  const before = prompt.slice(0, at);
  const index = before.lastIndexOf(INDEX_OPEN);
  return { head: index === -1 ? before : before.slice(0, index), block };
}

// Each step is now told which sections of the material to read, so its pointer to material.md and the
// pointer to the spec files say less than the original's "read ALL of it". The new pointers are put back
// to the original text here, so the comparison still covers every other character of the prompt; that each
// step got its own pointer is pinned in tests/node/review/reads.test.mjs.
const MATERIAL_POINTER = /the review material in the file `[^`]*material\.md` \([^)]*\)/g;
const SPEC_POINTER = /the "## spec sources" sections of `[^`]*material\.md`[^`]*`[^`]*\/specs\/`/g;
function withOriginalPointers(head, original) {
  const material = original.match(MATERIAL_POINTER);
  const specs = original.match(SPEC_POINTER);
  let out = material ? head.replace(MATERIAL_POINTER, material[0]) : head;
  if (specs) out = out.replace(SPEC_POINTER, specs[0]);
  return out;
}

describe("the built engine is equivalent to the agent-flows engine at d746331", () => {
  for (const scenario of SCENARIOS) {
    it(scenario.name, async () => {
      const before = await run(OLD_RUN, scenario.args, scenario.answer);
      const after = await run(NEW_RUN, scenario.args, scenario.answer);

      assert.ok(before.calls.length > 0, "the old engine made no agent calls");
      const inherited = renameAgentType(inheritedCalls(after.calls), NEW_AGENT_TYPE, OLD_AGENT_TYPE);
      const original = renameAgentType(keptCalls(before.calls), OLD_AGENT_TYPE, OLD_AGENT_TYPE);
      assert.deepEqual(
        inherited.map(optsOf),
        original.map((call) => withoutModelChoice(call.opts))
      );
      for (const [index, call] of inherited.entries()) {
        const expected = original[index].prompt;
        const head = withOriginalPointers(splitBlock(call.prompt).head, expected);
        if (EXTENDED_PROMPTS.includes(call.opts.label)) {
          assert.ok(carriesEveryLine(head, expected), `${call.opts.label}: a line of the original prompt is missing or reordered`);
        } else if (SHORTENED_PROMPTS.includes(call.opts.label)) {
          const changed = changedLines(head, expected);
          assert.ok(changed > 0 && changed <= MAX_SHORTENED_LINES, `${call.opts.label}: ${String(changed)} lines of the original differ`);
          assert.match(head, /at most 120 characters/, `${call.opts.label}: the shortened instruction is missing`);
        } else if (APPENDED_PROMPTS.includes(call.opts.label)) {
          assert.ok(head.startsWith(expected), `${call.opts.label}: the original prompt is not carried first`);
        } else {
          assert.equal(head, expected, `${call.opts.label}: prompt differs`);
        }
      }
      assert.deepEqual(after.phases.slice(0, 3), before.phases.slice(0, 3));
      assert.equal(after.phases.length === 4 ? after.phases[3] : "Writeup", "Writeup");
      assert.deepEqual(after.logs, before.logs);
      assert.deepEqual(withoutAddedSteps(after.outcome), withoutRemovedKeys(before.outcome));
      if (scenario.errors) assert.ok("error" in before.outcome, "expected the run to throw");
      else assert.ok("value" in before.outcome, `expected a result, got ${before.outcome.error}`);
    });
  }

  it("makes the calls the graph says, in order", async () => {
    const withSpecs = await run(NEW_RUN, ARGS_SPECS, same);
    assert.deepEqual(
      withSpecs.calls.map((call) => call.opts.label),
      ["brief", "radius", "correctness", "security", "falsifiability", "delivery", "standards", "spec", "verify", "writeup"]
    );
    const without = await run(NEW_RUN, ARGS_NO_SPECS, same);
    assert.deepEqual(
      without.calls.map((call) => call.opts.label),
      ["brief", "radius", "correctness", "security", "falsifiability", "standards", "verify", "writeup"]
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

  it("returns verify, coverage and the writeup, and a failed writeup leaves it out without ending the run", async () => {
    const healthyRun = await run(NEW_RUN, ARGS_SPECS, same);
    assert.equal(healthyRun.outcome.value.report, "writeup output");
    assert.deepEqual(Object.keys(healthyRun.outcome.value).sort(), ["coverage", "delivery", "report", "verify"]);
    const failed = await run(NEW_RUN, ARGS_SPECS, fails("writeup", "throw"));
    assert.ok(!("report" in failed.outcome.value), "no report data when the writeup failed");
    assert.ok(failed.outcome.value.verify, "the verifier's entries still come back");
    assert.ok(failed.logs.some((line) => /writeup failed/.test(line)));
    const empty = await run(NEW_RUN, ARGS_SPECS, fails("writeup", "null"));
    assert.ok(!("report" in empty.outcome.value));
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

  it("carries PROMPTS and SCHEMAS unchanged", () => {
    const before = tablesOf(OLD_SRC);
    const after = tablesOf(NEW_SRC);
    const inheritedKeys = Object.keys(before.PROMPTS).filter((key) => !REMOVED_STEPS.includes(key));
    for (const key of inheritedKeys.filter((key) => !EXTENDED_PROMPTS.includes(key) && !SHORTENED_PROMPTS.includes(key))) assert.equal(after.PROMPTS[key], before.PROMPTS[key], `${key}: prompt differs`);
    assert.match(after.PROMPTS.spec, /without restating them/, "spec: the shortened instruction is missing");
    for (const key of SHORTENED_PROMPTS) assert.ok(changedLines(after.PROMPTS[key], before.PROMPTS[key]) <= MAX_SHORTENED_LINES, `${key}: too many lines differ`);
    for (const key of EXTENDED_PROMPTS) assert.ok(carriesEveryLine(after.PROMPTS[key], before.PROMPTS[key]), `${key}: the original prompt is not carried`);
    assert.deepEqual(withoutAddedFields(after.SCHEMAS), before.SCHEMAS);
    assert.deepEqual(Object.keys(after.SCHEMAS).filter((key) => key !== "report" && key !== "prove"), Object.keys(before.SCHEMAS));
    assert.ok(!("synthesis" in after.PROMPTS) && !("synthesis" in after.STEPS), "the prose synthesis step is gone");
    assert.deepEqual(Object.keys(after.PROMPTS).filter((key) => !inheritedKeys.includes(key)).sort(), ADDED_STEPS.slice().sort());
    assert.deepEqual(Object.keys(after.STEPS).sort(), Object.keys(after.PROMPTS).sort());
  });

  it("differs in meta only by name and the skill it names", () => {
    const before = tablesOf(OLD_SRC).meta;
    const after = tablesOf(NEW_SRC).meta;
    assert.equal(before.name, "review-engine");
    assert.equal(after.name, "review");
    assert.match(after.description, /Do not start it directly - run \/review/);
    assert.deepEqual(
      after.phases.map((phase) => phase.title),
      [...before.phases.map((phase) => phase.title).slice(0, 3), "Writeup"]
    );
  });
});
