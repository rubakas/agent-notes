#!/usr/bin/env node
// Several PRs in one command (`/review 1638 1639`): the order they are reviewed in, and the table at the end.
//
//   node batch.mjs plan <n> [<n> ...] --repo-root <root>
//   node batch.mjs summary <n> [<n> ...] --since <ISO time> --repo-root <root>
//
// plan: reads each PR with `gh pr view` (a GET), drops repeats, and prints
//   {"ok":true,"order":["1638","1639"],"waves":[["1638"],["1639"]],"stacked":{"1639":"1638"},"startedAt":"<ISO>","notes":[]}
// A PR whose base branch is the head branch of another PR in the list is stacked on it and comes in a later wave
// than that PR; a wave holds at most 2 PRs, the most that are reviewed at the same time. The lead runs each wave's
// PRs together and the waves one after the other.
// summary: reads <root>/tmp/pr-review/state.json after the reviews and prints, as one JSON line, `text`: the table
// (one row per PR in plan's order: PR, the verdict line `done` recorded, the NEW findings per severity, the
// pre-existing ones, the ones that need validation), a line saying what the severity columns count, and the grouped
// summary of summary.mjs (evidence, fix before merging, already in the code, before you merge or deploy, questions,
// report paths). All of it is built from the <report>.summary.json that report.mjs wrote, never from model text.
// The lead prints `text` as it is. A PR with no review finished since --since (the plan's startedAt) says so; an
// earlier review's verdict is never shown for this run.
// Exit codes: 0 ok, 1 bad input, 2 environment (gh, git, corrupt state).

import { existsSync, realpathSync, statSync } from "node:fs";
import { isAbsolute, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { TABLE_NOTE, groupsOf, readSummary, tableOf } from "../summary.mjs";
import { Fail, PR_FIELDS, checkNumber, defaultBranchOf, die, ghJson, normPr, readState, stackedBase } from "./state.mjs";

export const MAX_PARALLEL = 2;
const MAX_PRS = 20;

const USAGE = [
  "usage: batch.mjs plan <n> [<n> ...] --repo-root <root>",
  "       batch.mjs summary <n> [<n> ...] --since <ISO time> --repo-root <root>",
  "",
  "plan     the order and the waves (at most 2 PRs at a time; a stacked PR after its base PR), one JSON line",
  "summary  the table (verdict, new findings per severity, pre-existing, needs validation) and the grouped summary for those PRs since the plan's startedAt, one JSON line whose `text` is printed as it is",
  "",
].join("\n");

/** Waves of at most `width` PRs: a PR is placed only after every PR it is stacked on. `stacked` maps a PR to its base PR. */
export function waves(numbers, stacked, width = MAX_PARALLEL) {
  const placed = new Set();
  const out = [];
  let rest = [...numbers];
  while (rest.length > 0) {
    const ready = rest.filter((n) => stacked[n] === undefined || placed.has(stacked[n]));
    if (ready.length === 0) die(1, `these PRs are each other's base and have no order: ${rest.join(", ")}`);
    const wave = ready.slice(0, width);
    for (const n of wave) placed.add(n);
    out.push(wave);
    rest = rest.filter((n) => !wave.includes(n));
  }
  return out;
}

export function plan(root, numbers) {
  const list = [...new Set(numbers.map(checkNumber))];
  if (list.length === 0) die(1, "give at least one PR number");
  if (list.length > MAX_PRS) die(1, `at most ${MAX_PRS} PRs in one command`);
  const prs = list.map((n) => {
    const pr = normPr({ ...ghJson(root, ["pr", "view", n, "--json", `${PR_FIELDS},state`]) });
    if (!pr || pr.number !== n) die(2, `gh pr view ${n} returned unusable data`);
    return pr;
  });
  const notes = [];
  if (list.length !== numbers.length) notes.push("repeated numbers were dropped");
  // The same definition as prepare and the report: an open PR of this repository, whose head branch is this PR's base.
  // The default branch is what origin/HEAD says (a local git read; the config is not needed to order PRs).
  const defaultBranch = defaultBranchOf(root, undefined);
  const candidates = prs.map((pr) => ({ number: pr.number, headRef: pr.headRef, fork: pr.fork, open: pr.state === "OPEN" }));
  const stacked = {};
  for (const pr of prs) {
    const below = stackedBase(pr, candidates, defaultBranch);
    if (below) stacked[pr.number] = below.number;
  }
  const ordered = waves(list, stacked);
  return { ok: true, order: ordered.flat(), waves: ordered, stacked, startedAt: new Date().toISOString(), notes };
}

export function summary(root, numbers, since) {
  const list = [...new Set(numbers.map(checkNumber))];
  if (list.length === 0) die(1, "give at least one PR number");
  const from = Date.parse(since ?? "");
  if (Number.isNaN(from)) die(1, "--since must be the ISO time that plan printed as startedAt");
  const state = readState(root);
  const rows = list.map((n) => {
    const entry = state.prs[n];
    if (entry && entry.reviewedAt && Date.parse(entry.reviewedAt) >= from && entry.verdict && entry.report) {
      return { pr: n, verdict: entry.verdict, report: isAbsolute(entry.report) ? entry.report : resolve(root, entry.report) };
    }
    const why = entry?.status === "failed" ? `failed: ${entry.error ?? "unknown"}` : entry?.status === "in-progress" ? "still in progress" : "not reviewed in this run";
    return { pr: n, verdict: why, report: "none" };
  });
  // The counts and the groups come from the summary report.mjs wrote beside each report, never from model text.
  const shown = rows.map((row) => ({ label: `#${row.pr}`, verdict: row.verdict, report: row.report, summary: row.report === "none" ? undefined : readSummary(row.report) }));
  const table = tableOf(shown);
  const groups = groupsOf(shown).join("\n");
  const text = [table, "", TABLE_NOTE, ...(groups ? ["", groups] : [])].join("\n");
  return { ok: true, rows: rows.map((row, i) => ({ ...row, counts: shown[i].summary?.counts ?? null })), table, note: TABLE_NOTE, groups, text };
}

function main(argv) {
  if (argv.includes("--help") || argv.includes("-h")) {
    process.stdout.write(USAGE);
    process.exit(0);
  }
  const positional = [];
  const opts = {};
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === "--repo-root" || argv[i] === "--since") {
      if (i + 1 >= argv.length) die(1, `${argv[i]} needs a value`);
      opts[argv[i] === "--since" ? "since" : "repoRoot"] = argv[i + 1];
      i += 1;
    } else {
      positional.push(argv[i]);
    }
  }
  const [command, ...numbers] = positional;
  if (command !== "plan" && command !== "summary") {
    process.stderr.write(USAGE);
    process.exit(2);
  }
  const rootArg = opts.repoRoot ?? process.cwd();
  if (!existsSync(rootArg) || !statSync(rootArg).isDirectory()) die(1, `repo root is not a directory: ${rootArg}`);
  const root = realpathSync(rootArg);
  return command === "plan" ? plan(root, numbers) : summary(root, numbers, opts.since);
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  try {
    process.stdout.write(`${JSON.stringify(main(process.argv.slice(2)))}\n`);
  } catch (error) {
    if (!(error instanceof Fail)) throw error;
    process.stdout.write(`${JSON.stringify({ ok: false, reason: error.message })}\n`);
    process.exit(error.code);
  }
}
