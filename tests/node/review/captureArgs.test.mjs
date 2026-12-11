// capture.mjs prints the args the engine is started with. They go to the Workflow tool as they are, so they must pass
// the engine's own argument check and name everything the caller gave capture.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, mkdirSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const here = dirname(fileURLToPath(import.meta.url));
const SKILL = join(here, "..", "..", "..", "agent_notes", "data", "skills", "review");
const CAPTURE = join(SKILL, "scripts", "capture.mjs");
const ENGINE = vm.runInThisContext(
  `(async function (args, agent, parallel, phase, log) {\n${readFileSync(join(SKILL, "engine", "review.js"), "utf8").replace("export const meta", "const meta")}\n})`,
  { filename: "engine.js" }
);

const roots = [];
after(() => {
  for (const root of roots) rmSync(root, { recursive: true, force: true });
});
const ENV = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1", GIT_TERMINAL_PROMPT: "0" };
const git = (cwd, ...args) => {
  const r = spawnSync("git", args, { cwd, encoding: "utf8", env: ENV });
  assert.equal(r.status, 0, r.stderr);
  return r.stdout.trim();
};

function repo() {
  const dir = realpathSync(mkdtempSync(join(tmpdir(), "review-capture-args-")));
  roots.push(dir);
  git(dir, "init", "-q", "-b", "main");
  for (const [k, v] of [["user.name", "T"], ["user.email", "t@example.invalid"], ["commit.gpgsign", "false"]]) git(dir, "config", k, v);
  writeFileSync(join(dir, "a.txt"), "one\n");
  writeFileSync(join(dir, "CONTRIBUTING.md"), "Keep it small.\n");
  git(dir, "add", "-A");
  git(dir, "commit", "-q", "-m", "base");
  git(dir, "checkout", "-q", "-b", "feature");
  writeFileSync(join(dir, "a.txt"), "one\ntwo\n");
  git(dir, "commit", "-qam", "change");
  return dir;
}
const capture = (cwd, extra = []) => {
  const r = spawnSync(process.execPath, [CAPTURE, "--base", "main", ...extra], { cwd, encoding: "utf8", env: ENV });
  return { ...r, json: JSON.parse(r.stdout) };
};

/** The engine with scripted agents: the argument check runs first, so any other outcome means the args were accepted. */
async function startEngine(args) {
  const agent = async (prompt, opts) => (opts.label === "verify" ? { codeReviewFindings: [] } : `${opts.label} output`);
  const parallel = async (thunks) => {
    const out = [];
    for (const thunk of thunks) out.push(await thunk());
    return out;
  };
  return ENGINE(args, agent, parallel, () => {}, () => {});
}

describe("capture's engine args", () => {
  it("are accepted by the engine as printed, as an object and as a JSON string", async () => {
    const dir = repo();
    const { json } = capture(dir);
    assert.deepEqual(Object.keys(json.args).sort(), ["hasSpecs", "partNotes", "parts", "root", "runDir", "securitySkill", "standards", "surface", "target"].filter((k) => k in json.args).sort());
    assert.equal(json.args.runDir, json.runDir);
    assert.equal(json.args.root, dir);
    assert.deepEqual(json.args.standards, []);
    assert.equal(json.args.target, json.target);
    for (const form of [json.args, JSON.stringify(json.args)]) {
      const result = await startEngine(form);
      assert.ok(result && typeof result === "object" && "verify" in result, "the engine ran to its result");
    }
  });

  it("the engine's own check rejects args without a runDir or a root, which is what makes the test above mean something", async () => {
    await assert.rejects(startEngine({ root: "/x" }), /review requires args/);
    await assert.rejects(startEngine({ runDir: "/x/y", root: "relative" }), /requires args\.root/);
  });

  it("carry what the caller gave capture: the plan text, standards files, target, no-commands and allow-run", async () => {
    const dir = repo();
    const scratch = realpathSync(mkdtempSync(join(tmpdir(), "review-capture-plan-")));
    roots.push(scratch);
    writeFileSync(join(scratch, "plan.md"), "Add a second line.\n");
    const standards = join(dir, "CONTRIBUTING.md");
    const { status, json } = capture(dir, ["--plan-file", join(scratch, "plan.md"), "--standards", standards, "--target", "#7", "--no-commands", "--allow-run"]);
    assert.equal(status, 0, JSON.stringify(json));
    assert.equal(json.args.plan, "Add a second line.\n");
    assert.deepEqual(json.args.standards, [standards]);
    assert.equal(json.args.target, "#7");
    assert.equal(json.args.noCommands, true);
    assert.equal(json.args.allowRun, true);
    assert.ok((await startEngine(json.args)).verify);
  });

  it("leave noCommands and allowRun out unless asked", () => {
    const { json } = capture(repo());
    assert.equal("noCommands" in json.args, false);
    assert.equal("allowRun" in json.args, false);
    assert.equal("plan" in json.args, false);
  });

  it("refuse a standards file that is missing, or outside the repository under review", () => {
    const dir = repo();
    const outside = join(realpathSync(mkdtempSync(join(tmpdir(), "review-capture-outside-"))), "S.md");
    roots.push(dirname(outside));
    writeFileSync(outside, "x");
    for (const bad of [join(dir, "NOPE.md"), outside, dir]) {
      const r = capture(dir, ["--standards", bad]);
      assert.equal(r.status, 2, bad);
      assert.equal(r.json.ok, false);
      assert.match(r.json.reason, /--standards/);
    }
  });
});
