// run-checks.sh: suite and lint runs of one repository never overlap, because PR worktrees share a test database.
// The "suite" here is a stub that writes start and end marks, with a pause between them, to a shared file.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const RUN_CHECKS = path.join(HERE, "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts", "pr", "run-checks.sh");

function setup(t, config = {}, pauseMs = 700) {
  const dir = realpathSync(mkdtempSync(path.join(tmpdir(), "run-checks-lock-")));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const marks = path.join(dir, "marks.txt");
  const stub = path.join(dir, "suite.mjs");
  writeFileSync(
    stub,
    `import { appendFileSync } from "node:fs";
const [, , label, pause] = process.argv;
appendFileSync(${JSON.stringify(marks)}, "start " + label + "\\n");
await new Promise((r) => setTimeout(r, Number(pause)));
appendFileSync(${JSON.stringify(marks)}, "end " + label + "\\n");
`,
  );
  const cfg = path.join(dir, "config.json");
  const tmp = path.join(dir, "tmp");
  mkdirSync(tmp);
  const writeConfig = (label, pause = pauseMs) => writeFileSync(cfg, JSON.stringify({ ...config, suite: `node ${stub} ${label} ${pause}` }));
  return {
    dir,
    marks,
    cfg,
    tmp,
    writeConfig,
    marksList: () => (existsSync(marks) ? readFileSync(marks, "utf8").split("\n").filter(Boolean) : []),
    /** Starts run-checks.sh for a worktree called `name` (its number); resolves with status and stdout. */
    start(name, env = {}, detached = false) {
      const wt = path.join(dir, name);
      mkdirSync(wt, { recursive: true });
      const child = spawn("zsh", [RUN_CHECKS, "--same-repo", wt, path.join(dir, `logs-${name}`), cfg, "suite"], {
        env: { ...process.env, TMPDIR: tmp, RUN_CHECKS_POLL_SECONDS: "0.1", ...env },
        detached,
      });
      let stdout = "";
      child.stdout.on("data", (d) => (stdout += d));
      const done = new Promise((resolve) => child.on("close", (status) => resolve({ status, stdout })));
      return { child, done, logs: path.join(dir, `logs-${name}`) };
    },
  };
}

const pauseFor = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

test("two concurrent runs for one config are serial: the second waits, says so once, and starts after the first ended", async (t) => {
  const s = setup(t);
  s.writeConfig("x");
  const first = s.start("101");
  await pauseFor(250);
  const second = s.start("102");
  const [a, b] = await Promise.all([first.done, second.done]);
  assert.equal(a.status, 0);
  assert.equal(b.status, 0);
  assert.deepEqual(s.marksList(), ["start x", "end x", "start x", "end x"], "never start, start");
  assert.equal(b.stdout.match(/^waiting for the checks of PR #101$/gm)?.length, 1, b.stdout);
  assert.doesNotMatch(a.stdout, /waiting/);
  assert.match(readFileSync(path.join(second.logs, "suite.log"), "utf8"), /EXIT=0\n$/);
  assert.deepEqual(readdirSync(s.tmp).filter((f) => f.endsWith(".lock")), [], "the lock is released");
});

test("parallel_checks: true turns the lock off, so the runs overlap", async (t) => {
  const s = setup(t, { parallel_checks: true });
  s.writeConfig("p");
  const first = s.start("201");
  await pauseFor(250);
  const second = s.start("202");
  await Promise.all([first.done, second.done]);
  assert.deepEqual(s.marksList().slice(0, 2), ["start p", "start p"]);
  assert.equal(readdirSync(s.tmp).length, 0, "no lock was made");
});

test("after the wait limit the second run exits 4 with `checks not run`, writes a note, and leaves the holder's lock alone", async (t) => {
  const s = setup(t, {}, 3000);
  s.writeConfig("h");
  const holder = s.start("301");
  await pauseFor(300);
  const waiter = s.start("302", { RUN_CHECKS_WAIT_SECONDS: "1" });
  const b = await waiter.done;
  assert.equal(b.status, 4);
  assert.match(b.stdout, /waiting for the checks of PR #301/);
  assert.match(b.stdout, /checks not run: another run held the lock \(PR #301, pid \d+\)/);
  assert.match(readFileSync(path.join(waiter.logs, "checks-not-run.txt"), "utf8"), /^checks not run: another run held the lock/);
  assert.equal(readdirSync(s.tmp).filter((f) => f.endsWith(".lock")).length, 1, "the holder still holds it");
  assert.equal((await holder.done).status, 0);
  assert.deepEqual(readdirSync(s.tmp).filter((f) => f.endsWith(".lock")), []);
  assert.deepEqual(s.marksList(), ["start h", "end h"], "the refused run ran nothing");
});

test("a lock whose holder was killed is stale: the next run takes it over without waiting out the limit", async (t) => {
  const s = setup(t, {}, 5000);
  s.writeConfig("k");
  const holder = s.start("401", {}, true);
  while (!s.marksList().includes("start k")) await pauseFor(50);
  process.kill(-holder.child.pid, "SIGKILL");
  await holder.done;
  assert.equal(readdirSync(s.tmp).filter((f) => f.endsWith(".lock")).length, 1, "the killed run left its lock");
  s.writeConfig("after", 100);
  const next = s.start("402", { RUN_CHECKS_WAIT_SECONDS: "20" });
  const r = await next.done;
  assert.equal(r.status, 0, r.stdout);
  assert.doesNotMatch(r.stdout, /waiting/);
  assert.deepEqual(s.marksList().slice(-2), ["start after", "end after"]);
});

test("a lock older than the config's checksTimeoutSeconds is stale even when its holder is alive", async (t) => {
  const s = setup(t, { checksTimeoutSeconds: 1 }, 3500);
  s.writeConfig("slow");
  const holder = s.start("501");
  await pauseFor(300);
  s.writeConfig("quick", 100);
  const waiter = s.start("502", { RUN_CHECKS_WAIT_SECONDS: "30" });
  const started = Date.now();
  const r = await waiter.done;
  assert.equal(r.status, 0, r.stdout);
  assert.ok(Date.now() - started < 3000, "took over after about a second, not after the holder finished");
  await holder.done;
});

test("setup takes no lock, and two repositories (two config files) do not wait for each other", async (t) => {
  const s = setup(t, {}, 1500);
  s.writeConfig("a");
  const holder = s.start("601");
  await pauseFor(300);
  const other = path.join(s.dir, "other.json");
  writeFileSync(other, JSON.stringify({ suite: `node ${path.join(s.dir, "suite.mjs")} b 100` }));
  const wt = path.join(s.dir, "602");
  mkdirSync(wt);
  const child = spawn("zsh", [RUN_CHECKS, "--same-repo", wt, path.join(s.dir, "logs-602"), other, "suite"], { env: { ...process.env, TMPDIR: s.tmp, RUN_CHECKS_POLL_SECONDS: "0.1" } });
  let out = "";
  child.stdout.on("data", (d) => (out += d));
  await new Promise((resolve) => child.on("close", resolve));
  assert.doesNotMatch(out, /waiting/);
  const setupRun = spawn("zsh", [RUN_CHECKS, "--same-repo", wt, path.join(s.dir, "logs-setup"), s.cfg, "setup"], { env: { ...process.env, TMPDIR: s.tmp } });
  const code = await new Promise((resolve) => setupRun.on("close", resolve));
  assert.equal(code, 0);
  await holder.done;
});
