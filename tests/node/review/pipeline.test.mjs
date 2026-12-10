// The review pipeline from capture to computed verdict, on synthetic repositories built from
// tests/fixtures/review. The engine runs with scripted agents, so no model is involved; the
// capture, the engine's wiring and the verdict are the real files.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import { CAPTURE_DIR } from "../../../agent_notes/data/skills/review/scripts/runDir.mjs";
import { withStep } from "./stepLabel.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const FIXTURES = join(here, "..", "..", "fixtures", "review");
const SKILL = join(here, "..", "..", "..", "agent_notes", "data", "skills", "review");
const CAPTURE = join(SKILL, "scripts", "capture.mjs");
const CHECK = join(SKILL, "scripts", "check.mjs");

const roots = [];
after(() => {
  for (const root of roots) rmSync(root, { recursive: true, force: true });
});

const GIT_ENV = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1", GIT_TERMINAL_PROMPT: "0" };

function git(cwd, ...args) {
  const result = spawnSync("git", args, { cwd, encoding: "utf8", env: GIT_ENV, timeout: 120_000 });
  assert.equal(result.status, 0, `git ${args.join(" ")}: ${result.stderr}`);
  return result.stdout.trim();
}

function commitFixture(repo, directory, message) {
  cpSync(join(FIXTURES, "repo", directory), repo, { recursive: true });
  git(repo, "add", "-A");
  git(repo, "commit", "-q", "-m", message);
  return git(repo, "rev-parse", "HEAD");
}

/** A repository on `feature`, one commit past `main`, built from the fixture files. */
function fixtureRepo() {
  const repo = realpathSync(mkdtempSync(join(tmpdir(), "review-pipeline-")));
  roots.push(repo);
  git(repo, "init", "-q", "-b", "main");
  git(repo, "config", "user.name", "Test");
  git(repo, "config", "user.email", "test@example.invalid");
  git(repo, "config", "commit.gpgsign", "false");
  const base = commitFixture(repo, "base", "base");
  git(repo, "checkout", "-q", "-b", "feature");
  const first = commitFixture(repo, "change-1", "extend the lot deadline");
  return { repo, base, first };
}

function capture(repo, args = []) {
  const result = spawnSync(process.execPath, [CAPTURE, ...args], { cwd: repo, encoding: "utf8", env: GIT_ENV, timeout: 120_000 });
  assert.equal(result.status, 0, result.stdout + result.stderr);
  const meta = JSON.parse(result.stdout);
  assert.notEqual(meta.ok, false, result.stdout);
  return meta;
}

const read = (dir, file) => readFileSync(join(dir, file), "utf8");

const ENGINE = vm.runInThisContext(
  `(async function (args, agent, parallel, phase, log) {\n${readFileSync(join(SKILL, "engine", "review.js"), "utf8").replace("export const meta", "const meta")}\n})`,
  { filename: "engine.js" }
);

/** Runs the real engine with scripted agents and writes its result as the procedure says. */
async function runEngine(runDir, args, { verify, failing = [] }) {
  const agent = async (prompt, rawOpts) => {
    const opts = withStep(rawOpts);
    if (failing.includes(opts.label)) throw new Error(`${opts.label} could not start`);
    if (opts.label === "verify") return verify;
    if (opts.label === "delivery") return { specSourcesProvided: true, codeReviewDelivery: [] };
    return `${opts.label} output`;
  };
  const parallel = async (thunks) => {
    const out = [];
    for (const thunk of thunks) out.push(await thunk());
    return out;
  };
  const root = JSON.parse(readFileSync(join(runDir, "meta.json"), "utf8")).root;
  const result = await ENGINE({ runDir, root, ...args }, agent, parallel, () => {}, () => {});
  mkdirSync(join(runDir, "out"), { recursive: true });
  writeFileSync(join(runDir, "out", "verify.json"), JSON.stringify(result.verify));
  writeFileSync(join(runDir, "out", "coverage.json"), JSON.stringify(result.coverage));
  if (result.delivery) writeFileSync(join(runDir, "out", "delivery.json"), JSON.stringify(result.delivery));
  return result;
}

const check = (...args) => spawnSync(process.execPath, [CHECK, ...args], { encoding: "utf8" });
const verifyFixture = (name) => JSON.parse(readFileSync(join(FIXTURES, "verdict", `${name}.verify.json`), "utf8"));

describe("branch mode on a fixture repository", () => {
  it("captures the branch against its derived base into a self-ignored run directory", () => {
    const { repo, first } = fixtureRepo();
    const meta = capture(repo);
    assert.equal(meta.baselineRule, "previous-commit");
    assert.equal(meta.runDir, join(repo, CAPTURE_DIR, meta.runId));
    for (const file of ["material.md", "diff.patch", "commits.txt", "changed-files.txt", "history.txt", "meta.json"]) {
      assert.ok(existsSync(join(meta.runDir, file)), `${file} missing`);
    }
    assert.equal(read(meta.runDir, "changed-files.txt"), "app/models/lot.rb\n");
    assert.ok(read(meta.runDir, "commits.txt").includes("extend the lot deadline"));
    assert.ok(read(meta.runDir, "diff.patch").includes("+  attr_reader :closes_at, :extended_until"));
    assert.equal(read(join(repo, CAPTURE_DIR), ".gitignore").trim(), "*");
    assert.equal(git(repo, "status", "--porcelain"), "");
    assert.equal(git(repo, "rev-parse", "HEAD"), first);
  });
});

describe("range mode on a fixture repository", () => {
  it("captures everything since the given ref", () => {
    const { repo, base } = fixtureRepo();
    commitFixture(repo, "change-2", "accept bids only on open lots");
    const meta = capture(repo, ["--base", base]);
    assert.deepEqual(read(meta.runDir, "changed-files.txt").trim().split("\n").sort(), ["app/models/bid.rb", "app/models/lot.rb"]);
    const commits = read(meta.runDir, "commits.txt");
    assert.ok(commits.includes("extend the lot deadline") && commits.includes("accept bids only on open lots"));
  });

  it("refuses a ref that does not resolve", () => {
    const { repo } = fixtureRepo();
    const result = spawnSync(process.execPath, [CAPTURE, "--base", "no-such-ref"], { cwd: repo, encoding: "utf8", env: GIT_ENV });
    assert.notEqual(result.status, 0);
    assert.equal(JSON.parse(result.stdout).ok, false);
  });
});

describe("the verdict of a whole run", () => {
  it("prints Not ready to merge for one confirmed blocking defect", async () => {
    const { repo } = fixtureRepo();
    const { runDir } = capture(repo);
    await runEngine(runDir, { hasSpecs: false }, { verify: verifyFixture("blocking") });
    assert.equal(check("findings", join(runDir, "out", "verify.json")).status, 0);
    const verdict = check("verdict", runDir);
    assert.equal(verdict.status, 0, verdict.stdout + verdict.stderr);
    assert.match(verdict.stdout, /^Not ready to merge: 1 blocking and 0 major finding\(s\) introduced by this change\./);
    assert.equal(read(runDir, "out/verdict.txt"), verdict.stdout);
  });

  it("prints Readiness not established when the Standards step fails", async () => {
    const { repo } = fixtureRepo();
    const { runDir } = capture(repo);
    const result = await runEngine(runDir, { hasSpecs: false }, { verify: verifyFixture("clean"), failing: ["standards"] });
    assert.deepEqual(result.coverage.failed.map((entry) => entry.step), ["standards"]);
    const verdict = check("verdict", runDir);
    assert.equal(verdict.status, 0, verdict.stdout + verdict.stderr);
    assert.equal(verdict.stdout.trim(), "Readiness not established: standards did not run (standards could not start).");
  });

  it("prints Ready to merge for a clean run and names both added dimensions", async () => {
    const { repo } = fixtureRepo();
    const { runDir } = capture(repo);
    await runEngine(runDir, { hasSpecs: false }, { verify: verifyFixture("clean") });
    const verdict = check("verdict", runDir);
    assert.equal(verdict.status, 0, verdict.stdout + verdict.stderr);
    assert.match(verdict.stdout, /^Ready to merge: .*examined .*standards/);
    assert.match(verdict.stdout, /spec not checked: no spec sources/);
  });

  it("writes standards and spec into coverage.json whether they ran, failed or were skipped", async () => {
    const { repo } = fixtureRepo();
    const { runDir } = capture(repo);
    const ran = await runEngine(runDir, { hasSpecs: true }, { verify: verifyFixture("clean") });
    const coverage = JSON.parse(read(runDir, "out/coverage.json"));
    assert.ok(coverage.ran.includes("standards") && coverage.ran.includes("spec"));
    assert.deepEqual(coverage, ran.coverage);

    await runEngine(runDir, { hasSpecs: false }, { verify: verifyFixture("clean") });
    const skipped = JSON.parse(read(runDir, "out/coverage.json"));
    assert.deepEqual(skipped.skipped.map((entry) => entry.step), ["delivery", "spec"]);

    await runEngine(runDir, { hasSpecs: true }, { verify: verifyFixture("clean"), failing: ["spec"] });
    const failed = JSON.parse(read(runDir, "out/coverage.json"));
    assert.deepEqual(failed.failed.map((entry) => entry.step), ["spec"]);
  });
});
