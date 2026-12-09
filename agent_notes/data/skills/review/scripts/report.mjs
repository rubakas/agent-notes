#!/usr/bin/env node
// Renders the review's one fixed report from the verified findings, so its layout and its
// verdict are code over data, not prose a model chose.
//
//   node report.mjs <runDir> [--subject <text>] [--out <file>] [--previous <report.md>]
//
// Reads <runDir>/out/verify.json and out/coverage.json, <runDir>/meta.json, commits.txt,
// changed-files.txt and diff.patch, and optionally out/checks.json (a list of
// {name, state, detail}, state one of PASS FAIL NOT RUN SKIPPED) and out/follow-up.json (a
// list of strings). Writes <runDir>/report.md unless --out names another file, and prints
// the path, and report.ids.json (named after the report) beside it, which maps each display id
// to the finding's identity hash. --previous names the report of an earlier review of the same PR
// or branch: its sidecar is read, kept findings keep their id, and every finding carries a status
// word (open, fixed, new) after it.
// Exit 0 written; 2 usage or unreadable input. Node >= 18, node builtins only.

import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, readdirSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export const SECTIONS = ["Decisions needed", "Findings", "Checked and clean", "Dropped claims", "Follow-up"];
export const HEADER_LABELS = ["Verdict", "Findings", "Decisions", "Reviewed", "Checks"];
export const CHECK_STATES = ["PASS", "FAIL", "NOT RUN", "SKIPPED"];
const CHECK_ICON = { PASS: "✅", FAIL: "❌", "NOT RUN": "⬜", SKIPPED: "⏭" };
const SEVERITY_ORDER = ["critical", "major", "minor", "nit"];
const SEVERITY_DOT = { critical: "🔴", major: "🟠", minor: "🟡", nit: "⚪" };
const VERDICT_DOT = {
  MERGE: "🟢",
  "FIX THEN MERGE": "🟠",
  "DO NOT MERGE": "🔴",
  "READINESS NOT ESTABLISHED": "⬜",
};
const QUESTION_DOT = "🟣";
export const NIT_LINES = 5;

// The one place the verifier's severity words meet the report's: blocking is shown as critical.
export const SEVERITY_OF = { blocking: "critical", major: "major", minor: "minor", nit: "nit" };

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
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const sentence = (text, max) => cut(text, max).replace(/[.?!]*$/, "");
const cell = (text) => String(text ?? "").replace(/\s*[\r\n]+\s*/g, " ").replace(/\|/g, "\\|");
const real = (finding) => finding.verdict === "CONFIRMED" || finding.verdict === "PARTIAL";
const isNew = (finding) => finding.scope !== "pre-existing";
const isDecision = (finding) => finding.kind !== "defect";
const heavy = (finding) => finding.severity === "blocking" || finding.severity === "major";

/** Lines of one block, joined by a hard break; the last line has none. */
const block = (lines) => lines.join("\\\n");

const hasOptions = (decision) => Array.isArray(decision.decision?.options) && decision.decision.options.filter((o) => oneLine(o)).length >= 2;
const blocksOf = (decision) => {
  const given = oneLine(decision.decision?.blocks);
  if (given) return given;
  return decision.origin === "new" && heavy(decision) ? "merge" : "nothing";
};

/** A decision blocks the merge when its Blocks is `merge`. */
export const blocksMerge = (decision) => blocksOf(decision).toLowerCase() === "merge";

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
  const all = kept.filter((entry) => !isDecision(entry)).sort(order);
  return { defects: all.filter((entry) => entry.sev !== "nit"), nits: all.filter((entry) => entry.sev === "nit"), decisions };
}

/**
 * MERGE, FIX THEN MERGE or DO NOT MERGE, from the shaped findings alone. Pre-existing findings
 * and nits never change it. `reason` is at most 100 characters.
 */
export function deriveVerdict({ defects, decisions }) {
  const fresh = defects.filter((finding) => finding.origin === "new");
  const critical = fresh.filter((finding) => finding.sev === "critical").length;
  const major = fresh.filter((finding) => finding.sev === "major").length;
  const blockingQuestions = decisions.filter(blocksMerge).length;
  if (critical > 0) {
    return { word: "DO NOT MERGE", reason: cut(`${plural(critical, "new critical finding")} must be fixed first`, 100) };
  }
  if (major > 0 || blockingQuestions > 0) {
    const parts = [];
    if (major > 0) parts.push(plural(major, "new major finding"));
    if (blockingQuestions > 0) parts.push(plural(blockingQuestions, "blocking question"));
    return { word: "FIX THEN MERGE", reason: cut(`${parts.join(" and ")} to settle first`, 100) };
  }
  return { word: "MERGE", reason: "no new critical or major finding, and no question blocks the merge" };
}

/** The identity a finding keeps across re-reviews: the same problem in the same file. */
export const identityOf = (finding) => createHash("sha1").update(`${oneLine(finding.claim).toLowerCase()}|${finding.file}`).digest("hex");

const HEADING = /^### \S+ (F-\d+)(?: · (open|fixed|new))? · (critical|major|minor) · (new|pre-existing) · (verified|unverified) · (.*)$/;

/**
 * The findings still standing in an earlier report. `sidecar` maps the display ids of that report
 * to their identity hashes; an id without a hash cannot be matched and is left out.
 */
export function parsePrevious(text, sidecar) {
  const entries = new Map();
  const hashes = new Map();
  let max = 0;
  for (const id of Object.keys(sidecar)) max = Math.max(max, Number(id.replace(/\D/g, "")) || 0);
  for (const line of text.split("\n")) {
    const match = HEADING.exec(line);
    if (!match || match[2] === "fixed" || !sidecar[match[1]]) continue;
    entries.set(match[1], { id: match[1], hash: sidecar[match[1]], sev: match[3], origin: match[4], verified: match[5], problem: match[6] });
    hashes.set(sidecar[match[1]], match[1]);
  }
  return { entries, hashes, max };
}

/**
 * Display ids for the findings, in report order: F-01, F-02, and so on. On a re-review a finding
 * whose identity is in the earlier report keeps its id; a new one takes the next number after the
 * highest earlier one. `sidecar` is what to write beside this report.
 */
export function assignIds(defects, previous) {
  const hashes = defects.map(identityOf);
  const numbers = Array.from({ length: defects.length }, () => 0);
  const kept = new Set();
  const taken = new Set();
  let next = previous ? previous.max + 1 : 1;
  hashes.forEach((hash, i) => {
    const old = previous?.hashes.get(hash);
    if (old && !taken.has(old)) {
      taken.add(old);
      kept.add(i);
      numbers[i] = Number(old.replace(/\D/g, ""));
    }
  });
  numbers.forEach((_, i) => {
    if (!kept.has(i)) numbers[i] = next++;
  });
  const width = Math.max(...numbers, 0) > 99 ? 3 : 2;
  const ids = numbers.map((n) => `F-${String(n).padStart(width, "0")}`);
  const present = new Set(hashes);
  return {
    ids,
    statuses: ids.map((_, i) => (previous ? (kept.has(i) ? "open" : "new") : "")),
    fixed: previous ? [...previous.entries.values()].filter((entry) => !present.has(entry.hash)) : [],
    sidecar: Object.fromEntries(ids.map((id, i) => [id, hashes[i]])),
  };
}

const question = (text) => `${sentence(text, 160)}?`;

function renderQuestion(decision, index) {
  const info = decision.decision ?? {};
  const options = hasOptions(decision)
    ? info.options.slice(0, 3).map((option, i) => `${"ABC"[i]}) ${oneLine(option)}`).join(" · ")
    : "not provided";
  const lines = [
    `**Context:** ${cut(info.context || decision.severityRationale || decision.claim, 240)}`,
    `**Where:** \`${decision.file}:${decision.line}\``,
    `**Options:** ${options}`,
    `**Default:** ${oneLine(info.default) && oneLine(info.defaultReason) ? `${cut(info.default, 3)}. ${cut(info.defaultReason, 160)}` : "not provided"}`,
    `**Blocks:** ${cut(blocksOf(decision), 80)}`,
  ];
  return [`### ${QUESTION_DOT} Q${index} · ${question(decision.claim)}`, block(lines)].join("\n");
}

function fixLine(finding) {
  const probes = finding.probes ?? {};
  const wording = oneLine(finding.correctedWording);
  const fix = wording && wording !== oneLine(finding.claim) ? wording : oneLine(probes.remedy) || "Fix the cited code";
  return fix.replace(/^./, (c) => c.toUpperCase()).replace(/[.]*$/, "");
}

function renderFinding(finding, id, status) {
  const after = status ? ` · ${status}` : "";
  const title = sentence(oneLine(finding.title) || finding.claim, 120);
  // Without a separate title the claim is the heading and there is no What line to repeat it.
  const what = oneLine(finding.title) ? cut(finding.claim, 240) : "";
  const same = (a, b) => a.toLowerCase().replace(/[.?!\s]+$/, "") === b.toLowerCase().replace(/[.?!\s]+$/, "");
  const lines = [
    `**Where:** \`${finding.file}:${finding.line}\``,
    ...(what && !same(what, title) ? [`**What:** ${what}`] : []),
    `**Why:** ${cut(finding.severityRationale, 240)}`,
    `**Fix:** ${fixLine(finding)}`,
    `**Evidence:** read \`${finding.file}:${finding.line}\`${finding.quote ? ` \`${cut(finding.quote, 80)}\`` : ""}`,
  ];
  return [
    `### ${SEVERITY_DOT[finding.sev]} ${id}${after} · ${finding.sev} · ${finding.origin} · verified · ${title}`,
    block(lines),
  ].join("\n");
}

function renderFixed(previous) {
  return [
    `### ${SEVERITY_DOT[previous.sev]} ${previous.id} · fixed · ${previous.sev} · ${previous.origin} · ${previous.verified} · ${previous.problem}`,
    "**What:** No longer present in the reviewed change.",
  ].join("\n");
}

function renderNits(nits) {
  const shown = nits.slice(0, NIT_LINES).map((nit) => `\`${nit.file}:${nit.line}\` ${sentence(nit.claim, 100)}; ${fixLine(nit).toLowerCase()}`);
  const rest = nits.length - shown.length;
  if (rest > 0) shown.push(`+${rest} more of the same kind`);
  const origin = nits.some((nit) => nit.origin === "new") ? "new" : "pre-existing";
  return [`### ${SEVERITY_DOT.nit} N-01 · nit · ${origin} · style and naming, ${nits.length} places`, block(shown)].join("\n");
}

function checksCell(checks) {
  if (!checks.length) return "none run";
  return checks
    .map(({ name, state, detail }) => `${CHECK_ICON[state]} ${name} ${state}${oneLine(detail) ? ` (${oneLine(detail)})` : ""}`)
    .join(" · ");
}

function decisionsCell(decisions) {
  if (decisions.length === 0) return "none";
  const ids = decisions.map((decision, i) => ({ decision, id: `Q${i + 1}` }));
  const blocking = ids.filter(({ decision }) => blocksMerge(decision)).map(({ id }) => id);
  const bare = decisions.filter((decision) => !hasOptions(decision)).length;
  const parts = [blocking.length > 0 ? `${blocking.join(", ")} block${blocking.length === 1 ? "s" : ""} the merge` : "none block the merge"];
  if (bare > 0) parts.push(`${bare} without options`);
  return `${QUESTION_DOT} ${decisions.length} needed (${parts.join("; ")})`;
}

/** Everything the template needs, already read. Returns the report text. */
export function renderReport(data) {
  const { subject, verdict, defects, nits = [], decisions, counts, reviewed, checks, clean, followUp, previous } = data;
  const tally = (sev) => defects.filter((finding) => finding.sev === sev).length;
  // The counts are report entries: each finding once, and the nit group once.
  const entries = [...defects, ...(nits.length > 0 ? [{ origin: nits.some((nit) => nit.origin === "new") ? "new" : "pre-existing" }] : [])];
  const fresh = entries.filter((entry) => entry.origin === "new").length;
  const rows = [
    ["Verdict", `${VERDICT_DOT[verdict.word]} **${verdict.word}** · ${cell(cut(verdict.reason, 100))}`],
    [
      "Findings",
      `${SEVERITY_DOT.critical} ${tally("critical")} critical · ${SEVERITY_DOT.major} ${tally("major")} major · ${SEVERITY_DOT.minor} ${tally("minor")} minor · ${SEVERITY_DOT.nit} ${nits.length > 0 ? 1 : 0} nit group (new ${fresh} · pre-existing ${entries.length - fresh})`,
    ],
    ["Decisions", cell(decisionsCell(decisions))],
    [
      "Reviewed",
      cell(`\`${reviewed.base}..${reviewed.head}\` · ${reviewed.commits} commits · ${reviewed.files} files · +${reviewed.added}/−${reviewed.removed} · spec: ${reviewed.specs}`),
    ],
    ["Checks", cell(checksCell(checks))],
  ];

  const { ids, statuses, fixed } = assignIds(defects, previous);
  const findingBlocks = [
    ...defects.map((finding, i) => renderFinding(finding, ids[i], statuses[i])),
    ...(nits.length > 0 ? [renderNits(nits)] : []),
    ...fixed.map(renderFixed),
  ];

  const lines = [
    `# Review: ${cut(subject, 60)}`,
    "",
    "| | |",
    "|---|---|",
    ...rows.map(([label, value]) => `| **${label}** | ${value} |`),
    "",
    "## Decisions needed",
    "",
    decisions.length > 0 ? decisions.map((decision, i) => renderQuestion(decision, i + 1)).join("\n\n") : "None.",
    "",
    "## Findings",
    "",
    findingBlocks.length > 0 ? findingBlocks.join("\n\n") : "None.",
    "",
    "## Checked and clean",
    "",
    ...(clean.length > 0
      ? ["| Area | Result |", "|---|---|", ...clean.map(({ area, what }) => `| ${cell(area)} | ${cell(what)} |`)]
      : ["None."]),
    "",
    "## Dropped claims",
    "",
    `${counts.raised} raised · ${counts.refuted} refuted · ${counts.answered} answered by the repository`,
    "",
    "## Follow-up",
    "",
    followUp.length > 0 ? followUp.map((item, i) => `${i + 1}. ${oneLine(item)}`).join("\n") : "None.",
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

const sidecarOf = (reportFile) => `${reportFile.replace(/\.md$/, "")}.ids.json`;

/** An earlier report and the sidecar beside it; without the sidecar there is nothing to match. */
function loadPrevious(file) {
  if (!file) return undefined;
  const sidecar = sidecarOf(resolve(file));
  if (!existsSync(sidecar)) {
    process.stderr.write(`report.mjs: no ${sidecar}; numbering from 1 with no status words\n`);
    return undefined;
  }
  return parsePrevious(readFileSync(file, "utf8"), readJson(sidecar));
}

function buildData(runDir, subject, previousFile) {
  const out = join(runDir, "out");
  const entries = readJson(join(out, "verify.json")).codeReviewFindings ?? [];
  const coverage = readOptional(join(out, "coverage.json"), { ran: [], failed: [], skipped: [] });
  const meta = readOptional(join(runDir, "meta.json"), {});
  const shaped = shapeFindings(entries);
  const verdict = readiness(runDir) ?? deriveVerdict(shaped);
  const stats = diffStats(join(runDir, "diff.patch"));
  const specDir = join(runDir, "specs");
  const specIds = existsSync(specDir) ? readdirSync(specDir).map((name) => name.replace(/\.[^.]+$/, "")).sort() : [];
  const prefixed = (axis, finding) => oneLine(finding.claim).toLowerCase().startsWith(`${axis}:`);
  const surviving = [...shaped.defects, ...shaped.nits, ...shaped.decisions];
  const fromAdded = (finding) => prefixed("standards", finding) || prefixed("spec", finding);
  // A row appears only for an area a step reported as examined (coverage.ran) with no surviving
  // finding that can be tied to it. Standards and Spec findings carry their prefix; the five
  // original dimensions are told apart only by having no finding at all outside those prefixes.
  const clean = AXES.filter((axis) => coverage.ran.includes(axis))
    .filter((axis) => (axis === "standards" || axis === "spec" ? !surviving.some((f) => prefixed(axis, f)) : !surviving.some((f) => !fromAdded(f))))
    .map((axis) => ({ area: AXIS_LABEL[axis], what: "examined by its step, no finding survived verification" }));
  const declined = entries.filter((entry) => entry.verdict === "DECLINED");
  return {
    subject: subject || `changes ${String(meta.baseline ?? "").slice(0, 8)}..${String(meta.head ?? "").slice(0, 8)}`,
    verdict,
    ...shaped,
    counts: {
      raised: entries.length,
      refuted: declined.filter((entry) => !isDecision(entry)).length,
      answered: declined.filter(isDecision).length,
    },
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
    previous: loadPrevious(previousFile),
  };
}

const USAGE = "usage: report.mjs <runDir> [--subject <text>] [--out <file>] [--previous <report.md>]\n";

function main(argv) {
  const [runDirArg, ...rest] = argv;
  const options = {};
  for (let i = 0; i < rest.length; i += 2) {
    if (!["--subject", "--out", "--previous"].includes(rest[i]) || rest[i + 1] === undefined) {
      process.stderr.write(USAGE);
      return 2;
    }
    options[rest[i].slice(2)] = rest[i + 1];
  }
  if (!runDirArg) {
    process.stderr.write(USAGE);
    return 2;
  }
  const runDir = resolve(runDirArg);
  let text;
  let sidecar;
  try {
    const data = buildData(runDir, options.subject, options.previous);
    for (const check of data.checks) {
      if (!CHECK_STATES.includes(check.state)) throw new Error(`checks.json: "${check.state}" is not one of ${CHECK_STATES.join(", ")}`);
    }
    text = renderReport(data);
    sidecar = assignIds(data.defects, data.previous).sidecar;
  } catch (error) {
    process.stderr.write(`report.mjs: ${error instanceof Error ? error.message : String(error)}\n`);
    return 2;
  }
  const target = resolve(options.out ?? join(runDir, "report.md"));
  mkdirSync(dirname(target), { recursive: true });
  writeFileSync(target, text);
  writeFileSync(sidecarOf(target), `${JSON.stringify(sidecar, null, 2)}\n`);
  process.stdout.write(`${target}\n`);
  return 0;
}

if (
  process.argv[1] !== undefined &&
  import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href
) {
  process.exitCode = main(process.argv.slice(2));
}
