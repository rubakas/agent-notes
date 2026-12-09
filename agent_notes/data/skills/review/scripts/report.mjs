#!/usr/bin/env node
// Renders the review's one fixed report from the verified findings, so its layout and its
// verdict are code over data, not prose a model chose.
//
//   node report.mjs <runDir> [--subject <text>] [--out <file>]
//
// Reads <runDir>/out/verify.json and out/coverage.json, <runDir>/meta.json, commits.txt,
// changed-files.txt and diff.patch, and optionally out/checks.json (a list of
// {name, state, detail}, state one of PASS FAIL NOT RUN SKIPPED) and out/follow-up.json (a
// list of strings). Writes <runDir>/report.md unless --out names another file, and prints
// the path. Exit 0 written; 2 usage or unreadable input.
// Node >= 18, node builtins only.

import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, readdirSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export const SECTIONS = ["Decisions needed", "Findings", "Checked and clean", "Dropped claims", "Follow-up"];
export const CHECK_STATES = ["PASS", "FAIL", "NOT RUN", "SKIPPED"];
const SEVERITY_ORDER = ["critical", "major", "minor", "nit"];
const SEVERITY_OF = { blocking: "critical", major: "major", minor: "minor" };
const AXES = ["correctness", "security", "radius", "falsifiability", "delivery", "standards", "spec"];
const AXIS_LABEL = {
  correctness: "Correctness",
  security: "Security",
  radius: "Blast radius",
  falsifiability: "Test falsifiability",
  delivery: "Delivery",
  standards: "Standards",
  spec: "Spec",
};

const oneLine = (text) => String(text ?? "").replace(/\s+/g, " ").trim();
const cut = (text, max) => {
  const line = oneLine(text);
  return line.length > max ? `${line.slice(0, max - 1)}…` : line;
};
const sentence = (text, max) => cut(text, max).replace(/[.?!]*$/, "");
const real = (finding) => finding.verdict === "CONFIRMED" || finding.verdict === "PARTIAL";
const isNew = (finding) => finding.scope !== "pre-existing";
const isDecision = (finding) => finding.kind !== "defect";
const heavy = (finding) => finding.severity === "blocking" || finding.severity === "major";

/** The findings the report shows: real ones, with the report's severity and origin words. */
export function shapeFindings(entries) {
  const kept = entries.filter(real).map((entry) => ({
    ...entry,
    sev: SEVERITY_OF[entry.severity] ?? "minor",
    origin: isNew(entry) ? "new" : "pre-existing",
  }));
  const rank = (finding) => SEVERITY_ORDER.indexOf(finding.sev);
  const order = (a, b) =>
    rank(a) - rank(b) ||
    (a.origin === b.origin ? 0 : a.origin === "new" ? -1 : 1) ||
    String(a.file).localeCompare(String(b.file)) ||
    Number(a.line) - Number(b.line);
  const decisions = kept.filter(isDecision).sort(order);
  const defects = kept.filter((entry) => !isDecision(entry)).sort(order);
  return { defects, decisions };
}

/** A decision blocks the merge when it is a new, real, blocking or major question. */
export const blocksMerge = (decision) => decision.origin === "new" && heavy(decision);

/**
 * MERGE, FIX THEN MERGE or DO NOT MERGE, from the shaped findings alone. Pre-existing findings
 * never change it. `reason` is at most 100 characters.
 */
export function deriveVerdict({ defects, decisions }) {
  const fresh = defects.filter((finding) => finding.origin === "new");
  const critical = fresh.filter((finding) => finding.sev === "critical").length;
  const major = fresh.filter((finding) => finding.sev === "major").length;
  const blockingQuestions = decisions.filter(blocksMerge).length;
  if (critical > 0) {
    return { word: "DO NOT MERGE", reason: cut(`${critical} new critical finding(s) must be fixed first`, 100) };
  }
  if (major > 0 || blockingQuestions > 0) {
    const parts = [];
    if (major > 0) parts.push(`${major} new major finding(s)`);
    if (blockingQuestions > 0) parts.push(`${blockingQuestions} blocking question(s)`);
    return { word: "FIX THEN MERGE", reason: cut(`${parts.join(" and ")} to settle first`, 100) };
  }
  return { word: "MERGE", reason: "no new critical or major finding, and no question blocks the merge" };
}

/** Stable across re-reviews: the same problem in the same place keeps its id. */
function idFor(finding, taken) {
  const identity = `${oneLine(finding.claim).toLowerCase()}|${finding.file}`;
  const digest = createHash("sha1").update(identity).digest("hex");
  for (let length = 4; length <= digest.length; length += 1) {
    const id = `F-${digest.slice(0, length)}`;
    if (!taken.has(id)) {
      taken.add(id);
      return id;
    }
  }
  return `F-${digest}`;
}

const question = (text) => `${sentence(text, 160)}?`;

function renderQuestion(decision, index) {
  const blocks = blocksMerge(decision) ? "merge" : "nothing";
  return [
    `### Q${index} · ${question(decision.claim)}`,
    `- **Context:** ${cut(decision.severityRationale || decision.claim, 240)}`,
    `- **Where:** \`${decision.file}:${decision.line}\``,
    "- **Options:** A) Accept the behaviour as it is · B) Change it as the finding describes",
    `- **Default:** ${blocks === "merge" ? "B" : "A"}. ${blocks === "merge" ? "The question blocks the merge until an owner answers it" : "Nothing depends on the answer yet"}`,
    `- **Blocks:** ${blocks}`,
  ].join("\n");
}

function renderFinding(finding, id) {
  const probes = finding.probes ?? {};
  const fix = oneLine(finding.correctedWording) && finding.correctedWording !== finding.claim
    ? oneLine(finding.correctedWording)
    : oneLine(probes.remedy) || "Fix the cited code";
  return [
    `### ${id} · ${finding.sev} · ${finding.origin} · verified · ${sentence(finding.claim, 120)}`,
    `- **Where:** \`${finding.file}:${finding.line}\``,
    `- **What:** ${cut(finding.claim, 240)}`,
    `- **Why:** ${cut(finding.severityRationale, 240)}`,
    `- **Fix:** ${fix.replace(/^./, (c) => c.toUpperCase()).replace(/[.]*$/, "")}`,
    `- **Evidence:** read ${finding.file}:${finding.line}${finding.quote ? ` \`${cut(finding.quote, 80)}\`` : ""}`,
  ].join("\n");
}

function renderChecks(checks) {
  if (!checks.length) return "none run";
  return checks
    .map(({ name, state, detail }) => `${name} ${state}${detail ? ` (${oneLine(detail)})` : ""}`)
    .join(" · ");
}

/** Everything the template needs, already read. Returns the report text. */
export function renderReport(data) {
  const { subject, verdict, defects, decisions, counts, reviewed, checks, clean, followUp } = data;
  const taken = new Set();
  const fresh = defects.filter((finding) => finding.origin === "new").length;
  const tally = (sev) => defects.filter((finding) => finding.sev === sev).length;
  const old = defects.length - fresh;
  const lines = [
    `# Review: ${cut(subject, 60)} · ${verdict.word}`,
    "",
    `- **Verdict:** ${verdict.word}. ${cut(verdict.reason, 100)}`,
    `- **Findings:** ${tally("critical")} critical · ${tally("major")} major · ${tally("minor")} minor · 0 nit group (new ${fresh} · pre-existing ${old})`,
    `- **Decisions:** ${decisions.length > 0 ? `${decisions.length} needed (${decisions.map((_, i) => `Q${i + 1}`).join(", ")})` : "none"}`,
    `- **Reviewed:** \`${reviewed.base}..${reviewed.head}\` · ${reviewed.commits} commits · ${reviewed.files} files · +${reviewed.added}/−${reviewed.removed} · spec: ${reviewed.specs}`,
    `- **Checks:** ${renderChecks(checks)}`,
    "",
    "## Decisions needed",
    decisions.length > 0 ? decisions.map((decision, i) => renderQuestion(decision, i + 1)).join("\n\n") : "None.",
    "",
    "## Findings",
    defects.length > 0 ? defects.map((finding) => renderFinding(finding, idFor(finding, taken))).join("\n\n") : "None.",
    "",
    "## Checked and clean",
    clean.length > 0 ? clean.map(({ area, what }) => `- **${area}:** ${what}`).join("\n") : "None.",
    "",
    "## Dropped claims",
    `${counts.raised} raised · ${counts.refuted} refuted · ${counts.answered} answered`,
    "",
    "## Follow-up",
    followUp.length > 0 ? followUp.map((item) => `- [ ] ${oneLine(item)}`).join("\n") : "None.",
    "",
  ];
  return lines.join("\n");
}

function readJson(file) {
  return JSON.parse(readFileSync(file, "utf8"));
}

function readOptional(file, fallback) {
  return existsSync(file) ? readJson(file) : fallback;
}

function countLines(file) {
  return existsSync(file) ? readFileSync(file, "utf8").split("\n").filter((line) => line.trim() !== "").length : 0;
}

function diffStats(file) {
  if (!existsSync(file)) return { added: 0, removed: 0 };
  let added = 0;
  let removed = 0;
  for (const line of readFileSync(file, "utf8").split("\n")) {
    if (line.startsWith("+++") || line.startsWith("---")) continue;
    if (line.startsWith("+")) added += 1;
    else if (line.startsWith("-")) removed += 1;
  }
  return { added, removed };
}

/** The verdict check.mjs computes decides whether readiness was established at all. */
function readiness(runDir) {
  const check = join(dirname(fileURLToPath(import.meta.url)), "check.mjs");
  const result = spawnSync(process.execPath, [check, "verdict", runDir], { encoding: "utf8" });
  const line = oneLine(result.stdout);
  if (result.status !== 0 || line.startsWith("Readiness not established")) {
    return { word: "READINESS NOT ESTABLISHED", reason: cut(line.replace(/^Verdict not established:\s*/, ""), 100) };
  }
  return null;
}

function buildData(runDir, subject) {
  const out = join(runDir, "out");
  const entries = readJson(join(out, "verify.json")).codeReviewFindings ?? [];
  const coverage = readOptional(join(out, "coverage.json"), { ran: [], failed: [], skipped: [] });
  const meta = readOptional(join(runDir, "meta.json"), {});
  const shaped = shapeFindings(entries);
  const verdict = readiness(runDir) ?? deriveVerdict(shaped);
  const stats = diffStats(join(runDir, "diff.patch"));
  const specDir = join(runDir, "specs");
  const specIds = existsSync(specDir) ? readdirSync(specDir).map((name) => name.replace(/\.[^.]+$/, "")).sort() : [];
  const attributed = (axis) =>
    shaped.defects.some((finding) => oneLine(finding.claim).toLowerCase().startsWith(`${axis}:`));
  const noFindings = shaped.defects.length === 0 && shaped.decisions.length === 0;
  const clean = AXES.filter((axis) => coverage.ran.includes(axis))
    .filter((axis) => (axis === "standards" || axis === "spec" ? !attributed(axis) : noFindings || !shaped.defects.some((finding) => !/^(standards|spec):/i.test(oneLine(finding.claim)))))
    .map((axis) => ({ area: AXIS_LABEL[axis], what: "examined, nothing to report" }));
  const refuted = entries.filter((entry) => entry.verdict === "DECLINED").length;
  return {
    subject: subject || `changes ${String(meta.baseline ?? "").slice(0, 8)}..${String(meta.head ?? "").slice(0, 8)}`,
    verdict,
    ...shaped,
    counts: { raised: entries.length, refuted, answered: shaped.decisions.length },
    reviewed: {
      base: String(meta.baseline ?? "?").slice(0, 8),
      head: String(meta.head ?? "?").slice(0, 8),
      commits: countLines(join(runDir, "commits.txt")),
      files: countLines(join(runDir, "changed-files.txt")),
      added: stats.added,
      removed: stats.removed,
      specs: specIds.length > 0 ? specIds.join(", ") : "none",
    },
    checks: readOptional(join(out, "checks.json"), []),
    clean,
    followUp: readOptional(join(out, "follow-up.json"), []),
  };
}

function main(argv) {
  const [runDirArg, ...rest] = argv;
  const options = {};
  for (let i = 0; i < rest.length; i += 2) {
    if (!["--subject", "--out"].includes(rest[i]) || rest[i + 1] === undefined) {
      process.stderr.write("usage: report.mjs <runDir> [--subject <text>] [--out <file>]\n");
      return 2;
    }
    options[rest[i].slice(2)] = rest[i + 1];
  }
  if (!runDirArg) {
    process.stderr.write("usage: report.mjs <runDir> [--subject <text>] [--out <file>]\n");
    return 2;
  }
  const runDir = resolve(runDirArg);
  let text;
  try {
    const data = buildData(runDir, options.subject);
    for (const check of data.checks) {
      if (!CHECK_STATES.includes(check.state)) throw new Error(`checks.json: "${check.state}" is not one of ${CHECK_STATES.join(", ")}`);
    }
    text = renderReport(data);
  } catch (error) {
    process.stderr.write(`report.mjs: ${error instanceof Error ? error.message : String(error)}\n`);
    return 2;
  }
  const target = resolve(options.out ?? join(runDir, "report.md"));
  mkdirSync(dirname(target), { recursive: true });
  writeFileSync(target, text);
  process.stdout.write(`${target}\n`);
  return 0;
}

if (
  process.argv[1] !== undefined &&
  import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href
) {
  process.exitCode = main(process.argv.slice(2));
}
