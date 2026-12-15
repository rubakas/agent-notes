// state.mjs against a throwaway git repo: real git for ancestry, a stub `gh` for the PR list,
// and a logging `git` wrapper that proves only read commands are issued.
// STATE_SCRIPT points the suite at another copy of state.mjs (used to prove a test can fail).
import assert from "node:assert/strict";
import { execFileSync, spawn, spawnSync } from "node:child_process";
import { chmodSync, cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const STATE = process.env.STATE_SCRIPT ?? path.join(HERE, "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts", "pr", "state.mjs");
const REAL_GIT = execFileSync("which", ["git"], { encoding: "utf8" }).trim();

const GH_STUB = `#!/bin/sh
printf '%s\\n' "$*" >> "$STUB_LOG.gh"
case "$1 $2" in
  "pr list") cat "$STUB_DIR/pr-list.json" ;;
  "pr view") cat "$STUB_DIR/pr-view-$3.json" ;;
  "repo view") echo '{"nameWithOwner":"o/r"}' ;;
  *) echo "gh stub: unexpected: $*" >&2; exit 9 ;;
esac
`;
const GIT_WRAPPER = `#!/bin/sh
printf '%s\\n' "$*" >> "$STUB_LOG.git"
exec "$REAL_GIT" "$@"
`;

const git = (cwd, ...args) =>
  execFileSync(REAL_GIT, ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", ...args], {
    cwd,
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });

function buildTemplate() {
  const base = realpathSync(mkdtempSync(path.join(tmpdir(), "pr-review-test-template-")));
  process.on("exit", () => rmSync(base, { recursive: true, force: true }));
  const [origin, seed, root, bin, stub] = ["origin.git", "seed", "root", "bin", "stub"].map((n) => path.join(base, n));
  mkdirSync(bin);
  mkdirSync(stub);
  writeFileSync(path.join(bin, "gh"), GH_STUB);
  writeFileSync(path.join(bin, "git"), GIT_WRAPPER);
  chmodSync(path.join(bin, "gh"), 0o755);
  chmodSync(path.join(bin, "git"), 0o755);

  git(base, "init", "-q", "--bare", "-b", "develop", origin);
  git(base, "clone", "-q", origin, seed);
  writeFileSync(path.join(seed, "base.txt"), "base");
  git(seed, "add", "-A");
  git(seed, "commit", "-q", "-m", "base");
  git(seed, "push", "-q", "origin", "develop");
  git(base, "clone", "-q", origin, root);
  const baseSha = git(seed, "rev-parse", "HEAD").trim();
  return { base, baseSha };
}

// The repositories every test starts from are built once, then copied; the copies' origin URL is pointed at the copy's own
// bare repository. Nothing here reads that URL: the scripts under test fetch from `origin` whatever it is.
let template;

function makeEnv(t, config = {}) {
  template ??= buildTemplate();
  const base = realpathSync(mkdtempSync(path.join(tmpdir(), "pr-review-test-")));
  t.after(() => rmSync(base, { recursive: true, force: true }));
  cpSync(template.base, base, { recursive: true, preserveTimestamps: true });
  const [origin, seed, root, bin, stub] = ["origin.git", "seed", "root", "bin", "stub"].map((n) => path.join(base, n));
  git(seed, "remote", "set-url", "origin", origin);
  git(root, "remote", "set-url", "origin", origin);
  const baseSha = template.baseSha;

  const cfgFile = path.join(base, "config.json");
  writeFileSync(cfgFile, JSON.stringify({ maxPerTick: 3, includeDrafts: false, ...config }));

  let counter = 0;
  const env = {
    base,
    root,
    baseSha,
    cfgFile,
    stub,
    stateFile: path.join(root, "tmp", "pr-review", "state.json"),
    indexFile: path.join(root, "tmp", "pr-review", "INDEX.md"),
    // A new commit on top of `parent`; pushed as the PR head when `pull` is given.
    commit(parent, label, pull) {
      git(seed, "checkout", "-q", "--detach", parent);
      counter += 1;
      writeFileSync(path.join(seed, `${label}-${counter}.txt`), label);
      git(seed, "add", "-A");
      git(seed, "commit", "-q", "-m", label);
      const sha = git(seed, "rev-parse", "HEAD").trim();
      if (pull) env.pushPull(pull, sha);
      return sha;
    },
    pushPull(n, sha) {
      git(seed, "push", "-q", "-f", "origin", `${sha}:refs/pull/${n}/head`);
    },
    setList(list) {
      writeFileSync(path.join(stub, "pr-list.json"), JSON.stringify(list));
    },
    setView(pr) {
      writeFileSync(path.join(stub, `pr-view-${pr.number}.json`), JSON.stringify({ state: "OPEN", ...pr }));
    },
    run(args, extraEnv = {}) {
      const r = spawnSync(process.execPath, [STATE, ...args], { encoding: "utf8", env: envFor(extraEnv) });
      return { ...r, json: parse(r.stdout) };
    },
    runAsync(args) {
      return new Promise((resolve) => {
        const child = spawn(process.execPath, [STATE, ...args], { env: envFor({}) });
        let stdout = "";
        let stderr = "";
        child.stdout.on("data", (d) => (stdout += d));
        child.stderr.on("data", (d) => (stderr += d));
        child.on("close", (status) => resolve({ status, stdout, stderr, json: parse(stdout) }));
      });
    },
    scan: () => env.run(["scan", "--repo-root", root, "--config", cfgFile]),
    cmd: (...args) => env.run([...args, "--repo-root", root, "--config", cfgFile]),
    readState: () => JSON.parse(readFileSync(env.stateFile, "utf8")),
    gitLog: () => readLog(`${path.join(base, "calls")}.git`),
    ghLog: () => readLog(`${path.join(base, "calls")}.gh`),
  };
  function envFor(extra) {
    return {
      ...process.env,
      HOME: path.join(base, "home"),
      PATH: `${bin}:${process.env.PATH}`,
      STUB_DIR: stub,
      STUB_LOG: path.join(base, "calls"),
      REAL_GIT,
      ...extra,
    };
  }
  return env;
}

const parse = (text) => {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
};
const readLog = (file) => (existsSync(file) ? readFileSync(file, "utf8").split("\n").filter(Boolean) : []);

const pr = (number, head, extra = {}) => ({
  number,
  headRefOid: head,
  baseRefName: "develop",
  headRefName: `feature/${number}`,
  isDraft: false,
  title: `PR ${number}`,
  author: { login: "alice" },
  updatedAt: "2026-01-01T00:00:00Z",
  isCrossRepository: false,
  ...extra,
});

let runDirs = 0;
/** The run directory finish.mjs leaves: the report path and the verdict line, in files. */
const finishedRun = (env, report = "/r.md", verdict = "Ready to merge") => {
  runDirs += 1;
  const dir = path.join(env.base, `run-${runDirs}`);
  mkdirSync(path.join(dir, "out"), { recursive: true });
  writeFileSync(path.join(dir, "out", "report-path.txt"), `${report}\n`);
  writeFileSync(path.join(dir, "out", "verdict.txt"), `${verdict}\n`);
  return dir;
};
const done = (env, number, head, report, verdict) => env.cmd("done", String(number), head, "--run-dir", finishedRun(env, report, verdict));

const reviewOnce = (env, number, head, report = "/r.md", verdict = "Ready to merge") => {
  assert.equal(env.cmd("begin", String(number), head).status, 0);
  const result = done(env, number, head, report, verdict);
  assert.equal(result.status, 0, result.stderr);
};

test("a PR not in the state is new: full review from the merge-base", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head)]);
  const r = env.scan();
  assert.equal(r.status, 0, r.stderr);
  assert.equal(r.json.review.length, 1);
  assert.deepEqual(
    { mode: r.json.review[0].mode, kind: r.json.review[0].kind, reviewBase: r.json.review[0].reviewBase, head: r.json.review[0].head },
    { mode: "full", kind: "new", reviewBase: env.baseSha, head },
  );
});

test("an updated head that descends from the reviewed one is a delta from the old head", (t) => {
  const env = makeEnv(t);
  const head1 = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head1)]);
  assert.equal(env.scan().status, 0);
  reviewOnce(env, 1, head1, "/reports/one.md", "Not ready");

  const head2 = env.commit(head1, "a2", 1);
  env.setList([pr(1, head2)]);
  const r = env.scan();
  assert.equal(r.status, 0, r.stderr);
  const item = r.json.review[0];
  assert.equal(item.mode, "delta");
  assert.equal(item.kind, "updated");
  assert.equal(item.reviewBase, head1);
  assert.equal(item.mergeBase, env.baseSha);
  assert.equal(item.previousReport, "/reports/one.md");
  assert.equal(item.previousVerdict, "Not ready");
});

test("a force-push to a non-descendant is rewritten: reviewed from the merge-base", (t) => {
  const env = makeEnv(t);
  const head1 = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head1)]);
  assert.equal(env.scan().status, 0);
  reviewOnce(env, 1, head1);

  const head2 = env.commit(env.baseSha, "rewrite", 1);
  env.setList([pr(1, head2)]);
  const r = env.scan();
  assert.equal(r.status, 0, r.stderr);
  const item = r.json.review[0];
  assert.equal(item.mode, "rewritten");
  assert.equal(item.kind, "rewritten");
  assert.equal(item.reviewBase, env.baseSha);
  assert.equal(item.previousHead, head1);
});

test("an old head that is gone from the repository is treated as rewritten, with a note", (t) => {
  const env = makeEnv(t);
  const head1 = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head1)]);
  assert.equal(env.scan().status, 0);
  reviewOnce(env, 1, head1);
  const state = env.readState();
  state.prs["1"].lastReviewedHead = "1".repeat(40);
  writeFileSync(env.stateFile, JSON.stringify(state));

  const r = env.scan();
  assert.equal(r.json.review[0].mode, "rewritten");
  assert.match(r.json.review[0].note, /not in the repository/);
});

test("same head with a newer updatedAt is comments-only: recorded once, not reviewed", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head)]);
  assert.equal(env.scan().status, 0);
  reviewOnce(env, 1, head);

  env.setList([pr(1, head)]);
  const quiet = env.scan();
  assert.deepEqual([quiet.json.review, quiet.json.commentsOnly], [[], []]);

  env.setList([pr(1, head, { updatedAt: "2026-01-02T00:00:00Z" })]);
  const r = env.scan();
  assert.deepEqual(r.json.review, []);
  assert.deepEqual(r.json.commentsOnly, [{ number: "1", head, updatedAt: "2026-01-02T00:00:00Z" }]);
  assert.equal(env.readState().prs["1"].commentsOnlyAt, "2026-01-02T00:00:00Z");

  assert.deepEqual(env.scan().json.commentsOnly, []);
});

test("a draft is skipped unless includeDrafts is set", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head, { isDraft: true })]);
  const r = env.scan();
  assert.deepEqual(r.json.review, []);
  assert.deepEqual(r.json.skipped, [{ number: "1", reason: "draft" }]);

  writeFileSync(env.cfgFile, JSON.stringify({ maxPerTick: 3, includeDrafts: true }));
  assert.equal(env.scan().json.review.length, 1);
});

test("a closed PR that still has a worktree is listed with its cleanup command", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head)]);
  assert.equal(env.scan().status, 0);
  reviewOnce(env, 1, head);
  mkdirSync(path.join(env.root, ".worktrees", "1"), { recursive: true });
  mkdirSync(path.join(env.root, ".worktrees", "9"), { recursive: true }); // no state entry at all
  mkdirSync(path.join(env.root, ".worktrees", "scratch"), { recursive: true }); // not a PR

  env.setList([]);
  const r = env.scan();
  assert.deepEqual(
    r.json.closed.map((c) => c.number),
    ["1", "9"],
  );
  assert.equal(r.json.closed[0].cleanup, `git -C '${env.root}' worktree remove '${path.join(env.root, ".worktrees", "1")}'`);
  assert.equal(env.readState().prs["1"].status, "closed");

  assert.equal(env.cmd("index").status, 0);
  const index = readFileSync(env.indexFile, "utf8");
  assert.match(index, /worktree remove '.*\.worktrees\/1'`/);
});

test("a PR beyond gh's list cap is not reported closed", (t) => {
  const env = makeEnv(t, { maxPerTick: 1 });
  const head = env.commit(env.baseSha, "a1", 1);
  const fake = (n) => pr(n, n.toString(16).padStart(40, "0"));
  env.setList([pr(1, head), ...Array.from({ length: 99 }, (_, i) => fake(i + 2))]);
  assert.equal(env.cmd("fail", "500", "old-one").status, 0);
  mkdirSync(path.join(env.root, ".worktrees", "500"), { recursive: true });
  const r = env.scan();
  assert.equal(r.json.truncated, true);
  assert.deepEqual(r.json.closed, []);
});

test("maxPerTick caps the reviews and lists the rest as waiting", (t) => {
  const env = makeEnv(t, { maxPerTick: 2 });
  const heads = [1, 2, 3, 4].map((n) => env.commit(env.baseSha, `p${n}`, n));
  env.setList(heads.map((h, i) => pr(i + 1, h)));
  const r = env.scan();
  assert.deepEqual(
    r.json.review.map((x) => x.number),
    ["1", "2"],
  );
  assert.deepEqual(
    r.json.waiting.map((x) => x.number),
    ["3", "4"],
  );
  assert.match(r.json.waiting[0].reason, /maxPerTick is 2/);
  // Waiting PRs were not fetched or touched.
  assert.equal(env.readState().prs["3"], undefined);
});

test("a PR with a live lock is skipped and begin refuses it", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head)]);
  assert.equal(env.cmd("begin", "1", head).status, 0);

  const r = env.scan();
  assert.deepEqual(r.json.review, []);
  assert.equal(r.json.locked.length, 1);
  assert.equal(r.json.locked[0].number, "1");
  assert.deepEqual(r.json.staleLocks, []);

  const again = env.cmd("begin", "1", head);
  assert.equal(again.status, 3);
  assert.match(again.stderr, /locked since/);
});

test("a lock older than 3 hours is reported as stale, not taken over", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head)]);
  assert.equal(env.cmd("begin", "1", head).status, 0);
  const state = env.readState();
  state.prs["1"].lock.startedAt = new Date(Date.now() - 4 * 60 * 60 * 1000).toISOString();
  writeFileSync(env.stateFile, JSON.stringify(state));

  const r = env.scan();
  assert.deepEqual(r.json.review, []);
  assert.deepEqual(r.json.locked, []);
  assert.equal(r.json.staleLocks.length, 1);
  assert.ok(r.json.staleLocks[0].ageMinutes >= 239);

  const begin = env.cmd("begin", "1", head);
  assert.equal(begin.status, 3);
  assert.match(begin.stderr, /stale/);
  assert.equal(env.readState().prs["1"].lock.head, head, "the stale lock is still there");

  assert.equal(env.cmd("fail", "1", "stale-lock").status, 0);
  assert.equal(env.scan().json.review.length, 1);
});

test("done records the review and index rewrites INDEX.md", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head, { title: "Fix | pipe" })]);
  assert.equal(env.scan().status, 0);

  assert.equal(done(env, "1", head, "/r.md", "ok").status, 3, "done needs a lock");
  assert.equal(env.cmd("begin", "1", head).status, 0);
  assert.equal(done(env, "1", "a".repeat(40), "/r.md", "ok").status, 3, "done needs the locked head");
  assert.equal(done(env, "1", head, "/r.md", "").status, 1, "an empty verdict file is refused");
  assert.equal(env.cmd("done", "1", head).status, 1, "done without --run-dir is refused");
  assert.equal(env.cmd("done", "1", head, "--run-dir", path.join(env.base, "nowhere")).status, 1, "a missing run directory is refused");
  const finished = done(env, "1", head, "/tmp/p/1-review/report.md", "Verdict: not ready | 2 blockers");
  assert.equal(finished.status, 0, finished.stderr);

  const entry = env.readState().prs["1"];
  assert.equal(entry.lastReviewedHead, head);
  assert.equal(entry.lock, undefined);
  assert.equal(entry.status, "reviewed");

  const idx = env.cmd("index");
  assert.equal(idx.status, 0, idx.stderr);
  const text = readFileSync(env.indexFile, "utf8");
  assert.match(text, new RegExp(`\\| #1 \\| Fix \\\\\\| pipe \\| ${head.slice(0, 8)} \\| Verdict: not ready \\\\\\| 2 blockers \\| /tmp/p/1-review/report.md \\|`));

  // A second index run replaces the file, it does not append.
  env.cmd("fail", "1", "later-failure");
  env.cmd("index");
  const again = readFileSync(env.indexFile, "utf8");
  assert.equal(again.match(/^\| #1 /gm).length, 1);
  assert.match(again, /failed: later-failure/);
});

test("suite-pending is listed on the next scan until a clean review clears it", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head)]);
  assert.equal(env.scan().status, 0);
  assert.equal(env.cmd("begin", "1", head).status, 0);
  assert.equal(env.cmd("suite-pending", "1").status, 0);
  assert.equal(done(env, "1", head, "/r.md", "ok").status, 0);
  assert.equal(env.readState().prs["1"].status, "suite-pending");

  const r = env.scan();
  assert.deepEqual(r.json.review, []);
  assert.equal(r.json.suitePending.length, 1);
  const { runChecks, ...rest } = r.json.suitePending[0];
  assert.deepEqual({ ...rest, runDir: typeof rest.runDir }, { number: "1", head, report: "/r.md", runDir: "string", fork: false });
  assert.equal(runChecks[1], "--same-repo");

  assert.equal(env.cmd("begin", "1", head).status, 0);
  assert.equal(done(env, "1", head, "/r.md", "ok").status, 0);
  assert.deepEqual(env.scan().json.suitePending, []);
  assert.equal(env.cmd("suite-pending", "77").status, 1, "unknown PR");
});

test("a failed review releases the lock and the PR is picked up again", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head)]);
  assert.equal(env.scan().status, 0);
  assert.equal(env.cmd("begin", "1", head).status, 0);
  assert.equal(env.cmd("fail", "1", "worktree-dirty").status, 0);
  const entry = env.readState().prs["1"];
  assert.equal(entry.lock, undefined);
  assert.equal(entry.error, "worktree-dirty");
  const r = env.scan();
  assert.equal(r.json.review[0].mode, "full");
});

test("select classifies one PR, ignoring drafts and the cap", (t) => {
  const env = makeEnv(t, { maxPerTick: 1 });
  const head1 = env.commit(env.baseSha, "a1", 1);
  const view = pr(1, head1, { isDraft: true });
  env.setView(view);
  const first = env.cmd("select", "1");
  assert.equal(first.status, 0, first.stderr);
  assert.equal(first.json.review[0].mode, "full");
  assert.equal(first.json.review[0].isDraft, true);
  reviewOnce(env, 1, head1);

  env.setView(view);
  const same = env.cmd("select", "1");
  assert.equal(same.json.review[0].kind, "re-review");
  assert.equal(same.json.review[0].mode, "full");

  const head2 = env.commit(head1, "a2", 1);
  env.setView(pr(1, head2));
  assert.equal(env.cmd("select", "1").json.review[0].mode, "delta");
});

test("invalid input is refused before anything is written or run", (t) => {
  const env = makeEnv(t);
  const sha = "a".repeat(40);
  const bad = [
    ["begin", "abc", sha],
    ["begin", "0", sha],
    ["begin", "1; rm -rf x", sha],
    ["begin", "-1", sha],
    ["begin", "1", "zzzz".repeat(10)],
    ["begin", "1", "abc123"],
    ["begin", "1", `${sha}; echo`],
    ["done", "x", sha, "--run-dir", "/nowhere"],
    ["done", "1", "not-hex", "--run-dir", "/nowhere"],
    ["fail", "1x", "why-not"],
    ["fail", "1", "free text with spaces"],
    ["fail", "1", "'; rm -rf x"],
    ["suite-pending", "../2"],
    ["select", "12abc"],
    ["begin", "1"],
  ];
  for (const args of bad) {
    const r = env.cmd(...args);
    assert.equal(r.status, 1, `${args.join(" ")} should be refused: ${r.stderr}`);
  }
  assert.equal(existsSync(env.stateFile), false, "no state file for refused input");
  assert.deepEqual(env.gitLog(), [], "git was never run");
  assert.deepEqual(env.ghLog(), [], "gh was never run");
});

test("bad data from gh is skipped, not passed to git", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head), pr(2, "not-a-sha"), pr(3, head, { baseRefName: "--upload-pack=x" })]);
  const r = env.scan();
  assert.deepEqual(
    r.json.review.map((x) => x.number),
    ["1"],
  );
  assert.equal(r.json.skipped.length, 2);
  assert.ok(env.gitLog().every((line) => !line.includes("upload-pack")));
});

test("the state file is written by rename, leaves no temp files and survives a stale one", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  const dir = path.dirname(env.stateFile);
  mkdirSync(dir, { recursive: true });
  writeFileSync(`${env.stateFile}.99999.tmp`, "{ half a wri"); // a crashed writer's leftover

  assert.equal(env.cmd("begin", "1", head).status, 0);
  const inode1 = statSync(env.stateFile).ino;
  assert.equal(env.cmd("fail", "1", "xx").status, 0);
  const inode2 = statSync(env.stateFile).ino;
  assert.notEqual(inode1, inode2, "each write replaces the file by rename");
  assert.deepEqual(
    readdirSync(dir).filter((f) => f.endsWith(".tmp") && !f.includes("99999")),
    [],
  );
  assert.equal(JSON.parse(readFileSync(env.stateFile, "utf8")).prs["1"].status, "failed");
  assert.equal(existsSync(path.join(dir, "state.lock")), false, "the write lock is released");
});

test("a corrupt state file stops the run and is left as it was", (t) => {
  const env = makeEnv(t);
  mkdirSync(path.dirname(env.stateFile), { recursive: true });
  writeFileSync(env.stateFile, "{not json");
  const r = env.cmd("begin", "1", "a".repeat(40));
  assert.equal(r.status, 2);
  assert.equal(readFileSync(env.stateFile, "utf8"), "{not json");
});

test("parallel writers do not lose each other's updates", async (t) => {
  const env = makeEnv(t);
  const numbers = Array.from({ length: 8 }, (_, i) => String(i + 1));
  const results = await Promise.all(numbers.map((n) => env.runAsync(["begin", n, n.repeat(40), "--repo-root", env.root])));
  assert.deepEqual(
    results.map((r) => r.status),
    numbers.map(() => 0),
  );
  assert.deepEqual(Object.keys(env.readState().prs).sort(), numbers);
});

test("without a config for the repository the scan stops", (t) => {
  const env = makeEnv(t);
  env.setList([]);
  const r = env.run(["scan", "--repo-root", env.root]);
  assert.equal(r.status, 2);
  assert.match(r.stderr, /no config for this repository: .*\/home\/\.config\/agent-notes\/review\/repos\/o__r\.json/);
  assert.match(r.stderr, /init-config --repo-root/, "names the command that creates it");
});

test("init-config writes the template at the default path, with suite, lint and setup empty, and no comments", (t) => {
  const env = makeEnv(t);
  const r = env.run(["init-config", "--repo-root", env.root]);
  assert.equal(r.status, 0, r.stderr);
  const file = path.join(env.base, "home", ".config", "agent-notes", "review", "repos", "o__r.json");
  assert.equal(r.json.config, file);
  const text = readFileSync(file, "utf8");
  const cfg = JSON.parse(text);
  assert.deepEqual([cfg.setup, cfg.suite, cfg.lint], [[], "", []]);
  assert.deepEqual([cfg.includeDrafts, cfg.runChecksOnForks, cfg.maxPerTick], [false, false, 3]);
  assert.deepEqual(r.json.defaultBranch, { value: "develop", detected: true });
  assert.equal(cfg.defaultBranch, "develop");
  assert.doesNotMatch(text, /\/\/|\/\*/);
  assert.deepEqual(r.json.fill.map((f) => f.field), ["setup", "suite", "lint"]);
  env.setList([]);
  assert.equal(env.run(["scan", "--repo-root", env.root]).status, 0, "the template loads");
});

test("init-config never overwrites a config, and --config names another place", (t) => {
  const env = makeEnv(t);
  const mine = path.join(env.base, "mine.json");
  writeFileSync(mine, '{"suite":"make test"}');
  const refused = env.run(["init-config", "--repo-root", env.root, "--config", mine]);
  assert.equal(refused.status, 1);
  assert.match(refused.stderr, /already exists/);
  assert.equal(readFileSync(mine, "utf8"), '{"suite":"make test"}');
  const other = path.join(env.base, "elsewhere", "o__r.json");
  assert.equal(env.run(["init-config", "--repo-root", env.root, "--config", other]).status, 0);
  assert.ok(existsSync(other));
});

test("a config file that does not exist stops the scan and names its path", (t) => {
  const env = makeEnv(t);
  env.setList([]);
  const missing = path.join(env.base, "repos", "o__r.json");
  const r = env.run(["scan", "--repo-root", env.root, "--config", missing]);
  assert.equal(r.status, 2);
  assert.ok(r.stderr.includes(`no config for this repository: ${missing}`), r.stderr);
});

test("an explicit false is the only same-repository value: missing, null and strings are forks", (t) => {
  const env = makeEnv(t, { maxPerTick: 10 });
  const values = [
    [1, { isCrossRepository: false }, false],
    [2, { isCrossRepository: true }, true],
    [3, { isCrossRepository: undefined }, true],
    [4, { isCrossRepository: null }, true],
    [5, { isCrossRepository: "false" }, true],
    [6, { isCrossRepository: 0 }, true],
  ];
  const heads = values.map(([n]) => env.commit(env.baseSha, `p${n}`, n));
  env.setList(values.map(([n, extra], index) => pr(n, heads[index], extra)));
  const scan = env.scan();
  assert.equal(scan.status, 0, scan.stderr);
  const flagOf = Object.fromEntries(scan.json.review.map((entry) => [entry.number, [entry.fork, entry.runChecks[1]]]));
  assert.deepEqual(flagOf, {
    1: [false, "--same-repo"],
    2: [true, "--fork"],
    3: [true, "--fork"],
    4: [true, "--fork"],
    5: [true, "--fork"],
    6: [true, "--fork"],
  });

  env.setView(pr(3, heads[2], { isCrossRepository: undefined }));
  const selected = env.cmd("select", "3");
  assert.equal(selected.json.review[0].fork, true);
  assert.equal(selected.json.review[0].runChecks[1], "--fork");
  env.setView(pr(1, heads[0]));
  assert.equal(env.cmd("select", "1").json.review[0].runChecks[1], "--same-repo");
});

test("the run-checks argv names the script, the worktree, the logs and the config", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head)]);
  const [entry] = env.scan().json.review;
  assert.deepEqual(entry.runChecks.slice(2), [
    path.join(env.root, ".worktrees", "1"),
    path.join(env.root, "tmp", "1-review", head.slice(0, 8), "checks"),
    env.cfgFile,
  ]);
  assert.ok(entry.runChecks[0].endsWith(path.join("scripts", "pr", "run-checks.sh")));
});

test("a fork PR whose suite was deferred is still a fork on the next scan", (t) => {
  const env = makeEnv(t);
  const head = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head, { isCrossRepository: true })]);
  assert.equal(env.scan().status, 0);
  assert.equal(env.cmd("begin", "1", head).status, 0);
  assert.equal(env.cmd("suite-pending", "1").status, 0);
  assert.equal(done(env, "1", head, "/r.md", "ok").status, 0);
  const [pending] = env.scan().json.suitePending;
  assert.equal(pending.fork, true);
  assert.equal(pending.runChecks[1], "--fork");
});

test("a config with the wrong type for a key stops the scan and names the key", (t) => {
  const cases = [
    ["setup", "make"],
    ["setup", [1]],
    ["suite", ["rspec"]],
    ["lint", "rubocop"],
    ["lint", [null]],
    ["runChecksOnForks", "true"],
    ["suiteGuard", 3],
    ["parallel_checks", "yes"],
    ["checksTimeoutSeconds", 0],
    ["checksTimeoutSeconds", "60"],
  ];
  for (const [key, value] of cases) {
    const env = makeEnv(t, { [key]: value });
    env.setList([]);
    const r = env.scan();
    assert.equal(r.status, 2, `${key}=${JSON.stringify(value)}`);
    assert.ok(r.stderr.includes(`"${key}" must be`), r.stderr);
  }
  const env = makeEnv(t, { setup: ["a"], suite: "b", lint: ["c"], runChecksOnForks: false, suiteGuard: "d" });
  env.setList([]);
  assert.equal(env.scan().status, 0);
});

test("select needs the config too and stops without it", (t) => {
  const env = makeEnv(t);
  const r = env.run(["select", "1", "--repo-root", env.root]);
  assert.equal(r.status, 2);
  assert.match(r.stderr, /no config for this repository/);
});

test("the config is found at the default path without --config", (t) => {
  const env = makeEnv(t);
  env.setList([]);
  assert.equal(env.run(["init-config", "--repo-root", env.root]).status, 0);
  assert.equal(env.run(["scan", "--repo-root", env.root]).status, 0);
});

test("only read commands reach gh and git", (t) => {
  const env = makeEnv(t);
  const head1 = env.commit(env.baseSha, "a1", 1);
  env.setList([pr(1, head1)]);
  env.setView(pr(1, head1));
  env.scan();
  reviewOnce(env, 1, head1);
  const head2 = env.commit(head1, "a2", 1);
  env.setList([pr(1, head2)]);
  env.scan();
  env.cmd("select", "1");

  const ghCalls = env.ghLog().map((l) => l.split(" ").slice(0, 2).join(" "));
  assert.ok(ghCalls.length > 0);
  for (const call of ghCalls) assert.ok(["pr list", "pr view"].includes(call), `unexpected gh call: ${call}`);
  assert.ok(env.ghLog().every((l) => !/(^| )(-X|--method|-f|-F|--field|--raw-field)( |$)/.test(l)));

  const gitCalls = env.gitLog().map((l) => l.split(" ")[2]);
  assert.ok(gitCalls.length > 0);
  for (const call of gitCalls) assert.ok(["fetch", "merge-base", "cat-file"].includes(call), `unexpected git call: ${call}`);
  assert.ok(env.gitLog().every((l) => !/ push| reset| checkout| worktree/.test(l)));
});
