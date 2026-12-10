#!/usr/bin/env node
// Renders the review's one fixed report from the verified findings, so its layout and its
// verdict are code over data, not prose a model chose.
//
//   node report.mjs <runDir> [--subject <text>] [--out <file>] [--previous <report.md>]
//
// Reads <runDir>/out/verify.json and out/coverage.json, <runDir>/meta.json, commits.txt,
// changed-files.txt and diff.patch, and optionally out/report.json (the merged findings the
// engine's writeup step produced), out/checks.json (a list of {name, state, detail}, state one of
// PASS FAIL NOT RUN SKIPPED) and out/follow-up.json (a list of strings).
//
// With a valid out/report.json the findings, questions and nits are drawn from it, merged, one
// concern each. Without it the report is drawn from the verifier's own entries, one finding per real entry, and says so
// in a note and in the Checks row (Report data FAIL); with one that fails `check.mjs report` the verdict is READINESS NOT ESTABLISHED. The verdict
// word is always computed from out/verify.json, never from report.json.
//
// Writes <runDir>/report.md unless --out names another file, and prints the path, and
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
import { checkReport } from "./check.mjs";
import { CAPTURE_MARKER } from "./runDir.mjs";

// "Needs validation" is printed between Findings and Checked and clean, only when a finding needs it.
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
const lcFirst = (text) => text.replace(/^[A-Z](?![A-Z])/, (c) => c.toLowerCase());
const ucFirst = (text) => text.replace(/^./, (c) => c.toUpperCase());
const cell = (text) => String(text ?? "").replace(/\s*[\r\n]+\s*/g, " ").replace(/\|/g, "\\|");
const real = (finding) => finding.verdict === "CONFIRMED" || finding.verdict === "PARTIAL";
const isNew = (finding) => finding.scope !== "pre-existing";
const isDecision = (finding) => finding.kind !== "defect";
const heavy = (finding) => finding.severity === "blocking" || finding.severity === "major";
const plain = (text) => oneLine(text).replace(/[.]+$/, "");

/** Lines of one block, joined by a hard break; the last line has none. */
const block = (lines) => lines.join("\\\n");

const optionList = (decision) => (decision.decision?.options ?? []).map((o) => oneLine(o).replace(/^[A-C][:.)]\s+/, "")).filter(Boolean);
const hasOptions = (decision) => (decision.options ?? optionList(decision)).length >= 2;
const blocksOf = (decision) => {
  const given = oneLine(decision.decision?.blocks);
  if (given) return given;
  return decision.origin === "new" && heavy(decision) ? "merge" : "nothing";
};

/** A decision blocks the merge when its Blocks is `merge`. Works on an entry or on a question view. */
export const blocksMerge = (decision) => decision.blocksMerge ?? blocksOf(decision).toLowerCase() === "merge";

const NEEDS_VALIDATION = "needs-validation";

/**
 * The findings the report shows: real ones, with the report's severity and origin words. A defect whose
 * evidence is needs-validation is listed apart (`unproven`): it is reported, and it counts toward nothing.
 */
export function shapeFindings(entries) {
  const kept = entries.filter(real).map((entry) => ({
    ...entry,
    sev: SEVERITY_OF[entry.severity] ?? "minor",
    origin: isNew(entry) ? "new" : "pre-existing",
  }));
  const decisions = kept.filter(isDecision).sort(byRank);
  const all = kept.filter((entry) => !isDecision(entry)).sort(byRank);
  const sized = all.filter((entry) => entry.sev !== "nit");
  return {
    defects: sized.filter((entry) => entry.evidence !== NEEDS_VALIDATION),
    unproven: sized.filter((entry) => entry.evidence === NEEDS_VALIDATION),
    nits: all.filter((entry) => entry.sev === "nit"),
    decisions,
  };
}

function byRank(a, b) {
  const rank = (finding) => SEVERITY_ORDER.indexOf(finding.sev);
  return (
    rank(a) - rank(b) ||
    (a.origin === b.origin ? 0 : a.origin === "new" ? -1 : 1) ||
    String(a.file).localeCompare(String(b.file)) ||
    Number(a.line) - Number(b.line)
  );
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
    evidence: `read \`${entry.file}:${entry.line}\`${entry.quote ? ` \`${cut(entry.quote, 80)}\`` : ""}`,
    level: entry.evidence,
    howToValidate: oneLine(entry.howToValidate),
    repro: oneLine(entry.repro),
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
  const primary = [...sources].sort((a, b) => (SEVERITY_ORDER.indexOf(SEVERITY_OF[a.severity] ?? "minor") - SEVERITY_ORDER.indexOf(SEVERITY_OF[b.severity] ?? "minor")))[0];
  return {
    sev: finding.severity,
    origin: finding.scope === "pre-existing" ? "pre-existing" : "new",
    identity: identityOf(primary ?? { claim: finding.title, file: finding.where.file }),
    title: plain(finding.title),
    where: placeOf(finding.where.file, finding.where.line, finding.where.symbol),
    what: oneLine(finding.what),
    why: oneLine(finding.why),
    fix: ucFirst(plain(finding.fix)),
    evidence: evidenceText(finding.trace),
    level: finding.evidence,
    howToValidate: oneLine(finding.howToValidate),
    repro: oneLine(finding.repro),
    file: finding.where.file,
    line: finding.where.line,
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
  const origin = nits.some((nit) => sourceEntries(nit, entries).some(isNew)) ? "new" : "pre-existing";
  return { lines, origin };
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

function renderFinding(view, id, status) {
  const after = status ? ` · ${status}` : "";
  const norm = (text) => text.toLowerCase().replace(/[.?!\s]+$/, "");
  const lines = [
    `**Where:** ${view.where}`,
    ...(view.what && norm(view.what) !== norm(view.title) ? [`**What:** ${view.what}`] : []),
    `**Why:** ${view.why}`,
    `**Fix:** ${view.fix}`,
    `**Evidence:** ${view.evidence}${view.level ? ` · ${view.level}` : ""}`,
    ...(view.repro ? [`**Repro:** ${view.repro}`] : []),
  ];
  return [`### ${SEVERITY_DOT[view.sev]} ${id}${after} · ${view.sev} · ${view.origin} · verified · ${view.title}`, block(lines)].join("\n");
}

/** A finding the review could neither trace nor run: what it saw, and the exact step that would settle it. */
function renderUnproven(view, id) {
  const lines = [
    `**Where:** ${view.where}`,
    ...(view.what ? [`**What:** ${view.what}`] : []),
    `**Why it matters:** ${view.why}`,
    `**How to validate:** ${view.howToValidate || "not provided"}`,
    ...(view.repro ? [`**Repro:** ${view.repro}`] : []),
  ];
  return [`### ⬜ ${id} · raised ${view.sev} · ${view.origin} · ${view.title}`, block(lines)].join("\n");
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

function checksCell(checks) {
  if (!checks.length) return "none run";
  return checks
    .map(({ name, state, detail }) => `${CHECK_ICON[state]} ${name} ${state}${oneLine(detail) ? ` (${oneLine(detail)})` : ""}`)
    .join(" · ");
}

function decisionsCell(questions) {
  if (questions.length === 0) return "none";
  const blocking = questions.map((q, i) => (q.blocksMerge ? `Q${i + 1}` : "")).filter(Boolean);
  const bare = questions.filter((q) => q.options.length < 2).length;
  const parts = [blocking.length > 0 ? `${blocking.join(", ")} block${blocking.length === 1 ? "s" : ""} the merge` : "none block the merge"];
  if (bare > 0) parts.push(`${bare} without options`);
  return `${QUESTION_DOT} ${questions.length} needed (${parts.join("; ")})`;
}

/** Everything the template needs, already read. Returns the report text. */
export function renderReport(data) {
  const { subject, verdict, defects, nits, decisions, counts, reviewed, checks, clean, followUp, previous, note } = data;
  const unproven = data.unproven ?? [];
  const nitGroup = nits && nits.lines.length > 0 ? nits : undefined;
  const tally = (sev) => defects.filter((finding) => finding.sev === sev).length;
  // The counts are report entries: each finding once, and the nit group once.
  const entries = [...defects, ...(nitGroup ? [{ origin: nitGroup.origin }] : [])];
  const fresh = entries.filter((entry) => entry.origin === "new").length;
  const rows = [
    ["Verdict", `${VERDICT_DOT[verdict.word]} **${verdict.word}** · ${cell(cut(verdict.reason, 100))}`],
    [
      "Findings",
      `${SEVERITY_DOT.critical} ${tally("critical")} critical · ${SEVERITY_DOT.major} ${tally("major")} major · ${SEVERITY_DOT.minor} ${tally("minor")} minor · ${SEVERITY_DOT.nit} ${nitGroup ? 1 : 0} nit group (new ${fresh} · pre-existing ${entries.length - fresh})${unproven.length > 0 ? ` · ⬜ ${unproven.length} need validation` : ""}`,
    ],
    ["Decisions", cell(decisionsCell(decisions))],
    [
      "Reviewed",
      cell(`\`${reviewed.base}..${reviewed.head}\` · ${plural(reviewed.commits, "commit")} · ${plural(reviewed.files, "file")} · +${reviewed.added}/−${reviewed.removed} · spec: ${reviewed.specs}`),
    ],
    ["Checks", cell(checksCell(checks))],
  ];

  const { ids, statuses, fixed } = assignIds(defects, previous);
  const findingBlocks = [
    ...defects.map((finding, i) => renderFinding(finding, ids[i], statuses[i])),
    ...(nitGroup ? [renderNits(nitGroup)] : []),
    ...fixed.map(renderFixed),
  ];
  const validationBlocks = unproven.map((view, i) => renderUnproven(view, `V-${String(i + 1).padStart(2, "0")}`));

  const lines = [
    `# Review: ${cut(subject, 60)}`,
    "",
    "| | |",
    "|---|---|",
    ...rows.map(([label, value]) => `| **${label}** | ${value} |`),
    "",
    "## Decisions needed",
    "",
    decisions.length > 0 ? decisions.map((question, i) => renderQuestion(question, i + 1)).join("\n\n") : "None.",
    "",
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
    `${counts.raised} raised · ${counts.refuted} refuted · ${counts.answered} answered by the repository`,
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

/** The verdict check.mjs computes decides whether readiness was established at all. */
function readiness(runDir) {
  const result = spawnSync(process.execPath, [join(HERE, "check.mjs"), "verdict", runDir], { encoding: "utf8" });
  const line = oneLine(result.stdout);
  if (result.status !== 0 || line.startsWith("Readiness not established")) {
    return { word: "READINESS NOT ESTABLISHED", reason: cut(line.replace(/^Verdict not established:\s*/, ""), 100), ok: false };
  }
  return { ok: true };
}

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
  const tree = spawnSync(process.execPath, [join(HERE, "capture.mjs"), "check-tree", runDir], { encoding: "utf8", cwd: meta.root && existsSync(meta.root) ? meta.root : runDir });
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

function buildData(runDir, subject, previousFile) {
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
    if (shaped.defects.length + shaped.unproven.length + shaped.nits.length + shaped.decisions.length > 0) {
      note = "out/report.json is missing, so findings are listed as raised and duplicates are not merged.";
    }
  }

  // A reproduction the review could not start is said once, whatever the number of findings it was meant for.
  const notRun = (coverage.notes ?? []).find((line) => String(line).startsWith("reproduction not run:"));
  if (notRun) note = note ? `${note} ${oneLine(notRun)}.` : `${oneLine(notRun)}.`;

  const ready = readiness(runDir);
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
    nits = { lines: shaped.nits.map((n) => viewOfEntry(n).nitLine), origin: shaped.nits.some((n) => n.origin === "new") ? "new" : "pre-existing" };
    decisions = shaped.decisions.map(questionOfEntry);
  }

  // The word is computed from the verifier's entries; the reason counts what the report shows.
  const rawVerdict = deriveVerdict(shaped);
  const shownVerdict = deriveVerdict({ defects, decisions });
  let verdict = shownVerdict.word === rawVerdict.word ? shownVerdict : rawVerdict;
  if (!ready.ok) verdict = { word: ready.word, reason: ready.reason };
  else if (reportProblem) verdict = { word: "READINESS NOT ESTABLISHED", reason: cut(reportProblem, 100) };

  const stats = diffStats(join(runDir, "diff.patch"));
  const specDir = join(runDir, "specs");
  const specIds = existsSync(specDir) ? readdirSync(specDir).map((name) => name.replace(/\.[^.]+$/, "")).sort() : [];
  const prefixed = (axis, finding) => oneLine(finding.claim).toLowerCase().startsWith(`${axis}:`);
  const surviving = [...shaped.defects, ...shaped.unproven, ...shaped.nits, ...shaped.decisions];
  const fromAdded = (finding) => prefixed("standards", finding) || prefixed("spec", finding);
  // A row appears only for an area a step reported as examined (coverage.ran) with no surviving
  // finding that can be tied to it. Standards and Spec findings carry their prefix; the five
  // original dimensions are told apart only by having no finding at all outside those prefixes.
  const clean = AXES.filter((axis) => coverage.ran.includes(axis))
    .filter((axis) => (axis === "standards" || axis === "spec" ? !surviving.some((f) => prefixed(axis, f)) : !surviving.some((f) => !fromAdded(f))))
    .map((axis) => ({ area: AXIS_LABEL[axis], what: "examined by its step, no finding survived verification" }));
  const declined = entries.filter((entry) => entry.verdict === "DECLINED");
  const checksFile = join(out, "checks.json");
  return {
    subject: subject || `changes ${shown(meta.baseline)}..${shown(meta.head)}`,
    verdict,
    defects,
    unproven,
    nits,
    decisions,
    note,
    counts: {
      raised: entries.length,
      refuted: declined.filter((entry) => !isDecision(entry)).length,
      answered: declined.filter(isDecision).length,
    },
    reviewed: {
      base: shown(meta.baseline),
      head: shown(meta.head),
      commits: countLines(join(runDir, "commits.txt")),
      files: countLines(join(runDir, "changed-files.txt")),
      added: stats.added,
      removed: stats.removed,
      specs: specIds.length > 0 ? specIds.join(", ") : "none",
    },
    checks: existsSync(checksFile) ? readJson(checksFile) : engineChecks(runDir, meta, ready.ok, reportState),
    clean,
    followUp: readOptional(join(out, "follow-up.json"), []),
    previous: loadPrevious(previousFile),
  };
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
