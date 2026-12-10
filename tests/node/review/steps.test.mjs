// The one table that sets a model and an effort for every engine step.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import { withStep } from "./stepLabel.mjs";

const ENGINE_DIR = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review", "engine");
const TEMPLATE = readFileSync(join(ENGINE_DIR, "review.template.js"), "utf8");
const BUILT = readFileSync(join(ENGINE_DIR, "review.js"), "utf8");

const EFFORTS = ["low", "medium", "high", "xhigh", "max"];
const MODELS = ["haiku", "sonnet", "opus"];

function stepsOf(source) {
  const start = source.indexOf("const STEPS = {");
  assert.notEqual(start, -1, "no STEPS table");
  const end = source.indexOf("\n}\n", start);
  return JSON.parse(JSON.stringify(vm.runInNewContext(`(${source.slice(start + "const STEPS = ".length, end + 2)})`)));
}

const EXPECTED = {
  brief: ["haiku", undefined],
  radius: ["sonnet", "medium"],
  correctness: ["opus", "high"],
  security: ["opus", "high"],
  falsifiability: ["sonnet", "high"],
  standards: ["sonnet", "medium"],
  spec: ["sonnet", "high"],
  delivery: ["sonnet", "high"],
  verify: ["opus", "high"],
  prove: ["sonnet", "medium"],
  writeup: ["sonnet", "medium"],
};

describe("the engine's step table", () => {
  it("holds the chosen model and effort for every step", () => {
    const table = stepsOf(TEMPLATE);
    assert.deepEqual(Object.keys(table).sort(), Object.keys(EXPECTED).sort());
    for (const [name, [model, effort]] of Object.entries(EXPECTED)) {
      assert.equal(table[name].model, model, `${name}: model`);
      assert.equal(table[name].effort, effort, `${name}: effort`);
      assert.ok(MODELS.includes(table[name].model));
      if (effort) assert.ok(EFFORTS.includes(effort));
    }
    assert.ok(!("effort" in table.brief), "haiku takes no effort setting");
  });

  it("has an entry for every step the engine runs", () => {
    const table = stepsOf(TEMPLATE);
    const used = new Set([...TEMPLATE.matchAll(/\b(?:worker|required|optional|options)\('(\w+)'/g)].map((match) => match[1]));
    assert.ok(used.size >= 9, `found only ${[...used].join(", ")}`);
    for (const name of used) assert.ok(name in table, `${name} has no entry in the table`);
  });

  it("is carried unchanged into the built review.js, and is its only model setting", () => {
    assert.deepEqual(stepsOf(BUILT), stepsOf(TEMPLATE));
    assert.doesNotMatch(BUILT, /\bMODELS\b/);
    assert.doesNotMatch(TEMPLATE, /ARGS\.(model|effort)/);
  });

  it("is what each agent() call receives", async () => {
    const run = vm.runInThisContext(`(async function (args, agent, parallel, phase, log) {\n${BUILT.replace("export const meta", "const meta")}\n})`, {
      filename: "engine.js",
    });
    const calls = [];
    const agent = async (prompt, rawOpts) => {
    const opts = withStep(rawOpts);
      calls.push(opts);
      return opts.label === "verify" ? { codeReviewFindings: [] } : opts.label === "delivery" ? { specSourcesProvided: true, codeReviewDelivery: [] } : `${opts.label} output`;
    };
    const parallel = async (thunks) => Promise.all(thunks.map((thunk) => thunk()));
    await run({ runDir: "/tmp/run", root: "/work/repo", hasSpecs: true }, agent, parallel, () => {}, () => {});
    // prove runs only when the skill sets allowRun (tests/node/review/prove.test.mjs).
    assert.deepEqual(calls.map((c) => c.label).sort(), Object.keys(EXPECTED).filter((name) => name !== "prove").sort());
    for (const call of calls) {
      assert.equal(call.model, EXPECTED[call.label][0], `${call.label}: model`);
      assert.equal(call.effort, EXPECTED[call.label][1], `${call.label}: effort`);
    }
  });
});
