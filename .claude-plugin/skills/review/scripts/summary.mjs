#!/usr/bin/env node
// The grouped summary the user reads after a review, built only from data: the <report>.summary.json that report.mjs
// writes beside each report (verdict line, counts, findings with their ids, questions, follow-up, CI). No model text.
//
//   node summary.mjs <report.md> [<report.md> ...]
//
// prints the verdict line of each review and then the groups below. `batch.mjs summary` puts its table in front of
// the same groups, so one review and many have the same shape. A group with nothing in it is left out.
//
//   one line on evidence
//   Fix before merging     per review that is not MERGE: its new critical and major findings, `F-01: <title>` and where
//   Already in the code    per review: its pre-existing critical and major findings
//   Before you merge or deploy   per review: merge order for a stacked PR, CI when it did not pass, the Follow-up items
//   Questions for you      per review: each decision with the report's default, and whether any blocks a merge
//   Reports                the absolute path of each report
//
// Exit 0 printed; 1 a report has no summary beside it (rendered by an older version) or the usage is wrong.

import { existsSync, readFileSync, realpathSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { summaryPathOf } from "./report.mjs";
import { SEVERITY_ORDER } from "./vocabulary.mjs";

const SEVERITY_LABEL = { critical: "critical", major: "major", minor: "minor", nit: "nit" };

/** The summary beside a report, or undefined when there is none or it cannot be read. */
export function readSummary(reportFile) {
  const file = summaryPathOf(resolve(reportFile));
  if (!existsSync(file)) return undefined;
  try {
    const data = JSON.parse(readFileSync(file, "utf8"));
    return data && data.version === 1 ? data : undefined;
  } catch {
    return undefined;
  }
}

const cell = (text) => String(text ?? "").replace(/\r?\n/g, " ").replace(/\|/g, "\\|");

/** `2 major`, `1 critical, 1 minor`, or `none`: the pre-existing findings by severity. */
export const olderText = (counts) => {
  const parts = SEVERITY_ORDER.filter((sev) => counts.preExisting[sev] > 0).map((sev) => `${counts.preExisting[sev]} ${SEVERITY_LABEL[sev]}`);
  return parts.length > 0 ? parts.join(", ") : "none";
};

export const TABLE_NOTE = "Severity columns count findings this change introduced; pre-existing ones are in their own column.";

/**
 * The table of a run: one row per PR. Critical to Nit count the findings the change introduced; Pre-existing and Needs
 * validation count the others. `rows` are {label, verdict, summary}; a row without a summary shows dashes.
 */
export function tableOf(rows) {
  const dash = "–";
  const head = ["PR", "Verdict", "Critical", "Major", "Minor", "Nit", "Pre-existing", "Needs validation"];
  const body = rows.map(({ label, verdict, summary }) => {
    const counts = summary?.counts;
    const cells = counts
      ? [...SEVERITY_ORDER.map((sev) => String(counts.new[sev])), olderText(counts), String(counts.needsValidation)]
      : SEVERITY_ORDER.map(() => dash).concat([dash, dash]);
    return `| ${[label, cell(verdict), ...cells].join(" | ")} |`;
  });
  return [`| ${head.join(" | ")} |`, `|${head.map(() => " --- ").join("|")}|`, ...body].join("\n");
}

const heavyOf = (summary, origin) =>
  (summary.findings ?? []).filter((finding) => finding.origin === origin && (finding.sev === "critical" || finding.sev === "major"));

const where = (finding) => (finding.file ? ` (\`${finding.file}${finding.line === "" ? "" : `:${finding.line}`}\`)` : "");

/**
 * The groups under the table, as lines. `rows` are {label, verdict, report, summary}; rows without a summary
 * (a PR that failed, or a report from before summaries) add nothing but their report path.
 */
export function groupsOf(rows) {
  const lines = [];
  const known = rows.filter((row) => row.summary);
  const many = rows.length > 1;

  /** One group: a bold title, then for each review with items its lines (under its label when there are several). */
  const group = (title, perRow, footer = []) => {
    const parts = [];
    for (const row of known) {
      const items = perRow(row);
      if (items.length === 0) continue;
      if (many) parts.push(`- ${row.label}`, ...items.map((item) => `  - ${item}`));
      else parts.push(...items.map((item) => `- ${item}`));
    }
    if (parts.length === 0) return;
    lines.push(`**${title}**`, ...parts, ...footer, "");
  };

  const reproduced = known.reduce((sum, row) => sum + row.summary.evidence.run, 0);
  const total = known.reduce((sum, row) => sum + row.summary.findings.length + row.summary.counts.needsValidation, 0);
  if (total > 0) {
    lines.push(
      reproduced === 0
        ? "The findings come from reading the code; none was reproduced by running it."
        : `${reproduced} of ${total} findings reproduced by running; the rest come from reading the code.`,
      ""
    );
  }

  group("Fix before merging", ({ summary }) => {
    if (summary.word === "MERGE") return [];
    const fixes = heavyOf(summary, "new").map((finding) => `${finding.id}: ${finding.title}${where(finding)}`);
    return fixes.length > 0 ? fixes : [summary.verdict];
  });

  group("Already in the code", ({ summary }) => heavyOf(summary, "pre-existing").map((finding) => `${finding.id}: ${finding.title}${where(finding)}`));

  group("Before you merge or deploy", ({ summary }) => {
    const items = [];
    const pr = summary.pr;
    if (pr?.stackedOn) items.push(`merge after #${pr.stackedOn}; retarget onto ${pr.retargetTo || "the default branch"} afterwards`);
    if (summary.ci && summary.ci.state !== "PASS") items.push(summary.ci.state === "NONE" ? `CI: ${summary.ci.detail}` : `CI ${summary.ci.state}: ${summary.ci.detail}`);
    for (const item of summary.followUp ?? []) items.push(`Follow-up: ${item}`);
    return items;
  });

  const blocking = [];
  for (const row of known) for (const q of row.summary.questions ?? []) if (q.blocksMerge) blocking.push(many ? `${q.id} of ${row.label}` : q.id);
  group(
    "Questions for you",
    ({ summary }) => (summary.questions ?? []).map((q) => `${q.id}: ${q.question} Default: ${q.default}. Blocks: ${q.blocks}.`),
    known.some((row) => (row.summary.questions ?? []).length > 0)
      ? [blocking.length > 0 ? `${blocking.join(", ")} ${blocking.length === 1 ? "blocks" : "block"} the merge.` : "None of these blocks a merge."]
      : []
  );

  const reports = rows.filter((row) => row.report && row.report !== "none");
  if (reports.length > 0) {
    lines.push("**Reports**", ...reports.map((row) => (many ? `- ${row.label}: ${row.report}` : `- ${row.report}`)), "");
  }
  while (lines.at(-1) === "") lines.pop();
  return lines;
}

function main(argv) {
  if (argv.length === 0 || argv.includes("--help")) {
    process.stderr.write("usage: summary.mjs <report.md> [<report.md> ...]\n");
    return argv.includes("--help") ? 0 : 1;
  }
  const rows = argv.map((file) => {
    const report = resolve(file);
    const summary = readSummary(report);
    return { label: summary?.pr ? `#${summary.pr.number}` : "this review", verdict: summary?.verdict ?? "unknown", report, summary };
  });
  const missing = rows.filter((row) => !row.summary);
  if (missing.length > 0) {
    process.stderr.write(`summary.mjs: no readable summary beside ${missing.map((row) => row.report).join(", ")}\n`);
    return 1;
  }
  const out = rows.length === 1 ? [rows[0].verdict, ""] : rows.flatMap((row) => [`${row.label}: ${row.verdict}`]).concat([""]);
  process.stdout.write(`${[...out, ...groupsOf(rows)].join("\n")}\n`);
  return 0;
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  process.exitCode = main(process.argv.slice(2));
}
