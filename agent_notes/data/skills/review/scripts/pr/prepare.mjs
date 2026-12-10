#!/usr/bin/env node
// Prepares one PR for review, the same way every time: takes the lock, fetches the PR head, creates or updates the
// throwaway worktree, gathers the PR's data (GET only), and chooses where the review's files and report go.
//
//   node prepare.mjs <n> --repo-root <root> [--config <file>] [--date <YYYY-MM-DD>]
//
// Prints ONE line of JSON on stdout:
//   {"ok":true,"n","head","base","headRef","title","mode","kind","fork","draft","reviewBase","mergeBase","previousHead",
//    "previousReport","previousVerdict","worktree","reviewDir","report","stackedOn","runChecks","setup",
//    "files":{"pr","comments","ci","conflicts","select","digest","tickets":[...]},"notes":[...]}
// or {"ok":false,"reason":"..."} (with "configMissing":true when the repository has no config; the reason names `state.mjs init-config`).
// Exit codes: 0 ready, 1 bad input, 2 environment or a refusal (config, gh, git, a dirty worktree, a PR that moved),
// 3 the PR is locked. A failure after the lock was taken releases it (`state.mjs fail`).
//
// What it does, in order:
//   1. reads the config, `gh pr view <n>`, and decides the mode (full, delta, rewritten) like `state.mjs select`;
//   2. takes the lock (`state.mjs begin`), fetches `+pull/<n>/head:refs/pr-review/<n>` and checks it is the head;
//   3. creates `<root>/.worktrees/<n>` detached at that ref, or moves an existing one; a worktree with local changes
//      is refused;
//   4. gathers pr.json, the three comment lists and their digest, ci.txt, conflicts.txt and the tickets' issue files;
//   5. chooses the review directory `<root>/tmp/<n>-review/<head8>` (or -2, -3 when reusing it would lose files),
//      writes everything there plus select.json, and runs the config's `setup` through run-checks.sh;
//   6. chooses the report path `<root>/tmp/<n>-review/report-<date>-<head8>.md`, or -2, -3 when it exists.
// Only `gh pr view|checks|issue view|repo view` and `gh api` with GET are used; git only fetches, adds a worktree,
// moves it with checkout, and reads.

import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { freeReportPath } from "./reportPath.mjs";
import {
  Fail,
  PR_FIELDS,
  checkNumber,
  cmdBegin,
  cmdFail,
  die,
  ghJson,
  git,
  loadConfig,
  normPr,
  observe,
  plan,
  readState,
  run,
  runChecksArgv,
  short,
  worktreeDir,
} from "./state.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const USAGE =
  "usage: prepare.mjs <n> --repo-root <root> [--config <file>] [--date <YYYY-MM-DD>]  (one JSON line on stdout; exit 0 ready, 1 bad input, 2 refused or environment, 3 locked)\n";
const PR_VIEW_FIELDS = "number,title,body,url,author,baseRefName,headRefName,headRefOid,isDraft,isCrossRepository,commits";
const TICKET_RE = /^[1-9][0-9]{0,6}$/;
const SLUG_RE = /^[A-Za-z0-9._-]+\/[A-Za-z0-9._-]+$/;

const oneLine = (text) => String(text ?? "").replace(/\s+/g, " ").trim().slice(0, 400);
const pad = (n) => String(n).padStart(2, "0");
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};

function ghText(root, args, timeout = 60_000) {
  const r = run("gh", args, root, timeout);
  if (r.status !== 0) die(2, `gh ${args.slice(0, 2).join(" ")} failed: ${oneLine(r.stderr)}`);
  return r.stdout;
}

/** Ticket numbers named by the PR: `#N` in the title, the branch and the commit subjects, and `/N` before `_` or `-` in the branch. */
export function ticketsOf(pr, own) {
  const texts = [pr.title, pr.headRefName, ...(pr.commits ?? []).map((c) => c?.messageHeadline)].filter((t) => typeof t === "string");
  const found = new Set();
  for (const text of texts) for (const m of text.matchAll(/#(\d+)/g)) found.add(m[1]);
  for (const m of String(pr.headRefName ?? "").matchAll(/\/(\d+)(?=[_-])/g)) found.add(m[1]);
  found.delete(String(own));
  return [...found].filter((n) => TICKET_RE.test(n)).sort((a, b) => Number(a) - Number(b));
}

/** A directory can be reused when it is empty, or holds nothing but files this run would write with the same bytes. */
function reusable(dir, files) {
  if (!existsSync(dir)) return true;
  const walk = (current, prefix) =>
    readdirSync(current, { withFileTypes: true }).flatMap((entry) =>
      entry.isDirectory() ? walk(path.join(current, entry.name), `${prefix}${entry.name}/`) : [`${prefix}${entry.name}`]
    );
  for (const rel of walk(dir, "")) {
    const wanted = files.get(rel);
    if (wanted === undefined || readFileSync(path.join(dir, rel), "utf8") !== wanted) return false;
  }
  return true;
}

/** The first of `<head8>`, `<head8>-2`, ... that can take `files(dir)`; `files` gets the candidate, because select.json names it. */
function chooseDir(root, n, head, files) {
  const base = path.join(root, "tmp", `${n}-review`);
  for (let k = 1; ; k += 1) {
    const dir = path.join(base, k === 1 ? short(head) : `${short(head)}-${k}`);
    if (reusable(dir, files(dir))) return dir;
  }
}

function prepare(n, root, opts) {
  const cfg = loadConfig(root, opts);
  const raw = ghJson(root, ["pr", "view", n, "--json", `${PR_FIELDS},state`]);
  const pr = normPr(raw);
  if (!pr || pr.number !== n) die(2, `gh pr view ${n} returned unusable data`);
  if (pr.state !== "OPEN") die(2, `PR ${n} is ${pr.state.toLowerCase()}, not open`);
  const before = readState(root).prs[n];

  // The lock first: a PR that is being reviewed is refused before anything is fetched. From here the lock is ours,
  // and every way out of this function but success releases it.
  cmdBegin(root, n, pr.head);
  try {
    const planned = plan(root, pr, before);
    if (planned.error) die(2, planned.error);
    observe(root, pr, () => ({ observed: { head: pr.head, updatedAt: pr.updatedAt } }));
    return afterLock(n, root, opts, cfg, pr, planned);
  } catch (error) {
    try {
      cmdFail(root, n, oneLine(error instanceof Error ? error.message : String(error)) || "prepare failed");
    } catch {
      // the original reason is what matters
    }
    throw error;
  }
}

function afterLock(n, root, opts, cfg, pr, planned) {
  const notes = [];
  const ref = `refs/pr-review/${n}`;
  const fetched = git(root, ["fetch", "--quiet", "origin", `+pull/${n}/head:${ref}`]);
  if (fetched.status !== 0) die(2, `fetch of pull/${n}/head failed: ${oneLine(fetched.stderr)}`);
  const at = git(root, ["rev-parse", ref]);
  if (at.status !== 0 || at.stdout.trim() !== pr.head) die(2, `the PR moved while it was being prepared (${short(at.stdout.trim())} is not ${short(pr.head)}); run it again`);

  const worktree = worktreeDir(root, n);
  if (!existsSync(worktree)) {
    mkdirSync(path.dirname(worktree), { recursive: true });
    const added = git(root, ["worktree", "add", "--detach", worktree, ref]);
    if (added.status !== 0) die(2, `git worktree add failed: ${oneLine(added.stderr)}`);
  } else {
    const dirty = git(worktree, ["status", "--porcelain"]);
    if (dirty.status !== 0) die(2, `git status failed in ${worktree}: ${oneLine(dirty.stderr)}`);
    if (dirty.stdout.trim() !== "") die(2, `the worktree ${worktree} has local changes; it is left alone (remove or clean it, then run again)`);
    const moved = git(worktree, ["checkout", "--quiet", "--detach", ref]);
    if (moved.status !== 0) die(2, `git checkout in ${worktree} failed: ${oneLine(moved.stderr)}`);
  }

  // Gather, in memory first: where it is written depends on what is already there.
  const files = new Map();
  files.set("pr.json", ghText(root, ["pr", "view", n, "--json", PR_VIEW_FIELDS]));
  const slugText = oneLine(ghJson(root, ["repo", "view", "--json", "nameWithOwner"]).nameWithOwner);
  if (!SLUG_RE.test(slugText)) die(2, `gh repo view gave an unusable repository name: ${JSON.stringify(slugText)}`);
  const api = (what) => ghText(root, ["api", "--paginate", "--slurp", `repos/${slugText}/${what}`]);
  const comments = { "issue-comments.json": api(`issues/${n}/comments`), "reviews.json": api(`pulls/${n}/reviews`), "review-comments.json": api(`pulls/${n}/comments`) };
  for (const [name, text] of Object.entries(comments)) files.set(name, text);
  const scratch = mkdtempSync(path.join(tmpdir(), "pr-digest-"));
  try {
    const inputs = Object.keys(comments).map((name) => {
      writeFileSync(path.join(scratch, name), comments[name]);
      return path.join(scratch, name);
    });
    const digest = run(process.execPath, [path.join(HERE, "comments-digest.mjs"), ...inputs], root);
    if (digest.status !== 0) die(2, `comments-digest.mjs failed: ${oneLine(digest.stderr)}`);
    files.set("comments-digest.md", digest.stdout);
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
  const ci = run("gh", ["pr", "checks", n], root, 60_000);
  files.set("ci.txt", `${ci.stdout}${ci.stderr}EXIT=${ci.status}\n`);
  const merge = git(root, ["merge-tree", "--write-tree", `origin/${pr.base}`, ref]);
  files.set("conflicts.txt", `${merge.stdout}${merge.stderr}EXIT=${merge.status}\n`);

  let prData = {};
  try {
    prData = JSON.parse(files.get("pr.json"));
  } catch {
    die(2, "gh pr view returned invalid JSON");
  }
  const tickets = [];
  for (const ticket of ticketsOf(prData, n)) {
    const issue = run("gh", ["issue", "view", ticket, "--json", "number,title,state,body"], root, 60_000);
    if (issue.status === 0) {
      files.set(`specs/issue-${ticket}.md`, issue.stdout);
      tickets.push(ticket);
    } else {
      notes.push(`#${ticket} did not resolve as an issue (it may be a PR); skipped`);
    }
  }

  const state = readState(root);
  const stackedOn = Object.entries(state.prs).find(([other, entry]) => other !== n && entry?.headRef === pr.base && entry?.status !== "closed")?.[0] ?? null;

  const selectFor = (dir) => ({
    ...planned,
    prState: pr.state,
    isDraft: pr.isDraft,
    runChecks: runChecksArgv(root, pr, cfg, dir),
    stackedOn,
    checksConfigured: { setup: cfg.setup.length, suite: cfg.suite !== "", lint: cfg.lint.length },
  });
  const withSelect = (dir) => new Map([...files, ["select.json", `${JSON.stringify(selectFor(dir), null, 2)}\n`]]);
  const reviewDir = chooseDir(root, n, pr.head, (dir) => withSelect(dir));
  const runChecks = runChecksArgv(root, pr, cfg, reviewDir);
  files.set("select.json", withSelect(reviewDir).get("select.json"));
  for (const [rel, text] of files) {
    const target = path.join(reviewDir, rel);
    mkdirSync(path.dirname(target), { recursive: true });
    writeFileSync(target, text);
  }

  // The config's setup commands, through the script that refuses them on a fork.
  const setup = run("zsh", [...runChecks, "setup"], root, 10 * 60_000);
  const lines = setup.stdout.split("\n").filter(Boolean);
  if (setup.status !== 0) die(2, `run-checks.sh setup failed: ${oneLine(setup.stderr || setup.stdout)}`);

  const report = freeReportPath(path.join(root, "tmp", `${n}-review`, `report-${opts.date}-${short(pr.head)}.md`));
  const at8 = (rel) => path.join(reviewDir, rel);
  return {
    ok: true,
    n,
    head: pr.head,
    base: pr.base,
    headRef: pr.headRef,
    title: pr.title,
    mode: planned.mode,
    kind: planned.kind,
    fork: pr.fork,
    draft: pr.isDraft,
    reviewBase: planned.reviewBase,
    mergeBase: planned.mergeBase,
    previousHead: planned.previousHead,
    previousReport: planned.previousReport,
    previousVerdict: planned.previousVerdict,
    worktree,
    reviewDir,
    report,
    stackedOn,
    runChecks,
    setup: { skipped: lines.find((line) => line.startsWith("setup and checks skipped")) ?? null, lines },
    files: {
      pr: at8("pr.json"),
      comments: [at8("issue-comments.json"), at8("reviews.json"), at8("review-comments.json")],
      digest: at8("comments-digest.md"),
      ci: at8("ci.txt"),
      conflicts: at8("conflicts.txt"),
      select: at8("select.json"),
      tickets: tickets.map((t) => at8(`specs/issue-${t}.md`)),
    },
    notes: [...notes, ...(planned.note ? [planned.note] : [])],
  };
}

function main(argv) {
  if (argv.includes("--help") || argv.includes("-h")) {
    process.stdout.write(USAGE);
    process.exit(0);
  }
  const opts = {};
  const positional = [];
  for (let i = 0; i < argv.length; i += 1) {
    const flag = { "--repo-root": "repoRoot", "--config": "config", "--date": "date" }[argv[i]];
    if (flag) {
      if (i + 1 >= argv.length) die(1, `${argv[i]} needs a value`);
      opts[flag] = argv[i + 1];
      i += 1;
    } else {
      positional.push(argv[i]);
    }
  }
  if (positional.length !== 1) {
    process.stderr.write(USAGE);
    process.exit(2);
  }
  const n = checkNumber(positional[0]);
  if (opts.date !== undefined && !/^\d{4}-\d{2}-\d{2}$/.test(opts.date)) die(1, "--date must be YYYY-MM-DD");
  opts.date ??= today();
  const rootArg = opts.repoRoot ?? process.cwd();
  if (!existsSync(rootArg) || !statSync(rootArg).isDirectory()) die(1, `repo root is not a directory: ${rootArg}`);
  return prepare(n, realpathSync(rootArg), opts);
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  try {
    process.stdout.write(`${JSON.stringify(main(process.argv.slice(2)))}\n`);
  } catch (error) {
    if (!(error instanceof Fail)) throw error;
    process.stdout.write(`${JSON.stringify({ ok: false, reason: error.message, ...(/^no config for this repository/.test(error.message) ? { configMissing: true } : {}) })}\n`);
    process.exit(error.code);
  }
}

export { prepare };
