// batch.mjs: several PRs in one command. gh is a stub on PATH that answers `pr view` from files; the fixtures are invented.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BATCH = path.join(HERE, "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts", "pr", "batch.mjs");
const { waves, MAX_PARALLEL } = await import(pathToFileURL(BATCH).href);

const GH = `#!/bin/sh
printf '%s\\n' "$*" >> "$STUB_DIR/calls"
[ "$1 $2" = "pr view" ] && [ -f "$STUB_DIR/pr-$3.json" ] && exec cat "$STUB_DIR/pr-$3.json"
echo "gh stub: unexpected: $*" >&2
exit 1
`;

function makeEnv(t) {
  const base = realpathSync(mkdtempSync(path.join(tmpdir(), "pr-batch-test-")));
  t.after(() => rmSync(base, { recursive: true, force: true }));
  const bin = path.join(base, "bin");
  const stub = path.join(base, "stub");
  const root = path.join(base, "root");
  for (const dir of [bin, stub, root, path.join(root, "tmp", "pr-review")]) mkdirSync(dir, { recursive: true });
  writeFileSync(path.join(bin, "gh"), GH);
  chmodSync(path.join(bin, "gh"), 0o755);
  const env = {
    root,
    stub,
    pr(number, headRef, baseRef = "develop") {
      const sha = String(number).padStart(40, "a");
      writeFileSync(
        path.join(stub, `pr-${number}.json`),
        JSON.stringify({ number, headRefOid: sha, baseRefName: baseRef, headRefName: headRef, isDraft: false, isCrossRepository: false, title: `Change ${number}`, author: { login: "alice" }, updatedAt: "2026-03-04T10:00:00Z" })
      );
    },
    state(prs) {
      writeFileSync(path.join(root, "tmp", "pr-review", "state.json"), JSON.stringify({ version: 1, prs }));
    },
    run(args) {
      const r = spawnSync(process.execPath, [BATCH, ...args, "--repo-root", root], { encoding: "utf8", env: { ...process.env, PATH: `${bin}:${process.env.PATH}`, STUB_DIR: stub } });
      return { ...r, json: r.stdout.trim().startsWith("{") ? JSON.parse(r.stdout) : null };
    },
  };
  return env;
}

test("waves hold at most two PRs, and a stacked PR comes after the PR it is stacked on", () => {
  assert.equal(MAX_PARALLEL, 2);
  assert.deepEqual(waves(["1", "2", "3", "4", "5"], {}), [["1", "2"], ["3", "4"], ["5"]]);
  assert.deepEqual(waves(["2", "1"], { 2: "1" }), [["1"], ["2"]]);
  assert.deepEqual(waves(["1", "2", "3"], { 2: "1", 3: "2" }), [["1"], ["2"], ["3"]]);
  assert.deepEqual(waves(["3", "1", "2"], { 3: "1" }), [["1", "2"], ["3"]]);
});

test("plan: `1639 1638` where 1639's base branch is 1638's head branch reviews 1638 first", (t) => {
  const env = makeEnv(t);
  env.pr(1638, "feature/base-work");
  env.pr(1639, "feature/on-top", "feature/base-work");
  const r = env.run(["plan", "1639", "1638"]);
  assert.equal(r.status, 0, r.stderr + r.stdout);
  assert.deepEqual(r.json.order, ["1638", "1639"]);
  assert.deepEqual(r.json.waves, [["1638"], ["1639"]]);
  assert.deepEqual(r.json.stacked, { 1639: "1638" });
  assert.match(r.json.startedAt, /^\d{4}-\d\d-\d\dT/);
  assert.equal(r.stdout.trim().split("\n").length, 1, "one line of JSON");
});

test("plan: independent PRs run two at a time, repeats are dropped, and only GET calls are made", (t) => {
  const env = makeEnv(t);
  for (const n of [11, 12, 13]) env.pr(n, `feature/${n}`);
  const r = env.run(["plan", "11", "12", "13", "11"]);
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(r.json.waves, [["11", "12"], ["13"]]);
  assert.deepEqual(r.json.stacked, {});
  assert.match(r.json.notes.join(" "), /repeated numbers were dropped/);
  const calls = readCalls(env);
  assert.equal(calls.length, 3, "one gh pr view per distinct PR");
  for (const call of calls) assert.match(call, /^pr view \d+ --json /);
});

const readCalls = (env) => spawnSync("cat", [path.join(env.stub, "calls")], { encoding: "utf8" }).stdout.split("\n").filter(Boolean);

test("plan: PRs that are each other's base are refused, and bad numbers never reach gh", (t) => {
  const env = makeEnv(t);
  env.pr(1, "a", "b");
  env.pr(2, "b", "a");
  const cycle = env.run(["plan", "1", "2"]);
  assert.equal(cycle.status, 1);
  assert.match(cycle.json.reason, /each other's base/);
  for (const bad of [["plan"], ["plan", "x"], ["plan", "0"], ["plan", "1;ls"]]) {
    const r = env.run(bad);
    assert.equal(r.status, 1, bad.join(" "));
    assert.equal(r.json.ok, false);
  }
});

test("plan: a PR gh cannot read stops the whole plan with exit 2", (t) => {
  const env = makeEnv(t);
  const r = env.run(["plan", "99"]);
  assert.equal(r.status, 2);
  assert.equal(r.json.ok, false);
});

test("summary: one row per PR in the table, with the verdict line and the report path of this run only", (t) => {
  const env = makeEnv(t);
  const since = "2026-03-04T12:00:00.000Z";
  env.state({
    1: { status: "reviewed", reviewedAt: "2026-03-04T12:05:00.000Z", verdict: "MERGE · no findings | clean", report: "/r/tmp/1-review/report-2026-03-04-aaaaaaaa.md" },
    2: { status: "reviewed", reviewedAt: "2026-03-03T09:00:00.000Z", verdict: "DO NOT MERGE · an old one", report: "/r/tmp/2-review/old.md" },
    3: { status: "failed", error: "worktree has local changes" },
    4: { status: "in-progress" },
  });
  const r = env.run(["summary", "1", "2", "3", "4", "5", "--since", since]);
  assert.equal(r.status, 0, r.stderr + r.stdout);
  assert.deepEqual(r.json.rows[0], { pr: "1", verdict: "MERGE · no findings | clean", report: "/r/tmp/1-review/report-2026-03-04-aaaaaaaa.md" });
  assert.equal(r.json.rows[1].verdict, "not reviewed in this run", "an earlier review's verdict is not this run's");
  assert.equal(r.json.rows[2].verdict, "failed: worktree has local changes");
  assert.equal(r.json.rows[3].verdict, "still in progress");
  assert.equal(r.json.rows[4].verdict, "not reviewed in this run");
  const lines = r.json.table.split("\n");
  assert.equal(lines[0], "| PR | Verdict | Report |");
  assert.equal(lines.length, 2 + 5);
  assert.equal(lines[2], "| #1 | MERGE · no findings \\| clean | /r/tmp/1-review/report-2026-03-04-aaaaaaaa.md |");
});

test("summary needs --since, and --help prints the usage", (t) => {
  const env = makeEnv(t);
  env.state({});
  assert.equal(env.run(["summary", "1"]).status, 1);
  assert.equal(env.run(["summary", "1", "--since", "yesterday"]).status, 1);
  const help = spawnSync(process.execPath, [BATCH, "--help"], { encoding: "utf8" });
  assert.equal(help.status, 0);
  assert.match(help.stdout, /^usage: batch\.mjs plan/);
  assert.equal(spawnSync(process.execPath, [BATCH], { encoding: "utf8" }).status, 2);
});

test("the skill accepts a list of PRs and says how: plan, waves of two, base first, summary table", async () => {
  const { readFileSync } = await import("node:fs");
  const skill = path.join(HERE, "..", "..", "..", "agent_notes", "data", "skills", "review");
  const read = (f) => readFileSync(path.join(skill, f), "utf8");
  assert.match(read("SKILL.md"), /two or more of the two rows above, separated by spaces/);
  assert.match(read("SKILL.md"), /a list that mixes in `since`, `loop` or anything else is refused/);
  const prMode = read("references/pr-mode.md");
  assert.match(prMode, /## Several PRs/);
  assert.match(prMode, /batch\.mjs' plan <n> <m> \.\.\. --repo-root '<root>'/);
  assert.match(prMode, /batch\.mjs' summary <n> <m> \.\.\. --since '<startedAt>' --repo-root '<root>'/);
  assert.match(prMode, /at most 2 at a time/);
  assert.match(prMode, /`\| PR \| Verdict \| Report \|`/);
  assert.match(read("references/loop-mode.md"), /Several PRs/);
});
