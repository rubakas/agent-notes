#!/usr/bin/env node
// Everything that happens after the engine, as one command, so that no model writes into the run directory.
//
//   node finish.mjs <runDir> --result <file> [--usage <agents>,<tokens>,<seconds>]
//                   [--pr-dir <review dir> --date <YYYY-MM-DD>] [--previous <report.md>] [--out <file>]
//                   [--checks <file>] [--follow-up <file>] [--no-render]
//
// --result is the file the Workflow tool wrote its result to: the engine's result object itself, the task-output
// wrapper around it ({summary, result, ...}), or either of them as a JSON string. In order, finish.mjs
//   1. writes out/verify.json, out/coverage.json, out/delivery.json (when present) and out/report.json (when present),
//      each verbatim from the result;
//   2. runs check.mjs findings, check.mjs delivery (when present) and check.mjs report (when present);
//   3. when report.json breaks its rules, sets it aside as out/report.rejected.json: the verdict and the report are
//      then drawn from the verifier's own entries, and the report says so in a note at its top (a review never ends
//      in "report check failed, fix the engine by hand");
//   4. runs check.mjs verdict (writes out/verdict.txt) and takes the working-tree comparison from out/tree.json when
//      `finish.mjs <runDir> --stage tree` recorded one (PR mode does, right after the engine and before the suite runs,
//      so a suite that writes a file does not read as a change the review made), else runs capture.mjs check-tree now;
//   5. writes out/checks.json when --checks is given (the engine's own four checks first, then the entries of that
//      file: suite, lint, CI, conflicts) and out/follow-up.json from --follow-up;
//   6. renders the report with report.mjs, unless --no-render.
// It prints ONE line of JSON:
//   {"ok","verdict","verdictEstablished","counts":{"new":{critical,major,minor,nit},"preExisting":{...},"needsValidation"},"checks":{"findings","delivery","report","tree"},"changed":[],
//    "reportPath","reportSource","warnings":[],"errors":[]}
// checks.findings/delivery/tree are "ok", "fail" (delivery also "none"); checks.report is "ok", "missing" or
// "rejected"; reportSource is "report.json" or "verifier entries". Exit 0 only when ok: the findings, the delivery
// and the tree checks passed, a verdict was established and the report was written. A report.json that was missing or
// rejected does not stop that: the report is the verifier-entries one and says so.
// Exit codes: 0 ok, 1 something failed (the JSON says what), 2 usage or an unreadable result.

import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, realpathSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { verdictOfRun } from "./check.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const USAGE =
  "usage: finish.mjs <runDir> --stage tree   (record the working-tree comparison before the suite runs)\n       finish.mjs <runDir> --result <file> [--usage <agents>,<tokens>,<seconds>] [--pr-dir <dir> --date <YYYY-MM-DD>] [--previous <report.md>] [--out <file>] [--checks <file>] [--follow-up <file>] [--no-render]\n";
const VALUE_FLAGS = ["--stage", "--result", "--usage", "--pr-dir", "--date", "--previous", "--out", "--checks", "--follow-up"];

const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const oneLine = (text) => String(text ?? "").replace(/\s+/g, " ").trim();

/** A JSON string holding JSON is read through, a few times at most. */
function unstring(value) {
  let v = value;
  for (let i = 0; i < 3 && typeof v === "string"; i += 1) v = JSON.parse(v);
  return v;
}

/** The engine's result object from the text of the file the Workflow tool wrote. */
export function engineResult(text) {
  let value = unstring(JSON.parse(text));
  if (isObject(value) && !("verify" in value) && !("coverage" in value) && "result" in value) value = unstring(value.result);
  if (!isObject(value)) throw new Error("the result is not an object");
  return value;
}

function node(script, args, cwd) {
  const r = spawnSync(process.execPath, [join(HERE, script), ...args], { encoding: "utf8", cwd, timeout: 300_000 });
  return { status: r.status ?? 2, stdout: (r.stdout ?? "").trim(), stderr: (r.stderr ?? "").trim() };
}

const lines = (text) => text.split("\n").map(oneLine).filter(Boolean);

function parseArgs(argv) {
  const [runDir, ...rest] = argv;
  const opts = { render: true };
  for (let i = 0; i < rest.length; i += 1) {
    if (rest[i] === "--no-render") {
      opts.render = false;
    } else if (VALUE_FLAGS.includes(rest[i]) && rest[i + 1] !== undefined) {
      opts[rest[i].slice(2)] = rest[i + 1];
      i += 1;
    } else {
      return undefined;
    }
  }
  if (opts.stage !== undefined && opts.stage !== "tree") return undefined;
  return runDir && !runDir.startsWith("--") && (opts.result !== undefined || opts.stage === "tree") ? { runDir: resolve(runDir), opts } : undefined;
}

const readJson = (file) => JSON.parse(readFileSync(file, "utf8"));

/** The working-tree paths that differ from before the review: capture.mjs check-tree, run in the reviewed repository. */
function compareTree(runDir) {
  const meta = readJson(join(runDir, "meta.json"));
  const tree = node("capture.mjs", ["check-tree", runDir], meta.root && existsSync(meta.root) ? meta.root : runDir);
  const parsed = JSON.parse(tree.stdout);
  if (!Array.isArray(parsed.changed)) throw new Error(parsed.reason ?? "no comparison");
  return parsed.changed;
}

/** `--stage tree`: compare now and record it in out/tree.json, for the finish that runs after the checks. */
export function stageTree(runDir) {
  try {
    const changed = compareTree(runDir);
    mkdirSync(join(runDir, "out"), { recursive: true });
    writeFileSync(join(runDir, "out", "tree.json"), `${JSON.stringify({ changed }, null, 2)}\n`);
    return { json: { ok: changed.length === 0, stage: "tree", changed, errors: [] }, code: changed.length === 0 ? 0 : 1 };
  } catch (error) {
    return { json: { ok: false, stage: "tree", changed: [], errors: [`tree: could not be compared (${oneLine(error instanceof Error ? error.message : String(error))})`] }, code: 2 };
  }
}

export function finish(runDir, opts) {
  const out = join(runDir, "out");
  const errors = [];
  const warnings = [];
  const checks = { findings: "fail", delivery: "none", report: "missing", tree: "fail" };
  const response = (extra) => ({
    ok: false,
    verdict: "READINESS NOT ESTABLISHED · the review did not finish",
    verdictEstablished: false,
    counts: null,
    checks,
    changed: [],
    reportPath: null,
    reportSource: "verifier entries",
    warnings,
    errors,
    ...extra,
  });

  let result;
  try {
    result = engineResult(readFileSync(opts.result, "utf8"));
  } catch (error) {
    errors.push(`the result file ${opts.result} cannot be read: ${oneLine(error instanceof Error ? error.message : String(error))}`);
    return { json: response({}), code: 2 };
  }
  if (!existsSync(join(runDir, "meta.json"))) {
    errors.push(`${runDir} is not a review run directory (no meta.json)`);
    return { json: response({}), code: 2 };
  }
  const meta = readJson(join(runDir, "meta.json"));

  // 1. Verbatim, and nothing stale from an earlier attempt at this run.
  mkdirSync(out, { recursive: true });
  for (const stale of ["verify.json", "coverage.json", "delivery.json", "report.json", "report.rejected.json", "verdict.txt", "checks.json", "follow-up.json"]) {
    rmSync(join(out, stale), { force: true });
  }
  for (const name of ["verify", "coverage", "delivery", "report"]) {
    if (isObject(result[name])) writeFileSync(join(out, `${name}.json`), `${JSON.stringify(result[name], null, 2)}\n`);
  }
  if (!isObject(result.verify)) errors.push("the engine returned no verify object");
  if (!isObject(result.coverage)) errors.push("the engine returned no coverage object, so the verdict will refuse");
  if (!isObject(result.report)) warnings.push("the engine returned no report object: the report is drawn from the verifier's entries");
  if (meta.hasSpecs === true && !isObject(result.delivery)) warnings.push("the spec was found but the engine returned no delivery: delivery was not checked");

  // 2. The schema and rule checks.
  if (isObject(result.verify)) {
    const found = node("check.mjs", ["findings", join(out, "verify.json")], runDir);
    checks.findings = found.status === 0 ? "ok" : "fail";
    if (found.status !== 0) errors.push(...lines(found.stdout || found.stderr).map((line) => `findings: ${line}`));
  } else {
    errors.push("findings: out/verify.json was not written");
  }
  if (isObject(result.delivery)) {
    const delivery = node("check.mjs", ["delivery", join(out, "delivery.json")], runDir);
    checks.delivery = delivery.status === 0 ? "ok" : "fail";
    if (delivery.status !== 0) errors.push(...lines(delivery.stdout || delivery.stderr).map((line) => `delivery: ${line}`));
  }
  let reportProblems = [];
  if (isObject(result.report) && isObject(result.verify)) {
    const report = node("check.mjs", ["report", runDir], runDir);
    if (report.status === 0) {
      checks.report = "ok";
    } else {
      checks.report = "rejected";
      reportProblems = lines(report.stdout || report.stderr);
      renameSync(join(out, "report.json"), join(out, "report.rejected.json"));
      warnings.push(`the merged writeup broke its rules (${reportProblems[0] ?? "unreadable"}${reportProblems.length > 1 ? ` and ${reportProblems.length - 1} more` : ""}); the report is drawn from the verifier's entries`);
    }
  }
  const reportSource = checks.report === "ok" ? "report.json" : "verifier entries";

  // 3. Verdict and tree.
  const verdict = node("check.mjs", ["verdict", runDir], runDir);
  const verdictEstablished = verdict.status === 0;
  // The counts are the verdict's own (tallyOf over the same units), so this JSON, the report's Findings row and the
  // batch table cannot disagree with the sentence.
  const counts = verdictEstablished ? (verdictOfRun(runDir).counts ?? null) : null;
  const verdictLine = verdict.stdout.split("\n")[0] || "READINESS NOT ESTABLISHED · check.mjs verdict printed nothing";
  if (!verdictEstablished) errors.push(`verdict: ${verdictLine}`);
  let changed = [];
  try {
    const recorded = join(out, "tree.json");
    changed = existsSync(recorded) ? readJson(recorded).changed : compareTree(runDir);
    if (!Array.isArray(changed)) throw new Error("out/tree.json holds no list");
    checks.tree = changed.length === 0 ? "ok" : "fail";
    if (changed.length > 0) errors.push(`tree: ${changed.length} path(s) changed during the review: ${changed.slice(0, 10).join(", ")}${changed.length > 10 ? ", ..." : ""}`);
  } catch (error) {
    errors.push(`tree: could not be compared (${oneLine(error instanceof Error ? error.message : String(error))})`);
  }

  // 4. The checks and follow-up the report shows.
  try {
    if (opts.checks !== undefined) {
      const given = readJson(opts.checks);
      if (!Array.isArray(given)) throw new Error("--checks must hold a JSON list");
      const mine = [
        { name: "Findings schema", state: checks.findings === "ok" ? "PASS" : "FAIL", detail: "" },
        { name: "Verdict check", state: verdictEstablished ? "PASS" : "FAIL", detail: "" },
        checks.report === "ok"
          ? { name: "Report data", state: "PASS", detail: "every verified entry is in one finding" }
          : { name: "Report data", state: "FAIL", detail: "rendered from unmerged entries" },
        checks.tree === "ok" ? { name: "Working tree", state: "PASS", detail: "unchanged" } : { name: "Working tree", state: "FAIL", detail: `${changed.length} paths changed during the review` },
      ];
      writeFileSync(join(out, "checks.json"), `${JSON.stringify([...mine, ...given], null, 2)}\n`);
    }
    if (opts["follow-up"] !== undefined) {
      const items = readJson(opts["follow-up"]);
      if (!Array.isArray(items) || items.some((item) => typeof item !== "string")) throw new Error("--follow-up must hold a JSON list of strings");
      writeFileSync(join(out, "follow-up.json"), `${JSON.stringify(items, null, 2)}\n`);
    }
  } catch (error) {
    errors.push(`input: ${oneLine(error instanceof Error ? error.message : String(error))}`);
  }

  // 5. The report.
  let reportPath = null;
  const recorded = join(out, "report-path.txt");
  if (opts.render && isObject(result.verify)) {
    const args = [runDir];
    for (const flag of ["usage", "pr-dir", "date", "previous", "out"]) if (opts[flag] !== undefined) args.push(`--${flag}`, opts[flag]);
    // Idempotent per run directory: a report this run already wrote is rewritten in place, not repeated as -2.
    const earlier = existsSync(recorded) ? readFileSync(recorded, "utf8").split("\n")[0].trim() : "";
    if (earlier !== "" && existsSync(earlier)) {
      const at = args.indexOf("--out");
      if (at >= 0) args.splice(at, 2);
      args.push("--out", earlier, "--overwrite");
    }
    const rendered = node("report.mjs", args, runDir);
    if (rendered.status === 0) {
      reportPath = rendered.stdout.split("\n").pop();
      writeFileSync(recorded, `${reportPath}\n`);
    } else {
      errors.push(`report: ${oneLine(rendered.stderr || rendered.stdout)}`);
    }
  }

  const failedChecks = checks.findings !== "ok" || checks.delivery === "fail" || checks.tree !== "ok";
  const ok = !failedChecks && verdictEstablished && errors.length === 0 && (reportPath !== null || !opts.render);
  return { json: response({ ok, verdict: verdictLine, verdictEstablished, counts, changed, reportPath, reportSource }), code: ok ? 0 : 1 };
}

function main(argv) {
  const parsed = parseArgs(argv);
  if (parsed === undefined) {
    process.stderr.write(USAGE);
    return 2;
  }
  // Whatever throws (an unreadable meta.json, a rename that fails) still ends in the one JSON line the skill reads.
  try {
    const { json, code } = parsed.opts.stage === "tree" ? stageTree(parsed.runDir) : finish(parsed.runDir, parsed.opts);
    process.stdout.write(`${JSON.stringify(json)}\n`);
    return code;
  } catch (error) {
    process.stdout.write(`${JSON.stringify({ ok: false, reason: oneLine(error instanceof Error ? error.message : String(error)) })}\n`);
    return 2;
  }
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  process.exitCode = main(process.argv.slice(2));
}
