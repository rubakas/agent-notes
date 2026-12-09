#!/usr/bin/env node
// Validates a review step's JSON output against the two schemas in
// ../references/schemas/. Node >= 18, node builtins only.
//
// This is a deliberately small JSON-schema checker: it supports exactly the keywords
// those schemas use and THROWS on any other keyword, so a future schema edit cannot
// be silently left unchecked. It is the gate the review runs on verify and delivery output.
//
//   node check.mjs <findings|delivery> <file.json> [--root <dir>]
//   node check.mjs verdict <runDir>
//   node check.mjs report <runDir>
//   exit 0 valid; exit 1 invalid - an unreadable file, text that is not JSON (a fenced code
//   block, say) or a schema/rule violation - with one readable line per problem on stdout;
//   exit 2 only for a usage error (bad argv, unknown schema name), on stderr
//
// `findings` also holds each entry to the repository under review (--root, else the root in the run's meta.json):
// an absolute `file` outside it, or a relative one that leaves it or does not exist under it, is a problem.
//
// `verdict` computes the merge verdict line from <runDir>/out/verify.json (checked against the
// findings schema) and <runDir>/out/coverage.json: exit 0 and the line on stdout, also written
// to <runDir>/out/verdict.txt, when a verdict is established, ready or not; exit 1 and
// "Verdict not established: <why>" when an input is missing or invalid.
//
// `report` checks <runDir>/out/report.json (the merged findings the report is drawn from) against
// its schema and against <runDir>/out/verify.json: every CONFIRMED or PARTIAL entry is in exactly
// one `sources` list, a merged finding is never less severe than its sources, a nit never holds a
// blocking or major entry, a finding is never older (pre-existing) than a source, and a question
// is well formed. Exit 0 and "report ok", or exit 1 and one line per problem.

import { existsSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, join, resolve, sep } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

/** Keywords that carry no validation meaning. */
const ANNOTATIONS = new Set(["$schema", "title", "description"]);

/** Keywords validated below. */
const SUPPORTED = new Set([
  "type",
  "properties",
  "required",
  "additionalProperties",
  "items",
  "enum",
  "const",
  "maxItems",
  "maxLength",
  "pattern",
  "allOf",
  "if",
  "then",
  "not",
]);

const SCHEMAS = ["findings", "delivery"];

function typeOf(value) {
  if (value === null) return "null";
  if (Array.isArray(value)) return "array";
  return typeof value;
}

function deepEqual(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

/**
 * Control characters (ESC, NUL, DEL, the C1 range ...) become spaces, so nothing echoed can drive
 * a terminal. Filtered by code point: a regex literal over control characters trips no-control-regex.
 */
const clean = (text) =>
  Array.from(String(text), (ch) => {
    const code = ch.codePointAt(0);
    return code < 0x20 || (code >= 0x7f && code <= 0x9f) ? " " : ch;
  }).join("");

const display = (value) => clean(JSON.stringify(value) ?? String(value));

/** Throws on any keyword this checker does not implement. */
function assertSupported(schema, path) {
  if (schema === null || typeof schema !== "object" || Array.isArray(schema)) {
    throw new Error(`schema at ${path || "(root)"} is not an object`);
  }
  for (const keyword of Object.keys(schema)) {
    if (!ANNOTATIONS.has(keyword) && !SUPPORTED.has(keyword)) {
      throw new Error(`unsupported schema keyword "${keyword}" at ${path || "(root)"}`);
    }
  }
}

/** Checks every subschema up front, so a keyword in a branch that never fires still throws. */
function assertTreeSupported(schema, path) {
  assertSupported(schema, path);
  for (const [name, sub] of Object.entries(schema.properties ?? {})) {
    assertTreeSupported(sub, `${path}/properties/${name}`);
  }
  if (schema.additionalProperties !== undefined && schema.additionalProperties !== false) {
    throw new Error(`unsupported additionalProperties value at ${path || "(root)"}`);
  }
  for (const key of ["items", "if", "then", "not"]) {
    if (schema[key] !== undefined) assertTreeSupported(schema[key], `${path}/${key}`);
  }
  (schema.allOf ?? []).forEach((sub, index) =>
    assertTreeSupported(sub, `${path}/allOf/${String(index)}`)
  );
}

function collect(schema, value, path, errors) {
  const at = path === "" ? "(root)" : path;

  if (schema.type !== undefined) {
    const types = Array.isArray(schema.type) ? schema.type : [schema.type];
    if (!types.includes(typeOf(value))) {
      errors.push(`${at}: must be ${types.join(" or ")} — got ${display(value)}`);
      return;
    }
  }
  if (schema.enum !== undefined && !schema.enum.some((option) => deepEqual(option, value))) {
    errors.push(
      `${at}: must be one of ${schema.enum.map(display).join(", ")} — got ${display(value)}`
    );
  }
  if (schema.const !== undefined && !deepEqual(schema.const, value)) {
    errors.push(`${at}: must be ${display(schema.const)} — got ${display(value)}`);
  }
  if (typeof value === "string") {
    if (schema.maxLength !== undefined && value.length > schema.maxLength) {
      errors.push(`${at}: must be at most ${String(schema.maxLength)} characters - got ${String(value.length)}`);
    }
    if (schema.pattern !== undefined && !new RegExp(schema.pattern, "u").test(value)) {
      errors.push(`${at}: must match pattern ${schema.pattern} — got ${display(value)}`);
    }
  }
  if (Array.isArray(value)) {
    if (schema.maxItems !== undefined && value.length > schema.maxItems) {
      errors.push(`${at}: must have at most ${String(schema.maxItems)} items`);
    }
    if (schema.items !== undefined) {
      value.forEach((item, index) =>
        collect(schema.items, item, `${path}/${String(index)}`, errors)
      );
    }
  }
  if (typeOf(value) === "object") {
    for (const name of schema.required ?? []) {
      if (!Object.hasOwn(value, name)) errors.push(`${at}: missing required field "${name}"`);
    }
    const properties = schema.properties ?? {};
    for (const [name, sub] of Object.entries(properties)) {
      if (Object.hasOwn(value, name)) collect(sub, value[name], `${path}/${name}`, errors);
    }
    if (schema.additionalProperties === false) {
      for (const name of Object.keys(value)) {
        if (!Object.hasOwn(properties, name))
          errors.push(`${at}: unexpected field "${clean(name)}"`);
      }
    }
  }
  for (const sub of schema.allOf ?? []) collect(sub, value, path, errors);
  if (schema.if !== undefined) {
    const probe = [];
    collect(schema.if, value, path, probe);
    if (probe.length === 0 && schema.then !== undefined) {
      const failed = [];
      collect(schema.then, value, path, failed);
      // The rule's own description is the actionable part; the sub-errors say where.
      if (failed.length > 0) {
        const rule = schema.description ?? "a conditional requirement is not met";
        errors.push(`${at}: ${rule} [${failed.join("; ")}]`);
      }
    }
  }
  if (schema.not !== undefined) {
    const probe = [];
    collect(schema.not, value, path, probe);
    if (probe.length === 0)
      errors.push(`${at}: must not match the forbidden form — got ${display(value)}`);
  }
}

/**
 * @param schema a parsed JSON schema (only the keywords listed above)
 * @param value the parsed value to check
 * @returns one `path: message` string per violation; empty when valid
 * @throws when the schema uses a keyword this checker does not implement
 */
export function validate(schema, value) {
  assertTreeSupported(schema, "");
  const errors = [];
  collect(schema, value, "", errors);
  return errors;
}

export function loadSchema(name) {
  const here = dirname(fileURLToPath(import.meta.url));
  return JSON.parse(
    readFileSync(join(here, "..", "references", "schemas", `${name}.json`), "utf8")
  );
}

/** The review's worker axes, as the engine names them. */
/**
 * Findings whose location is not in the repository under review. A finding is read against the
 * wrong code when its file is outside the root; this catches it from the file alone.
 *   - an absolute `file` outside the root: any entry that is not DECLINED (a declined `outside-root`
 *     entry is the verifier doing its job);
 *   - a relative `file` that leaves the root through `..`, or that does not exist under it: a
 *     CONFIRMED or PARTIAL entry, unless its evidence is the absence of that file.
 * `sites` are held to the same rules. Returns one line per problem.
 */
export function confinementErrors(value, root) {
  const errors = [];
  if (typeOf(value) !== "object" || !Array.isArray(value.codeReviewFindings)) return errors;
  const roots = new Set([resolve(root)]);
  try {
    roots.add(realpathSync(root));
  } catch {
    // a root that does not exist leaves only the lexical form
  }
  const under = (path) => [...roots].some((base) => path === base || path.startsWith(base + sep));
  const check = (where, entry, file) => {
    if (typeof file !== "string" || file === "") return;
    const real = entry.verdict === "CONFIRMED" || entry.verdict === "PARTIAL";
    if (isAbsolute(file)) {
      let path = resolve(file);
      if (!under(path)) {
        try {
          path = realpathSync(path);
        } catch {
          // keep the lexical form
        }
      }
      if (!under(path) && entry.verdict !== "DECLINED") {
        errors.push(`${where}: ${display(file)} is outside the repository under review (${display(root)})`);
      }
      return;
    }
    if (!real) return;
    const path = resolve(root, file);
    if (!under(path)) errors.push(`${where}: ${display(file)} leaves the repository under review (${display(root)})`);
    else if (entry.evidenceBasis !== "absence-of-file" && !existsSync(path)) {
      errors.push(`${where}: ${display(file)} does not exist under the repository under review (${display(root)})`);
    }
  };
  value.codeReviewFindings.forEach((entry, index) => {
    if (typeOf(entry) !== "object") return;
    check(`codeReviewFindings[${String(index)}].file`, entry, entry.file);
    if (Array.isArray(entry.sites)) {
      entry.sites.forEach((site, at) => {
        if (typeOf(site) === "object") check(`codeReviewFindings[${String(index)}].sites[${String(at)}].file`, entry, site.file);
      });
    }
  });
  return errors;
}

/** The root of the run a findings file belongs to: <runDir>/meta.json, one or two levels above it. */
function runRootOf(file) {
  for (const dir of [dirname(file), dirname(dirname(file))]) {
    try {
      const meta = JSON.parse(readFileSync(join(dir, "meta.json"), "utf8"));
      if (typeOf(meta) === "object" && typeof meta.root === "string" && meta.root !== "") return meta.root;
    } catch {
      // no meta here
    }
  }
  return undefined;
}

export const AXES = ["falsifiability", "correctness", "security", "radius", "delivery", "standards", "spec"];

const oneLine = (text) => clean(text).replace(/\s+/g, " ").trim();

const REASON_MAX = 200;
const capped = (text) => {
  const line = oneLine(text);
  return line.length > REASON_MAX ? `${line.slice(0, REASON_MAX - 1)}\u2026` : line;
};

/** Returns the coverage as `{ran, failed, skipped}` or throws an Error saying what is wrong. */
function readCoverage(file) {
  let coverage;
  try {
    coverage = JSON.parse(readFileSync(file, "utf8"));
  } catch (err) {
    throw new Error(
      `${file} is not readable bare JSON - ${err instanceof Error ? err.message : String(err)}`,
      { cause: err }
    );
  }
  if (typeOf(coverage) !== "object") throw new Error(`${file} must be a JSON object`);
  const unexpected = (where, object, allowed) => {
    const extra = Object.keys(object).find((key) => !allowed.includes(key));
    if (extra !== undefined) {
      throw new Error(
        `${file}: ${where} has unexpected key "${extra}" (allowed: ${allowed.join(", ")})`
      );
    }
  };
  unexpected("coverage", coverage, ["ran", "failed", "skipped", "notes"]);
  const seen = [];
  const parted = new Set();
  const whole = new Set();
  // A failed part of a dimension reviewed in parts is `correctness[part 3]`; it is only valid under failed.
  const partOf = (where, step) => {
    const axis = typeof step === "string" && where === "failed" ? /^(\w+)\[part [1-9][0-9]*\]$/.exec(step)?.[1] : undefined;
    return axis !== undefined && AXES.includes(axis) ? axis : undefined;
  };
  const stepOf = (where, step) => {
    const part = partOf(where, step);
    if (part !== undefined) {
      seen.push(part);
      parted.add(part);
      return step;
    }
    if (!AXES.includes(step)) {
      throw new Error(`${file}: ${where} names ${display(step)}, not one of ${AXES.join(", ")}`);
    }
    seen.push(step);
    whole.add(step);
    return step;
  };
  if (!Array.isArray(coverage.ran)) throw new Error(`${file}: "ran" must be an array of step ids`);
  const ran = coverage.ran.map((step) => stepOf("ran", step));
  const withReasons = (key) => {
    if (!Array.isArray(coverage[key])) throw new Error(`${file}: "${key}" must be an array`);
    return coverage[key].map((entry) => {
      if (typeOf(entry) !== "object" || typeof entry.reason !== "string") {
        throw new Error(`${file}: every "${key}" entry needs a step and a string reason`);
      }
      unexpected(`a "${key}" entry`, entry, ["step", "reason"]);
      return { step: stepOf(key, entry.step), reason: capped(entry.reason) };
    });
  };
  const failed = withReasons("failed");
  const skipped = withReasons("skipped");
  // A dropped axis reads as a clean one, so every axis must be accounted for exactly once.
  for (const axis of AXES) {
    const count = seen.filter((step) => step === axis).length;
    if (count !== 1 && !(parted.has(axis) && count > 1 && !whole.has(axis))) {
      throw new Error(
        `${file}: ${axis} must appear exactly once across ran, failed and skipped - found ${String(count)}`
      );
    }
  }
  return { ran, failed, skipped };
}

/** The merge verdict line (spec 049 D1-D3): code over the verified findings and the coverage. */
function computeVerdict(findings, coverage) {
  const defects = findings.filter((f) => f.kind === "defect");
  const real = (f) => f.verdict === "CONFIRMED" || f.verdict === "PARTIAL";
  const heavy = (f) => f.severity === "blocking" || f.severity === "major";
  // A finding the verifier could not trace or run (evidence needs-validation) is reported, never counted:
  // it blocks nothing, whatever severity it was raised at.
  const unproven = (f) => f.evidence === "needs-validation";
  const gate = defects.filter((f) => real(f) && f.scope !== "pre-existing" && !unproven(f));
  const blocking = gate.filter((f) => f.severity === "blocking").length;
  const major = gate.filter((f) => f.severity === "major").length;
  const failed = coverage.failed.map(({ step, reason }) => `${step} (${reason})`);

  if (blocking + major > 0) {
    const notExamined = failed.length > 0 ? ` Not examined: ${failed.join(", ")}.` : "";
    return (
      `Not ready to merge: ${String(blocking)} blocking and ${String(major)} major ` +
      `finding(s) introduced by this change.${notExamined}`
    );
  }
  if (failed.length > 0) {
    const did = coverage.failed.map(({ step, reason, output }) =>
      output
        ? `${step} output did not pass its check (${reason})`
        : `${step} did not run (${reason})`
    );
    return `Readiness not established: ${did.join(", ")}.`;
  }
  const unverifiable = defects.filter(
    (f) => f.verdict === "UNVERIFIABLE" && heavy(f) && f.scope !== "pre-existing"
  ).length;
  if (unverifiable > 0) {
    return `Readiness not established: ${String(unverifiable)} blocking or major claim(s) could not be verified.`;
  }

  const minor = gate.filter((f) => f.severity === "minor").length;
  const preExisting = defects.filter((f) => real(f) && heavy(f) && f.scope === "pre-existing" && !unproven(f));
  const toValidate = defects.filter((f) => real(f) && unproven(f)).length;
  const questions = findings.filter((f) => f.kind !== "defect" && real(f)).length;
  let line = `Ready to merge: no blocking or major defect introduced; examined ${coverage.ran.join(", ")}`;
  for (const { step, reason } of coverage.skipped) line += `; ${step} not checked: ${reason}`;
  line += ".";
  if (minor > 0) line += ` ${String(minor)} minor finding(s).`;
  if (toValidate > 0) line += ` ${String(toValidate)} finding(s) need validation.`;
  if (preExisting.length > 0) {
    line += ` ${String(preExisting.length)} pre-existing blocking/major finding(s) not introduced by this change.`;
  }
  if (questions > 0) line += ` ${String(questions)} question(s) for owners.`;
  return line;
}

/**
 * Delivery only counts as examined when its output passes the delivery schema and does not
 * contradict the coverage. A problem with the output is a failure of its own kind (`output`),
 * so the verdict line says the output did not pass, not that the step did not run.
 */
function checkedCoverage(out, coverage) {
  if (!coverage.ran.includes("delivery")) return coverage;
  let problem;
  try {
    const value = JSON.parse(readFileSync(join(out, "delivery.json"), "utf8"));
    if (validate(loadSchema("delivery"), value).length > 0) {
      problem = "out/delivery.json is missing or breaks the delivery schema";
    } else if (value.specSourcesProvided === false) {
      problem = "coverage says delivery ran but out/delivery.json reports no spec sources";
    }
  } catch {
    problem = "out/delivery.json is missing or breaks the delivery schema";
  }
  if (problem === undefined) return coverage;
  return {
    ran: coverage.ran.filter((step) => step !== "delivery"),
    failed: [...coverage.failed, { step: "delivery", reason: problem, output: true }],
    skipped: coverage.skipped,
  };
}

function verdictMain(runDir) {
  const out = join(runDir, "out");
  const verdictFile = join(out, "verdict.txt");
  const refuse = (why) => {
    process.stdout.write(`Verdict not established: ${oneLine(why)}\n`);
    return 1;
  };
  const reason = (err) => (err instanceof Error ? err.message : String(err));
  // A verdict file left by an earlier run must never outlive a refusal.
  try {
    rmSync(verdictFile, { force: true });
  } catch (err) {
    return refuse(`${verdictFile} cannot be cleared - ${reason(err)}`);
  }
  let findings;
  const verifyFile = join(out, "verify.json");
  try {
    const value = JSON.parse(readFileSync(verifyFile, "utf8"));
    const errors = validate(loadSchema("findings"), value);
    if (errors.length > 0) {
      return refuse(
        `${verifyFile} breaks the findings schema (${errors[0]}); run check.mjs findings on it`
      );
    }
    findings = value.codeReviewFindings;
    if (Array.isArray(value.readsOutsideRoot) && value.readsOutsideRoot.length > 0) {
      return refuse(`the verifier read outside the repository under review: ${value.readsOutsideRoot.join(", ")}`);
    }
    const root = runRootOf(verifyFile);
    const outside = root === undefined ? [] : confinementErrors(value, root);
    if (outside.length > 0) return refuse(`${verifyFile}: ${outside[0]}`);
  } catch (err) {
    return refuse(`${verifyFile} is not a readable bare JSON object - ${reason(err)}`);
  }
  let coverage;
  try {
    coverage = checkedCoverage(out, readCoverage(join(out, "coverage.json")));
  } catch (err) {
    return refuse(reason(err));
  }
  const line = computeVerdict(findings, coverage);
  try {
    writeFileSync(verdictFile, line + "\n");
  } catch (err) {
    return refuse(`${verdictFile} cannot be written - ${reason(err)}`);
  }
  process.stdout.write(line + "\n");
  return 0;
}

const SEVERITY_RANK = { blocking: 0, critical: 0, major: 1, minor: 2, nit: 3 };
const EVIDENCE_RANK = { run: 0, traced: 1, "needs-validation": 2 };
const isReal = (entry) => entry.verdict === "CONFIRMED" || entry.verdict === "PARTIAL";

/**
 * The rules out/report.json must keep against the verifier's entries. Code, not the model, holds
 * them: the report is built from merged findings only if none of the verified entries was lost.
 * @returns one message per problem; empty when the report is sound
 */
export function checkReport(verify, report) {
  const errors = validate(loadSchema("report"), report);
  if (errors.length > 0) return errors;
  const entries = verify.codeReviewFindings;
  const seen = new Map();
  const claim = (list, label) => {
    if (list.length === 0) errors.push(`${label}: sources is empty`);
    for (const index of list) {
      if (!Number.isInteger(index) || index < 0 || index >= entries.length) {
        errors.push(`${label}: source ${String(index)} is not an entry index`);
      } else if (!isReal(entries[index])) {
        errors.push(`${label}: source ${String(index)} is ${entries[index].verdict}, not a real finding`);
      } else if (seen.has(index)) {
        errors.push(`${label}: source ${String(index)} is also in ${seen.get(index)}`);
      } else {
        seen.set(index, label);
      }
    }
  };
  const sourcesOf = (item) => item.sources.filter((i) => Number.isInteger(i) && entries[i]).map((i) => entries[i]);
  report.findings.forEach((finding, i) => {
    const label = `findings/${String(i)}`;
    claim(finding.sources, label);
    const sources = sourcesOf(finding);
    const strongest = Math.min(...sources.map((s) => SEVERITY_RANK[s.severity] ?? 3));
    if (sources.length > 0 && SEVERITY_RANK[finding.severity] > strongest) {
      errors.push(`${label}: severity ${finding.severity} is below its sources' highest`);
    }
    // The level is the strongest a source reached: a merge never raises it and never lowers it.
    const reached = Math.min(...sources.map((s) => EVIDENCE_RANK[s.evidence] ?? 2));
    if (sources.length > 0 && EVIDENCE_RANK[finding.evidence] !== reached) {
      errors.push(`${label}: evidence ${finding.evidence} is not the strongest of its sources (${Object.keys(EVIDENCE_RANK)[reached]})`);
    }
    if (finding.scope === "pre-existing" && sources.some((s) => s.scope !== "pre-existing")) {
      errors.push(`${label}: scope pre-existing, but a source is ${sources.find((s) => s.scope !== "pre-existing").scope}`);
    }
    if (sources.some((s) => s.kind !== "defect")) errors.push(`${label}: holds a business-decision or external-confirmation entry; that is a question`);
    if (oneLine(finding.title).split(" ").length > 8) errors.push(`${label}: title is longer than eight words`);
    for (const field of ["title", "what", "why", "fix", "trace"]) {
      if (oneLine(finding[field]) === "") errors.push(`${label}: ${field} is empty`);
    }
  });
  report.questions.forEach((question, i) => {
    const label = `questions/${String(i)}`;
    claim(question.sources, label);
    if (sourcesOf(question).some((s) => s.kind === "defect")) errors.push(`${label}: holds a defect entry; that is a finding`);
    if (!oneLine(question.question).endsWith("?")) errors.push(`${label}: question does not end in "?"`);
    if (question.options.length < 2 || question.options.some((o) => oneLine(o) === "")) {
      errors.push(`${label}: needs two or three options`);
    }
    if (!Number.isInteger(question.default) || question.default < 0 || question.default >= question.options.length) {
      errors.push(`${label}: default is not an option index`);
    }
    if (oneLine(question.blocks) === "") errors.push(`${label}: blocks is empty`);
  });
  report.nits.forEach((nit, i) => {
    const label = `nits/${String(i)}`;
    claim(nit.sources, label);
    if (sourcesOf(nit).some((s) => SEVERITY_RANK[s.severity] < 2)) errors.push(`${label}: holds a blocking or major entry`);
  });
  entries.forEach((entry, index) => {
    if (isReal(entry) && !seen.has(index)) errors.push(`entry ${String(index)} (${oneLine(entry.claim).slice(0, 60)}) is in no finding, question or nit`);
  });
  if (report.dropped.raised !== entries.length) {
    errors.push(`dropped.raised is ${String(report.dropped.raised)}, the verifier raised ${String(entries.length)}`);
  }
  return errors;
}

function reportMain(runDir) {
  const out = join(runDir, "out");
  let verify;
  let report;
  try {
    verify = JSON.parse(readFileSync(join(out, "verify.json"), "utf8"));
    const problems = validate(loadSchema("findings"), verify);
    if (problems.length > 0) throw new Error(`verify.json breaks the findings schema (${problems[0]})`);
    report = JSON.parse(readFileSync(join(out, "report.json"), "utf8"));
  } catch (err) {
    process.stdout.write(`report not checked: ${oneLine(err instanceof Error ? err.message : String(err))}\n`);
    return 1;
  }
  const errors = checkReport(verify, report);
  if (errors.length > 0) {
    process.stdout.write(errors.map(oneLine).join("\n") + "\n");
    return 1;
  }
  process.stdout.write("report ok\n");
  return 0;
}

function main(argv) {
  if (argv[0] === "verdict") {
    if (argv.length === 2) return verdictMain(argv[1]);
    process.stderr.write("usage: node check.mjs verdict <runDir>\n");
    return 2;
  }
  if (argv[0] === "report") {
    if (argv.length === 2) return reportMain(argv[1]);
    process.stderr.write("usage: node check.mjs report <runDir>\n");
    return 2;
  }
  const [name, file] = argv;
  const rootFlag = argv.length === 4 && argv[2] === "--root" ? argv[3] : undefined;
  if ((argv.length !== 2 && rootFlag === undefined) || !SCHEMAS.includes(name)) {
    process.stderr.write(
      "usage: node check.mjs <findings|delivery> <file.json> [--root <dir>] | node check.mjs verdict|report <runDir>\n"
    );
    return 2;
  }
  let value;
  try {
    value = JSON.parse(readFileSync(file, "utf8"));
  } catch (err) {
    const why = clean(err instanceof Error ? err.message : String(err));
    process.stdout.write(
      `(root): ${file} is not a readable bare JSON object (no code fences, no prose) - ${why}\n`
    );
    return 1;
  }
  const errors = validate(loadSchema(name), value);
  // The location rule needs the root: --root, else the meta.json of the run the file belongs to.
  const root = name === "findings" ? (rootFlag ?? runRootOf(file)) : undefined;
  if (errors.length === 0 && root !== undefined) errors.push(...confinementErrors(value, root));
  if (errors.length > 0) process.stdout.write(errors.join("\n") + "\n");
  return errors.length > 0 ? 1 : 0;
}

// realpath: import.meta.url is symlink-resolved, argv[1] is not (symlinked skill dir).
if (
  process.argv[1] !== undefined &&
  import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href
) {
  process.exitCode = main(process.argv.slice(2));
}
