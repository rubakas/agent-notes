// The verdict, as one function over one unit. The unit is the merged finding (out/report.json) when the
// writeup produced a sound one, and the verifier's entry otherwise; every number the user sees (the verdict line, the
// report header, the findings) counts that unit. `check.mjs verdict` prints the sentence and `report.mjs` puts the
// same sentence in the Verdict row, both from verdictOf() below.
//
// Pure functions, no file access. Node >= 18.

import { classifyFiles } from "./parts.mjs";
import { SEVERITY_ORDER, SEVERITY_OF, severityShown } from "./vocabulary.mjs";

/** The longest reason a verdict states. */
export const REASON_MAX = 200;

export const NEEDS_VALIDATION = "needs-validation";

export const oneLine = (text) => String(text ?? "").replace(/\s+/g, " ").trim();
export const cut = (text, max) => {
  const line = oneLine(text);
  return line.length > max ? `${line.slice(0, max - 1)}…` : line;
};
export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

export const real = (finding) => finding.verdict === "CONFIRMED" || finding.verdict === "PARTIAL";
export const isNew = (finding) => finding.scope !== "pre-existing";
export const isDecision = (finding) => finding.kind !== "defect";
export const heavy = (finding) => finding.severity === "blocking" || finding.severity === "major";

export const optionList = (decision) => (decision.decision?.options ?? []).map((o) => oneLine(o).replace(/^[A-C][:.)]\s+/, "")).filter(Boolean);
export const blocksOf = (decision) => {
  const given = oneLine(decision.decision?.blocks);
  if (given) return given;
  return decision.origin === "new" && heavy(decision) ? "merge" : "nothing";
};

/** A decision blocks the merge when its Blocks is `merge`. Works on an entry or on a question view. */
export const blocksMerge = (decision) => decision.blocksMerge ?? blocksOf(decision).toLowerCase() === "merge";

/** A finding about a test rather than about code: by its path, or a writeup dimension that says so. */
export const aboutTest = (finding) =>
  classifyFiles([{ path: String(finding.file ?? finding.where?.file ?? "") }]).test.length === 1 ||
  (Array.isArray(finding.dimension) && finding.dimension.length > 0 && finding.dimension.every((d) => d === "tests"));

/**
 * Order of the findings: severity, then new before pre-existing, then a code defect before the test finding that
 * would have caught it, then path and line.
 */
export function byRank(a, b) {
  const rank = (finding) => SEVERITY_ORDER.indexOf(finding.sev);
  return (
    rank(a) - rank(b) ||
    (a.origin === b.origin ? 0 : a.origin === "new" ? -1 : 1) ||
    Number(aboutTest(a)) - Number(aboutTest(b)) ||
    String(a.file).localeCompare(String(b.file)) ||
    Number(a.line) - Number(b.line)
  );
}

/**
 * The verifier's entries as the report shows them: real ones, with the report's severity and origin words. A defect
 * whose evidence is needs-validation is listed apart (`unproven`): it is reported, and it counts toward nothing.
 */
export function shapeFindings(entries) {
  const kept = entries.filter(real).map((entry) => ({
    ...entry,
    sev: severityShown(entry.severity),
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

/**
 * The one count of findings: by severity, new apart from pre-existing, and the ones that need validation. Every
 * number the user sees (the verdict sentence, the report's Findings row, the batch table, finish.mjs's JSON) is
 * this function's result over the same units, so no two of them can disagree. A unit is {sev, origin}; a nit is a
 * unit with sev "nit". A finding that needs validation counts toward nothing else.
 */
export function tallyOf({ defects = [], unproven = [], nits = [] }) {
  const blank = () => ({ critical: 0, major: 0, minor: 0, nit: 0 });
  const counts = { new: blank(), preExisting: blank(), needsValidation: unproven.length };
  for (const unit of [...defects, ...nits]) {
    const bucket = unit.origin === "new" ? counts.new : counts.preExisting;
    if (unit.sev in bucket) bucket[unit.sev] += 1;
  }
  return counts;
}

/** The same shape from a sound out/report.json: one unit per merged finding. `entries` are the verifier's, to date the nits. */
export function shapeMerged(merged, entries = []) {
  const views = merged.findings.map((finding) => ({
    sev: severityShown(finding.severity),
    origin: finding.scope === "pre-existing" ? "pre-existing" : "new",
    evidence: finding.evidence,
  }));
  return {
    defects: views.filter((view) => view.evidence !== NEEDS_VALIDATION),
    unproven: views.filter((view) => view.evidence === NEEDS_VALIDATION),
    nits: merged.nits.map((nit) => ({ sev: "nit", origin: nit.sources.some((i) => entries[i] && isNew(entries[i])) ? "new" : "pre-existing" })),
    decisions: merged.questions.map((question) => ({ blocksMerge: oneLine(question.blocks).toLowerCase() === "merge" })),
  };
}

/**
 * The verdict, from the units alone. Pre-existing findings, nits and findings that need validation never change it.
 * `unverifiable` counts the critical or major claims of the change that the verifier could not settle; `coverage.failed`
 * the steps that did not run. A new critical or major finding decides before a step that did not run (the change is
 * not ready whatever else is learned).
 * @returns {{word: string, reason: string}}
 */
export function verdictOf(units) {
  return { ...decide(units), counts: tallyOf(units) };
}

function decide({ defects, decisions, unproven = [], nits = [], coverage = { failed: [], skipped: [] }, unverifiable = 0 }) {
  const counts = tallyOf({ defects, unproven, nits });
  const critical = counts.new.critical;
  const major = counts.new.major;
  const blockingQuestions = decisions.filter(blocksMerge).length;
  const notExamined = coverage.failed.map(({ step, reason }) => `${step} (${oneLine(reason)})`);
  const suffix = notExamined.length > 0 ? `; not examined: ${notExamined.join(", ")}` : "";

  if (critical > 0) {
    return { word: "DO NOT MERGE", reason: cut(`${plural(critical, "new critical finding")} must be fixed first${suffix}`, REASON_MAX) };
  }
  if (major > 0 || blockingQuestions > 0) {
    const parts = [];
    if (major > 0) parts.push(plural(major, "new major finding"));
    if (blockingQuestions > 0) parts.push(plural(blockingQuestions, "blocking question"));
    return { word: "FIX THEN MERGE", reason: cut(`${parts.join(" and ")} to settle first${suffix}`, REASON_MAX) };
  }
  if (coverage.failed.length > 0) {
    const did = coverage.failed.map(({ step, reason, output }) =>
      output ? `${step} output did not pass its check (${oneLine(reason)})` : `${step} did not run (${oneLine(reason)})`
    );
    return { word: "READINESS NOT ESTABLISHED", reason: cut(did.join(", "), REASON_MAX) };
  }
  if (unverifiable > 0) {
    return { word: "READINESS NOT ESTABLISHED", reason: cut(`${plural(unverifiable, "critical or major claim")} could not be verified`, REASON_MAX) };
  }
  const notChecked = (coverage.skipped ?? []).map(({ step, reason }) => `${step} not checked: ${oneLine(reason)}`);
  const older = counts.preExisting.critical + counts.preExisting.major;
  const notes = [
    ...(older > 0 ? [`${plural(older, "pre-existing critical or major finding")} not introduced by this change`] : []),
    ...notChecked,
  ];
  const base = "no new critical or major finding, and no question blocks the merge";
  return { word: "MERGE", reason: cut(notes.length > 0 ? `${base}; ${notes.join("; ")}` : base, REASON_MAX) };
}

/** The one sentence the user reads: the verdict line check.mjs prints and the report's Verdict row after its dot. */
export const verdictLine = ({ word, reason }) => `${word} · ${reason}`;

export { SEVERITY_OF };
