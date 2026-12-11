#!/usr/bin/env node
// Review state for the review skill's PR mode: which PRs to review this tick, and the locks.
// Node built-ins only. gh and git run through spawnSync with argv arrays, never a shell,
// and only for reads: `gh pr list|view`, `git fetch|merge-base|cat-file`.
//
//   node state.mjs scan --config <file> [--repo-root <dir>]
//   node state.mjs select <n> --config <file> [--repo-root <dir>]
//   node state.mjs begin <n> <head>
//   node state.mjs done <n> <head> --run-dir <dir>
//   node state.mjs fail <n> <code>
//   node state.mjs suite-pending <n>
//   node state.mjs index
//
// State: <repo-root>/tmp/pr-review/state.json, written atomically (temp file, then rename).
// Exit codes: 0 ok, 1 bad input, 2 environment (config, gh, git, corrupt state), 3 lock conflict.

import { spawnSync } from "node:child_process";
import {
  closeSync,
  existsSync,
  mkdirSync,
  openSync,
  readdirSync,
  readFileSync,
  realpathSync,
  renameSync,
  statSync,
  unlinkSync,
  writeFileSync,
} from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const NUM_RE = /^[1-9][0-9]{0,8}$/;
const SHA_RE = /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/;
export const REF_RE = /^[A-Za-z0-9._@+/-]+$/;
export const STALE_LOCK_MS = 3 * 60 * 60 * 1000;
const PR_LIST_LIMIT = 100;
export const PR_FIELDS = "number,headRefOid,baseRefName,headRefName,isDraft,isCrossRepository,title,author,updatedAt";

export class Fail extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}
export const die = (code, message) => {
  throw new Fail(code, message);
};

const now = () => new Date().toISOString();
export const short = (sha) => (sha ? sha.slice(0, 8) : "");
const shq = (text) => `'${String(text).replaceAll("'", "'\\''")}'`;

export function run(cmd, args, cwd, timeout = 120_000) {
  const r = spawnSync(cmd, args, { cwd, encoding: "utf8", timeout, maxBuffer: 64 * 1024 * 1024 });
  if (r.error) die(2, `${cmd} could not run: ${r.error.message}`);
  return { status: r.status, stdout: r.stdout ?? "", stderr: r.stderr ?? "" };
}
export const git = (root, args) => run("git", ["-C", root, ...args], root);

export function ghJson(root, args) {
  const r = run("gh", args, root, 60_000);
  if (r.status !== 0) die(2, `gh ${args.slice(0, 2).join(" ")} failed: ${r.stderr.trim()}`);
  try {
    return JSON.parse(r.stdout);
  } catch {
    return die(2, `gh ${args.slice(0, 2).join(" ")} returned invalid JSON`);
  }
}

export function checkNumber(value) {
  if (!NUM_RE.test(String(value))) die(1, `invalid PR number: ${JSON.stringify(value)}`);
  return String(value);
}
function checkSha(value) {
  if (!SHA_RE.test(String(value))) die(1, `invalid commit SHA: ${JSON.stringify(value)}`);
  return String(value);
}
function checkText(value, what) {
  // eslint-disable-next-line no-control-regex
  if (typeof value !== "string" || value.trim() === "" || /[\u0000-\u001f]/.test(value)) {
    die(1, `${what} must be a non-empty single line`);
  }
  return value.trim().slice(0, 500);
}

// ---- state file ----

const stateDir = (root) => path.join(root, "tmp", "pr-review");
export const statePath = (root) => path.join(stateDir(root), "state.json");

function writeAtomic(file, text) {
  const tmp = `${file}.${process.pid}.tmp`;
  writeFileSync(tmp, text);
  renameSync(tmp, file);
}

export function readState(root) {
  const file = statePath(root);
  if (!existsSync(file)) return { version: 1, prs: {} };
  let state;
  try {
    state = JSON.parse(readFileSync(file, "utf8"));
  } catch {
    return die(2, `${file} is not valid JSON; not overwriting it`);
  }
  if (state === null || typeof state !== "object" || typeof state.prs !== "object" || state.prs === null) {
    die(2, `${file} has an unexpected shape; not overwriting it`);
  }
  return state;
}

// Read-modify-write under an exclusive lock file, so parallel `done` calls do not lose updates.
export function mutate(root, fn) {
  const dir = stateDir(root);
  mkdirSync(dir, { recursive: true });
  const lock = path.join(dir, "state.lock");
  const deadline = Date.now() + 15_000;
  for (;;) {
    try {
      closeSync(openSync(lock, "wx"));
      break;
    } catch (error) {
      if (error.code !== "EEXIST") throw error;
      try {
        if (Date.now() - statSync(lock).mtimeMs > 30_000) {
          unlinkSync(lock);
          continue;
        }
      } catch {
        continue;
      }
      if (Date.now() > deadline) die(2, `state lock ${lock} stayed busy`);
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 25);
    }
  }
  try {
    const state = readState(root);
    const result = fn(state);
    writeAtomic(statePath(root), `${JSON.stringify(state, null, 2)}\n`);
    return result;
  } finally {
    try {
      unlinkSync(lock);
    } catch {
      // already gone
    }
  }
}

// ---- gh data ----

export function normPr(raw) {
  if (raw === null || typeof raw !== "object") return null;
  const number = String(raw.number);
  if (!NUM_RE.test(number)) return null;
  if (!SHA_RE.test(String(raw.headRefOid))) return null;
  const base = String(raw.baseRefName);
  const headRef = String(raw.headRefName);
  if (!REF_RE.test(base) || base.startsWith("-") || base.includes("..")) return null;
  return {
    number,
    head: raw.headRefOid,
    base,
    headRef: REF_RE.test(headRef) ? headRef : "",
    isDraft: raw.isDraft === true,
    // Anything but an explicit false is a fork: an unknown origin is never trusted.
    fork: raw.isCrossRepository !== false,
    title: typeof raw.title === "string" ? raw.title : "",
    author: typeof raw.author?.login === "string" ? raw.author.login : "",
    updatedAt: typeof raw.updatedAt === "string" ? raw.updatedAt : "",
    state: typeof raw.state === "string" ? raw.state : "OPEN",
  };
}

/** `<owner>__<repo>.json` in the owner's config folder, named after the repository `gh` reports for <root>. */
export function defaultConfigPath(root) {
  const slug = String(ghJson(root, ["repo", "view", "--json", "nameWithOwner"]).nameWithOwner ?? "");
  if (!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(slug)) die(2, `gh repo view gave an unusable repository name: ${JSON.stringify(slug)}`);
  return path.join(os.homedir(), ".config", "agent-notes", "review", "repos", `${slug.replace("/", "__")}.json`);
}

const TEMPLATE_FIELDS = ["setup", "suite", "lint"];

/**
 * Writes the starting config for this repository and prints where it is and what to fill in. Nothing in it is a
 * guess at a command: setup, suite and lint start empty, and with them empty PR mode still runs, with the report's
 * Checks row saying none are configured. An existing file is never touched.
 */
export function cmdInitConfig(root, opts) {
  const file = opts.config ?? defaultConfigPath(root);
  if (existsSync(file)) die(1, `config already exists, left as it is: ${file}`);
  const detected = detectDefaultBranch(root);
  const template = {
    defaultBranch: detected || "main",
    includeDrafts: false,
    maxPerTick: 3,
    runChecksOnForks: false,
    setup: [],
    suiteGuard: "",
    suite: "",
    lint: [],
  };
  mkdirSync(path.dirname(file), { recursive: true });
  writeFileSync(file, `${JSON.stringify(template, null, 2)}\n`, { flag: "wx" });
  return {
    ok: true,
    config: file,
    created: true,
    defaultBranch: { value: template.defaultBranch, detected: detected !== "" },
    fill: TEMPLATE_FIELDS.map((field) => ({
      field,
      now: Array.isArray(template[field]) ? "[]" : '""',
      meaning: {
        setup: "commands that prepare a fresh worktree (install dependencies, build), run in order; {n} and {worktree} are substituted",
        suite: "the one command that runs the test suite in the worktree",
        lint: "commands that lint or type-check the worktree, one string each",
      }[field],
    })),
    note: "Fill in setup, suite and lint, or leave them empty: the review still runs and its Checks row says none configured. Optional landmines go in the .landmines.md file beside this one.",
  };
}

export function loadConfig(root, opts) {
  const file = path.resolve(opts.config ?? defaultConfigPath(root));
  if (!existsSync(file)) die(2, `no config for this repository: ${file} (create it with: node '${path.join(SCRIPT_DIR, "state.mjs")}' init-config --repo-root '${root}')`);
  let cfg;
  try {
    cfg = JSON.parse(readFileSync(file, "utf8"));
  } catch {
    return die(2, `${file} is not valid JSON`);
  }
  if (cfg === null || typeof cfg !== "object" || Array.isArray(cfg)) die(2, `${file} must hold a JSON object`);
  const isStrings = (value) => Array.isArray(value) && value.every((item) => typeof item === "string");
  const shapes = {
    setup: [isStrings, "an array of strings"],
    suite: [(value) => typeof value === "string", "a string"],
    lint: [isStrings, "an array of strings"],
    suiteGuard: [(value) => typeof value === "string", "a string"],
    runChecksOnForks: [(value) => typeof value === "boolean", "a boolean"],
    includeDrafts: [(value) => typeof value === "boolean", "a boolean"],
    parallel_checks: [(value) => typeof value === "boolean", "a boolean"],
    checksTimeoutSeconds: [(value) => Number.isInteger(value) && value >= 1, "a whole number of seconds"],
  };
  for (const [key, [valid, expected]] of Object.entries(shapes)) {
    if (key in cfg && !valid(cfg[key])) die(2, `${file}: "${key}" must be ${expected}`);
  }
  const max = Number.isInteger(cfg.maxPerTick) && cfg.maxPerTick >= 1 ? cfg.maxPerTick : 3;
  return { maxPerTick: max, includeDrafts: cfg.includeDrafts === true, defaultBranch: typeof cfg.defaultBranch === "string" ? cfg.defaultBranch : "", file, setup: cfg.setup ?? [], suite: cfg.suite ?? "", lint: cfg.lint ?? [] };
}

// The argv for run-checks.sh up to the phase. The fork flag is decided here, never by the caller.
export function runChecksArgv(root, pr, cfg, reviewDir) {
  return [
    path.join(SCRIPT_DIR, "run-checks.sh"),
    pr.fork ? "--fork" : "--same-repo",
    worktreeDir(root, pr.number),
    path.join(reviewDir ?? path.join(root, "tmp", `${pr.number}-review`, short(pr.head)), "checks"),
    cfg.file,
  ];
}

// ---- classification ----

export const lockAge = (entry) => Date.now() - Date.parse(entry.lock.startedAt);

// Fetches the PR head and decides the review range. Returns {error} when it cannot.
export function plan(root, pr, entry) {
  const fetchHead = git(root, ["fetch", "--quiet", "origin", `pull/${pr.number}/head`]);
  if (fetchHead.status !== 0) return { error: `fetch of pull/${pr.number}/head failed: ${fetchHead.stderr.trim()}` };
  const fetchBase = git(root, ["fetch", "--quiet", "origin", `+refs/heads/${pr.base}:refs/remotes/origin/${pr.base}`]);
  if (fetchBase.status !== 0) return { error: `fetch of ${pr.base} failed: ${fetchBase.stderr.trim()}` };
  if (git(root, ["cat-file", "-e", `${pr.head}^{commit}`]).status !== 0) {
    return { error: `head ${short(pr.head)} is not in the repository after fetch (the PR moved; rerun)` };
  }

  const previous = entry?.lastReviewedHead ?? null;
  let mode = "full";
  let kind = "new";
  let reviewBase = null;
  let note;
  if (previous && previous !== pr.head) {
    const ancestor = git(root, ["merge-base", "--is-ancestor", previous, pr.head]);
    if (ancestor.status === 0) {
      mode = "delta";
      kind = "updated";
      reviewBase = previous;
    } else {
      mode = "rewritten";
      kind = "rewritten";
      if (ancestor.status !== 1) note = `previous head ${short(previous)} is not in the repository; treated as rewritten`;
    }
  } else if (previous === pr.head) {
    kind = "re-review";
    note = "same head as the last review";
  }

  const mb = git(root, ["merge-base", `origin/${pr.base}`, pr.head]);
  const mergeBase = mb.status === 0 ? mb.stdout.trim() : null;
  if (!reviewBase) {
    if (!mergeBase) return { error: `no merge-base between origin/${pr.base} and ${short(pr.head)}` };
    reviewBase = mergeBase;
  }
  return {
    number: pr.number,
    head: pr.head,
    base: pr.base,
    headRef: pr.headRef,
    title: pr.title,
    author: pr.author,
    fork: pr.fork,
    mode,
    kind,
    reviewBase,
    mergeBase,
    previousHead: previous,
    previousReport: entry?.report ?? null,
    previousVerdict: entry?.verdict ?? null,
    ...(note ? { note } : {}),
  };
}

const emptyResult = () => ({
  review: [],
  waiting: [],
  suitePending: [],
  commentsOnly: [],
  closed: [],
  locked: [],
  staleLocks: [],
  skipped: [],
});

function lockedInfo(pr, entry) {
  const info = { number: pr.number, head: entry.lock.head, since: entry.lock.startedAt };
  return { info, stale: lockAge(entry) > STALE_LOCK_MS };
}

/** The repository's default branch: origin/HEAD when git knows it, else the empty string. */
export function detectDefaultBranch(root) {
  const ref = run("git", ["-C", root, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], root);
  return ref.status === 0 ? ref.stdout.trim().replace(/^origin\//, "") : "";
}

/** The default branch from the config when there is one, else detected, else `main`. */
export function defaultBranchOf(root, cfg) {
  return (typeof cfg?.defaultBranch === "string" && cfg.defaultBranch) || detectDefaultBranch(root) || "main";
}

/** The PRs the state file knows, as stackedBase wants them. Only what was observed as open, in this repository, counts. */
export function stackCandidates(state) {
  return Object.entries(state.prs ?? {}).map(([number, entry]) => ({
    number,
    headRef: typeof entry?.headRef === "string" ? entry.headRef : "",
    // A PR recorded before forks were noted is treated as a fork: an unknown origin is never trusted.
    fork: entry?.fork !== false,
    open: entry?.status !== "closed" && (entry?.prState === undefined || entry.prState === "OPEN"),
  }));
}

/**
 * The PR that `pr` is stacked on, or null. The one definition, used by prepare, batch and the report: the other PR must be
 * open, from this repository (a fork's branch named like our base branch is not our base), its head branch must be this
 * PR's base branch, and that base branch must not be the repository's default branch (a PR that targets the default
 * branch is not stacked on a PR that merely has a head branch of that name).
 * `others` are {number, headRef, fork, open}.
 */
export function stackedBase(pr, others, defaultBranch) {
  if (pr.base === "" || pr.base === defaultBranch) return null;
  return others.find((other) => other.number !== pr.number && other.open && !other.fork && other.headRef !== "" && other.headRef === pr.base) ?? null;
}

// Applies what a scan/select observed. Runs under the state lock, on a fresh read.
export function observe(root, pr, patch) {
  mutate(root, (state) => {
    const entry = (state.prs[pr.number] ??= { status: "new" });
    entry.title = pr.title;
    entry.base = pr.base;
    entry.headRef = pr.headRef;
    entry.fork = pr.fork;
    entry.prState = pr.state;
    Object.assign(entry, patch(entry));
  });
}

export function worktreeDir(root, number) {
  return path.join(root, ".worktrees", number);
}

function cmdScan(root, opts) {
  const cfg = loadConfig(root, opts);
  const raw = ghJson(root, ["pr", "list", "--state", "open", "--limit", String(PR_LIST_LIMIT), "--json", PR_FIELDS]);
  if (!Array.isArray(raw)) die(2, "gh pr list did not return an array");
  const state = readState(root);
  const out = emptyResult();
  const open = new Set();
  const candidates = [];
  const recordComments = [];

  const prs = raw
    .map((item) => ({ item, pr: normPr(item) }))
    .sort((a, b) => Number(a.pr?.number ?? a.item?.number ?? 0) - Number(b.pr?.number ?? b.item?.number ?? 0));
  for (const { item, pr } of prs) {
    if (!pr) {
      out.skipped.push({ number: item?.number ?? null, reason: "invalid data from gh" });
      continue;
    }
    open.add(pr.number);
    if (pr.isDraft && !cfg.includeDrafts) {
      out.skipped.push({ number: pr.number, reason: "draft" });
      continue;
    }
    const entry = state.prs[pr.number];
    if (entry?.lock) {
      const { info, stale } = lockedInfo(pr, entry);
      if (stale) out.staleLocks.push({ ...info, ageMinutes: Math.round(lockAge(entry) / 60_000) });
      else out.locked.push(info);
      continue;
    }
    if (!entry?.lastReviewedHead || entry.lastReviewedHead !== pr.head) {
      candidates.push({ pr, entry });
      continue;
    }
    if (entry.suitePending) {
      out.suitePending.push({
        number: pr.number,
        head: pr.head,
        report: entry.report ?? null,
        runDir: entry.runDir ?? null,
        fork: pr.fork,
        runChecks: runChecksArgv(root, pr, cfg),
      });
    } else if (entry.seenUpdatedAt && Date.parse(pr.updatedAt) > Date.parse(entry.seenUpdatedAt)) {
      out.commentsOnly.push({ number: pr.number, head: pr.head, updatedAt: pr.updatedAt });
      recordComments.push(pr);
    }
  }

  const taken = candidates.slice(0, cfg.maxPerTick);
  for (const { pr } of candidates.slice(cfg.maxPerTick)) {
    out.waiting.push({ number: pr.number, head: pr.head, reason: `waiting: maxPerTick is ${cfg.maxPerTick}` });
  }
  for (const { pr, entry } of taken) {
    const planned = plan(root, pr, entry);
    if (planned.error) {
      out.skipped.push({ number: pr.number, reason: planned.error });
      continue;
    }
    out.review.push({ ...planned, runChecks: runChecksArgv(root, pr, cfg) });
    observe(root, pr, () => ({ observed: { head: pr.head, updatedAt: pr.updatedAt } }));
  }
  for (const pr of recordComments) {
    observe(root, pr, () => ({ seenUpdatedAt: pr.updatedAt, commentsOnlyAt: pr.updatedAt }));
  }

  // gh pr list is capped, so a PR beyond the cap would look closed.
  out.truncated = raw.length >= PR_LIST_LIMIT;
  if (!out.truncated) {
    const numbers = new Set(Object.keys(state.prs));
    const wt = path.join(root, ".worktrees");
    if (existsSync(wt)) {
      for (const name of readdirSync(wt)) {
        if (NUM_RE.test(name) && statSync(path.join(wt, name)).isDirectory()) numbers.add(name);
      }
    }
    for (const number of [...numbers].sort((a, b) => Number(a) - Number(b))) {
      if (open.has(number)) continue;
      const entry = state.prs[number];
      if (entry && !entry.lock && entry.status !== "closed") {
        mutate(root, (fresh) => {
          if (fresh.prs[number] && !fresh.prs[number].lock) fresh.prs[number].status = "closed";
        });
      }
      const dir = worktreeDir(root, number);
      if (existsSync(dir)) {
        out.closed.push({ number, worktree: dir, cleanup: `git -C ${shq(root)} worktree remove ${shq(dir)}` });
      }
    }
  }
  return out;
}

function cmdSelect(root, number, opts) {
  const cfg = loadConfig(root, opts);
  const n = checkNumber(number);
  const raw = ghJson(root, ["pr", "view", n, "--json", `${PR_FIELDS},state`]);
  const pr = normPr(raw);
  if (!pr || pr.number !== n) die(2, `gh pr view ${n} returned unusable data`);
  const out = emptyResult();
  const entry = readState(root).prs[n];
  if (entry?.lock) {
    const { info, stale } = lockedInfo(pr, entry);
    if (stale) out.staleLocks.push({ ...info, ageMinutes: Math.round(lockAge(entry) / 60_000) });
    else out.locked.push(info);
    return out;
  }
  const planned = plan(root, pr, entry);
  if (planned.error) {
    out.skipped.push({ number: n, reason: planned.error });
    return out;
  }
  out.review.push({ ...planned, prState: pr.state, isDraft: pr.isDraft, runChecks: runChecksArgv(root, pr, cfg) });
  observe(root, pr, () => ({ observed: { head: pr.head, updatedAt: pr.updatedAt } }));
  return out;
}

// ---- lock and result commands ----

export function cmdBegin(root, number, head) {
  const n = checkNumber(number);
  const sha = checkSha(head);
  return mutate(root, (state) => {
    const entry = (state.prs[n] ??= { status: "new" });
    if (entry.lock) {
      const stale = lockAge(entry) > STALE_LOCK_MS;
      die(
        3,
        `PR ${n} is locked since ${entry.lock.startedAt} (head ${short(entry.lock.head)})${
          stale ? ", stale: check nothing is running, then run `fail` to release it" : ""
        }`,
      );
    }
    entry.lock = { head: sha, startedAt: now() };
    entry.status = "in-progress";
    entry.suitePending = false;
    delete entry.error;
    return { ok: true, number: n, head: sha, lockedAt: entry.lock.startedAt };
  });
}

/** One line of a file the review's own scripts wrote into the run directory; nothing from a command line. */
function runDirLine(runDir, name) {
  const file = path.join(runDir, "out", name);
  if (!existsSync(file)) die(1, `${file} does not exist: run finish.mjs on that run directory first`);
  return checkText(readFileSync(file, "utf8").split("\n")[0] ?? "", name);
}

function cmdDone(root, number, head, runDirArg) {
  const n = checkNumber(number);
  const sha = checkSha(head);
  if (runDirArg === undefined) die(1, "done needs --run-dir <the run directory finish.mjs wrote the report for>");
  const runDir = path.resolve(runDirArg);
  if (!existsSync(runDir) || !statSync(runDir).isDirectory()) die(1, `--run-dir is not a directory: ${runDirArg}`);
  // The verdict line and the report path are what finish.mjs and check.mjs wrote; the lead types neither.
  const reportPath = runDirLine(runDir, "report-path.txt");
  const line = runDirLine(runDir, "verdict.txt");
  return mutate(root, (state) => {
    const entry = state.prs[n];
    if (!entry?.lock) die(3, `PR ${n} has no lock; call begin first`);
    if (entry.lock.head !== sha) die(3, `PR ${n} is locked for head ${short(entry.lock.head)}, not ${short(sha)}`);
    entry.lastReviewedHead = sha;
    entry.reviewedAt = now();
    entry.report = reportPath;
    entry.runDir = runDir;
    entry.verdict = line;
    entry.seenUpdatedAt = entry.observed?.updatedAt ?? entry.seenUpdatedAt ?? null;
    delete entry.commentsOnlyAt;
    delete entry.lock;
    delete entry.error;
    entry.status = entry.suitePending ? "suite-pending" : "reviewed";
    return { ok: true, number: n, head: sha, status: entry.status };
  });
}

export function cmdFail(root, number, why) {
  const n = checkNumber(number);
  const reason = checkText(why, "why");
  return mutate(root, (state) => {
    const entry = (state.prs[n] ??= { status: "new" });
    delete entry.lock;
    entry.status = "failed";
    entry.error = reason;
    entry.failedAt = now();
    return { ok: true, number: n, status: "failed" };
  });
}

function cmdSuitePending(root, number) {
  const n = checkNumber(number);
  return mutate(root, (state) => {
    const entry = state.prs[n];
    if (!entry) die(1, `PR ${n} is not in the state file`);
    entry.suitePending = true;
    return { ok: true, number: n, suitePending: true };
  });
}

// ---- INDEX.md ----

const cell = (text) => String(text ?? "").replace(/\r?\n/g, " ").replace(/\|/g, "\\|");

function pendingItems(entry) {
  const items = [];
  if (entry.status === "in-progress") items.push(`review in progress since ${entry.lock?.startedAt ?? "?"}`);
  if (entry.status === "failed") items.push(`failed: ${entry.error ?? "unknown"}`);
  if (entry.suitePending) items.push("suite pending");
  if (entry.commentsOnlyAt) items.push(`new comments since review (${entry.commentsOnlyAt})`);
  if (!entry.lastReviewedHead && entry.status !== "failed" && entry.status !== "in-progress") items.push("not reviewed");
  return items.join("; ");
}

function cmdIndex(root) {
  const state = readState(root);
  const lines = [
    "# PR review index",
    "",
    `Updated ${now()}`,
    "",
    "| PR | Title | Last reviewed head | Verdict | Report | Pending | Cleanup |",
    "| --- | --- | --- | --- | --- | --- | --- |",
  ];
  const numbers = Object.keys(state.prs).sort((a, b) => Number(a) - Number(b));
  for (const n of numbers) {
    const entry = state.prs[n];
    let cleanup = "";
    if (entry.status === "closed" && existsSync(worktreeDir(root, n))) {
      cleanup = `\`git -C ${shq(root)} worktree remove ${shq(worktreeDir(root, n))}\``;
    }
    const pending = entry.status === "closed" ? [pendingItems(entry), "closed"].filter(Boolean).join("; ") : pendingItems(entry);
    lines.push(
      `| #${n} | ${cell(entry.title)} | ${short(entry.lastReviewedHead)} | ${cell(entry.verdict)} | ${cell(entry.report)} | ${cell(pending)} | ${cell(cleanup)} |`,
    );
  }
  mkdirSync(stateDir(root), { recursive: true });
  const file = path.join(stateDir(root), "INDEX.md");
  writeAtomic(file, `${lines.join("\n")}\n`);
  return { ok: true, index: file, rows: numbers.length };
}

// ---- main ----

function parseArgs(argv) {
  const positional = [];
  const opts = {};
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === "--repo-root" || argv[i] === "--config" || argv[i] === "--run-dir") {
      if (i + 1 >= argv.length) die(1, `${argv[i]} needs a value`);
      opts[argv[i] === "--config" ? "config" : argv[i] === "--run-dir" ? "runDir" : "repoRoot"] = argv[i + 1];
      i += 1;
    } else {
      positional.push(argv[i]);
    }
  }
  return { positional, opts };
}

// Every subcommand, once: its arguments, whether it reads the config, and what it does. The usage block and the
// argument count are made from this table.
const SUBCOMMANDS = [
  ["scan", [], "list the open PRs to review this tick (needs --config)"],
  ["select", ["<n>"], "plan the review of PR <n> now: mode, range, runChecks argv (needs --config)"],
  ["begin", ["<n>", "<head>"], "take the lock for PR <n> at the 40-hex head; exit 3 when it is locked"],
  ["done", ["<n>", "<head>"], "record the finished review from --run-dir (its out/report-path.txt and out/verdict.txt); releases the lock"],
  ["fail", ["<n>", "<code>"], "record a failure and release the lock; <code> is one short word-with-dashes such as prepare-failed, never free text"],
  ["suite-pending", ["<n>"], "mark that the suite could not run yet"],
  ["index", [], "rewrite <repo-root>/tmp/pr-review/INDEX.md"],
  ["init-config", [], "write the repository's config template (suite, lint, setup empty) and print its path and the fields to fill"],
];
const arity = Object.fromEntries(SUBCOMMANDS.map(([name, args]) => [name, args.length]));

const USAGE = [
  "usage: state.mjs <subcommand> [arguments] [--repo-root <dir>] [--config <file>]",
  "",
  "subcommands:",
  ...SUBCOMMANDS.map(([name, args, about]) => `  ${[name, ...args].join(" ").padEnd(36)}${about}`),
  "",
  "options:",
  "  --repo-root <dir>   the session's repository root (default: the current directory)",
  "  --run-dir <dir>     (done) the review's run directory, where finish.mjs wrote out/verdict.txt and out/report-path.txt",
  "  --config <file>     the repository's config (default: ~/.config/agent-notes/review/repos/<owner>__<repo>.json, named after `gh repo view`)",
  "  --help              print this block and exit 0",
  "",
  "state: <repo-root>/tmp/pr-review/state.json. Every subcommand prints one JSON document on stdout.",
  "exit codes: 0 ok, 1 bad input, 2 environment (config, gh, git, corrupt state) or an unknown subcommand, 3 lock conflict.",
].join("\n");

function main(argv) {
  if (argv.includes("--help") || argv.includes("-h")) {
    process.stdout.write(`${USAGE}\n`);
    process.exit(0);
  }
  const { positional, opts } = parseArgs(argv);
  const [command, ...args] = positional;
  if (command === undefined || !Object.hasOwn(arity, command)) {
    process.stderr.write(`${command === undefined ? "" : `unknown subcommand: ${JSON.stringify(command)}\n`}${USAGE}\n`);
    process.exit(2);
  }
  if (args.length !== arity[command]) die(1, `${command} takes ${arity[command]} argument(s), got ${args.length}`);
  const rootArg = opts.repoRoot ?? process.cwd();
  if (!existsSync(rootArg) || !statSync(rootArg).isDirectory()) die(1, `repo root is not a directory: ${rootArg}`);
  const root = realpathSync(rootArg);

  switch (command) {
    case "scan":
      return cmdScan(root, opts);
    case "select":
      return cmdSelect(root, args[0], opts);
    case "begin":
      return cmdBegin(root, args[0], args[1]);
    case "done":
      return cmdDone(root, args[0], args[1], opts.runDir);
    case "fail":
      if (!/^[a-z][a-z0-9-]{1,39}$/.test(args[1])) die(1, "fail takes a short code such as prepare-failed (lowercase words joined by dashes), never free text");
      return cmdFail(root, args[0], args[1]);
    case "suite-pending":
      return cmdSuitePending(root, args[0]);
    case "init-config":
      return cmdInitConfig(root, opts);
    default:
      return cmdIndex(root);
  }
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  try {
    process.stdout.write(`${JSON.stringify(main(process.argv.slice(2)), null, 2)}\n`);
  } catch (error) {
    if (error instanceof Fail) {
      process.stderr.write(`error: ${error.message}\n`);
      process.exit(error.code);
    }
    throw error;
  }
}
