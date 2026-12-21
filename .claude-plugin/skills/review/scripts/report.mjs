#!/usr/bin/env node
// Renders the review's one fixed report from the verified findings, so its layout and its
// verdict are code over data, not prose a model chose.
//
//   node report.mjs <runDir> [--subject <text>] [--out <file>] [--previous <report.md>]
//                   [--usage <agents>,<tokens>,<seconds>] [--pr-dir <review dir>] [--date <YYYY-MM-DD>]
//
// Reads <runDir>/out/verify.json and out/coverage.json, <runDir>/meta.json, commits.txt,
// changed-files.txt and diff.patch, and optionally out/report.json (the merged findings the
// engine's writeup step produced), out/checks.json (a list of {name, state, detail, log?}, state one of
// PASS FAIL NOT RUN SKIPPED TIMED OUT NONE; log is the path of the check's log) and out/follow-up.json (a list of strings).
//
// With a valid out/report.json the findings, questions and nits are drawn from it, merged, one
// concern each. Without it the report is drawn from the verifier's own entries, one finding per real entry, and says so
// in a note and in the Checks row (Report data FAIL); with one that fails `check.mjs report` the verdict is READINESS NOT ESTABLISHED.
// The Verdict row is the sentence `check.mjs verdict` prints (verdictOfRun): the same function over the same merged findings.
//
// --usage adds a Run row (agents, tokens, seconds, which the skill has from the Workflow tool's completion); without it
// there is no such row. --pr-dir names a pull request's review directory (pr.json from `gh pr view` and select.json, the
// PR's item of `state.mjs select`): the title and the PR, Head, Base and Mode rows then describe the pull request.
//
// Writes <runDir>/report.md unless --out names another file, and prints the path (the one actually written: an --out
// that already exists is never overwritten, the report is written to the same name with -2, -3, ... instead), and
// report.ids.json (named after the report) beside it, which maps each display id to the finding's
// identity hash. --previous names the report of an earlier review of the same PR or branch: its
// sidecar is read, kept findings keep their id, and every finding carries a status word (open,
// fixed, new) after it.
// Exit 0 written; 2 usage or unreadable input. Node >= 18, node builtins only.

import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, readdirSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { checkReport, verdictOfRun } from "./check.mjs";
import { freeReportPath } from "./pr/reportPath.mjs";
import { CAPTURE_MARKER } from "./runDir.mjs";
import { SEVERITY_ORDER, SEVERITY_OF, VERDICT_WORDS, severityShown } from "./vocabulary.mjs";
import {
  blocksMerge,
  blocksOf,
  byRank,
  cut,
  isNew,
  NEEDS_VALIDATION,
  oneLine,
  optionList,
  plural,
  real,
  shapeFindings,
  tallyOf,
  verdictLine,
  verdictOf,
} from "./verdict.mjs";

export { SEVERITY_OF, blocksMerge, shapeFindings };
export const deriveVerdict = verdictOf;

// "Needs validation" is printed between Findings and Checked and clean, only when a finding needs it.
export const SECTIONS = ["Decisions needed", "Findings", "Checked and clean", "Dropped claims", "Follow-up"];
// The header rows, in order. A pull request adds PR, Head, Base and Mode after Verdict; --usage adds Run last.
export const HEADER_LABELS = ["Verdict", "Findings", "Evidence", "Decisions", "Reviewed", "Checks"];
export const PR_LABELS = ["PR", "Head", "Base", "Mode"];
/** Lines of a reproduction kept in the report. */
export const REPRO_LINES = 40;
export const CHECK_STATES = ["PASS", "FAIL", "NOT RUN", "SKIPPED", "TIMED OUT", "NONE"];
const CHECK_ICON = { PASS: "✅", FAIL: "❌", "NOT RUN": "⬜", SKIPPED: "⏭", "TIMED OUT": "⏱", NONE: "➖" };
const SEVERITY_DOT = { critical: "🔴", major: "🟠", minor: "🟡", nit: "⚪" };
const VERDICT_DOT = Object.fromEntries(VERDICT_WORDS.map((word, i) => [word, ["🟢", "🟠", "🔴", "⬜"][i]]));
const QUESTION_DOT = "🟣";
export const NIT_LINES = 5;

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

const sentence = (text, max) => cut(text, max).replace(/[.?!]*$/, "");
const lcFirst = (text) => text.replace(/^[A-Z](?![A-Z])/, (c) => c.toLowerCase());
const ucFirst = (text) => text.replace(/^./, (c) => c.toUpperCase());
const cell = (text) => String(text ?? "").replace(/\s*[\r\n]+\s*/g, " ").replace(/\|/g, "\\|");
const plain = (text) => oneLine(text).replace(/[.]+$/, "");

/** Lines of one block, joined by a hard break; the last line has none. */
const block = (lines) => lines.join("\\\n");

const hasOptions = (decision) => (decision.options ?? optionList(decision)).length >= 2;
/** The identity a finding keeps across re-reviews: the same problem in the same file. */
export const identityOf = (finding) =>
  createHash("sha1").update(`${oneLine(finding.claim).toLowerCase()}|${finding.file}`).digest("hex");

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
  const hashes = defects.map((finding) => finding.identity ?? identityOf(finding));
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

// ---------------------------------------------------------------------------------------------
// Views: what the template prints, whichever way the findings were produced.

/** `read path:line` gets its path in backticks; any other evidence is free text and stays as written. */
const evidenceText = (evidence) => oneLine(evidence).replace(/^read (\S+)/, (_, path) => `read \`${path.replace(/[`,.;]+$/, "")}\``);

/** A reproduction with its lines kept, at most REPRO_LINES of them; the last line says how many were left out. */
export function blockText(raw) {
  const lines = String(raw ?? "")
    .replace(/\r\n?/g, "\n")
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, "")
    .split("\n")
    .map((line) => line.replace(/\s+$/, ""));
  while (lines.length > 0 && lines[0] === "") lines.shift();
  while (lines.length > 0 && lines.at(-1) === "") lines.pop();
  if (lines.length > REPRO_LINES) {
    const kept = lines.slice(0, REPRO_LINES - 1);
    return [...kept, `… ${lines.length - kept.length} more lines`].join("\n");
  }
  return lines.join("\n");
}

/** The path a verifier traced to reach the code, as its hop list; nothing when it traced none. */
const hopsOf = (entry) => {
  const hops = oneLine(entry?.probes?.reachability);
  return /^(?:unverified|none|n\/a)\b/i.test(hops) ? "" : cut(hops, 240);
};

/** A code block that its own contents cannot close. */
function fenced(text) {
  const longest = Math.max(2, ...[...text.matchAll(/`+/g)].map((run) => run[0].length));
  const mark = "`".repeat(longest + 1);
  return `${mark}text\n${text}\n${mark}`;
}

const placeOf = (file, line, symbol) => `\`${file}:${line}\`${symbol ? ` (${symbol})` : ""}`;

function fixLine(finding) {
  const probes = finding.probes ?? {};
  const wording = oneLine(finding.correctedWording);
  const fix = wording && wording !== oneLine(finding.claim) ? wording : oneLine(probes.remedy) || "Fix the cited code";
  return ucFirst(fix).replace(/[.]*$/, "");
}

/** A finding as the verifier reported it, one entry to one finding. */
function viewOfEntry(entry) {
  const hasTitle = oneLine(entry.title) !== "";
  return {
    sev: entry.sev,
    origin: entry.origin,
    identity: identityOf(entry),
    file: entry.file,
    line: entry.line,
    title: sentence(hasTitle ? entry.title : entry.claim, 120),
    where: placeOf(entry.file, entry.line),
    what: hasTitle ? cut(entry.claim, 240) : "",
    why: cut(entry.severityRationale, 240),
    fix: fixLine(entry),
    trace: `read \`${entry.file}:${entry.line}\`${entry.quote ? ` \`${cut(entry.quote, 80)}\`` : ""}`,
    traceRaw: "",
    hops: hopsOf(entry),
    level: entry.evidence,
    howToValidate: oneLine(entry.howToValidate),
    repro: blockText(entry.repro),
    nitLine: `\`${entry.file}:${entry.line}\` ${sentence(entry.claim, 100)}; ${lcFirst(fixLine(entry))}`,
  };
}

function questionOfEntry(entry) {
  const info = entry.decision ?? {};
  const options = optionList(entry);
  const letter = oneLine(info.default).slice(0, 1).toUpperCase();
  const index = "ABC".indexOf(letter);
  return {
    question: `${sentence(entry.claim, 160)}?`,
    context: cut(info.context || entry.severityRationale || entry.claim, 240),
    where: placeOf(entry.file, entry.line),
    options: options.length >= 2 ? options.slice(0, 3) : [],
    defaultIndex: index >= 0 && index < options.length ? index : -1,
    defaultReason: oneLine(info.defaultReason),
    blocks: cut(blocksOf(entry), 80),
    blocksMerge: blocksMerge(entry),
  };
}

/** The sources of a merged item, as verifier entries. */
const sourceEntries = (item, entries) => item.sources.map((i) => entries[i]).filter(Boolean);

function viewOfMerged(finding, entries) {
  const sources = sourceEntries(finding, entries);
  const primary = [...sources].sort((a, b) => SEVERITY_ORDER.indexOf(severityShown(a.severity)) - SEVERITY_ORDER.indexOf(severityShown(b.severity)))[0];
  return {
    sev: finding.severity,
    origin: finding.scope === "pre-existing" ? "pre-existing" : "new",
    identity: identityOf(primary ?? { claim: finding.title, file: finding.where.file }),
    title: plain(finding.title),
    where: placeOf(finding.where.file, finding.where.line, finding.where.symbol),
    what: oneLine(finding.what),
    why: oneLine(finding.why),
    fix: ucFirst(plain(finding.fix)),
    trace: evidenceText(finding.trace),
    traceRaw: String(finding.trace ?? ""),
    hops: hopsOf(primary),
    level: finding.evidence,
    howToValidate: oneLine(finding.howToValidate),
    repro: blockText(finding.repro),
    file: finding.where.file,
    line: finding.where.line,
    dimension: finding.dimension,
  };
}

function questionOfMerged(question) {
  return {
    question: oneLine(question.question),
    context: oneLine(question.context),
    where: question.where ? placeOf(question.where.file, question.where.line, question.where.symbol) : "",
    options: question.options.map((o) => oneLine(o).replace(/^[A-C][:.)]\s+/, "")),
    defaultIndex: question.default,
    defaultReason: oneLine(question.defaultReason),
    blocks: oneLine(question.blocks),
    blocksMerge: oneLine(question.blocks).toLowerCase() === "merge",
  };
}

function nitsOfMerged(nits, entries) {
  const lines = nits.map((nit) => `\`${nit.where.file}:${nit.where.line}\` ${plain(nit.problem)}; ${lcFirst(plain(nit.fix))}`);
  const origins = nits.map((nit) => (sourceEntries(nit, entries).some(isNew) ? "new" : "pre-existing"));
  return { lines, origin: origins.includes("new") ? "new" : "pre-existing", origins };
}

// ---------------------------------------------------------------------------------------------
// Rendering

function renderQuestion(q, index) {
  const options = q.options.length >= 2 ? q.options.map((option, i) => `${"ABC"[i]}) ${option}`).join(" · ") : "not provided";
  const chosen = q.defaultIndex >= 0 && q.defaultIndex < q.options.length && q.defaultReason;
  const lines = [
    `**Context:** ${q.context}`,
    ...(q.where ? [`**Where:** ${q.where}`] : []),
    `**Options:** ${options}`,
    `**Default:** ${chosen ? `${"ABC"[q.defaultIndex]}. ${q.defaultReason}` : "not provided"}`,
    `**Blocks:** ${q.blocks}`,
  ];
  return [`### ${QUESTION_DOT} Q${index} · ${q.question}`, block(lines)].join("\n");
}

/**
 * The Evidence line, and the reproduction under it when there is one. A finding that was run says so, with the path
 * it traced when it has one; the commands and their output go in the block, never in the line as well.
 */
function evidenceOf(view) {
  const command = /^\$ /.test(view.traceRaw);
  if (view.level === "run") {
    const code = view.repro || (command ? blockText(view.traceRaw) : "");
    const restated = command || (code && oneLine(code).includes(view.trace));
    return { line: `**Evidence:** reproduced by running · run${restated || !view.trace ? "" : ` · ${view.trace}`}`, code };
  }
  const hops = view.hops ? ` · path: ${view.hops}` : "";
  return { line: `**Evidence:** ${view.trace}${view.level ? ` · ${view.level}` : ""}${hops}`, code: view.repro };
}

function renderFinding(view, id, status) {
  const after = status ? ` · ${status}` : "";
  const norm = (text) => text.toLowerCase().replace(/[.?!\s]+$/, "");
  const evidence = evidenceOf(view);
  const lines = [
    `**Where:** ${view.where}`,
    ...(view.what && norm(view.what) !== norm(view.title) ? [`**What:** ${view.what}`] : []),
    `**Why:** ${view.why}`,
    `**Fix:** ${view.fix}`,
    evidence.line,
  ];
  return [
    `### ${SEVERITY_DOT[view.sev]} ${id}${after} · ${view.sev} · ${view.origin} · verified · ${view.title}`,
    block(lines),
    ...(evidence.code ? ["", fenced(evidence.code)] : []),
  ].join("\n");
}

/** A finding the review could neither trace nor run: what it saw, and the exact step that would settle it. */
function renderUnproven(view, id) {
  const lines = [
    `**Where:** ${view.where}`,
    ...(view.what ? [`**What:** ${view.what}`] : []),
    `**Why it matters:** ${view.why}`,
    `**How to validate:** ${view.howToValidate || "not provided"}`,
  ];
  return [
    `### ⬜ ${id} · raised ${view.sev} · ${view.origin} · ${view.title}`,
    block(lines),
    ...(view.repro ? ["", fenced(view.repro)] : []),
  ].join("\n");
}

function renderFixed(previous) {
  return [
    `### ${SEVERITY_DOT[previous.sev]} ${previous.id} · fixed · ${previous.sev} · ${previous.origin} · ${previous.verified} · ${previous.problem}`,
    "**What:** No longer present in the reviewed change.",
  ].join("\n");
}

function renderNits(nits) {
  const shown = nits.lines.slice(0, NIT_LINES);
  const rest = nits.lines.length - shown.length;
  if (rest > 0) shown.push(`+${rest} more of the same kind`);
  return [`### ${SEVERITY_DOT.nit} N-01 · nit · ${nits.origin} · style and naming, ${plural(nits.lines.length, "place")}`, block(shown)].join("\n");
}

// The review's own checks are not test results. Anything else in the list that passed or failed is one.
const OWN_CHECKS = new Set(["Findings schema", "Verdict check", "Report data", "Working tree"]);
const RESULT_STATES = new Set(["PASS", "FAIL", "TIMED OUT"]);
// A finding that says a suite or CI passed. Only a warning: the words are a heuristic, and the verdict never reads them.
const RESULT_CLAIMS = [
  /\bgreen\s+(test\s+)?(suite|tests?|build|ci)\b/i,
  /\b(tests?|test suite|suite|ci|build)\s+(still\s+|all\s+)?(passes|passed|is green|are green|stays green|stay green)\b/i,
  /\b(passing|passes the)\s+(test\s+)?(suite|tests?|ci)\b/i,
  /\ball (the )?tests (pass|passed|are passing)\b/i,
];

/**
 * The findings (their titles) that state the result of a test, suite or CI when no such result is in the run: the
 * model was told to say "no test covers this" instead, and this notices when it did not. A warning only.
 */
export function resultClaimsOf(views, checks) {
  if (checks.some((check) => !OWN_CHECKS.has(check.name) && RESULT_STATES.has(check.state))) return [];
  return views
    .filter((view) => RESULT_CLAIMS.some((pattern) => pattern.test([view.title, view.what, view.why, view.claim, view.fix].filter(Boolean).join(" "))))
    .map((view) => String(view.title ?? view.claim ?? "a finding"));
}

/** `unconfigured`: the repository's config names no setup, suite or lint command, so there is nothing of its own to run. */
function checksCell(checks, unconfigured = false, setupFailed = [], resultClaims = []) {
  if (!checks.length && setupFailed.length === 0 && resultClaims.length === 0) return unconfigured ? "none configured" : "none run";
  const lines = checks.map(({ name, state, detail, log }) => {
    // A check that found nothing to run is not a failure and not "not run": it says so in its own words.
    if (state === "NONE") return `${CHECK_ICON.NONE} ${name}: ${oneLine(detail) || "nothing configured"}`;
    // A passing check shows its counts only; the log is named for a check that did not pass.
    const notes = [oneLine(detail), state !== "PASS" && oneLine(log) ? `log ${oneLine(log)}` : ""].filter(Boolean);
    return `${CHECK_ICON[state]} ${name} ${state}${notes.length > 0 ? ` (${notes.join("; ")})` : ""}`;
  });
  const failedSetup = setupFailed.map(({ name, exit }) => `${CHECK_ICON.FAIL} setup failed: ${oneLine(name)} (exit ${exit})`);
  const warned = resultClaims.length === 0 ? [] : [`⚠ ${plural(resultClaims.length, "finding")} states a test or CI result although none ran (${resultClaims.map(oneLine).join("; ")})`];
  return [...failedSetup, ...(unconfigured ? ["setup, suite and lint: none configured"] : []), ...lines, ...warned].join(" · ");
}

function decisionsCell(questions) {
  if (questions.length === 0) return "none";
  const blocking = questions.map((q, i) => (q.blocksMerge ? `Q${i + 1}` : "")).filter(Boolean);
  const bare = questions.filter((q) => q.options.length < 2).length;
  const parts = [blocking.length > 0 ? `${blocking.join(", ")} block${blocking.length === 1 ? "s" : ""} the merge` : "none block the merge"];
  if (bare > 0) parts.push(`${bare} without options`);
  return `${QUESTION_DOT} ${questions.length} needed (${parts.join("; ")})`;
}

/**
 * The Findings row. `new:` counts what this change introduced, severity by severity; `pre-existing:` follows only when
 * there is any, and names only the severities that occur; `need validation` counts the findings the review could neither
 * trace nor run. The counts are tallyOf()'s, the same ones the verdict sentence and the batch table read.
 */
export function findingsRow(counts) {
  const part = (bucket, onlyPresent) =>
    SEVERITY_ORDER.filter((sev) => !onlyPresent || bucket[sev] > 0)
      .map((sev) => `${SEVERITY_DOT[sev]} ${bucket[sev]} ${sev}`)
      .join(" · ");
  const older = SEVERITY_ORDER.reduce((sum, sev) => sum + counts.preExisting[sev], 0);
  return [
    `new: ${part(counts.new, false)}`,
    ...(older > 0 ? [`pre-existing: ${part(counts.preExisting, true)}`] : []),
    ...(counts.needsValidation > 0 ? [`⬜ ${counts.needsValidation} need validation`] : []),
  ].join(" · ");
}

/** What the Dropped claims section says: where the claims the steps raised went. The parts add up to the raised ones. */
function droppedLine(counts) {
  const parts = [`${plural(counts.raised, "claim")} raised by the steps`, `${counts.merged} merged as duplicates`, `${counts.declined} declined by verification`];
  if (counts.unverifiable > 0) parts.push(`${counts.unverifiable} could not be verified`);
  if (counts.unaccounted > 0) parts.push(`${counts.unaccounted} not accounted for by the verifier`);
  return parts.join(" · ");
}

/** `--usage <agents>,<tokens>,<seconds>` as the Run row's text. */
export function usageText({ agents, tokens, seconds }) {
  const count = tokens >= 1_000_000 ? `${(tokens / 1_000_000).toFixed(1).replace(/\.0$/, "")}M` : tokens >= 1000 ? `${Math.round(tokens / 1000)}k` : String(tokens);
  const total = Math.round(seconds);
  const time = total >= 60 ? `${Math.floor(total / 60)} min ${total % 60} s` : `${total} s`;
  return `${plural(agents, "agent")} · ${count} tokens · ${time}`;
}

/** Everything the template needs, already read. Returns the report text. */
export function renderReport(data) {
  const { subject, verdict, defects, nits, decisions, counts, reviewed, checks, clean, followUp, previous, note, usage, pr } = data;
  const unproven = data.unproven ?? [];
  const nitGroup = nits && nits.lines.length > 0 ? nits : undefined;
  // One unit everywhere: a finding is counted once, and each nit line is one finding. The counts are the verdict's own.
  const nitUnits = (nitGroup?.lines ?? []).map((_, i) => ({ sev: "nit", origin: nitGroup.origins?.[i] ?? nitGroup.origin }));
  const tally = data.tally ?? tallyOf({ defects, unproven, nits: nitUnits });
  const levelCount = (level) => [...defects, ...unproven].filter((finding) => finding.level === level).length;
  const rows = [
    ["Verdict", `${VERDICT_DOT[verdict.word]} **${verdict.word}** · ${cell(verdict.reason)}`],
    ...(pr ? PR_LABELS.map((label, i) => [label, cell(pr.rows[i])]) : []),
    ["Findings", findingsRow(tally)],
    ["Evidence", `${levelCount("run")} run · ${levelCount("traced")} traced · ${levelCount(NEEDS_VALIDATION)} needs validation`],
    ["Decisions", cell(decisionsCell(decisions))],
    [
      "Reviewed",
      cell(`\`${reviewed.base}..${reviewed.head}\` · ${plural(reviewed.commits, "commit")} · ${plural(reviewed.files, "file")} · +${reviewed.added}/−${reviewed.removed} · spec: ${reviewed.specs}`),
    ],
    ["Checks", cell(checksCell(checks, pr?.unconfigured === true, pr?.setupFailed ?? [], data.resultClaims ?? []))],
    ...(usage ? [["Run", cell(usageText(usage))]] : []),
  ];

  const { ids, statuses, fixed } = assignIds(defects, previous);
  const findingBlocks = [
    ...defects.map((finding, i) => renderFinding(finding, ids[i], statuses[i])),
    ...(nitGroup ? [renderNits(nitGroup)] : []),
    ...fixed.map(renderFixed),
  ];
  const validationBlocks = unproven.map((view, i) => renderUnproven(view, `V-${String(i + 1).padStart(2, "0")}`));

  const lines = [
    `# ${pr ? pr.title : `Review: ${cut(subject, 60)}`}`,
    "",
    "| | |",
    "|---|---|",
    ...rows.map(([label, value]) => `| **${label}** | ${value} |`),
    "",
    ...(decisions.length > 0 ? ["## Decisions needed", "", decisions.map((question, i) => renderQuestion(question, i + 1)).join("\n\n"), ""] : []),
    "## Findings",
    "",
    ...(note ? [`**Note:** ${note}`, ""] : []),
    findingBlocks.length > 0 ? findingBlocks.join("\n\n") : "None.",
    "",
    ...(validationBlocks.length > 0 ? ["## Needs validation", "", validationBlocks.join("\n\n"), ""] : []),
    "## Checked and clean",
    "",
    ...(clean.length > 0
      ? ["| Area | Result |", "|---|---|", ...clean.map(({ area, what }) => `| ${cell(area)} | ${cell(what)} |`)]
      : ["None."]),
    "",
    "## Dropped claims",
    "",
    droppedLine(counts),
    "",
    "## Follow-up",
    "",
    followUp.length > 0 ? followUp.map((item, i) => `${i + 1}. ${oneLine(item)}`).join("\n") : "None.",
    "",
  ];
  return lines.join("\n");
}

// ---------------------------------------------------------------------------------------------
// Reading a run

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

const HERE = dirname(fileURLToPath(import.meta.url));

/** What the Checks row says when the report is drawn from the verifier's own entries. */
const UNMERGED = "rendered from unmerged entries";

/** Paths the review printed are repository-relative: the run's root is stripped wherever it appears. */
function scrubberFor(runDir, meta) {
  const roots = new Set();
  const add = (root) => {
    if (!root) return;
    roots.add(root);
    if (existsSync(root)) roots.add(realpathSync(root));
    if (root.startsWith("/private/")) roots.add(root.slice("/private".length));
  };
  add(meta.root);
  const marker = runDir.indexOf(CAPTURE_MARKER);
  if (marker > 0) add(runDir.slice(0, marker));
  const ordered = [...roots].filter((r) => r.length > 1).sort((a, b) => b.length - a.length);
  const strip = (text) => ordered.reduce((out, root) => out.split(`${root}/`).join(""), text);
  const deep = (value) => {
    if (typeof value === "string") return strip(value);
    if (Array.isArray(value)) return value.map(deep);
    if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, deep(v)]));
    return value;
  };
  return deep;
}

/** A ref name is shown whole; only a commit id is shortened. */
const shown = (ref) => (/^[0-9a-f]{7,40}$/.test(String(ref)) ? String(ref).slice(0, 8) : String(ref ?? "?"));

/** The engine's own checks, listed when the skill wrote no checks.json. */
function engineChecks(runDir, meta, ready, reportState) {
  const out = join(runDir, "out");
  const schema = spawnSync(process.execPath, [join(HERE, "check.mjs"), "findings", join(out, "verify.json")], { encoding: "utf8" });
  const checks = [
    { name: "Findings schema", state: schema.status === 0 ? "PASS" : "FAIL", detail: "" },
    { name: "Verdict check", state: ready ? "PASS" : "FAIL", detail: "" },
    reportState,
  ];
  const recorded = join(out, "tree.json");
  const tree = existsSync(recorded) ? { stdout: readFileSync(recorded, "utf8") } : spawnSync(process.execPath, [join(HERE, "capture.mjs"), "check-tree", runDir], { encoding: "utf8", cwd: meta.root && existsSync(meta.root) ? meta.root : runDir });
  try {
    const changed = JSON.parse(tree.stdout).changed;
    if (!Array.isArray(changed)) throw new Error("no comparison");
    checks.push(
      changed.length === 0
        ? { name: "Working tree", state: "PASS", detail: "unchanged" }
        : { name: "Working tree", state: "FAIL", detail: `${changed.length} paths changed during the review` }
    );
  } catch {
    checks.push({ name: "Working tree", state: "NOT RUN", detail: "could not be compared" });
  }
  checks.push({ name: "Suite and lint", state: "NOT RUN", detail: "branch mode runs no suite" });
  return checks;
}

/**
 * CI as `gh pr checks` printed it into ci.txt (the output, then EXIT=<code>). A PR that GitHub runs no checks for is
 * NONE, which is neither a failure nor "not run" nor pending; pending checks are NOT RUN and say so; a failed one fails.
 */
export function ciCheck(text) {
  const rows = text.split("\n").filter((line) => line.trim() !== "" && !/^EXIT=\d+$/.test(line));
  const exit = Number(/^EXIT=(\d+)$/m.exec(text)?.[1] ?? NaN);
  if (rows.length === 0 || rows.some((line) => /no checks reported/i.test(line))) {
    return { name: "CI", state: "NONE", detail: "no checks configured for this PR on GitHub" };
  }
  const status = (line) => (line.split("\t")[1] ?? "").trim().toLowerCase();
  const failed = rows.filter((line) => status(line) === "fail").map((line) => line.split("\t")[0].trim());
  const pending = rows.filter((line) => status(line) === "pending").length;
  const passed = rows.filter((line) => status(line) === "pass").length;
  if (failed.length > 0) return { name: "CI", state: "FAIL", detail: `${failed.length} of ${rows.length} checks failed: ${failed.join(", ")}` };
  if (pending > 0 || exit === 8) return { name: "CI", state: "NOT RUN", detail: `${pending || "some"} of ${rows.length} checks still pending on GitHub` };
  if (passed > 0) return { name: "CI", state: "PASS", detail: `${passed} check${passed === 1 ? "" : "s"}` };
  return { name: "CI", state: "NOT RUN", detail: "GitHub's checks could not be read" };
}

/** The checks as the Checks row shows them: log paths relative to the repository root, CI computed from ci.txt in PR mode. */
function checksOf(checks, prDir) {
  if (!prDir) return checks;
  const dir = resolve(prDir);
  const roots = [resolve(dir, "..", "..", "..")];
  if (existsSync(roots[0])) roots.push(realpathSync(roots[0]));
  const rel = (text) => roots.reduce((out, root) => String(out ?? "").split(`${root}/`).join(""), text);
  const ci = join(dir, "ci.txt");
  const entry = existsSync(ci) ? ciCheck(readFileSync(ci, "utf8")) : undefined;
  // CI is computed from ci.txt, replacing the skill's own entry in its place, or added at the end when it listed none.
  const listed = entry === undefined ? checks : checks.some((check) => check.name === "CI") ? checks.map((check) => (check.name === "CI" ? entry : check)) : [...checks, entry];
  return listed.map((check) => ({ ...check, detail: rel(check.detail), ...(check.log === undefined ? {} : { log: rel(check.log) }) }));
}

/** The pull request's rows from its review directory: pr.json, select.json and, for the stack, the state file. */
function prInfo(prDir, date) {
  const dir = resolve(prDir);
  const pr = readOptional(join(dir, "pr.json"), {});
  const plan = readOptional(join(dir, "select.json"), {});
  const number = pr.number ?? plan.number;
  const head = String(pr.headRefOid ?? plan.head ?? "");
  const base = String(pr.baseRefName ?? plan.base ?? "?");
  const headRef = String(pr.headRefName ?? plan.headRef ?? "?");
  // Which PR this one is stacked on is decided once, by prepare (state.mjs stackedBase), and recorded in select.json.
  const below = plan.stackedOn ? String(plan.stackedOn) : null;
  const retargetTo = plan.retargetTo;
  const from = plan.reviewBase ? shown(plan.reviewBase) : "";
  // Always the word and the reason: a full review says why it is not incremental.
  const mode =
    plan.mode === "delta"
      ? `incremental · since \`${shown(plan.previousHead ?? plan.reviewBase)}\``
      : plan.mode === "rewritten"
        ? `full · head changed since the last review (\`${shown(plan.previousHead)}\`), incremental not possible because ${/not in the repository/.test(String(plan.note ?? "")) ? "that head is no longer in the repository" : "the branch was rewritten"}`
        : plan.kind === "re-review"
          ? `full · head unchanged since the last review (\`${shown(plan.previousHead ?? head)}\`), so there is no increment to review; reviewed again from the merge base`
          : "full · first review by this tool of this head";
  const stack = below
    ? `stacked on PR #${below}, reviewed from \`${from || "?"}\` · merge after #${below}`
    : from
      ? `reviewed from \`${from}\``
      : "";
  const setupFailed = Array.isArray(plan.setupFailed) ? plan.setupFailed : [];
  const configured = plan.checksConfigured;
  const unconfigured = configured !== undefined && configured.setup === 0 && configured.suite === false && configured.lint === 0;
  return {
    unconfigured,
    setupFailed,
    number,
    stackedOn: below,
    retargetTo: retargetTo ?? null,
    title: `PR #${number} review: ${date}, head ${shown(head)}`,
    rows: [
      `#${number} · ${cut(pr.title ?? plan.title ?? "", 120)}${pr.url ? ` · ${pr.url}` : ""}`,
      `\`${shown(head)}\` · ${headRef}`,
      `${base}${stack ? ` · ${stack}` : ""}`,
      mode,
    ],
  };
}

/**
 * The claims the steps raised and where each went, from the dedupe note in coverage and the verified entries. When the
 * verifier named the claims each entry settles (`claimIds`, against the places in out/dedupe.json), every claim is counted
 * under the entry that lists it: raised = merged + declined + unverifiable + findings + unaccounted. Without them (an
 * older run, a parts run) an entry stands for one claim and the places' duplicates are the difference.
 */
function claimCounts(coverage, entries, itemCount, groups = new Map()) {
  const found = (coverage.notes ?? [])
    .map(String)
    .map((line) => line.match(/^(\d+) reported finding\(s\) (?:merged into (\d+) entr|grouped into (\d+) place)/))
    .find(Boolean);
  const raised = found ? Number(found[1]) : entries.length;
  const places = found ? Number(found[2] ?? found[3]) : entries.length;
  if (groups.size === 0 || !entries.some((entry) => Array.isArray(entry.claimIds))) {
    return {
      raised,
      merged: raised - places + (entries.filter(real).length - itemCount),
      declined: entries.filter((entry) => entry.verdict === "DECLINED").length,
      unverifiable: entries.filter((entry) => entry.verdict === "UNVERIFIABLE").length,
      unaccounted: 0,
    };
  }
  const taken = new Set();
  const claimsOf = (entry) => {
    const place = groups.get(entry.group);
    if (!place || !Array.isArray(entry.claimIds)) return 1;
    const own = [...new Set(entry.claimIds)].filter((id) => place.sources?.includes(id) && !taken.has(id));
    for (const id of own) taken.add(id);
    return Math.max(own.length, 1);
  };
  const per = entries.map((entry) => ({ entry, n: claimsOf(entry) }));
  const sum = (test) => per.filter(({ entry }) => test(entry)).reduce((total, { n }) => total + n, 0);
  return {
    raised,
    merged: sum(real) - itemCount,
    declined: sum((entry) => entry.verdict === "DECLINED"),
    unverifiable: sum((entry) => entry.verdict === "UNVERIFIABLE"),
    unaccounted: Math.max(0, raised - per.reduce((total, { n }) => total + n, 0)),
  };
}

function buildData(runDir, subject, previousFile, extra = {}) {
  const out = join(runDir, "out");
  const meta = readOptional(join(runDir, "meta.json"), {});
  const scrub = scrubberFor(runDir, meta);
  const rawVerify = readJson(join(out, "verify.json"));
  const entries = scrub(rawVerify.codeReviewFindings ?? []);
  const coverage = readOptional(join(out, "coverage.json"), { ran: [], failed: [], skipped: [] });
  const shaped = shapeFindings(entries);

  // The merged findings, when the writeup step produced them and they keep the rules.
  let merged;
  let note = "";
  let reportProblem = "";
  let reportState;
  const reportFile = join(out, "report.json");
  if (existsSync(reportFile)) {
    let problems;
    try {
      problems = checkReport(rawVerify, readJson(reportFile));
    } catch (error) {
      problems = [error instanceof Error ? error.message : String(error)];
    }
    if (problems.length === 0) {
      merged = scrub(readJson(reportFile));
      reportState = { name: "Report data", state: "PASS", detail: "every verified entry is in one finding" };
    } else {
      reportProblem = `out/report.json breaks its rules (${oneLine(problems[0])})`;
      note = `${reportProblem}${problems.length > 1 ? ` and ${problems.length - 1} more` : ""}; findings are listed as raised, so duplicates are not merged.`;
      reportState = { name: "Report data", state: "FAIL", detail: UNMERGED };
    }
  } else {
    reportState = { name: "Report data", state: "FAIL", detail: UNMERGED };
    const rejectedFile = join(out, "report.rejected.json");
    if (existsSync(rejectedFile)) {
      // finish.mjs set a writeup aside that broke its rules; the verdict and this report come from the verifier's entries.
      let problems;
      try {
        problems = checkReport(rawVerify, readJson(rejectedFile));
      } catch (error) {
        problems = [error instanceof Error ? error.message : String(error)];
      }
      note = `the merged writeup broke its rules (${oneLine(problems[0] ?? "it could not be read")}${problems.length > 1 ? ` and ${problems.length - 1} more` : ""}), so findings are listed as the verifier raised them, one per entry, and duplicates are not merged.`;
    } else if (shaped.defects.length + shaped.unproven.length + shaped.nits.length + shaped.decisions.length > 0) {
      note = "out/report.json is missing, so findings are listed as raised and duplicates are not merged.";
    }
  }

  // A reproduction the review could not start is said once, whatever the number of findings it was meant for.
  const notRun = (coverage.notes ?? []).find((line) => String(line).startsWith("reproduction not run:"));
  if (notRun) note = note ? `${note} ${oneLine(notRun)}.` : `${oneLine(notRun)}.`;

  let defects;
  let unproven;
  let nits;
  let decisions;
  if (merged) {
    const views = merged.findings.map((f) => viewOfMerged(f, entries)).sort(byRank);
    defects = views.filter((view) => view.level !== NEEDS_VALIDATION);
    unproven = views.filter((view) => view.level === NEEDS_VALIDATION);
    nits = nitsOfMerged(merged.nits, entries);
    decisions = merged.questions.map(questionOfMerged);
  } else {
    defects = shaped.defects.map(viewOfEntry);
    unproven = shaped.unproven.map(viewOfEntry);
    nits = {
      lines: shaped.nits.map((n) => viewOfEntry(n).nitLine),
      origin: shaped.nits.some((n) => n.origin === "new") ? "new" : "pre-existing",
      origins: shaped.nits.map((n) => n.origin),
    };
    decisions = shaped.decisions.map(questionOfEntry);
  }

  // The sentence `check.mjs verdict` prints: one function over the same findings.
  const run = verdictOfRun(runDir);
  const verdict = { word: run.word, reason: scrub(run.reason) };
  const ready = { ok: !run.refused };
  const tally = run.counts;

  const stats = diffStats(join(runDir, "diff.patch"));
  const specDir = join(runDir, "specs");
  const specIds = existsSync(specDir) ? readdirSync(specDir).map((name) => name.replace(/\.[^.]+$/, "")).sort() : [];
  const prefixed = (axis, finding) => oneLine(finding.claim).toLowerCase().startsWith(`${axis}:`);
  const surviving = [...shaped.defects, ...shaped.unproven, ...shaped.nits, ...shaped.decisions];
  // A row appears only for an area a step reported as examined (coverage.ran) with no surviving finding (merged
  // entry, nit or one that needs validation) that the area contributed to. What contributed is derived, not read from
  // the prose: the dedupe record (out/dedupe.json) lists the steps behind each verified entry, and the entry names its
  // group. An entry that cannot be tied to a group falls back to its claim's prefix (Standards:, Spec:); one with
  // neither counts against every area, because nothing says it did not come from there.
  const dedupe = readOptional(join(out, "dedupe.json"), undefined);
  const groups = new Map((Array.isArray(dedupe?.groups) ? dedupe.groups : []).map((group) => [group.id, group]));
  const fromAdded = (finding) => prefixed("standards", finding) || prefixed("spec", finding);
  const dimsOf = (finding) => {
    const place = groups.get(finding.group);
    if (place === undefined) return undefined;
    const own = Array.isArray(finding.claimIds) && place.claimDims ? finding.claimIds.map((id) => place.claimDims[String(id)]).filter(Boolean) : [];
    return own.length > 0 ? own : place.dims;
  };
  const contributes = (axis, finding) => {
    const dims = dimsOf(finding);
    if (Array.isArray(dims)) return dims.includes(axis);
    if (fromAdded(finding)) return prefixed(axis, finding);
    return dedupe !== undefined || (axis !== "standards" && axis !== "spec");
  };
  const clean = AXES.filter((axis) => coverage.ran.includes(axis))
    .filter((axis) => !surviving.some((finding) => contributes(axis, finding)))
    .map((axis) => ({ area: AXIS_LABEL[axis], what: "examined by its step, no finding survived verification" }));
  const checksFile = join(out, "checks.json");
  const checks = checksOf(existsSync(checksFile) ? readJson(checksFile) : engineChecks(runDir, meta, ready.ok, reportState), extra.prDir);
  return {
    // Free text from the user or a PR never reaches a command line: the title of a PR report comes from pr.json, the
    // subject of any other from the run's own meta.json (the branch name capture cut to a safe alphabet).
    subject: subject || (/^[A-Za-z0-9._/#@+-]+$/.test(String(meta.target ?? "")) ? meta.target : `changes ${shown(meta.baseline)}..${shown(meta.head)}`),
    verdict,
    tally,
    defects,
    unproven,
    nits,
    decisions,
    note,
    counts: claimCounts(coverage, entries, defects.length + unproven.length + nits.lines.length + decisions.length, groups),
    usage: extra.usage,
    pr: extra.prDir ? prInfo(extra.prDir, extra.date) : undefined,
    reviewed: {
      base: shown(meta.baseline),
      head: shown(meta.head),
      commits: countLines(join(runDir, "commits.txt")),
      files: countLines(join(runDir, "changed-files.txt")),
      added: stats.added,
      removed: stats.removed,
      specs: specIds.length > 0 ? specIds.join(", ") : "none",
    },
    checks,
    resultClaims: resultClaimsOf([...defects, ...unproven], checks),
    clean,
    followUp: readOptional(join(out, "follow-up.json"), []),
    previous: loadPrevious(previousFile),
  };
}

const sidecarOf = (reportFile) => `${reportFile.replace(/\.md$/, "")}.ids.json`;

/**
 * What a summary across reviews needs, drawn from the same data the report was: the verdict line, the counts, each
 * finding with its id, the questions, the follow-up and CI. Written beside the report as <report>.summary.json and
 * read by summary.mjs, so no model text goes into a summary.
 */
export function summaryOf(data, ids) {
  const nitUnits = (data.nits?.lines ?? []).map((_, i) => ({ sev: "nit", origin: data.nits.origins?.[i] ?? data.nits.origin }));
  const tally = data.tally ?? tallyOf({ defects: data.defects, unproven: data.unproven ?? [], nits: nitUnits });
  const level = (name) => [...data.defects, ...(data.unproven ?? [])].filter((view) => view.level === name).length;
  const ci = data.checks.find((check) => check.name === "CI");
  return {
    version: 1,
    verdict: verdictLine(data.verdict),
    word: data.verdict.word,
    counts: tally,
    evidence: { run: level("run"), traced: level("traced"), needsValidation: level(NEEDS_VALIDATION) },
    findings: data.defects.map((view, i) => ({ id: ids[i], sev: view.sev, origin: view.origin, title: view.title, file: view.file ?? "", line: view.line ?? "", level: view.level ?? "" })),
    questions: data.decisions.map((q, i) => ({
      id: `Q${i + 1}`,
      question: q.question,
      default: q.defaultIndex >= 0 && q.defaultIndex < q.options.length && q.defaultReason ? `${"ABC"[q.defaultIndex]}. ${q.defaultReason}` : "not provided",
      blocks: q.blocks,
      blocksMerge: q.blocksMerge,
    })),
    followUp: data.followUp,
    ci: ci ? { state: ci.state, detail: oneLine(ci.detail) } : null,
    pr: data.pr ? { number: data.pr.number, stackedOn: data.pr.stackedOn, retargetTo: data.pr.retargetTo } : null,
  };
}

export const summaryPathOf = (reportFile) => `${reportFile.replace(/\.md$/, "")}.summary.json`;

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

const USAGE =
  "usage: report.mjs <runDir> [--subject <text>] [--out <file> [--overwrite]] [--previous <report.md>] [--usage <agents>,<tokens>,<seconds>] [--pr-dir <review dir>] [--date <YYYY-MM-DD>]\n";

/** `--usage 12,480000,300` as {agents, tokens, seconds}; undefined when it is not three non-negative numbers. */
function parseUsage(text) {
  const parts = String(text).split(",").map((part) => part.trim());
  if (parts.length !== 3 || !parts.every((part) => /^\d+(?:\.\d+)?$/.test(part))) return undefined;
  const [agents, tokens, seconds] = parts.map(Number);
  return { agents, tokens, seconds };
}

export function main(argv) {
  const [runDirArg, ...args] = argv;
  // --overwrite: write the report to the --out name even when it exists (finish.mjs, rendering the same run again).
  const overwrite = args.includes("--overwrite");
  const rest = args.filter((arg) => arg !== "--overwrite");
  const options = {};
  for (let i = 0; i < rest.length; i += 2) {
    if (!["--subject", "--out", "--previous", "--usage", "--pr-dir", "--date"].includes(rest[i]) || rest[i + 1] === undefined) {
      process.stderr.write(USAGE);
      return 2;
    }
    options[rest[i].slice(2)] = rest[i + 1];
  }
  const usage = options.usage === undefined ? undefined : parseUsage(options.usage);
  if ((options.usage !== undefined && !usage) || (options.date !== undefined && !/^\d{4}-\d{2}-\d{2}$/.test(options.date))) {
    process.stderr.write(USAGE);
    return 2;
  }
  if (!runDirArg) {
    process.stderr.write(USAGE);
    return 2;
  }
  const runDir = resolve(runDirArg);
  let text;
  let sidecar;
  let summary;
  try {
    const data = buildData(runDir, options.subject, options.previous, {
      usage,
      prDir: options["pr-dir"],
      date: options.date ?? new Date().toISOString().slice(0, 10),
    });
    for (const check of data.checks) {
      if (!CHECK_STATES.includes(check.state)) throw new Error(`checks.json: "${check.state}" is not one of ${CHECK_STATES.join(", ")}`);
    }
    text = renderReport(data);
    const assigned = assignIds(data.defects, data.previous);
    sidecar = assigned.sidecar;
    summary = summaryOf(data, assigned.ids);
  } catch (error) {
    process.stderr.write(`report.mjs: ${error instanceof Error ? error.message : String(error)}\n`);
    return 2;
  }
  // A report named with --out is never overwritten: a name that is taken (or whose sidecar is) gets -2, -3, ...
  // The default <runDir>/report.md belongs to its run directory and is rewritten when the run is rendered again.
  const target = options.out === undefined ? resolve(runDir, "report.md") : overwrite ? resolve(options.out) : freeReportPath(resolve(options.out));
  mkdirSync(dirname(target), { recursive: true });
  writeFileSync(target, text);
  writeFileSync(sidecarOf(target), `${JSON.stringify(sidecar, null, 2)}\n`);
  writeFileSync(summaryPathOf(target), `${JSON.stringify(summary, null, 2)}\n`);
  process.stdout.write(`${target}\n`);
  return 0;
}

if (
  process.argv[1] !== undefined &&
  import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href
) {
  process.exitCode = main(process.argv.slice(2));
}
