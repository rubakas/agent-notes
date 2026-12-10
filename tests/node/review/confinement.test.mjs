// A step never reads outside the repository under review: the block every prompt carries, the
// self-report that fails a dimension, the location rule of check.mjs, and the root the capture states.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, realpathSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import { CAPTURE_DIR } from "../../../agent_notes/data/skills/review/scripts/runDir.mjs";
import { withStep } from "./stepLabel.mjs";

const SKILL = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");
const CAPTURE = join(SKILL, "scripts", "capture.mjs");
const CHECK = join(SKILL, "scripts", "check.mjs");
const ENGINE_SRC = readFileSync(join(SKILL, "engine", "review.js"), "utf8");
const TEMPLATE_SRC = readFileSync(join(SKILL, "engine", "review.template.js"), "utf8");

const ENGINE = vm.runInThisContext(
  `(async function (args, agent, parallel, phase, log, pipeline) {\n${ENGINE_SRC.replace("export const meta", "const meta")}\n})`,
  { filename: "engine.js" }
);

const ROOT = "/work/under review/repo";
const RUN = `${ROOT}/${CAPTURE_DIR}/r1`;
const SCHEMA_STEPS = ["delivery", "verify", "writeup"];
const PARTS = [
  { n: 1, files: ["a/x.py"], lines: 500 },
  { n: 2, files: ["b/y.py"], lines: 400 },
];

async function runEngine(args, answer = () => undefined) {
  const calls = [];
  const logs = [];
  const agent = async (prompt, rawOpts) => {
    const opts = withStep(rawOpts);
    calls.push({ prompt, opts });
    const custom = answer(opts.label, prompt);
    if (custom !== undefined) return custom;
    if (opts.label.startsWith("verify")) return { codeReviewFindings: [] };
    if (opts.label === "delivery") return { specSourcesProvided: true, codeReviewDelivery: [] };
    if (opts.label === "writeup") return { findings: [], questions: [], nits: [], dropped: { raised: 0, refuted: 0, answered: 0 } };
    return `${opts.label} output`;
  };
  const parallel = async (thunks) => Promise.all(thunks.map((thunk) => thunk()));
  const pipeline = async (items, fn) => Promise.all(items.map((item) => fn(item).catch(() => null)));
  const value = await ENGINE({ runDir: RUN, root: ROOT, hasSpecs: true, ...args }, agent, parallel, () => {}, (line) => logs.push(line), pipeline);
  return { calls, logs, value };
}

const blockOf = (prompt) => prompt.slice(prompt.lastIndexOf("\n\n<repository-root>\n"));
// The sentences every step shares: the block up to the sentence that says how the step reports.
const sharedPart = (block) => block.slice(0, block.indexOf(" Fill `readsOutsideRoot`") >= 0 ? block.indexOf(" Fill `readsOutsideRoot`") : block.indexOf(" End your answer"));

describe("the confinement block in every step prompt", () => {
  it("names the root, requires absolute paths under it, forbids relative ones and gives the reason", async () => {
    const { calls } = await runEngine({});
    assert.deepEqual(
      calls.map((call) => call.opts.label).sort(),
      ["brief", "correctness", "delivery", "falsifiability", "radius", "security", "spec", "standards", "verify", "writeup"]
    );
    for (const { prompt, opts } of calls) {
      const block = blockOf(prompt);
      assert.ok(block.includes(`\`${ROOT}\``), `${opts.label}: the root is missing`);
      assert.match(block, /MUST be absolute and under/, opts.label);
      assert.ok(block.includes(`under the run directory \`${RUN}\``), opts.label);
      assert.match(block, /a relative path is forbidden/, opts.label);
      assert.ok(block.includes(`prefix them with \`${ROOT}/\``), `${opts.label}: no prefix instruction`);
      assert.match(block, /DIFFERENT checkout/, opts.label);
      assert.match(block, /review the wrong code without any sign of it/, `${opts.label}: no reason`);
      assert.ok(block.endsWith("\n</repository-root>"), opts.label);
    }
  });

  it("is one fragment: the shared part is byte-identical across the steps", async () => {
    const { calls } = await runEngine({});
    const shared = new Set(calls.map((call) => sharedPart(blockOf(call.prompt))));
    assert.equal(shared.size, 1, [...shared].join("\n---\n"));
    assert.equal(TEMPLATE_SRC.split("<repository-root>").length - 1, 1, "the template holds the fragment once");
    assert.ok(ENGINE_SRC.includes("<repository-root>"), "the built review.js carries it");
  });

  it("says how each step reports: a field for the schema steps, a closing line for the text steps", async () => {
    const { calls } = await runEngine({});
    for (const { prompt, opts } of calls) {
      const block = blockOf(prompt);
      if (SCHEMA_STEPS.includes(opts.label)) assert.match(block, /Fill `readsOutsideRoot`/, opts.label);
      else assert.match(block, /End your answer with one last line, `READS OUTSIDE ROOT: none`/, opts.label);
    }
  });

  it("tells the verifier to decline an entry outside the root as outside-root", async () => {
    const { calls } = await runEngine({});
    for (const call of calls) {
      const has = /`outside-root:`/.test(blockOf(call.prompt));
      assert.equal(has, call.opts.label === "verify", call.opts.label);
    }
  });

  it("is in every part's prompts too, and the part material names the root", async () => {
    const { calls } = await runEngine({ parts: PARTS, hasSpecs: false });
    const labels = calls.map((call) => call.opts.label);
    assert.ok(labels.includes("correctness 2/2") && labels.includes("verify 1/2"));
    for (const call of calls) assert.ok(blockOf(call.prompt).includes(`\`${ROOT}\``), call.opts.label);
  });

  it("refuses to start without an absolute root", async () => {
    await assert.rejects(runEngine({ root: undefined }), /requires args\.root/);
    await assert.rejects(runEngine({ root: "relative/repo" }), /requires args\.root/);
  });
});

describe("the self-report of reads outside the root", () => {
  it("accepts `none` and a missing line, and does not pass the line on", async () => {
    const { value, calls } = await runEngine({}, (label) => (label === "correctness" ? "a finding\nREADS OUTSIDE ROOT: none" : undefined));
    assert.deepEqual(value.coverage.failed, []);
    const verify = calls.find((call) => call.opts.label === "verify").prompt;
    assert.ok(verify.includes("a finding"));
    assert.ok(!verify.includes("READS OUTSIDE ROOT: none\n") || verify.indexOf("READS OUTSIDE ROOT: none") > verify.indexOf("<repository-root>"));
  });

  it("fails a text dimension that names a path, with the paths in the reason", async () => {
    const { value } = await runEngine({}, (label) => (label === "security" ? "x\nREADS OUTSIDE ROOT: /real/checkout/a.py, /real/checkout/b.py" : undefined));
    assert.deepEqual(value.coverage.failed, [
      { step: "security", reason: "read outside the repository under review: /real/checkout/a.py, /real/checkout/b.py" },
    ]);
    assert.ok(!value.coverage.ran.includes("security"));
    assert.ok(value.coverage.ran.includes("correctness"));
  });

  it("ignores a harness result file by its path, with or without a note in parentheses", async () => {
    const saved = "/private/tmp/session/tool-results/toolu_01AbC.txt";
    const line = `x\nREADS OUTSIDE ROOT: ${saved} (Grep output persistence only, not opened)`;
    const { value } = await runEngine({}, (label) => (label === "correctness" ? line : undefined));
    assert.deepEqual(value.coverage.failed, []);
    const field = await runEngine({}, (label) =>
      label === "delivery" ? { specSourcesProvided: true, codeReviewDelivery: [], readsOutsideRoot: [saved, `${saved} (not opened)`] } : undefined
    );
    assert.deepEqual(field.value.coverage.failed, []);
  });

  it("still fails for a real outside path listed beside a harness file, and for a lookalike", async () => {
    const mixed = "x\nREADS OUTSIDE ROOT: /real/checkout/a.py, /s/tool-results/toolu_9.txt (saved, not opened)";
    const { value } = await runEngine({}, (label) => (label === "security" ? mixed : undefined));
    assert.deepEqual(value.coverage.failed, [{ step: "security", reason: "read outside the repository under review: /real/checkout/a.py" }]);
    for (const lookalike of ["/s/tool-results/notes.txt", "/s/other/toolu_9.txt", "/s/tool-results/sub/toolu_9.txt/x.py"]) {
      const out = await runEngine({}, (label) => (label === "security" ? `x\nREADS OUTSIDE ROOT: ${lookalike}` : undefined));
      assert.deepEqual(out.value.coverage.failed.map((entry) => entry.step), ["security"], lookalike);
    }
  });

  it("tells every step that opening a saved tool result is allowed and is not reported", async () => {
    const { calls } = await runEngine({});
    for (const call of calls) assert.match(blockOf(call.prompt), /harness may save it to a file outside the root and name that file: opening that file is allowed and is not reported/, call.opts.label);
  });

  it("fails the delivery dimension from its readsOutsideRoot field", async () => {
    const { value } = await runEngine({}, (label) =>
      label === "delivery" ? { specSourcesProvided: true, codeReviewDelivery: [], readsOutsideRoot: ["/real/checkout/spec.md"] } : undefined
    );
    assert.deepEqual(value.coverage.failed.map((entry) => entry.step), ["delivery"]);
    assert.match(value.coverage.failed[0].reason, /\/real\/checkout\/spec\.md/);
  });

  it("names the failed part when one part reads outside the root", async () => {
    const { value } = await runEngine({ parts: PARTS, hasSpecs: false }, (label) =>
      label === "correctness 2/2" ? "x\nREADS OUTSIDE ROOT: /real/checkout/y.py" : undefined
    );
    assert.deepEqual(value.coverage.failed.map((entry) => entry.step), ["correctness[part 2]"]);
  });

  it("ends the run when the radius or the verifier read outside the root, and drops a writeup that did", async () => {
    await assert.rejects(runEngine({}, (label) => (label === "radius" ? "r\nREADS OUTSIDE ROOT: /real/a.py" : undefined)), /radius read outside the repository under review: \/real\/a\.py/);
    await assert.rejects(
      runEngine({}, (label) => (label === "verify" ? { codeReviewFindings: [], readsOutsideRoot: ["/real/a.py"] } : undefined)),
      /verify read outside the repository under review/
    );
    const { value, logs } = await runEngine({}, (label) => (label === "writeup" ? { findings: [], questions: [], nits: [], dropped: {}, readsOutsideRoot: ["/real/a.py"] } : undefined));
    assert.ok(!("report" in value));
    assert.ok(logs.some((line) => /writeup read outside the repository under review/.test(line)));
  });
});

describe("check.mjs findings: the location rule", () => {
  const run = (...args) => spawnSync(process.execPath, [CHECK, ...args], { encoding: "utf8" });
  const entry = (over) => ({
    claim: "c", file: "src/a.py", line: 1, quote: "q", verdict: "CONFIRMED", citationAccurate: true, evidenceBasis: "file-content", evidence: "traced",
    remedyScope: "single-site", sites: [], scope: "introduced", kind: "defect", severity: "major", severityRationale: "r",
    probes: { guard: "none", reachability: "reachable", remedy: "fix", callers: "one", scope: "diff" }, correctedWording: "", ...over,
  });
  function fixture(entries, meta = true) {
    const dir = realpathSync(mkdtempSync(join(tmpdir(), "review-conf.")));
    const repo = join(dir, "repo");
    mkdirSync(join(repo, "src"), { recursive: true });
    writeFileSync(join(repo, "src", "a.py"), "x = 1\n");
    const runDir = join(dir, "run");
    mkdirSync(join(runDir, "out"), { recursive: true });
    if (meta) writeFileSync(join(runDir, "meta.json"), JSON.stringify({ root: repo }));
    const file = join(runDir, "out", "verify.json");
    writeFileSync(file, JSON.stringify({ codeReviewFindings: entries }));
    return { dir, repo, runDir, file };
  }

  it("accepts a relative file that exists and an absolute one under the root", () => {
    const relative = fixture([entry({})]);
    assert.equal(run("findings", relative.file).status, 0, run("findings", relative.file).stdout);
    const abs = fixture([entry({})]);
    writeFileSync(abs.file, JSON.stringify({ codeReviewFindings: [entry({ file: join(abs.repo, "src", "a.py") })] }));
    assert.equal(run("findings", abs.file).status, 0);
  });

  it("rejects an absolute file outside the root, naming it", () => {
    const { file } = fixture([entry({ file: "/real/checkout/src/a.py" })]);
    const out = run("findings", file);
    assert.equal(out.status, 1);
    assert.match(out.stdout, /codeReviewFindings\[0\]\.file: "\/real\/checkout\/src\/a\.py" is outside the repository under review/);
  });

  it("rejects a relative file that is missing under the root or leaves it through ..", () => {
    const missing = run("findings", fixture([entry({ file: "src/gone.py" })]).file);
    assert.equal(missing.status, 1);
    assert.match(missing.stdout, /does not exist under the repository under review/);
    const escaping = run("findings", fixture([entry({ file: "../outside.py" })]).file);
    assert.equal(escaping.status, 1);
    assert.match(escaping.stdout, /leaves the repository under review/);
  });

  it("holds the sites to the same rule", () => {
    const { file } = fixture([entry({ remedyScope: "sites-differ", sites: [{ file: "/real/checkout/b.py", line: 2, remedySafe: true, remedyNote: "n" }] })]);
    const out = run("findings", file);
    assert.equal(out.status, 1);
    assert.match(out.stdout, /sites\[0\]\.file/);
  });

  it("lets a declined entry and an absence-of-file entry through, as the verifier writes them", () => {
    const { file } = fixture([
      entry({ file: "/real/checkout/src/a.py", verdict: "DECLINED", citationAccurate: false, severityRationale: "outside-root: read in another checkout" }),
      entry({ file: "src/never-written.py", evidenceBasis: "absence-of-file" }),
      entry({ file: "radius", verdict: "UNVERIFIABLE", line: 0 }),
    ]);
    assert.equal(run("findings", file).status, 0, run("findings", file).stdout);
  });

  it("takes the root from --root, and applies no rule without any root", () => {
    const { file, repo } = fixture([entry({ file: "src/gone.py" })], false);
    assert.equal(run("findings", file).status, 0, "no meta.json and no --root: the rule is off");
    assert.equal(run("findings", file, "--root", repo).status, 1);
  });

  it("makes the verdict refuse on an outside file or a self-reported outside read", () => {
    const outside = fixture([entry({ file: "/real/checkout/src/a.py" })]);
    assert.match(run("verdict", outside.runDir).stdout, /^READINESS NOT ESTABLISHED · .*outside the repository under review/);
    const reported = fixture([]);
    writeFileSync(reported.file, JSON.stringify({ codeReviewFindings: [], readsOutsideRoot: ["/real/checkout/a.py"] }));
    writeFileSync(join(reported.runDir, "out", "coverage.json"), JSON.stringify({ ran: ["falsifiability", "correctness", "security", "radius", "standards"], failed: [], skipped: [{ step: "delivery", reason: "no spec sources" }, { step: "spec", reason: "no spec sources" }] }));
    assert.match(run("verdict", reported.runDir).stdout, /^READINESS NOT ESTABLISHED · the verifier read outside the repository under review: \/real\/checkout\/a\.py/);
  });
});

describe("the capture states the root", () => {
  function repo() {
    const dir = realpathSync(mkdtempSync(join(tmpdir(), "review-root.")));
    const env = { ...process.env, GIT_AUTHOR_NAME: "t", GIT_AUTHOR_EMAIL: "t@example.com", GIT_COMMITTER_NAME: "t", GIT_COMMITTER_EMAIL: "t@example.com", GIT_CONFIG_NOSYSTEM: "1" };
    const git = (...args) => {
      const out = spawnSync("git", args, { cwd: dir, encoding: "utf8", env });
      assert.equal(out.status, 0, out.stderr);
    };
    git("init", "-q", "-b", "main");
    writeFileSync(join(dir, "README.md"), "base\n");
    git("add", "-A");
    git("commit", "-q", "-m", "base");
    for (let i = 0; i < 62; i++) {
      mkdirSync(join(dir, `pkg${String(i % 3)}`, "mod"), { recursive: true });
      writeFileSync(join(dir, `pkg${String(i % 3)}`, "mod", `f${String(i)}.py`), Array.from({ length: 30 }, (_, n) => `v_${String(i)}_${String(n)} = ${String(n)}`).join("\n") + "\n");
    }
    git("add", "-A");
    git("commit", "-q", "-m", "change");
    const out = spawnSync(process.execPath, [CAPTURE, "--base", "HEAD~1"], { cwd: dir, encoding: "utf8", env });
    return { dir, meta: JSON.parse(out.stdout) };
  }

  it("writes the root as the first line of material.md and of every part file", () => {
    const { dir, meta } = repo();
    const note = `Repository under review: ${dir}. All paths below are relative to it.`;
    assert.equal(meta.root, dir);
    assert.ok(meta.parts.length >= 2);
    assert.equal(readFileSync(join(meta.runDir, "material.md"), "utf8").split("\n")[0], note);
    for (const part of meta.parts) {
      assert.equal(readFileSync(join(meta.runDir, `material.part-${String(part.n)}.md`), "utf8").split("\n")[0], note);
    }
  });
});

describe("check.mjs findings: the length limits of the verifier's output", () => {
  const run = (file) => spawnSync(process.execPath, [CHECK, "findings", file], { encoding: "utf8" });
  const base = () => ({
    claim: "c", file: "src/a.py", line: 1, quote: "q", verdict: "CONFIRMED", citationAccurate: true, evidenceBasis: "file-content", evidence: "traced",
    remedyScope: "sites-differ", sites: [{ file: "src/a.py", line: 1, remedySafe: true, remedyNote: "One sentence." }], scope: "introduced", kind: "defect", severity: "major",
    severityRationale: "r", probes: { guard: "none", reachability: "reachable", remedy: "fix", callers: "one", scope: "diff" }, correctedWording: "",
  });
  const write = (entry) => {
    const dir = mkdtempSync(join(tmpdir(), "review-len."));
    const file = join(dir, "verify.json");
    writeFileSync(file, JSON.stringify({ codeReviewFindings: [entry] }));
    return file;
  };

  it("accepts a probe or remedy note of 240 characters and refuses one of 241, naming the field", () => {
    const ok = base();
    ok.probes.guard = "g".repeat(240);
    ok.sites[0].remedyNote = "n".repeat(240);
    assert.equal(run(write(ok)).status, 0, run(write(ok)).stdout);
    const long = base();
    long.probes.reachability = "r".repeat(241);
    const probes = run(write(long));
    assert.equal(probes.status, 1);
    assert.match(probes.stdout, /probes\/reachability: must be at most 240 characters/);
    const note = base();
    note.sites[0].remedyNote = "n".repeat(241);
    assert.match(run(write(note)).stdout, /sites\/0\/remedyNote: must be at most 240 characters/);
  });

  it("leaves severityRationale and correctedWording unlimited: full prose goes there", () => {
    const entry = base();
    entry.severityRationale = "s".repeat(2000);
    entry.correctedWording = "w".repeat(2000);
    assert.equal(run(write(entry)).status, 0);
  });
});

describe("the callers outside the change reach the finders", () => {
  const PROMPT_DIR = join(SKILL, "references", "prompts");
  const prompt = (name) => readFileSync(join(PROMPT_DIR, `${name}.md`), "utf8");

  it("makes the radius step answer an External callers section for every kind of caller, with a valid empty answer", () => {
    const text = prompt("radius");
    assert.match(text, /\*\*External callers\*\*/);
    for (const kind of ["hooks", "CI workflows", "shell scripts", "other tools' configuration", "documentation that tells users to script it"]) {
      assert.ok(text.includes(kind), kind);
    }
    assert.match(text, /file:line/);
    assert.match(text, /REGISTERS its callers/);
    assert.match(text, /one line per registered command or call site/);
    assert.match(text, /never one statement about the callers as a group/);
    assert.match(text, /\(a\) the `file:line` where it is registered, \(b\) the path from that command or call site to the changed behaviour, and \(c\) the `file:line` of the guard[^.]*or the words `no guard`/);
    assert.match(text, /`none found, searched X, Y, Z`/);
    assert.match(text, /The `External callers` section comes last and is never omitted/);
    assert.match(text, /`N registered, N traced`/);
  });

  it("gives correctness a short checklist of defect classes, each answered `checked, clean` or a finding", () => {
    const text = prompt("correctness");
    const start = text.indexOf("Defect classes to check");
    const block = text.slice(start, text.indexOf("Include only real defects:"));
    const items = block.split("\n").filter((line) => line.startsWith("- "));
    assert.equal(items.length, 7);
    assert.ok(block.split("\n").filter((line) => line.trim() !== "").length < 15, "under 15 lines");
    assert.match(block, /`checked, clean`/);
    assert.match(text, /The `External callers` section of the blast-radius report is part of your input/);
    assert.match(text, /Every line that ends `no guard` is a candidate finding/);
    assert.match(text, /fewer traced than registered[^.]*coverage gap/);
    assert.match(prompt("security"), /The `External callers` section of the blast-radius report is part of your input/);
  });

  it("names no evaluation case and no specific exit status or tool in any prompt: the gate is not taught the answer", () => {
    const cases = readdirSync(join(SKILL, "..", "..", "..", "..", "tests", "eval", "review", "cases"));
    assert.ok(cases.length > 0);
    for (const name of readdirSync(PROMPT_DIR)) {
      const text = readFileSync(join(PROMPT_DIR, name), "utf8");
      for (const id of cases) assert.ok(!text.includes(id), `${name} names the case ${id}`);
      assert.ok(!/exit (code )?2\b|treats? .{0,20}as block|Claude Code/i.test(text), `${name} carries a specific exit status or tool`);
    }
  });

  it("hands the whole radius output, section included, to correctness and security, whole-change and by part", async () => {
    const radius = "blast radius output\n## External callers\n- settings.json:12 registers the command";
    for (const parts of [undefined, PARTS]) {
      const { calls } = await runEngine({ parts, hasSpecs: false }, (label) => (label === "radius" ? radius : undefined));
      const wanted = calls.filter((call) => /^(correctness|security)\b/.test(call.opts.label));
      assert.ok(wanted.length >= 2);
      for (const call of wanted) assert.ok(call.prompt.includes(radius), `${call.opts.label} did not receive the External callers section`);
    }
  });
});
