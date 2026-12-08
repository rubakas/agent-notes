// The Standards and Spec steps the engine adds beside the five original dimensions.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const skill = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");
const SOURCE = readFileSync(join(skill, "engine", "review.js"), "utf8");
const SMELLS = readFileSync(join(skill, "SMELLS.md"), "utf8");

const RUN = vm.runInThisContext(
  `(async function (args, agent, parallel, phase, log) {\n${SOURCE.replace("export const meta", "const meta")}\n})`,
  { filename: "engine.js" }
);

const FINDINGS = { codeReviewFindings: [] };
const DELIVERY = { specSourcesProvided: true, codeReviewDelivery: [] };
const ARGS = { runDir: "/tmp/review.X1", plan: "Add the lot deadline.", hasSpecs: true };

async function run(args, answer = (label) => `${label} output`) {
  const calls = [];
  const agent = async (prompt, opts) => {
    calls.push({ prompt, opts });
    if (opts.label === "verify") return FINDINGS;
    if (opts.label === "delivery") return DELIVERY;
    return answer(opts.label);
  };
  const parallel = async (thunks) => {
    const out = [];
    for (const thunk of thunks) out.push(await thunk());
    return out;
  };
  const value = await RUN(args, agent, parallel, () => {}, () => {});
  const byLabel = (label) => calls.find((call) => call.opts.label === label);
  return { calls, value, byLabel };
}

describe("the standards and spec steps", () => {
  it("run as the reviewer and analyst agents, the rest as review-step", async () => {
    const { calls } = await run(ARGS);
    const agents = Object.fromEntries(calls.map((call) => [call.opts.label, call.opts.agentType]));
    assert.equal(agents.standards, "reviewer");
    assert.equal(agents.spec, "analyst");
    for (const label of ["brief", "radius", "correctness", "security", "falsifiability", "delivery", "verify", "synthesis"]) {
      assert.equal(agents[label], "review-step", label);
    }
  });

  it("run in the Review phase beside the other dimensions, and verify comes after both", async () => {
    const { calls } = await run(ARGS);
    const labels = calls.map((call) => call.opts.label);
    for (const label of ["standards", "spec"]) {
      assert.equal(calls[labels.indexOf(label)].opts.phase, "Review");
      assert.ok(labels.indexOf(label) < labels.indexOf("verify"), `${label} must finish before verify`);
    }
  });

  it("hand the standards step the smell baseline in full and the standards files", async () => {
    const { byLabel } = await run({ ...ARGS, standards: ["CODING_STANDARDS.md", "docs/style.md"] });
    const prompt = byLabel("standards").prompt;
    assert.ok(prompt.includes(SMELLS), "SMELLS.md must be pasted in full");
    assert.ok(prompt.includes("- CODING_STANDARDS.md\n- docs/style.md"));
    assert.ok(prompt.includes("You may run the repository's linter"));
  });

  it("say so when the repository has no standards files", async () => {
    const { byLabel } = await run(ARGS);
    assert.match(byLabel("standards").prompt, /no standards files were found/);
  });

  it("forbid every command on a fork pull request", async () => {
    const { byLabel } = await run({ ...ARGS, noCommands: true });
    const prompt = byLabel("standards").prompt;
    assert.match(prompt, /Run no command at all: no linter, no tests/);
    assert.doesNotMatch(prompt, /You may run the repository's linter/);
  });

  it("leave the spec step out when there are no spec sources, and say it was skipped", async () => {
    const { calls, value, byLabel } = await run({ ...ARGS, hasSpecs: false });
    assert.equal(calls.some((call) => call.opts.label === "spec"), false);
    assert.deepEqual(value.coverage.skipped.map((entry) => entry.step), ["delivery", "spec"]);
    assert.match(byLabel("verify").prompt, /The spec step did not run: no spec sources were provided/);
  });

  it("list both axes in the coverage of a clean run", async () => {
    const { value } = await run(ARGS);
    assert.ok(value.coverage.ran.includes("standards"));
    assert.ok(value.coverage.ran.includes("spec"));
    assert.deepEqual(value.coverage.failed, []);
  });

  it("degrade a failed standards step to a marker the verifier sees, and record the failure", async () => {
    const { value, byLabel } = await run(ARGS, (label) => {
      if (label === "standards") throw new Error("standards blew up");
      return `${label} output`;
    });
    assert.deepEqual(value.coverage.failed, [{ step: "standards", reason: "standards blew up" }]);
    assert.ok(!value.coverage.ran.includes("standards"));
    assert.match(byLabel("verify").prompt, /## standards unavailable/);
  });

  it("carry both outputs into the verify and synthesis prompts", async () => {
    const { byLabel } = await run(ARGS);
    const verify = byLabel("verify").prompt;
    assert.ok(verify.includes("Standards:\nstandards output"));
    assert.ok(verify.includes("Spec:\nspec output"));
    assert.match(byLabel("synthesis").prompt, /Label every finding with the dimension that produced it/);
  });
});
