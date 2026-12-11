// What each step is told to read: no step is told to page through the whole material unless it needs
// the whole of it, the spec files are opened once, and a part reviewer does not read the other parts.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import { withStep } from "./stepLabel.mjs";

const SKILL = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");
const ENGINE_SRC = readFileSync(join(SKILL, "engine", "review.js"), "utf8");

const ENGINE = vm.runInThisContext(
  `(async function (args, agent, parallel, phase, log, pipeline) {\n${ENGINE_SRC.replace("export const meta", "const meta")}\n})`,
  { filename: "engine.js" }
);

const RUN = "/run";
const ROOT = "/work/repo";
const POINTER = /the review material in the file `[^`]*material\.md` \(([^)]*)\)/;

async function run(args) {
  const calls = [];
  const agent = async (prompt, rawOpts) => {
    const opts = withStep(rawOpts);
    calls.push({ prompt, opts });
    if (opts.label.startsWith("verify")) return { codeReviewFindings: [] };
    if (opts.label === "delivery") return { specSourcesProvided: true, codeReviewDelivery: [] };
    if (opts.label === "writeup") return { findings: [], questions: [], nits: [], dropped: { raised: 0, refuted: 0, answered: 0 } };
    return `${opts.label} output`;
  };
  const parallel = async (thunks) => Promise.all(thunks.map((thunk) => thunk()));
  const pipeline = async (items, fn) => Promise.all(items.map((item) => fn(item).catch(() => null)));
  await ENGINE({ runDir: RUN, root: ROOT, hasSpecs: true, ...args }, agent, parallel, () => {}, () => {}, pipeline);
  return calls;
}

const promptOf = (calls, label) => calls.find((call) => call.opts.label === label).prompt;
const pointerOf = (calls, label) => {
  const match = POINTER.exec(promptOf(calls, label));
  assert.ok(match, `${label}: no pointer to the material`);
  return match[1];
};

describe("what each step is told to read of the material", () => {
  it("tells no step to page through ALL of it", async () => {
    const calls = await run({});
    for (const call of calls.filter((c) => POINTER.test(c.prompt))) {
      assert.doesNotMatch(POINTER.exec(call.prompt)[1], /read ALL of it/, call.opts.label);
    }
  });

  it("keeps the spec sources out of the steps that do not judge a spec", async () => {
    const calls = await run({});
    for (const label of ["radius", "correctness", "security", "standards", "spec"]) {
      assert.match(pointerOf(calls, label), /every section except `## spec sources`/, label);
    }
    assert.match(pointerOf(calls, "falsifiability"), /Skip `## spec sources` and `## commits`/);
  });

  it("gives falsifiability the test hunks, found by Grep, and not the whole diff", async () => {
    const calls = await run({});
    const pointer = pointerOf(calls, "falsifiability");
    assert.match(pointer, /only the hunks of `## diff` that belong to a changed test file/);
    assert.match(pointer, /Grep for its `diff --git` line/);
  });

  it("gives delivery the spec sources in full and the diff by lookup", async () => {
    const calls = await run({});
    const pointer = pointerOf(calls, "delivery");
    assert.match(pointer, /read `## spec sources` in full/);
    assert.match(pointer, /never the whole diff/);
  });

  it("gives the brief the commits and changed files and a listing of the diff, and no history probes", async () => {
    const calls = await run({});
    const pointer = pointerOf(calls, "brief");
    assert.match(pointer, /`## commits`, `## changed files` and `## spec sources` in full/);
    assert.match(pointer, /only the hunks you need to say what a changed file is for/);
    assert.match(pointer, /Skip `## history probes`/);
  });

  it("gives every verify call the evidence for Scope, the diff of its own files and the cited ranges", async () => {
    const calls = await run({});
    const pointer = pointerOf(calls, "verify");
    assert.match(pointer, /for the Scope probe/);
    assert.match(pointer, /only for the files of the findings you carry/);
    assert.match(pointer, /only at the cited range/);
    assert.match(pointer, /`## spec sources` only when a finding begins `Spec:`/);
  });

  it("opens the full spec files only for a source that was cut", async () => {
    const calls = await run({});
    for (const label of ["delivery", "spec"]) {
      const prompt = promptOf(calls, label);
      assert.match(prompt, /only for a source whose section ends in a cut marker, its full spec file in `\/run\/specs\/`/, label);
      assert.doesNotMatch(prompt, /and the full spec files in/, label);
    }
  });

  it("tells a part reviewer to read its own part and not the diff or the spec sources of the whole change", async () => {
    const parts = [
      { n: 1, files: ["a/x.py"], lines: 500 },
      { n: 2, files: ["b/y.py"], lines: 400 },
    ];
    const calls = await run({ parts });
    for (const label of ["correctness 1/2", "security 2/2"]) {
      const prompt = promptOf(calls, label);
      assert.match(prompt, /its diff and its spec sources are not your input/, label);
      assert.match(prompt, /only to follow a call, a type or a value out of this part's hunks/, label);
      assert.doesNotMatch(prompt, /read any file of the repository freely/, label);
      assert.doesNotMatch(prompt, /open the full artefact files the material names/, label);
    }
  });
});
