// run-checks.sh: suite and lint runs of one repository never overlap, because PR worktrees share a test database.
// The "suite" here is a stub that writes start and end marks, with a pause between them, to a shared file.
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync, symlinkSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const RUN_CHECKS = path.join(HERE, "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts", "pr", "run-checks.sh");

const pauseFor = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const alive = (pid) => {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
};
const groupAlive = (pgid) => alive(-pgid);
async function until(what, test, ms = 8000) {
  const end = Date.now() + ms;
  while (!test()) {
    if (Date.now() > end) assert.fail(`timed out waiting for ${what}`);
    await pauseFor(30);
  }
}

function setup(t, config = {}, pauseMs = 700) {
  const dir = realpathSync(mkdtempSync(path.join(tmpdir(), "run-checks-lock-")));
  t.after(() => {
    // Nothing the test started outlives it.
    for (const pid of pidsIn(path.join(dir, "pids.txt"))) {
      try {
        process.kill(pid, "SIGKILL");
      } catch {
        /* already gone */
      }
    }
    rmSync(dir, { recursive: true, force: true });
  });
  const marks = path.join(dir, "marks.txt");
  const stub = path.join(dir, "suite.mjs");
  writeFileSync(
    stub,
    `import { appendFileSync } from "node:fs";
const [, , label, pause] = process.argv;
appendFileSync(${JSON.stringify(path.join(dir, "pids.txt"))}, process.pid + "\\n");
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
    suitePids: () => pidsIn(path.join(dir, "pids.txt")),
    locks: () => readdirSync(tmp).filter((f) => f.endsWith(".lock")),
    /** Starts run-checks.sh for a worktree called `name` (its number); resolves with status, stdout and stderr. */
    start(name, env = {}, detached = false) {
      const wt = path.join(dir, name);
      mkdirSync(wt, { recursive: true });
      const child = spawn("zsh", [RUN_CHECKS, "--same-repo", wt, path.join(dir, `logs-${name}`), cfg, "suite"], {
        env: { ...process.env, TMPDIR: tmp, RUN_CHECKS_POLL_SECONDS: "0.1", ...env },
        detached,
      });
      let stdout = "";
      let stderr = "";
      child.stdout.on("data", (d) => (stdout += d));
      child.stderr.on("data", (d) => (stderr += d));
      const done = new Promise((resolve) => child.on("close", (status, signal) => resolve({ status, signal, stdout, stderr })));
      return { child, done, logs: path.join(dir, `logs-${name}`) };
    },
  };
}

function pidsIn(file) {
  return existsSync(file) ? readFileSync(file, "utf8").split("\n").filter(Boolean).map(Number) : [];
}

/** The lock directory run-checks.sh uses for a config file: named after the cksum of its real path. */
function lockPathOf(s) {
  const key = spawnSync("sh", ["-c", `printf %s '${s.cfg}' | cksum | cut -d' ' -f1`], { encoding: "utf8" }).stdout.trim();
  return path.join(s.tmp, `agent-notes-review-checks-${key}.lock`);
}

/** A pid that is certainly not running. */
function deadPid() {
  const r = spawnSync("true");
  return r.pid;
}

test("two concurrent runs for one config are serial: the second waits, says so once, and starts after the first ended", async (t) => {
  const s = setup(t);
  s.writeConfig("x");
  const first = s.start("101");
  await until("the first suite to start", () => s.marksList().length > 0);
  const second = s.start("102");
  const [a, b] = await Promise.all([first.done, second.done]);
  assert.equal(a.status, 0);
  assert.equal(b.status, 0);
  assert.deepEqual(s.marksList(), ["start x", "end x", "start x", "end x"], "never start, start");
  assert.equal(b.stdout.match(/^waiting for the checks of PR #101$/gm)?.length, 1, b.stdout);
  assert.doesNotMatch(a.stdout, /waiting/);
  assert.match(readFileSync(path.join(second.logs, "suite.log"), "utf8"), /EXIT=0\n$/);
  assert.deepEqual(s.locks(), [], "the lock is released");
  assert.equal(b.stderr, "", "a waiter's stderr is clean (no `no such file` from a lock that went away)");
  assert.equal(a.stderr, "");
});

test("parallel_checks: true turns the lock off, so the runs overlap", async (t) => {
  const s = setup(t, { parallel_checks: true });
  s.writeConfig("p");
  const first = s.start("201");
  await until("the first suite to start", () => s.marksList().length > 0);
  const second = s.start("202");
  await Promise.all([first.done, second.done]);
  assert.deepEqual(s.marksList().slice(0, 2), ["start p", "start p"]);
  assert.equal(readdirSync(s.tmp).length, 0, "no lock was made");
});

test("after the wait limit the second run exits 4 with `checks not run`, writes a note, and leaves the holder's lock alone", async (t) => {
  const s = setup(t, {}, 2000);
  s.writeConfig("h");
  const holder = s.start("301");
  await until("the holder's suite to start", () => s.marksList().length > 0);
  const waiter = s.start("302", { RUN_CHECKS_WAIT_SECONDS: "1" });
  const b = await waiter.done;
  assert.equal(b.status, 4);
  assert.match(b.stdout, /waiting for the checks of PR #301/);
  assert.match(b.stdout, /checks not run: another run held the lock \(PR #301, pid \d+\)/);
  assert.match(readFileSync(path.join(waiter.logs, "checks-not-run.txt"), "utf8"), /^checks not run: another run held the lock/);
  assert.equal(s.locks().length, 1, "the holder still holds it");
  assert.equal((await holder.done).status, 0);
  assert.deepEqual(s.locks(), []);
  assert.deepEqual(s.marksList(), ["start h", "end h"], "the refused run ran nothing");
});

test("SIGTERM to the script kills the suite at once and releases the lock", async (t) => {
  const s = setup(t, {}, 20000);
  s.writeConfig("term");
  const holder = s.start("701");
  await until("the suite to start", () => s.marksList().includes("start term"));
  const [suitePid] = s.suitePids();
  assert.ok(alive(suitePid));
  const sent = Date.now();
  holder.child.kill("SIGTERM");
  const r = await holder.done;
  assert.equal(r.status, 143);
  assert.ok(Date.now() - sent < 4000, "the script did not wait for the suite to end by itself");
  await until("the suite to be gone", () => !alive(suitePid), 4000);
  assert.deepEqual(s.locks(), [], "the lock is released");
  assert.deepEqual(s.marksList(), ["start term"], "the suite never reached its end");
});

test("SIGKILL to the script leaves the suite running: the lock stays held, a second caller does not start, and it is free once the suite is gone", async (t) => {
  const s = setup(t, {}, 30000);
  s.writeConfig("orphan");
  const holder = s.start("801");
  await until("the suite to start", () => s.marksList().includes("start orphan"));
  const [suitePid] = s.suitePids();
  const lock = lockPathOf(s);
  await until("the lock to name its group", () => existsSync(path.join(lock, "pgid")) && readFileSync(path.join(lock, "pgid"), "utf8").trim() !== "");
  const pgid = Number(readFileSync(path.join(lock, "pgid"), "utf8"));
  process.kill(holder.child.pid, "SIGKILL");
  await holder.done;
  assert.ok(alive(suitePid), "the orphaned suite is still running");
  assert.ok(groupAlive(pgid));
  assert.deepEqual(s.locks().length, 1, "the killed script's lock is still there");

  // A second caller must not start a second suite while the first one lives.
  s.writeConfig("second", 100);
  const blocked = await s.start("802", { RUN_CHECKS_WAIT_SECONDS: "1" }).done;
  assert.equal(blocked.status, 4, blocked.stdout);
  assert.deepEqual(s.marksList(), ["start orphan"], "no second suite was started");

  // Once the orphan is gone the lock is stale: taken over at once.
  process.kill(-pgid, "SIGKILL");
  await until("the orphan to die", () => !alive(suitePid), 4000);
  const next = await s.start("803", { RUN_CHECKS_WAIT_SECONDS: "20" }).done;
  assert.equal(next.status, 0, next.stdout);
  assert.doesNotMatch(next.stdout, /waiting/);
  assert.deepEqual(s.marksList().slice(-2), ["start second", "end second"]);
});

test("a lock whose script and group are both gone is stale: the next run takes it over without waiting", async (t) => {
  const s = setup(t, {}, 20000);
  s.writeConfig("k");
  const holder = s.start("401", {}, true);
  await until("the suite to start", () => s.marksList().includes("start k"));
  process.kill(-holder.child.pid, "SIGKILL");
  const lock = lockPathOf(s);
  const pgid = Number(readFileSync(path.join(lock, "pgid"), "utf8"));
  process.kill(-pgid, "SIGKILL");
  await holder.done;
  await until("the suite to die", () => !groupAlive(pgid), 4000);
  assert.equal(s.locks().length, 1, "the killed run left its lock");
  s.writeConfig("after", 100);
  const r = await s.start("402", { RUN_CHECKS_WAIT_SECONDS: "20" }).done;
  assert.equal(r.status, 0, r.stdout);
  assert.doesNotMatch(r.stdout, /waiting/);
  assert.deepEqual(s.marksList().slice(-2), ["start after", "end after"]);
  assert.equal(r.stderr, "");
});

test("six starters on a lock whose holder is dead, twenty rounds: never two running at once, none refused", async (t) => {
  const rounds = await Promise.all(
    Array.from({ length: 20 }, async (_, round) => {
      const s = setup(t, {}, 60);
      s.writeConfig(`r${round}`);
      const lock = lockPathOf(s);
      mkdirSync(lock);
      writeFileSync(path.join(lock, "pid"), `${deadPid()}\n`);
      writeFileSync(path.join(lock, "lstart"), "Mon Jan  1 00:00:00 2001\n");
      writeFileSync(path.join(lock, "pr"), "PR #0\n");
      const runs = Array.from({ length: 6 }, (__, i) => s.start(`${900 + i}`, { RUN_CHECKS_WAIT_SECONDS: "60" }));
      const results = await Promise.all(runs.map((run) => run.done));
      return { s, results };
    }),
  );
  for (const { s, results } of rounds) {
    let running = 0;
    let most = 0;
    for (const mark of s.marksList()) {
      running += mark.startsWith("start") ? 1 : -1;
      most = Math.max(most, running);
    }
    assert.equal(most, 1, `two suites ran at once: ${s.marksList().join(", ")}`);
    assert.equal(s.marksList().length, 12, "all six ran");
    for (const r of results) {
      assert.equal(r.status, 0, r.stdout + r.stderr);
      assert.equal(r.stderr, "", "stderr is clean");
    }
    assert.deepEqual(s.locks(), []);
  }
});

test("a lock directory with no pid file is stale once it is older than the grace, and held before", async (t) => {
  const s = setup(t, {}, 100);
  s.writeConfig("g");
  const lock = lockPathOf(s);
  mkdirSync(lock);
  const young = await s.start("1001", { RUN_CHECKS_WAIT_SECONDS: "1", RUN_CHECKS_GRACE_SECONDS: "30" }).done;
  assert.equal(young.status, 4, "a lock that may be mid-creation is respected");
  assert.deepEqual(s.marksList(), []);
  // Back-date the lock past the grace instead of waiting for it to age.
  const past = new Date(Date.now() - 5000);
  utimesSync(lock, past, past);
  const old = await s.start("1002", { RUN_CHECKS_WAIT_SECONDS: "20", RUN_CHECKS_GRACE_SECONDS: "1" }).done;
  assert.equal(old.status, 0, old.stdout);
  assert.deepEqual(s.marksList(), ["start g", "end g"]);
  assert.equal(old.stderr, "");
});

test("a pid that was reused by another process does not hold the lock: the start time must match too", async (t) => {
  const s = setup(t, {}, 100);
  s.writeConfig("reuse");
  const lock = lockPathOf(s);
  mkdirSync(lock);
  // This test's own pid is alive, but it did not start when the lock says its holder did.
  writeFileSync(path.join(lock, "pid"), `${process.pid}\n`);
  writeFileSync(path.join(lock, "lstart"), "Mon Jan  1 00:00:00 2001\n");
  writeFileSync(path.join(lock, "pr"), "PR #0\n");
  const r = await s.start("1101", { RUN_CHECKS_WAIT_SECONDS: "20" }).done;
  assert.equal(r.status, 0, r.stdout);
  assert.deepEqual(s.marksList(), ["start reuse", "end reuse"]);
});

test("a command that runs longer than checksTimeoutSeconds is killed and reported as timed out; the lock is released", async (t) => {
  const s = setup(t, { checksTimeoutSeconds: 1 }, 20000);
  s.writeConfig("slow");
  const run = s.start("1201");
  const r = await run.done;
  assert.equal(r.status, 5, r.stdout + r.stderr);
  assert.match(r.stdout, /^checks timed out after 1 s \(suite\)$/m);
  const log = readFileSync(path.join(run.logs, "suite.log"), "utf8");
  assert.match(log, /checks timed out after 1 s\nEXIT=124\n$/);
  const [suitePid] = s.suitePids();
  await until("the suite to be gone", () => !alive(suitePid), 4000);
  assert.deepEqual(s.marksList(), ["start slow"]);
  assert.deepEqual(s.locks(), []);
});

test("a command that ignores TERM is killed after the kill grace and still reported as timed out", async (t) => {
  const s = setup(t, { checksTimeoutSeconds: 1 });
  const stub = path.join(s.dir, "stubborn.mjs");
  writeFileSync(stub, `import { appendFileSync } from "node:fs";\nprocess.on("SIGTERM", () => {});\nappendFileSync(${JSON.stringify(path.join(s.dir, "pids.txt"))}, process.pid + "\\n");\nsetInterval(() => {}, 1000);\n`);
  writeFileSync(s.cfg, JSON.stringify({ checksTimeoutSeconds: 1, suite: `node ${stub}` }));
  const started = Date.now();
  const run = s.start("1401", { RUN_CHECKS_KILL_GRACE_SECONDS: "1" });
  const r = await run.done;
  assert.equal(r.status, 5, r.stdout + r.stderr);
  assert.ok(Date.now() - started < 5000, "the kill grace of 1 s was used, not the default 5 s");
  assert.match(r.stdout, /^checks timed out after 1 s \(suite\)$/m);
  const [pid] = s.suitePids();
  assert.ok(!alive(pid), "the stubborn command is gone");
  assert.deepEqual(s.locks(), []);
});

test("a holder that is alive is never taken over, however long it has held the lock", async (t) => {
  const s = setup(t, { checksTimeoutSeconds: 3600 }, 2000);
  s.writeConfig("long");
  const holder = s.start("1301");
  await until("the holder's suite to start", () => s.marksList().length > 0);
  // Back-date the lock: age alone does not make it stale.
  const lock = lockPathOf(s);
  writeFileSync(path.join(lock, "started"), "1000000000\n");
  const waiter = await s.start("1302", { RUN_CHECKS_WAIT_SECONDS: "1" }).done;
  assert.equal(waiter.status, 4);
  assert.deepEqual(s.marksList(), ["start long"]);
  assert.equal((await holder.done).status, 0);
});

test("setup takes no lock, and two repositories (two config files) do not wait for each other", async (t) => {
  const s = setup(t, {}, 1500);
  s.writeConfig("a");
  const holder = s.start("601");
  await until("the holder's suite to start", () => s.marksList().length > 0);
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

// ── The takeover mutex: an fcntl lock on "<lock>.takeover", dropped by the kernel when its holder dies ─────────────────

/** A process that holds the takeover lock for `seconds` and prints "held" once it does. */
async function holdTakeover(t, s, seconds) {
  const file = `${lockPathOf(s)}.takeover`;
  writeFileSync(file, "");
  const holder = spawn("zsh", ["-c", `zmodload zsh/system; zmodload zsh/zselect; zsystem flock -t 5 -f fd ${JSON.stringify(file)} && print held && zselect -t ${seconds * 100}`], { stdio: ["ignore", "pipe", "ignore"] });
  t.after(() => holder.kill("SIGKILL"));
  let out = "";
  holder.stdout.on("data", (d) => (out += d));
  await until("the takeover lock to be held", () => out.includes("held"));
  return holder;
}

test("a lock directory that cannot be used fails at once with exit 2 and says so", async (t) => {
  const s = setup(t, {}, 100);
  s.writeConfig("u");
  const started = Date.now();
  const r = await s.start("1501", { TMPDIR: path.join(s.dir, "no-such-directory"), RUN_CHECKS_WAIT_SECONDS: "20" }).done;
  assert.equal(r.status, 2, r.stdout + r.stderr);
  assert.match(r.stdout, /^checks not run: the lock directory .*no-such-directory cannot be used \(missing or not writable\)$/m);
  assert.ok(Date.now() - started < 4000, "it did not wait out the limit");
  assert.deepEqual(s.marksList(), []);
});

test("a takeover lock held by a live process delays a starter at most RUN_CHECKS_WAIT_SECONDS, then it exits 4", async (t) => {
  const s = setup(t, {}, 100);
  s.writeConfig("m");
  await holdTakeover(t, s, 30);
  const started = Date.now();
  const r = await s.start("1502", { RUN_CHECKS_WAIT_SECONDS: "2" }).done;
  assert.equal(r.status, 4, r.stdout + r.stderr);
  assert.match(r.stdout, /checks not run: another run held the lock/);
  assert.ok(Date.now() - started < 4500, `took ${Date.now() - started} ms`);
  assert.deepEqual(s.marksList(), []);
  assert.deepEqual(s.locks(), []);
});

test("a holder killed while holding the takeover lock does not stall the next starter", async (t) => {
  const s = setup(t, {}, 100);
  s.writeConfig("k");
  const holder = await holdTakeover(t, s, 30);
  holder.kill("SIGKILL");
  await new Promise((resolve) => holder.on("exit", resolve));
  const started = Date.now();
  const r = await s.start("1503", { RUN_CHECKS_WAIT_SECONDS: "20" }).done;
  assert.equal(r.status, 0, r.stdout + r.stderr);
  assert.ok(Date.now() - started < 5000, `took ${Date.now() - started} ms`);
  assert.deepEqual(s.marksList(), ["start k", "end k"]);
});

test("TERM sent while a starter waits for the takeover lock ends it within seconds, not at the end of the wait", async (t) => {
  const s = setup(t, {}, 100);
  s.writeConfig("q");
  await holdTakeover(t, s, 30);
  const run = s.start("1504", { RUN_CHECKS_WAIT_SECONDS: "30" });
  await pauseFor(1000);
  const sent = Date.now();
  run.child.kill("SIGTERM");
  const r = await run.done;
  assert.equal(r.status, 143, r.stdout + r.stderr);
  assert.ok(Date.now() - sent < 3000, `ended ${Date.now() - sent} ms after TERM`);
  assert.deepEqual(s.marksList(), []);
});

test("a symbolic link where the takeover file belongs is refused with exit 2, and nothing is created at its target", async (t) => {
  const s = setup(t, {}, 100);
  s.writeConfig("l");
  const target = path.join(s.dir, "link-target");
  symlinkSync(target, `${lockPathOf(s)}.takeover`);
  const r = await s.start("1505", { RUN_CHECKS_WAIT_SECONDS: "20" }).done;
  assert.equal(r.status, 2, r.stdout + r.stderr);
  assert.match(r.stdout, /is a symbolic link/);
  assert.equal(existsSync(target), false, "nothing was created through the link");
  assert.deepEqual(s.marksList(), []);
});

test("a huge RUN_CHECKS_WAIT_SECONDS with the takeover lock free runs normally", async (t) => {
  const s = setup(t, {}, 100);
  s.writeConfig("h2");
  for (const [i, wait] of ["99999999999999999999999", "4000000000", "1e30"].entries()) {
    const r = await s.start(`160${i}`, { RUN_CHECKS_WAIT_SECONDS: wait }).done;
    assert.equal(r.status, 0, `${wait}: ${r.stdout}${r.stderr}`);
  }
  assert.equal(s.marksList().length, 6);
});
