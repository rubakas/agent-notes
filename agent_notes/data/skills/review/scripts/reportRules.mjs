// The rules the report data (out/report.json) keeps against the verifier's entries, and the part of that data that
// code, not the model, fills in. One source of truth: check.mjs imports it, and engine/build.mjs inlines it into
// engine/review.js (the engine cannot import), so it takes no import and its names must not clash with the engine's.
//
//   reportRuleErrors(entries, report)  the problems of a COMPLETE report (the shape of references/schemas/report.json)
//   completeReport(entries, draft)     the complete report from the writeup step's draft (references/schemas/writeup.json)
//   cutTitles(report)                  the one safe repair: a title longer than eight words is cut at eight
//
// The writeup step decides only what needs reading: which entries are one concern (`sources`), and the prose
// (title, what, why, fix, trace; the question and its options; a nit's problem and fix). Everything else is
// derivable from the entries and is computed here: severity, scope, confidence, evidence, dimension, where,
// howToValidate, repro, severityReason, the order, and every count in `dropped`.

export const RULE_SEVERITY_RANK = { blocking: 0, critical: 0, major: 1, minor: 2, nit: 3 };
export const RULE_EVIDENCE_RANK = { run: 0, traced: 1, "needs-validation": 2 };
export const TITLE_MAX_WORDS = 8;

const ruleLine = (text) =>
  Array.from(String(text ?? ""), (ch) => {
    const code = ch.codePointAt(0);
    return code < 0x20 || (code >= 0x7f && code <= 0x9f) ? " " : ch;
  })
    .join("")
    .replace(/\s+/g, " ")
    .trim();
const ruleReal = (entry) => entry !== undefined && entry !== null && (entry.verdict === "CONFIRMED" || entry.verdict === "PARTIAL");
const ruleList = (value) => (Array.isArray(value) ? value : []);

/** Words as the title rule counts them: separated by single spaces after the whitespace is collapsed. */
export const titleWordCount = (title) => {
  const line = ruleLine(title);
  return line === "" ? 0 : line.split(" ").length;
};

/**
 * One message per broken rule; empty when the report is sound. The report must already have the shape of the schema
 * (check.mjs validates that first; the engine's schema-bound agent call guarantees it).
 */
export function reportRuleErrors(entries, report) {
  const errors = [];
  const seen = new Map();
  const claim = (list, label) => {
    if (list.length === 0) errors.push(`${label}: sources is empty`);
    for (const index of list) {
      if (!Number.isInteger(index) || index < 0 || index >= entries.length) {
        errors.push(`${label}: source ${String(index)} is not an entry index`);
      } else if (!ruleReal(entries[index])) {
        errors.push(`${label}: source ${String(index)} is ${entries[index].verdict}, not a real finding`);
      } else if (seen.has(index)) {
        errors.push(`${label}: source ${String(index)} is also in ${seen.get(index)}`);
      } else {
        seen.set(index, label);
      }
    }
  };
  const sourcesOf = (item) => ruleList(item.sources).filter((i) => Number.isInteger(i) && entries[i]).map((i) => entries[i]);
  ruleList(report.findings).forEach((finding, i) => {
    const label = `findings/${String(i)}`;
    claim(ruleList(finding.sources), label);
    const sources = sourcesOf(finding);
    const strongest = Math.min(...sources.map((s) => RULE_SEVERITY_RANK[s.severity] ?? 3));
    if (sources.length > 0 && RULE_SEVERITY_RANK[finding.severity] > strongest) {
      errors.push(`${label}: severity ${finding.severity} is below its sources' highest`);
    }
    // The level is the strongest a source reached: a merge never raises it and never lowers it.
    const reached = Math.min(...sources.map((s) => RULE_EVIDENCE_RANK[s.evidence] ?? 2));
    if (sources.length > 0 && RULE_EVIDENCE_RANK[finding.evidence] !== reached) {
      errors.push(`${label}: evidence ${finding.evidence} is not the strongest of its sources (${Object.keys(RULE_EVIDENCE_RANK)[reached]})`);
    }
    if (finding.scope === "pre-existing" && sources.some((s) => s.scope !== "pre-existing")) {
      errors.push(`${label}: scope pre-existing, but a source is ${sources.find((s) => s.scope !== "pre-existing").scope}`);
    }
    if (sources.some((s) => s.kind !== "defect")) errors.push(`${label}: holds a business-decision or external-confirmation entry; that is a question`);
    // Two entries of one place are two defects by the verifier's own judgement (one entry per distinct defect); a finding
    // absorbs true duplicates only, and the places are a batching device, not a defect.
    const byPlace = new Map();
    for (const index of ruleList(finding.sources)) {
      const place = entries[index]?.group;
      if (!Number.isInteger(place)) continue;
      if (byPlace.has(place)) errors.push(`${label}: entries ${String(byPlace.get(place))} and ${String(index)} are different defects in the same place (group ${String(place)}); write one finding per entry`);
      else byPlace.set(place, index);
    }
    const words = titleWordCount(finding.title);
    if (words > TITLE_MAX_WORDS) errors.push(`${label}: title is longer than eight words (${String(words)}: ${ruleLine(finding.title)})`);
    for (const field of ["title", "what", "why", "fix", "trace"]) {
      if (ruleLine(finding[field]) === "") errors.push(`${label}: ${field} is empty`);
    }
  });
  ruleList(report.questions).forEach((question, i) => {
    const label = `questions/${String(i)}`;
    claim(ruleList(question.sources), label);
    if (sourcesOf(question).some((s) => s.kind === "defect")) errors.push(`${label}: holds a defect entry; that is a finding`);
    if (!ruleLine(question.question).endsWith("?")) errors.push(`${label}: question does not end in "?"`);
    const options = ruleList(question.options);
    if (options.length < 2 || options.some((o) => ruleLine(o) === "")) {
      errors.push(`${label}: needs two or three options`);
    }
    if (!Number.isInteger(question.default) || question.default < 0 || question.default >= options.length) {
      errors.push(`${label}: default is not an option index`);
    }
    if (ruleLine(question.blocks) === "") errors.push(`${label}: blocks is empty`);
  });
  ruleList(report.nits).forEach((nit, i) => {
    const label = `nits/${String(i)}`;
    claim(ruleList(nit.sources), label);
    if (sourcesOf(nit).some((s) => RULE_SEVERITY_RANK[s.severity] < 2)) errors.push(`${label}: holds a critical or major entry`);
  });
  entries.forEach((entry, index) => {
    if (ruleReal(entry) && !seen.has(index)) errors.push(`entry ${String(index)} (${ruleLine(entry.claim).slice(0, 60)}) is in no finding, question or nit`);
  });
  const dropped = report.dropped ?? {};
  if (dropped.raised !== entries.length) {
    errors.push(`dropped.raised is ${String(dropped.raised)}, the verifier raised ${String(entries.length)}`);
  }
  return errors;
}

/** `dropped` for these entries: raised, refuted (a declined defect), answered (a declined question). */
export function droppedCounts(entries) {
  const declined = entries.filter((entry) => entry.verdict === "DECLINED");
  return {
    raised: entries.length,
    refuted: declined.filter((entry) => entry.kind === "defect").length,
    answered: declined.filter((entry) => entry.kind !== "defect").length,
  };
}

const RULE_SHOWN = { blocking: "critical", critical: "critical", major: "major", minor: "minor", nit: "minor" };
const ruleText = (value) => (typeof value === "string" ? value : "");
const ruleRank = (entry) => RULE_SEVERITY_RANK[entry.severity] ?? 3;

/** The best of the sources: the most severe, then the strongest evidence, then the first listed. */
function ruleBest(sources) {
  return sources.slice().sort((a, b) => ruleRank(a) - ruleRank(b) || (RULE_EVIDENCE_RANK[a.evidence] ?? 2) - (RULE_EVIDENCE_RANK[b.evidence] ?? 2))[0];
}

const rulePlaceOf = (entry) => ({ file: String(entry.file ?? ""), line: entry.line ?? 0 });

/**
 * The complete report from the writeup's draft. A field the code derives is always the derived value, whatever the
 * draft carried: the model never states a count or copies a fact it was given. Sources that are not entry indexes are
 * left in place for reportRuleErrors to name.
 */
export function completeReport(entries, draft) {
  const known = (list) => ruleList(list).filter((i) => Number.isInteger(i) && entries[i]);
  const sourcesOf = (item) => known(item.sources).map((i) => entries[i]);
  const findings = ruleList(draft.findings).map((item) => {
    const sources = sourcesOf(item);
    const out = { title: ruleText(item.title), what: ruleText(item.what), why: ruleText(item.why), fix: ruleText(item.fix), trace: ruleText(item.trace), sources: ruleList(item.sources) };
    if (sources.length === 0) return out;
    const best = ruleBest(sources);
    const strongest = Math.min(...sources.map((s) => ruleRank(s)));
    const evidence = Object.keys(RULE_EVIDENCE_RANK)[Math.min(...sources.map((s) => RULE_EVIDENCE_RANK[s.evidence] ?? 2))];
    const dimension = [];
    for (const source of sources) {
      const word = ruleLine(source.claim).split(":")[0];
      if (ruleLine(source.claim).includes(":") && word !== "" && !dimension.includes(word)) dimension.push(word);
    }
    const reason = ruleLine(best.severityRationale);
    return {
      ...out,
      severity: RULE_SHOWN[Object.keys(RULE_SEVERITY_RANK).find((k) => RULE_SEVERITY_RANK[k] === strongest)] ?? "minor",
      scope: sources.every((s) => s.scope === "pre-existing") ? "pre-existing" : sources.some((s) => s.scope === "introduced") ? "introduced" : "undetermined",
      confidence: sources.every((s) => s.verdict === "CONFIRMED") ? "high" : sources.some((s) => s.verdict === "PARTIAL") && sources.every((s) => s.verdict === "CONFIRMED" || s.verdict === "PARTIAL") ? "medium" : "low",
      where: rulePlaceOf(best),
      evidence,
      ...(evidence === "needs-validation"
        ? { howToValidate: ruleLine((sources.find((s) => s.evidence === "needs-validation" && ruleLine(s.howToValidate) !== "") ?? {}).howToValidate) || `Open ${rulePlaceOf(best).file}:${String(rulePlaceOf(best).line)} and check the claim.` }
        : {}),
      ...(sources.some((s) => ruleLine(s.repro) !== "") ? { repro: String(sources.find((s) => ruleLine(s.repro) !== "").repro).trimEnd() } : evidence === "run" ? { repro: "The verifier ran a command for this finding; see the trace." } : {}),
      ...(reason === "" ? {} : { severityReason: reason }),
      dimension,
    };
  });
  // Most severe first; the sort is stable, so the writeup's own order decides within a severity.
  const order = { critical: 0, major: 1, minor: 2 };
  findings.sort((a, b) => (order[a.severity] ?? 3) - (order[b.severity] ?? 3));
  const questions = ruleList(draft.questions).map((item) => {
    const first = sourcesOf(item)[0];
    return {
      question: ruleText(item.question),
      context: ruleText(item.context),
      ...(first === undefined || first.file === undefined ? {} : { where: rulePlaceOf(first) }),
      options: ruleList(item.options).map(ruleText),
      default: item.default,
      defaultReason: ruleText(item.defaultReason),
      blocks: ruleText(item.blocks),
      sources: ruleList(item.sources),
    };
  });
  const nits = ruleList(draft.nits).map((item) => {
    const first = sourcesOf(item)[0];
    return { where: first === undefined ? { file: "", line: 0 } : rulePlaceOf(first), problem: ruleText(item.problem), fix: ruleText(item.fix), sources: ruleList(item.sources) };
  });
  return {
    ...(Array.isArray(draft.readsOutsideRoot) ? { readsOutsideRoot: draft.readsOutsideRoot } : {}),
    findings,
    questions,
    nits,
    dropped: droppedCounts(entries),
  };
}

/**
 * A title longer than eight words is cut at eight. The cut can drop a qualifier from the end of the title; the finding's
 * other fields (what, why, fix) carry its meaning. Returns the repaired titles, as messages, for the log.
 */
export function cutTitles(report) {
  const cut = [];
  ruleList(report.findings).forEach((finding, i) => {
    if (titleWordCount(finding.title) > TITLE_MAX_WORDS) {
      const was = ruleLine(finding.title);
      finding.title = was.split(" ").slice(0, TITLE_MAX_WORDS).join(" ");
      cut.push(`title of finding ${String(i + 1)} cut to eight words: ${was} -> ${finding.title}`);
    }
  });
  return cut;
}

/**
 * The retry's instruction: every violation, verbatim, one per line, numbered from 1 in the words a reader of the
 * list would use ("findings/2" is "finding 3").
 */
export function violationLines(errors) {
  return errors.map((message) => `- ${message.replace(/^(findings|questions|nits)\/(\d+)/, (_, kind, n) => `${{ findings: "finding", questions: "question", nits: "nit" }[kind]} ${String(Number(n) + 1)}`)}`).join("\n");
}
